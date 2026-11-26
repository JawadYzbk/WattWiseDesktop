"""Silent self-update from GitHub releases (packaged build only).

Flow, for an install at ...\\WattWise\\WattWise.exe:
1. check(): ask GitHub for the latest release; newer than __version__ and it
   carries WattWise-win64.zip -> download it next to the install, verify the
   size (and SHA-256 when GitHub lists one), unzip into ...\\WattWise.new.
2. The running app starts ...\\WattWise.new\\WattWise.exe --finish-update and quits.
3. finish_update() (in that staged copy): waits for the old process to exit,
   renames WattWise -> WattWise.old, copies WattWise.new -> WattWise, carries
   over any config/log kept inside the install folder, starts the new exe from
   the normal path (so autostart keeps pointing at it) and checks it stays up;
   if it dies straight away, the old version is put back.
4. The new version deletes WattWise.old / WattWise.new once it has run a while.
Everything is silent; problems are only logged.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

from . import __version__

REPO = "JawadYzbk/WattWiseDesktop"
ASSET_NAME = "WattWise-win64.zip"
EXE_NAME = "WattWise.exe"
# For testing against a local server: URL of a JSON shaped like GitHub's "latest release".
LATEST_URL = os.environ.get("WATTWISE_UPDATE_URL") or f"https://api.github.com/repos/{REPO}/releases/latest"
USER_AGENT = "WattWise-Desktop-Updater"

FINISH_FLAG = "--finish-update"
UPDATED_FLAG = "--updated"


def parse_version(text):
    parts = []
    for piece in str(text or "").strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple((parts + [0, 0, 0])[:3])


def is_packaged():
    return bool(getattr(sys, "frozen", False))


def install_dir():
    return os.path.dirname(os.path.abspath(sys.executable))


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def _latest_from_web():
    """Fallback when the API is rate-limited (60 calls/hour per IP, easily hit on a
    VPN or shared connection): github.com/<repo>/releases/latest redirects to the
    newest tag, and release files have a fixed download URL. No size or checksum
    then; the zip is still tested and must contain WattWise.exe."""
    with _get(f"https://github.com/{REPO}/releases/latest") as r:
        final = r.geturl()
    tag = final.rstrip("/").rsplit("/", 1)[-1]
    if "/releases/tag/" not in final or not tag:
        return None
    return {"version": tag, "url": f"https://github.com/{REPO}/releases/download/{tag}/{ASSET_NAME}",
            "size": 0, "sha256": None}


def latest_release():
    """{"version", "url", "size", "sha256"} of the newest release with our zip, or None."""
    try:
        with _get(LATEST_URL) as r:
            rel = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (403, 429) and "WATTWISE_UPDATE_URL" not in os.environ:
            return _latest_from_web()
        raise
    if rel.get("draft") or rel.get("prerelease"):
        return None
    for a in rel.get("assets") or []:
        if a.get("name") == ASSET_NAME:
            digest = a.get("digest") or ""
            return {
                "version": rel.get("tag_name", ""),
                "url": a.get("browser_download_url"),
                "size": int(a.get("size") or 0),
                "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None,
            }
    return None


def newer_release():
    rel = latest_release()
    if rel and parse_version(rel["version"]) > parse_version(__version__):
        return rel
    return None


def stage(rel, app_dir, log):
    """Download and unpack the release beside the install. Returns the staged exe path."""
    zip_path = app_dir + ".download.zip"
    staged = app_dir + ".new"
    h = hashlib.sha256()
    got = 0
    with _get(rel["url"], timeout=60) as r, open(zip_path, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            got += len(chunk)
    if rel["size"] and got != rel["size"]:
        raise IOError(f"download incomplete ({got} of {rel['size']} bytes)")
    if rel["sha256"] and h.hexdigest() != rel["sha256"]:
        raise IOError("download checksum mismatch")
    shutil.rmtree(staged, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        if z.testzip() is not None:
            raise IOError("download is corrupt")
        z.extractall(staged)
    os.remove(zip_path)
    # The zip holds a top-level WattWise\ folder; accept a flat zip too.
    root = staged
    if not os.path.exists(os.path.join(root, EXE_NAME)):
        subs = [d for d in os.listdir(staged) if os.path.isdir(os.path.join(staged, d))]
        if len(subs) == 1 and os.path.exists(os.path.join(staged, subs[0], EXE_NAME)):
            inner = os.path.join(staged, subs[0])
            tmp = staged + ".tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            os.rename(inner, tmp)
            shutil.rmtree(staged)
            os.rename(tmp, staged)
    exe = os.path.join(staged, EXE_NAME)
    if not os.path.exists(exe):
        raise IOError(f"{EXE_NAME} missing from the update")
    log(f"Update {rel['version']} downloaded and unpacked ({got // 1024} KB).")
    return exe


def _flags():
    return (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0))


def _spawn(args):
    try:
        return subprocess.Popen(args, creationflags=_flags(), close_fds=True)
    except OSError:
        # Breaking away from a job object can be refused; start normally instead.
        return subprocess.Popen(args, creationflags=subprocess.DETACHED_PROCESS
                                | subprocess.CREATE_NEW_PROCESS_GROUP, close_fds=True)


def launch_finisher(staged_exe, app_dir):
    _spawn([staged_exe, FINISH_FLAG, app_dir, str(os.getpid())])


# -- step 3, runs inside the staged copy ------------------------------------
def _wait_for_exit(pid, timeout=30):
    import ctypes
    SYNCHRONIZE = 0x00100000
    k32 = ctypes.windll.kernel32
    handle = k32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not handle:
        return True  # already gone
    try:
        return k32.WaitForSingleObject(handle, int(timeout * 1000)) == 0
    finally:
        k32.CloseHandle(handle)


def _retry(fn, tries=40, delay=0.25):
    for i in range(tries):
        try:
            return fn()
        except OSError:
            if i == tries - 1:
                raise
            time.sleep(delay)  # antivirus or Explorer can hold files for a moment


def finish_update(app_dir, pid, log):
    staged = install_dir()
    old = app_dir + ".old"
    exe = os.path.join(app_dir, EXE_NAME)
    try:
        if not _wait_for_exit(pid):
            log("Update: old WattWise did not exit; update postponed.")
            return
        if os.path.exists(old):
            _retry(lambda: shutil.rmtree(old))
        _retry(lambda: os.rename(app_dir, old))
    except OSError as e:
        log(f"Update: could not move the old version aside ({e}); keeping it.")
        if os.path.exists(exe):
            _spawn([exe])
        return

    try:
        shutil.copytree(staged, app_dir)
        # Settings or logs kept inside the install folder (when there is no
        # ShinePlatform folder above it) must survive the swap.
        for name in os.listdir(old):
            src = os.path.join(old, name)
            if os.path.isfile(src) and name.lower().endswith((".json", ".log")) \
                    and not os.path.exists(os.path.join(app_dir, name)):
                shutil.copy2(src, os.path.join(app_dir, name))
        proc = _spawn([exe, UPDATED_FLAG])
        time.sleep(12)
        if proc.poll() is not None:
            raise RuntimeError(f"new version exited straight away (code {proc.returncode})")
        log("Update installed; new version is running.")
    except Exception as e:
        log(f"Update failed ({e}); restoring the previous version.")
        shutil.rmtree(app_dir, ignore_errors=True)
        try:
            _retry(lambda: os.rename(old, app_dir))
        except OSError as e2:
            log(f"Update: restore failed too ({e2}).")
            return
        _spawn([exe])


def cleanup(app_dir, log):
    """Remove leftovers from an earlier update (run once the app has been up a while)."""
    for path in (app_dir + ".old", app_dir + ".new", app_dir + ".new.tmp"):
        if os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)
            if not os.path.exists(path):
                log(f"Removed {os.path.basename(path)}.")
    try:
        os.remove(app_dir + ".download.zip")
    except OSError:
        pass
