import atexit
import ctypes
import json
import os
import subprocess
import threading
import time
import numpy as np

from ok.device.capture_methods.base import BaseWindowCaptureMethod
from ok.util.logger import Logger

logger = Logger.get_logger(__name__)

_lib = None
_lib_lock = threading.Lock()
_shared_lock = threading.Lock()
_shared_cap = None
_shared_serial = None
_shared_node_id = None
_last_probe = 0.0
_cached_node = None
_PROBE_INTERVAL = 1.0


def _load_pw_lib():
    global _lib
    with _lib_lock:
        if _lib is not None:
            return _lib
        cur_dir = os.path.dirname(os.path.abspath(__file__))
        so_path = os.path.join(cur_dir, 'bin', 'ok-pw-capture.so')
        c_path = os.path.join(cur_dir, 'pipewire', 'pw_capture.c')
        if not os.path.exists(so_path) and os.path.exists(c_path):
            os.makedirs(os.path.dirname(so_path), exist_ok=True)
            cflags = subprocess.check_output(['pkg-config', '--cflags', 'libpipewire-0.3'], text=True).split()
            libs = subprocess.check_output(['pkg-config', '--libs', 'libpipewire-0.3'], text=True).split()
            base_cmd = ['gcc', '-O3', '-fPIC', '-shared', c_path, *cflags, *libs, '-lpthread', '-o', so_path]
            try:
                subprocess.run([*base_cmd[:2], '-march=native', *base_cmd[2:]], check=True)
                logger.info('Compiled PipeWire capture backend with -O3 -march=native')
            except subprocess.CalledProcessError:
                subprocess.run(base_cmd, check=True)
                logger.info('Compiled PipeWire capture backend with portable -O3')
        if not os.path.exists(so_path):
            return None
        lib = ctypes.CDLL(so_path)
        lib.pwcap_open.restype = ctypes.c_void_p
        lib.pwcap_open.argtypes = [ctypes.c_uint32]
        lib.pwcap_get_latest.restype = ctypes.c_int
        lib.pwcap_get_latest.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint64),
        ]
        lib.pwcap_wait_frame.restype = ctypes.c_int
        lib.pwcap_wait_frame.argtypes = [
            ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint64),
            ctypes.c_int,
        ]
        lib.pwcap_set_active.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.pwcap_set_max_fps.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.pwcap_is_connected.restype = ctypes.c_int
        lib.pwcap_is_connected.argtypes = [ctypes.c_void_p]
        lib.pwcap_close.argtypes = [ctypes.c_void_p]
        _lib = lib
        logger.info('Loaded PipeWire capture backend ok-pw-capture.so')
        return _lib


def find_gamescope_pipewire_node(force: bool = False) -> tuple[int, int] | None:
    """Return (node_id, object_serial) for the active Gamescope Video/Source node."""
    global _last_probe, _cached_node
    now = time.monotonic()
    if not force and now - _last_probe < _PROBE_INTERVAL:
        return _cached_node
    _last_probe = now
    try:
        raw = subprocess.check_output(['pw-dump'], text=True, stderr=subprocess.DEVNULL, timeout=1.5)
        items = json.loads(raw)
    except Exception:
        _cached_node = None
        return None
    for item in items:
        props = (item.get('info') or {}).get('props') or {}
        if props.get('node.name') == 'gamescope' and props.get('media.class') == 'Video/Source':
            nid = item.get('id')
            serial = props.get('object.serial')
            if isinstance(nid, int) and isinstance(serial, int):
                _cached_node = (nid, serial)
                return _cached_node
    _cached_node = None
    return None


def _close_shared():
    global _shared_cap, _shared_serial, _shared_node_id
    with _shared_lock:
        if _shared_cap is not None and _lib is not None:
            try:
                _lib.pwcap_close(_shared_cap)
            except Exception:
                pass
        _shared_cap = None
        _shared_serial = None
        _shared_node_id = None


atexit.register(_close_shared)


class LinuxPipeWireCaptureMethod(BaseWindowCaptureMethod):
    """Long-lived PipeWire Video/Source capture for Gamescope (no OBS_VKCAPTURE injection required)."""

    name = 'PipeWire'
    description = 'Gamescope PipeWire 实时视频源采集（免注入）'

    def __init__(self, hwnd_window, exit_event=None):
        super().__init__(hwnd_window)
        self.exit_event = exit_event
        self._buf = None
        self._buf_shape = (0, 0)
        self._last_seq = 0
        self._out_w = ctypes.c_int()
        self._out_h = ctypes.c_int()
        self._out_seq = ctypes.c_uint64()
        self._last_max_fps = None
        self._lib = None
        try:
            self._lib = _load_pw_lib()
        except Exception as e:
            logger.error(f'Failed to initialize PipeWire capture library: {e}')

    def _ensure_stream(self):
        """Reuse one PipeWire stream per Gamescope node serial to avoid disconnect/reconnect races."""
        global _shared_cap, _shared_serial, _shared_node_id
        if self._lib is None:
            return None
        node = find_gamescope_pipewire_node()
        if node is None:
            return None
        nid, serial = node
        with _shared_lock:
            if _shared_cap is not None:
                if _shared_serial == serial and self._lib.pwcap_is_connected(_shared_cap):
                    self._lib.pwcap_set_active(_shared_cap, 1)
                    return _shared_cap
                try:
                    self._lib.pwcap_close(_shared_cap)
                except Exception:
                    pass
                _shared_cap = None
                _shared_serial = None
                _shared_node_id = None
            cap = self._lib.pwcap_open(nid)
            if cap:
                _shared_cap = cap
                _shared_serial = serial
                _shared_node_id = nid
                logger.info(f'Connected long-lived PipeWire stream to Gamescope node id={nid} serial={serial}')
            return cap

    def connected(self):
        if self._lib is None or self.hwnd_window is None or not self.hwnd_window.exists:
            return False
        with _shared_lock:
            if _shared_cap is not None and self._lib.pwcap_is_connected(_shared_cap):
                return True
        return find_gamescope_pipewire_node() is not None

    def clickable(self):
        return self.hwnd_window is not None and self.hwnd_window.visible

    def get_abs_cords(self, x, y):
        if self.hwnd_window:
            return self.hwnd_window.get_abs_cords(x, y)
        return int(x), int(y)

    def _ensure_buf(self, w: int, h: int):
        if self._buf is None or self._buf_shape != (h, w):
            self._buf = np.empty((h, w, 3), dtype=np.uint8)
            self._buf_shape = (h, w)

    def _sync_max_fps(self, cap):
        fps = int(self.get_target_fps() or 0)
        if fps != self._last_max_fps:
            self._lib.pwcap_set_max_fps(cap, fps)
            self._last_max_fps = fps

    def do_get_frame(self):
        cap = self._ensure_stream()
        if cap is None:
            return None
        self._sync_max_fps(cap)
        w = int(getattr(self.hwnd_window, 'width', 0) or 1920)
        h = int(getattr(self.hwnd_window, 'height', 0) or 1080)
        if w <= 0 or h <= 0:
            w, h = 1920, 1080
        self._ensure_buf(w, h)
        rc = self._lib.pwcap_get_latest(
            cap, self._buf.ctypes.data, self._buf.nbytes,
            ctypes.byref(self._out_w), ctypes.byref(self._out_h), ctypes.byref(self._out_seq),
        )
        if rc == 0:
            rc = self._lib.pwcap_wait_frame(
                cap, self._last_seq, self._buf.ctypes.data, self._buf.nbytes,
                ctypes.byref(self._out_w), ctypes.byref(self._out_h), ctypes.byref(self._out_seq),
                1000,
            )
        if rc == -2:
            nw, nh = self._out_w.value, self._out_h.value
            if nw > 0 and nh > 0:
                self._ensure_buf(nw, nh)
                rc = self._lib.pwcap_get_latest(
                    cap, self._buf.ctypes.data, self._buf.nbytes,
                    ctypes.byref(self._out_w), ctypes.byref(self._out_h), ctypes.byref(self._out_seq),
                )
        if rc == 1:
            fw, fh = self._out_w.value, self._out_h.value
            self._last_seq = self._out_seq.value
            out = self._buf
            self._buf = None
            self._buf_shape = (0, 0)
            if (fh, fw) == out.shape[:2]:
                return out
            return out[:fh, :fw]
        return None

    def close(self):
        # Keep the shared PipeWire stream alive until process exit or node serial change
        # to avoid Gamescope pipewire.cpp destroy_buffer races on rapid switch/reconnect.
        with _shared_lock:
            if _shared_cap is not None and self._lib is not None:
                self._lib.pwcap_set_active(_shared_cap, 0)

    def reset(self):
        self._last_seq = 0
