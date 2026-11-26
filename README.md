# WattWise for Windows

Tray app and desktop window for a MonitorMyInverter server: live battery, grid
and solar values, grid on/off alerts with sound, a low-battery siren with a
spoken warning, history, and a grid forecast. It is the Windows companion of the
[WattWise phone app](https://github.com/JawadYzbk/MonitorMyInverterMobile).

## Install

1. Download `WattWise-win64.zip` from the latest [release](../../releases/latest).
2. Unzip it anywhere, for example to `C:\Apps`, and run `WattWise\WattWise.exe`.
3. Open **Settings** from the tray icon, enter your server address, username and
   password, and click **Save and sign in**.

Your settings are saved in `tray_config.json` on your PC. Nothing about your
server or account is stored in this repository.

## Updates

WattWise checks this repository's latest release when it starts and twice a day.
When there is a newer version it downloads it in the background, swaps it in
and restarts quietly into the tray. If the new version fails to start, the
previous one is put back. **Settings > About > Check for updates** checks
straight away.

## Build from source

Requires Python 3.14 on Windows.

```powershell
pip install -r requirements.txt pyinstaller==6.21.0
python -m PyInstaller WattWise.spec --noconfirm
```

The app is built to `dist\WattWise\WattWise.exe`. `python tray_app.py` runs it
straight from source (updates apply only to the built app).

## Releasing

Raise `__version__` in `wattwise_desktop/__init__.py`, add a matching section
to `CHANGELOG.md`, and push to `main`. The Build workflow compiles the app and
publishes the release, and installed copies pick it up.
