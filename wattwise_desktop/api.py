"""On-demand server calls for the window (history pages, devices, sign-in).

Live telemetry, grid history and the forecast come from tray_app's worker; this
module only covers what the user asks for. All functions block: call them via
tasks.run_async. `cfg` is the tray app's live config dict (shared, updated here
when a new session token is issued).
"""
import requests

TIMEOUT = 30  # Render instances can be slow to wake up


class ApiError(Exception):
    pass


def base_url(cfg):
    ip = (cfg.get("api_ip") or "").strip()
    port = str(cfg.get("api_port") or "").strip()
    if not ip:
        raise ApiError("Enter your server address in Settings.")
    if ip.startswith(("http://", "https://")):
        url = ip
    else:
        host = ip.split("/")[0].split(":")[0]
        local = host == "localhost" or host.replace(".", "").isdigit() or "." not in host
        url = ("http://" if local else "https://") + ip
    if port and port not in ("80", "443") and ":" not in url.split("//", 1)[1]:
        url = f"{url}:{port}"
    return url.rstrip("/")


def _detail(res):
    try:
        return res.json().get("detail") or f"Request failed ({res.status_code})."
    except Exception:
        return f"Request failed ({res.status_code})."


def login(cfg, username=None, password=None):
    """Signs in, stores the token in cfg and returns it."""
    username = cfg.get("username") if username is None else username
    password = cfg.get("password") if password is None else password
    res = requests.post(f"{base_url(cfg)}/api/auth/login",
                        json={"username": username, "password": password}, timeout=TIMEOUT)
    if res.status_code != 200:
        raise ApiError(_detail(res))
    cfg["token"] = res.json().get("token")
    return cfg["token"]


def _request(cfg, method, path, **kw):
    def call():
        headers = {"Authorization": f"Bearer {cfg.get('token') or ''}"}
        return requests.request(method, f"{base_url(cfg)}{path}", headers=headers, timeout=TIMEOUT, **kw)

    res = call()
    unauthorized = res.status_code == 401 or (res.status_code == 500 and _detail(res).startswith("401"))
    if unauthorized and cfg.get("username") and cfg.get("password"):
        login(cfg)
        res = call()
    if res.status_code != 200:
        raise ApiError(_detail(res))
    return res.json()


def history(cfg, page=1, limit=50, sort_by="timestamp", order="desc", **filters):
    params = {"page": page, "limit": limit, "sort_by": sort_by, "order": order}
    params.update({k: v for k, v in filters.items() if v not in (None, "")})
    data = _request(cfg, "GET", "/api/history", params=params)
    if isinstance(data, list):
        return {"total": len(data), "page": 1, "limit": len(data), "pages": 1, "data": data}
    return data


def devices(cfg):
    return _request(cfg, "GET", "/api/devices")


def select_device(cfg, serial):
    return _request(cfg, "POST", "/api/devices/select", json={"serial_number": serial})


def logout(cfg):
    try:
        requests.post(f"{base_url(cfg)}/api/auth/logout",
                      headers={"Authorization": f"Bearer {cfg.get('token') or ''}"}, timeout=10)
    except Exception:
        pass
