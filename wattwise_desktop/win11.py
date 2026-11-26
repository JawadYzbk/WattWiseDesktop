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


def acrylic(widget, rgba=(18, 18, 24, 0xB0)):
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
        accent = _Accent(4, 2, (a << 24) | (b << 16) | (g << 8) | r, 0)  # 4 = acrylic blur behind
        data = _CompositionData(19, ctypes.cast(ctypes.byref(accent), ctypes.c_void_p),
                                ctypes.sizeof(accent))  # 19 = WCA_ACCENT_POLICY
        return bool(ctypes.windll.user32.SetWindowCompositionAttribute(
            ctypes.c_void_p(hwnd), ctypes.byref(data)))
    except Exception:
        return False


# -- glass window: client area drawn over the title bar, native acrylic behind ----
class _Margins(ctypes.Structure):
    _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]


def glass_frame(hwnd):
    """Turn a normal window into one sheet of native acrylic (title bar included).

    Windows keeps drawing the minimize/maximize/close buttons, the shadow,
    rounded corners and snapping. Needs the WM_NCCALCSIZE handling in
    `calc_client` so the client covers the title bar. Returns False if the
    backdrop could not be set (Windows 11 21H2 and older)."""
    if sys.platform != "win32":
        return False
    try:
        _set(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1)
        _set(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
        ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(
            ctypes.c_void_p(hwnd), ctypes.byref(_Margins(-1, -1, -1, -1)))
        ok = _set(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, 3)  # 3 = acrylic (transient window)
        refresh_frame(hwnd)
        return ok
    except Exception:
        return False


def refresh_frame(hwnd):
    """Make Windows recompute the frame (sends WM_NCCALCSIZE)."""
    SWP = 0x0020 | 0x0002 | 0x0001 | 0x0004 | 0x0010  # FRAMECHANGED|NOMOVE|NOSIZE|NOZORDER|NOACTIVATE
    ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(hwnd), None, 0, 0, 0, 0, SWP)


def _frame_insets(hwnd):
    u = ctypes.windll.user32
    dpi = u.GetDpiForWindow(ctypes.c_void_p(hwnd)) or 96
    pad = u.GetSystemMetricsForDpi(92, dpi)  # SM_CXPADDEDBORDER
    return u.GetSystemMetricsForDpi(32, dpi) + pad, u.GetSystemMetricsForDpi(33, dpi) + pad  # SM_CX/CYFRAME


def is_maximized(hwnd):
    return bool(ctypes.windll.user32.IsZoomed(ctypes.c_void_p(hwnd)))


def native_msg(message):
    """The MSG behind a Qt nativeEvent message pointer.

    In nativeEvent: use msg.hWnd, never widget.winId() (the first messages
    arrive while the window is still being created, and winId() would recurse),
    and never call super().nativeEvent (crashes in PyQt6 6.11)."""
    from ctypes import wintypes
    return wintypes.MSG.from_address(message.__int__())


def calc_client(msg):
    """WM_NCCALCSIZE: keep the side/bottom resize borders, drop the title bar."""
    from ctypes import wintypes
    fx, fy = _frame_insets(msg.hWnd)
    r = wintypes.RECT.from_address(msg.lParam)
    r.left += fx
    r.right -= fx
    r.bottom -= fy
    if is_maximized(msg.hWnd):
        r.top += fy  # a maximized window hangs its frame off-screen
    return 0


_dwm_def = None


def dwm_hit(msg):
    """Let DWM handle its caption buttons (hover, press, snap layouts).

    Returns the LRESULT when DWM handled the message, else None."""
    global _dwm_def
    from ctypes import wintypes
    if _dwm_def is None:
        _dwm_def = ctypes.windll.dwmapi.DwmDefWindowProc
        _dwm_def.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                             ctypes.POINTER(ctypes.c_ssize_t)]
        _dwm_def.restype = wintypes.BOOL
    result = ctypes.c_ssize_t(0)
    if _dwm_def(msg.hWnd, msg.message, msg.wParam, msg.lParam, ctypes.byref(result)):
        return result.value
    return None


def client_point(msg):
    """Mouse point of a WM_NCHITTEST message in client coordinates (physical px)."""
    from ctypes import wintypes
    pt = wintypes.POINT(ctypes.c_short(msg.lParam & 0xFFFF).value,
                        ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value)
    ctypes.windll.user32.ScreenToClient(msg.hWnd, ctypes.byref(pt))
    return pt.x, pt.y


def caption_button_hit(msg):
    """HTMINBUTTON / HTMAXBUTTON / HTCLOSE for a WM_NCHITTEST point, or None.

    Fallback for when DwmDefWindowProc does not claim its own buttons (it skips
    them while the window is maximized); Windows then still handles the click."""
    from ctypes import wintypes
    bounds, win = wintypes.RECT(), wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(msg.hWnd), 5, ctypes.byref(bounds),
                                                  ctypes.sizeof(bounds)) != 0:  # 5 = CAPTION_BUTTON_BOUNDS
        return None
    ctypes.windll.user32.GetWindowRect(msg.hWnd, ctypes.byref(win))
    x = ctypes.c_short(msg.lParam & 0xFFFF).value - win.left
    y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value - win.top
    if not (bounds.left <= x < bounds.right and bounds.top <= y < bounds.bottom):
        return None
    third = (bounds.right - bounds.left) / 3
    return (8, 9, 20)[min(2, int((x - bounds.left) // third))]


def top_resize_border(hwnd):
    """Height (physical px) of the top edge that resizes the window."""
    return _frame_insets(hwnd)[1]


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
