"""Windows 11 touches: app identity, dark title bar, optional Mica, rounded corners."""
import ctypes
import sys

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_CAPTION_COLOR = 35
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMWCP_ROUND = 2
DWMSBT_MAINWINDOW = 2  # Mica


def set_app_id(app_id):
    """Group the taskbar button and toasts under our name/icon instead of Python's.

    Must run before the QApplication is created."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))
    except Exception:
        pass


def bring_to_front(widget):
    """Really put the window in front. Windows ignores activation requests from
    background apps (like a tray app) unless they have foreground permission."""
    if sys.platform != "win32":
        return
    try:
        u = ctypes.windll.user32
        hwnd = int(widget.winId())
        u.ShowWindow(hwnd, 9)  # SW_RESTORE
        u.SetForegroundWindow(hwnd)
        u.BringWindowToTop(hwnd)
    except Exception:
        pass


def transparency_enabled():
    """Windows' "Transparency effects" switch (Settings > Personalization > Colors)."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(winreg.QueryValueEx(k, "EnableTransparency")[0])
    except OSError:
        return True  # value missing: Windows default is on


class _Accent(ctypes.Structure):
    _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]


class _CompositionData(ctypes.Structure):
    _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p), ("SizeOfData", ctypes.c_size_t)]


def acrylic(widget, rgba=(18, 18, 24, 0xB0), moving=False):
    """Blurred acrylic behind a frameless, translucent popup (as Windows 11 flyouts).

    Uses the accent policy rather than DWM's Mica/acrylic backdrop types: those
    render solid grey on a window that is never activated (a hover popup), while
    this keeps blurring. Returns False when unavailable or transparency is off;
    the caller then paints an opaque background."""
    if sys.platform != "win32" or not transparency_enabled():
        return False
    try:
        hwnd = int(widget.winId())
        _set(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1)
        _set(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
        r, g, b, a = rgba
        # 4 = acrylic blur behind; 3 = plain blur (cheap, used while a window moves)
        state = 3 if moving else 4
        if moving:
            a = min(255, a + 0x20)
        accent = _Accent(state, 2, (a << 24) | (b << 16) | (g << 8) | r, 0)
        data = _CompositionData(19, ctypes.cast(ctypes.byref(accent), ctypes.c_void_p),
                                ctypes.sizeof(accent))  # 19 = WCA_ACCENT_POLICY
        return bool(ctypes.windll.user32.SetWindowCompositionAttribute(
            ctypes.c_void_p(hwnd), ctypes.byref(data)))
    except Exception:
        return False


def _set(hwnd, attr, value):
    v = ctypes.c_int(value)
    try:
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), ctypes.c_uint(attr), ctypes.byref(v), ctypes.sizeof(v)) == 0
    except Exception:
        return False


def style_window(widget, caption_rgb=(9, 9, 11), mica=False):
    """Dark title bar matching the app background, rounded corners, optional Mica.

    Mica only shows through if the widget paints a translucent background, so it
    is off by default (the opaque dark background is the reliable look)."""
    if sys.platform != "win32":
        return
    hwnd = int(widget.winId())
    _set(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1)
    _set(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
    r, g, b = caption_rgb
    _set(hwnd, DWMWA_CAPTION_COLOR, r | (g << 8) | (b << 16))  # COLORREF is 0x00BBGGRR
    if mica:
        _set(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_MAINWINDOW)
