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

# Win32 SendInput constants and key lookup tables for Linux input forwarding.
_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_SCANCODE = 0x0008
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040

_VK_TO_KEY_NAME = {
    **{c: chr(c).lower() for c in range(0x30, 0x3A)},  # 0-9
    **{c: chr(c).lower() for c in range(0x41, 0x5B)},  # A-Z
    0x08: 'backspace',
    0x09: 'tab',
    0x0D: 'enter',
    0x10: 'lshift',
    0x11: 'lctrl',
    0x12: 'lalt',
    0x1B: 'esc',
    0x20: 'space',
    0xA0: 'lshift',
    0xA1: 'rshift',
    0xA2: 'lctrl',
    0xA3: 'rctrl',
    0xA4: 'lalt',
    0xA5: 'ralt',
    **{0x70 + i: f'f{i + 1}' for i in range(12)},
}

# PS/2 Set 1 scancodes match Win32 KEYEVENTF_SCANCODE values.
_SCANCODE_TO_KEY_NAME = {
    0x01: 'esc',
    0x02: '1', 0x03: '2', 0x04: '3', 0x05: '4', 0x06: '5',
    0x07: '6', 0x08: '7', 0x09: '8', 0x0A: '9', 0x0B: '0',
    0x0E: 'backspace', 0x0F: 'tab',
    0x10: 'q', 0x11: 'w', 0x12: 'e', 0x13: 'r', 0x14: 't',
    0x15: 'y', 0x16: 'u', 0x17: 'i', 0x18: 'o', 0x19: 'p',
    0x1C: 'enter', 0x1D: 'lctrl',
    0x1E: 'a', 0x1F: 's', 0x20: 'd', 0x21: 'f', 0x22: 'g',
    0x23: 'h', 0x24: 'j', 0x25: 'k', 0x26: 'l',
    0x2A: 'lshift',
    0x2C: 'z', 0x2D: 'x', 0x2E: 'c', 0x2F: 'v', 0x30: 'b',
    0x31: 'n', 0x32: 'm',
    0x36: 'rshift', 0x38: 'lalt', 0x39: 'space',
    0x3B: 'f1', 0x3C: 'f2', 0x3D: 'f3', 0x3E: 'f4',
    0x3F: 'f5', 0x40: 'f6', 0x41: 'f7', 0x42: 'f8',
    0x43: 'f9', 0x44: 'f10', 0x57: 'f11', 0x58: 'f12',
}

_MOUSE_FLAG_ACTIONS = (
    (_MOUSEEVENTF_LEFTDOWN, 'down', 'left'),
    (_MOUSEEVENTF_LEFTUP, 'up', 'left'),
    (_MOUSEEVENTF_RIGHTDOWN, 'down', 'right'),
    (_MOUSEEVENTF_RIGHTUP, 'up', 'right'),
    (_MOUSEEVENTF_MIDDLEDOWN, 'down', 'middle'),
    (_MOUSEEVENTF_MIDDLEUP, 'up', 'middle'),
)


def _get_active_interaction():
    """Return the active non-PostMessage Linux interaction backend, if any."""
    try:
        from ok import og
    except Exception:
        return None
    interaction = None
    dm = getattr(og, 'device_manager', None)
    if dm is not None:
        interaction = getattr(dm, 'interaction', None)
    if interaction is None:
        ex = getattr(og, 'executor', None)
        if ex is not None:
            interaction = getattr(ex, 'interaction', None)
    if interaction is None:
        return None
    # PostMessage cannot keep mouse holds across character switches; returning None
    # makes SendInput return 0 so callers use their built-in PostMessage fallback.
    cls_name = type(interaction).__name__
    if 'PostMessage' in cls_name:
        return None
    if not all(hasattr(interaction, m) for m in ('send_key_down', 'send_key_up', 'mouse_down', 'mouse_up')):
        return None
    return interaction


def _resolve_send_input_key(ki):
    flags = int(getattr(ki, 'dwFlags', 0))
    if flags & _KEYEVENTF_SCANCODE:
        key = _SCANCODE_TO_KEY_NAME.get(int(getattr(ki, 'wScan', 0)))
        if key:
            return key
    vk = int(getattr(ki, 'wVk', 0))
    if vk:
        return _VK_TO_KEY_NAME.get(vk)
    return _SCANCODE_TO_KEY_NAME.get(int(getattr(ki, 'wScan', 0)))


class _SendInputStub:
    """Forward Win32 ctypes.windll.user32.SendInput structs to active Linux backends."""

    def __init__(self):
        self.restype = None
        self.argtypes = None

    def __call__(self, count, p_inputs, _cb_size=0):
        interaction = _get_active_interaction()
        if interaction is None or not count:
            return 0
        # Read the Python ctypes Structure directly via _obj to avoid LP64/LLP64
        # padding differences (c_ulong is 8 bytes on 64-bit Linux vs 4 on Windows).
        obj = getattr(p_inputs, '_obj', p_inputs)
        if obj is None:
            return 0
        items = list(obj) if hasattr(obj, '__len__') else [obj]
        sent = 0
        for item in items[:int(count)]:
            try:
                inp_type = int(item.type)
                if inp_type == _INPUT_KEYBOARD:
                    ki = item.u.ki
                    key = _resolve_send_input_key(ki)
                    if not key:
                        continue
                    if int(ki.dwFlags) & _KEYEVENTF_KEYUP:
                        interaction.send_key_up(key)
                    else:
                        interaction.send_key_down(key)
                    sent += 1
                elif inp_type == _INPUT_MOUSE:
                    mi_flags = int(item.u.mi.dwFlags)
                    matched = False
                    for flag, action, button in _MOUSE_FLAG_ACTIONS:
                        if mi_flags & flag:
                            if action == 'down':
                                interaction.mouse_down(x=-1, y=-1, key=button)
                            else:
                                interaction.mouse_up(key=button)
                            matched = True
                    if matched:
                        sent += 1
            except Exception:
                continue
        return sent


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
        self.SendInput = _SendInputStub()

    def __getattr__(self, name):
        if name == 'GetAsyncKeyState':
            return self.GetAsyncKeyState
        if name == 'SendInput':
            return self.SendInput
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

