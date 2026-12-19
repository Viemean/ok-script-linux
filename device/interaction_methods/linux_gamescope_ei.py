import ctypes
import glob
import os
import stat
import threading
import time
from typing import Optional

from ok.device.interaction_methods.base import BaseInteraction
from ok.util.logger import Logger

logger = Logger.get_logger(__name__)

# Linux evdev key codes
KEY_MAP = {
    'a': 30, 'b': 48, 'c': 46, 'd': 32, 'e': 18, 'f': 33, 'g': 34, 'h': 35,
    'i': 23, 'j': 36, 'k': 37, 'l': 38, 'm': 50, 'n': 49, 'o': 24, 'p': 25,
    'q': 16, 'r': 19, 's': 31, 't': 20, 'u': 22, 'v': 47, 'w': 17, 'x': 45,
    'y': 21, 'z': 44,
    '0': 11, '1': 2, '2': 3, '3': 4, '4': 5, '5': 6, '6': 7, '7': 8, '8': 9, '9': 10,
    'space': 57, 'esc': 1, 'escape': 1, 'enter': 28, 'return': 28, 'tab': 15,
    'backspace': 14, 'delete': 111, 'insert': 110,
    'home': 102, 'end': 107, 'pageup': 104, 'pagedown': 109,
    'up': 103, 'left': 105, 'right': 106, 'down': 108,
    'capslock': 58, 'minus': 12, 'equal': 13,
    'lshift': 42, 'rshift': 54, 'shift': 42, 'shift_l': 42, 'shift_r': 54,
    'lctrl': 29, 'rctrl': 97, 'ctrl': 29, 'ctrl_l': 29, 'ctrl_r': 97,
    'lalt': 56, 'ralt': 100, 'alt': 56, 'alt_l': 56, 'alt_r': 100,
    'f1': 59, 'f2': 60, 'f3': 61, 'f4': 62, 'f5': 63, 'f6': 64,
    'f7': 65, 'f8': 66, 'f9': 67, 'f10': 68, 'f11': 87, 'f12': 88,
}

BTN_MAP = {
    'left': 0x110,
    'right': 0x111,
    'middle': 0x112,
}

# libei constants
EI_EVENT_CONNECT = 1
EI_EVENT_DISCONNECT = 2
EI_EVENT_SEAT_ADDED = 3
EI_EVENT_SEAT_REMOVED = 4
EI_EVENT_DEVICE_ADDED = 5
EI_EVENT_DEVICE_REMOVED = 6
EI_EVENT_DEVICE_PAUSED = 7
EI_EVENT_DEVICE_RESUMED = 8

EI_DEVICE_CAP_POINTER = 1 << 0
EI_DEVICE_CAP_POINTER_ABSOLUTE = 1 << 1
EI_DEVICE_CAP_KEYBOARD = 1 << 2
EI_DEVICE_CAP_TOUCH = 1 << 3
EI_DEVICE_CAP_SCROLL = 1 << 4
EI_DEVICE_CAP_BUTTON = 1 << 5

_libei = None
_libei_loaded = False


def _load_libei():
    global _libei, _libei_loaded
    if _libei_loaded:
        return _libei

    _libei_loaded = True
    for path in ["libei.so.1", "/usr/lib/libei.so.1", "/usr/lib64/libei.so.1", "libei.so"]:
        try:
            lib = ctypes.CDLL(path)
            lib.ei_new_sender.argtypes = [ctypes.c_void_p]
            lib.ei_new_sender.restype = ctypes.c_void_p

            lib.ei_setup_backend_socket.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            lib.ei_setup_backend_socket.restype = ctypes.c_int

            lib.ei_dispatch.argtypes = [ctypes.c_void_p]
            lib.ei_dispatch.restype = None

            lib.ei_get_event.argtypes = [ctypes.c_void_p]
            lib.ei_get_event.restype = ctypes.c_void_p

            lib.ei_event_unref.argtypes = [ctypes.c_void_p]
            lib.ei_event_unref.restype = ctypes.c_void_p

            lib.ei_event_get_type.argtypes = [ctypes.c_void_p]
            lib.ei_event_get_type.restype = ctypes.c_int

            lib.ei_event_get_seat.argtypes = [ctypes.c_void_p]
            lib.ei_event_get_seat.restype = ctypes.c_void_p

            lib.ei_event_get_device.argtypes = [ctypes.c_void_p]
            lib.ei_event_get_device.restype = ctypes.c_void_p

            lib.ei_seat_bind_capabilities.argtypes = [ctypes.c_void_p]

            lib.ei_device_ref.argtypes = [ctypes.c_void_p]
            lib.ei_device_ref.restype = ctypes.c_void_p

            lib.ei_device_unref.argtypes = [ctypes.c_void_p]
            lib.ei_device_unref.restype = ctypes.c_void_p

            lib.ei_device_start_emulating.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            lib.ei_device_start_emulating.restype = None

            lib.ei_device_stop_emulating.argtypes = [ctypes.c_void_p]
            lib.ei_device_stop_emulating.restype = None

            lib.ei_device_frame.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
            lib.ei_device_frame.restype = None

            lib.ei_device_keyboard_key.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_bool]
            lib.ei_device_keyboard_key.restype = None

            lib.ei_device_pointer_motion.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double]
            lib.ei_device_pointer_motion.restype = None

            lib.ei_device_pointer_motion_absolute.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double]
            lib.ei_device_pointer_motion_absolute.restype = None

            lib.ei_device_button_button.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_bool]
            lib.ei_device_button_button.restype = None

            lib.ei_device_scroll_discrete.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32]
            lib.ei_device_scroll_discrete.restype = None

            lib.ei_device_scroll_stop.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_bool]
            lib.ei_device_scroll_stop.restype = None

            lib.ei_now.argtypes = [ctypes.c_void_p]
            lib.ei_now.restype = ctypes.c_uint64

            lib.ei_unref.argtypes = [ctypes.c_void_p]
            lib.ei_unref.restype = ctypes.c_void_p

            _libei = lib
            logger.info(f"Loaded libei successfully from {path}")
            break
        except Exception:
            continue

    if _libei is None:
        logger.warning("libei library not found on system; Gamescope EI interaction disabled")
    return _libei


def _is_unix_socket(path: str) -> bool:
    try:
        return stat.S_ISSOCK(os.stat(path).st_mode)
    except OSError:
        return False


def _find_gamescope_ei_sockets() -> list[str]:
    custom = os.environ.get("GAMESCOPE_EI_SOCKET")
    if custom and _is_unix_socket(custom):
        return [custom]

    uid = os.getuid()
    run_dir = f"/run/user/{uid}"
    matches = [p for p in glob.glob(os.path.join(run_dir, "gamescope-*-ei")) if _is_unix_socket(p)]
    matches.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return matches


def _find_gamescope_ei_socket() -> Optional[str]:
    matches = _find_gamescope_ei_sockets()
    return matches[0] if matches else None


class LinuxGamescopeEIInteraction(BaseInteraction):
    """Hardware-level virtual input device via Gamescope Emulated Input (libei)."""
    name = "libei"
    description = "Gamescope libei 硬件级虚拟输入（无注入标记，支持视角）"

    def __init__(self, capture, hwnd_window=None, socket_path=None):
        super().__init__(capture)
        self.hwnd_window = hwnd_window
        self.socket_path = socket_path
        self._lock = threading.RLock()
        self._ei = None
        self._device = None
        self._sequence = 0
        self._connected = False
        self._is_emulating = False
        self._emulation_depth = 0
        self._held_keys: set[int] = set()
        self._held_buttons: set[int] = set()
        self._lib = _load_libei()
        self._init_connection()

    def _init_connection(self):
        with self._lock:
            if not self._lib:
                return

            candidates = [self.socket_path] if self.socket_path else _find_gamescope_ei_sockets()
            if not candidates:
                logger.warning("Gamescope EIS socket not found")
                return

            for sock_path in candidates:
                if not sock_path or not _is_unix_socket(sock_path):
                    continue
                if self._connect_socket(sock_path):
                    return

    def _connect_socket(self, sock_path: str) -> bool:
        self._reset_connection_locked()
        try:
            self._ei = self._lib.ei_new_sender(None)
            if not self._ei:
                return False

            res = self._lib.ei_setup_backend_socket(self._ei, sock_path.encode("utf-8"))
            if res != 0:
                logger.warning(f"Failed to setup libei backend socket {sock_path}: {res}")
                self._reset_connection_locked()
                return False

            start_t = time.time()
            while time.time() - start_t < 2.0:
                self._lib.ei_dispatch(self._ei)
                disconnected = False
                while True:
                    ev = self._lib.ei_get_event(self._ei)
                    if not ev:
                        break
                    ev_type = self._lib.ei_event_get_type(ev)
                    if ev_type == EI_EVENT_SEAT_ADDED:
                        seat = self._lib.ei_event_get_seat(ev)
                        self._lib.ei_seat_bind_capabilities(
                            seat,
                            ctypes.c_int(EI_DEVICE_CAP_POINTER),
                            ctypes.c_int(EI_DEVICE_CAP_POINTER_ABSOLUTE),
                            ctypes.c_int(EI_DEVICE_CAP_KEYBOARD),
                            ctypes.c_int(EI_DEVICE_CAP_TOUCH),
                            ctypes.c_int(EI_DEVICE_CAP_SCROLL),
                            ctypes.c_int(EI_DEVICE_CAP_BUTTON),
                            ctypes.c_void_p(None),
                        )
                    elif ev_type == EI_EVENT_DEVICE_ADDED:
                        dev = self._lib.ei_event_get_device(ev)
                        if self._device:
                            self._lib.ei_device_unref(self._device)
                        self._device = self._lib.ei_device_ref(dev)
                    elif ev_type == EI_EVENT_DEVICE_RESUMED:
                        self._connected = True
                    elif ev_type in (EI_EVENT_DISCONNECT, EI_EVENT_DEVICE_REMOVED, EI_EVENT_DEVICE_PAUSED):
                        disconnected = True
                    self._lib.ei_event_unref(ev)

                if disconnected:
                    self._reset_connection_locked()
                    return False
                if self._connected and self._device:
                    logger.info(f"LinuxGamescopeEIInteraction connected to {sock_path}")
                    return True
                time.sleep(0.02)

            self._reset_connection_locked()
            return False
        except Exception as e:
            logger.error(f"Error connecting to Gamescope EIS socket {sock_path}: {e}")
            self._reset_connection_locked()
            return False

    def _drain_events_locked(self):
        if not self._ei or not self._lib:
            return
        try:
            self._lib.ei_dispatch(self._ei)
            while True:
                ev = self._lib.ei_get_event(self._ei)
                if not ev:
                    break
                ev_type = self._lib.ei_event_get_type(ev)
                if ev_type == EI_EVENT_DEVICE_RESUMED:
                    self._connected = True
                elif ev_type in (EI_EVENT_DISCONNECT, EI_EVENT_DEVICE_REMOVED, EI_EVENT_SEAT_REMOVED):
                    self._connected = False
                    self._is_emulating = False
                    self._emulation_depth = 0
                    self._held_keys.clear()
                    self._held_buttons.clear()
                    self._lib.ei_event_unref(ev)
                    self._reset_connection_locked()
                    return
                elif ev_type == EI_EVENT_DEVICE_PAUSED:
                    # Server resets logical key/button state on pause.
                    self._connected = False
                    self._is_emulating = False
                    self._held_keys.clear()
                    self._held_buttons.clear()
                self._lib.ei_event_unref(ev)
        except Exception as e:
            logger.debug(f"libei dispatch failed, resetting connection: {e}")
            self._reset_connection_locked()

    def _ensure_ready(self) -> bool:
        with self._lock:
            if self._connected and self._device and self._ei and self._lib:
                self._drain_events_locked()
            if not self._connected or not self._device or not self._lib or not self._ei:
                self._init_connection()
            return self._connected and self._device is not None

    def _start_emulating(self) -> bool:
        with self._lock:
            if not self._ensure_ready():
                return False
            if not self._is_emulating:
                self._sequence += 1
                self._lib.ei_device_start_emulating(self._device, self._sequence)
                self._is_emulating = True
            return True

    def _stop_emulating(self, force: bool = False):
        with self._lock:
            if not force and (self._emulation_depth > 0 or self._held_keys or self._held_buttons):
                return
            if self._is_emulating and self._device and self._lib:
                try:
                    self._lib.ei_device_stop_emulating(self._device)
                    self._lib.ei_dispatch(self._ei)
                except Exception:
                    pass
                self._is_emulating = False

    def _begin_emulation_locked(self) -> bool:
        if not self._start_emulating():
            return False
        self._emulation_depth += 1
        return True

    def _end_emulation_locked(self):
        if self._emulation_depth > 0:
            self._emulation_depth -= 1
        self._stop_emulating(force=False)

    def _to_code(self, key):
        if isinstance(key, int):
            return key
        return KEY_MAP.get(str(key).lower())

    def send_key(self, key, down_time=0.02):
        super().send_key(key, down_time)
        code = self._to_code(key)
        if not code:
            return
        with self._lock:
            if not self._begin_emulation_locked():
                return
            self._held_keys.add(code)
            self._lib.ei_device_keyboard_key(self._device, code, True)
            self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
            self._lib.ei_dispatch(self._ei)
        try:
            time.sleep(down_time)
        finally:
            with self._lock:
                self._held_keys.discard(code)
                if self._device and self._ei and self._lib and self._is_emulating:
                    self._lib.ei_device_keyboard_key(self._device, code, False)
                    self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                    self._lib.ei_dispatch(self._ei)
                self._end_emulation_locked()

    def send_key_down(self, key):
        code = self._to_code(key)
        if not code:
            return
        with self._lock:
            if self._start_emulating():
                self._held_keys.add(code)
                self._lib.ei_device_keyboard_key(self._device, code, True)
                self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                self._lib.ei_dispatch(self._ei)

    def send_key_up(self, key):
        code = self._to_code(key)
        if not code:
            return
        with self._lock:
            self._held_keys.discard(code)
            if self._is_emulating and self._device and self._ei and self._lib:
                self._lib.ei_device_keyboard_key(self._device, code, False)
                self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                self._lib.ei_dispatch(self._ei)
            self._stop_emulating(force=False)

    def move_rel(self, dx: float, dy: float):
        """Relative mouse movement for 3D camera rotation."""
        with self._lock:
            if self._begin_emulation_locked():
                try:
                    self._lib.ei_device_pointer_motion(self._device, float(dx), float(dy))
                    self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                    self._lib.ei_dispatch(self._ei)
                finally:
                    self._end_emulation_locked()

    def move(self, x: float, y: float):
        """Absolute pointer movement within window/screen."""
        with self._lock:
            if self._begin_emulation_locked():
                try:
                    self._lib.ei_device_pointer_motion_absolute(self._device, float(x), float(y))
                    self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                    self._lib.ei_dispatch(self._ei)
                finally:
                    self._end_emulation_locked()

    def mouse_down(self, x=-1, y=-1, name=None, key="left"):
        btn = BTN_MAP.get(str(key).lower(), 0x110)
        with self._lock:
            if not self._start_emulating():
                return
            if x >= 0 and y >= 0:
                self._lib.ei_device_pointer_motion_absolute(self._device, float(x), float(y))
                self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
            self._held_buttons.add(btn)
            self._lib.ei_device_button_button(self._device, btn, True)
            self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
            self._lib.ei_dispatch(self._ei)

    def mouse_up(self, key="left"):
        btn = BTN_MAP.get(str(key).lower(), 0x110)
        with self._lock:
            self._held_buttons.discard(btn)
            if self._is_emulating and self._device and self._ei and self._lib:
                self._lib.ei_device_button_button(self._device, btn, False)
                self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                self._lib.ei_dispatch(self._ei)
            self._stop_emulating(force=False)

    def click(self, x=-1, y=-1, move_back=False, name=None, move=True, down_time=0.05, key="left"):
        btn = BTN_MAP.get(str(key).lower(), 0x110)
        with self._lock:
            if not self._begin_emulation_locked():
                return
            if x >= 0 and y >= 0:
                self._lib.ei_device_pointer_motion_absolute(self._device, float(x), float(y))
                self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
            self._held_buttons.add(btn)
            self._lib.ei_device_button_button(self._device, btn, True)
            self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
            self._lib.ei_dispatch(self._ei)
        try:
            time.sleep(down_time)
        finally:
            with self._lock:
                self._held_buttons.discard(btn)
                if self._device and self._ei and self._lib and self._is_emulating:
                    self._lib.ei_device_button_button(self._device, btn, False)
                    self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                    self._lib.ei_dispatch(self._ei)
                self._end_emulation_locked()

    def scroll(self, x, y, scroll_amount):
        with self._lock:
            if self._begin_emulation_locked():
                try:
                    if x >= 0 and y >= 0:
                        self._lib.ei_device_pointer_motion_absolute(self._device, float(x), float(y))
                        self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                    # scroll_discrete: dy > 0 is scroll up, dy < 0 is scroll down
                    self._lib.ei_device_scroll_discrete(self._device, 0, int(scroll_amount * 120))
                    self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                    self._lib.ei_device_scroll_stop(self._device, False, True)
                    self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                    self._lib.ei_dispatch(self._ei)
                finally:
                    self._end_emulation_locked()

    def input_text(self, text: str):
        for ch in text:
            self.send_key(ch, down_time=0.01)
            time.sleep(0.01)

    def clickable(self) -> bool:
        return self.hwnd_window is not None and self.hwnd_window.exists

    def should_capture(self) -> bool:
        return True

    def on_run(self):
        pass

    def on_destroy(self):
        self.close()

    def _release_held_locked(self):
        if self._is_emulating and self._device and self._ei and self._lib:
            released = False
            for code in list(self._held_keys):
                try:
                    self._lib.ei_device_keyboard_key(self._device, code, False)
                    released = True
                except Exception:
                    pass
            for btn in list(self._held_buttons):
                try:
                    self._lib.ei_device_button_button(self._device, btn, False)
                    released = True
                except Exception:
                    pass
            if released:
                try:
                    self._lib.ei_device_frame(self._device, self._lib.ei_now(self._ei))
                    self._lib.ei_dispatch(self._ei)
                except Exception:
                    pass
        self._held_keys.clear()
        self._held_buttons.clear()
        self._emulation_depth = 0

    def _reset_connection_locked(self):
        self._release_held_locked()
        self._stop_emulating(force=True)
        if self._device and self._lib:
            try:
                self._lib.ei_device_unref(self._device)
            except Exception:
                pass
            self._device = None
        if self._ei and self._lib:
            try:
                self._lib.ei_unref(self._ei)
            except Exception:
                pass
            self._ei = None
        self._connected = False

    def close(self):
        with self._lock:
            self._reset_connection_locked()
