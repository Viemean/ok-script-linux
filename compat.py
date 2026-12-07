"""Platform compatibility layer for ok-script on non-Windows systems."""
# [LINUX-PORT-CRITICAL] Linux runtime Win32 API stub and emulation layer
import ctypes
import platform
import sys
import threading
import types

_pressed_vkeys = set()
_vkeys_lock = threading.Lock()
_listener_started = False

_MOUSE_BUTTON_MAP = {
    'left': 0x01,
    'right': 0x02,
    'middle': 0x04,
}

_SPECIAL_KEY_MAP = {
    'space': 0x20,
    'enter': 0x0D,
    'esc': 0x1B,
    'escape': 0x1B,
    'tab': 0x09,
    'backspace': 0x08,
    'shift': 0x10,
    'shift_l': 0xA0,
    'shift_r': 0xA1,
    'ctrl': 0x11,
    'ctrl_l': 0xA2,
    'ctrl_r': 0xA3,
    'alt': 0x12,
    'alt_l': 0xA4,
    'alt_r': 0xA5,
    'f1': 0x70, 'f2': 0x71, 'f3': 0x72, 'f4': 0x73,
    'f5': 0x74, 'f6': 0x75, 'f7': 0x76, 'f8': 0x77,
    'f9': 0x78, 'f10': 0x79, 'f11': 0x7A, 'f12': 0x7B,
}


def _on_key_press(key):
    vkey = None
    if hasattr(key, 'char') and key.char:
        vkey = ord(key.char.upper())
    elif hasattr(key, 'name'):
        vkey = _SPECIAL_KEY_MAP.get(key.name.lower())
    if vkey is not None:
        with _vkeys_lock:
            _pressed_vkeys.add(vkey)
            if vkey in (0xA0, 0xA1):
                _pressed_vkeys.add(0x10)
            elif vkey in (0xA2, 0xA3):
                _pressed_vkeys.add(0x11)
            elif vkey in (0xA4, 0xA5):
                _pressed_vkeys.add(0x12)


def _on_key_release(key):
    vkey = None
    if hasattr(key, 'char') and key.char:
        vkey = ord(key.char.upper())
    elif hasattr(key, 'name'):
        vkey = _SPECIAL_KEY_MAP.get(key.name.lower())
    if vkey is not None:
        with _vkeys_lock:
            _pressed_vkeys.discard(vkey)
            if vkey in (0xA0, 0xA1):
                _pressed_vkeys.discard(0x10)
            elif vkey in (0xA2, 0xA3):
                _pressed_vkeys.discard(0x11)
            elif vkey in (0xA4, 0xA5):
                _pressed_vkeys.discard(0x12)


def _on_mouse_click(x, y, button, pressed):
    vkey = _MOUSE_BUTTON_MAP.get(getattr(button, 'name', '').lower())
    if vkey is not None:
        with _vkeys_lock:
            if pressed:
                _pressed_vkeys.add(vkey)
            else:
                _pressed_vkeys.discard(vkey)


def _start_key_listener():
    global _listener_started
    if _listener_started or platform.system() == 'Windows':
        return
    _listener_started = True
    try:
        from pynput import keyboard
        listener = keyboard.Listener(on_press=_on_key_press, on_release=_on_key_release)
        listener.daemon = True
        listener.start()
    except Exception:
        pass
    try:
        from pynput import mouse
        m_listener = mouse.Listener(on_click=_on_mouse_click)
        m_listener.daemon = True
        m_listener.start()
    except Exception:
        pass


class _GetAsyncKeyStateStub:
    def __init__(self):
        self.restype = None
        self.argtypes = None

    def __call__(self, vkey):
        _start_key_listener()
        with _vkeys_lock:
            if vkey in _pressed_vkeys:
                return 0x8000
        return 0


class _User32Stub:
    def __init__(self):
        self.GetAsyncKeyState = _GetAsyncKeyStateStub()

    def __getattr__(self, name):
        if name == 'GetAsyncKeyState':
            return self.GetAsyncKeyState
        return _WindowsStub()

    def __call__(self, *args, **kwargs):
        return 0


class _WindowsStub:
    """A minimal fallback stub for Windows attributes."""

    def __getattr__(self, name):
        if name.startswith('__') and name.endswith('__'):
            raise AttributeError(name)
        if name == 'user32':
            return _user32_instance
        return _WindowsStub()

    def __call__(self, *args, **kwargs):
        return 0

    def __int__(self):
        return 0

    def __bool__(self):
        return False

    def __iter__(self):
        return iter([])


_user32_instance = _User32Stub()


def _install_win32_module_stubs():
    """Register minimal win32api/win32con/win32gui stubs when running off Windows."""
    if platform.system() == 'Windows':
        return

    if 'win32api' not in sys.modules:
        win32api_mod = types.ModuleType('win32api')
        win32api_mod.GetAsyncKeyState = _user32_instance.GetAsyncKeyState
        win32api_mod.MAKELONG = lambda low, high: ((int(high) & 0xFFFF) << 16) | (int(low) & 0xFFFF)
        win32api_mod.GetCursorPos = lambda: (0, 0)
        win32api_mod.__getattr__ = lambda _name: _WindowsStub()
        sys.modules['win32api'] = win32api_mod

    if 'win32con' not in sys.modules:
        win32con_mod = types.ModuleType('win32con')
        for name, val in {
            'VK_LBUTTON': 0x01,
            'VK_RBUTTON': 0x02,
            'VK_MBUTTON': 0x04,
            'VK_XBUTTON1': 0x05,
            'VK_XBUTTON2': 0x06,
            'WM_KEYDOWN': 0x0100,
            'WM_KEYUP': 0x0101,
            'WM_MOUSEMOVE': 0x0200,
            'WM_LBUTTONDOWN': 0x0201,
            'WM_LBUTTONUP': 0x0202,
            'WM_RBUTTONDOWN': 0x0204,
            'WM_RBUTTONUP': 0x0205,
            'WM_MBUTTONDOWN': 0x0207,
            'WM_MBUTTONUP': 0x0208,
            'MK_LBUTTON': 0x0001,
            'MK_RBUTTON': 0x0002,
            'MK_MBUTTON': 0x0010,
            'SW_SHOW': 5,
            'SW_RESTORE': 9,
        }.items():
            setattr(win32con_mod, name, val)
        win32con_mod.__getattr__ = lambda _name: 0
        sys.modules['win32con'] = win32con_mod

    if 'win32gui' not in sys.modules:
        win32gui_mod = types.ModuleType('win32gui')
        win32gui_mod.GetForegroundWindow = lambda: 0
        win32gui_mod.IsChild = lambda _parent, _hwnd: False
        win32gui_mod.ScreenToClient = lambda _hwnd, _pt: (0, 0)
        win32gui_mod.GetClientRect = lambda _hwnd: (0, 0, 0, 0)
        win32gui_mod.__getattr__ = lambda _name: _WindowsStub()
        sys.modules['win32gui'] = win32gui_mod


def init_platform_compat():
    """Initialize safe ctypes and pywin32 fallbacks on Linux runtime."""
    if not hasattr(ctypes, 'windll'):
        ctypes.windll = _WindowsStub()
    if not hasattr(ctypes, 'WinDLL'):
        ctypes.WinDLL = lambda *args, **kwargs: _WindowsStub()
    _install_win32_module_stubs()

