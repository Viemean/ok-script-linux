import ctypes
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


def _load_ok_and_compat():
    pkg_dir = Path(__file__).resolve().parents[1]
    if 'ok' not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            'ok', pkg_dir / '__init__.py', submodule_search_locations=[str(pkg_dir)]
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules['ok'] = mod
        spec.loader.exec_module(mod)
    compat = importlib.import_module('ok.compat')
    compat.init_platform_compat()
    return sys.modules['ok'], compat


_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_SCANCODE = 0x0008
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ('wVk', ctypes.c_ushort),
        ('wScan', ctypes.c_ushort),
        ('dwFlags', ctypes.c_ulong),
        ('time', ctypes.c_ulong),
        ('dwExtraInfo', ctypes.c_size_t),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ('dx', ctypes.c_long),
        ('dy', ctypes.c_long),
        ('mouseData', ctypes.c_ulong),
        ('dwFlags', ctypes.c_ulong),
        ('time', ctypes.c_ulong),
        ('dwExtraInfo', ctypes.c_size_t),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [('ki', _KEYBDINPUT), ('mi', _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [('type', ctypes.c_ulong), ('u', _INPUTUNION)]


class FakeLinuxUinputInteraction:
    def __init__(self):
        self.events = []

    def send_key_down(self, key):
        self.events.append(('key_down', key))

    def send_key_up(self, key):
        self.events.append(('key_up', key))

    def mouse_down(self, x=-1, y=-1, name=None, key='left'):
        self.events.append(('mouse_down', key, x, y))

    def mouse_up(self, key='left'):
        self.events.append(('mouse_up', key))


class FakePostMessageInteraction(FakeLinuxUinputInteraction):
    pass


class TestSendInputCompat(unittest.TestCase):
    def setUp(self):
        self.ok_mod, self.compat = _load_ok_and_compat()

    def test_forwards_keyboard_vk_and_scancode_to_non_postmessage_backend(self):
        backend = FakeLinuxUinputInteraction()
        fake_dm = types.SimpleNamespace(interaction=backend)
        with patch.object(self.ok_mod.og, 'device_manager', fake_dm, create=True):
            # VK 'E' down
            inp1 = _INPUT(type=_INPUT_KEYBOARD)
            inp1.u.ki = _KEYBDINPUT(0x45, 0, 0, 0, 0)
            self.assertEqual(1, ctypes.windll.user32.SendInput(1, ctypes.byref(inp1), ctypes.sizeof(_INPUT)))

            # Scancode 0x10 ('q') up
            inp2 = _INPUT(type=_INPUT_KEYBOARD)
            inp2.u.ki = _KEYBDINPUT(0, 0x10, _KEYEVENTF_SCANCODE | _KEYEVENTF_KEYUP, 0, 0)
            self.assertEqual(1, ctypes.windll.user32.SendInput(1, ctypes.byref(inp2), ctypes.sizeof(_INPUT)))

            # Array of 2: lshift down, space up
            inp3 = _INPUT(type=_INPUT_KEYBOARD)
            inp3.u.ki = _KEYBDINPUT(0, 0x2A, _KEYEVENTF_SCANCODE, 0, 0)
            inp4 = _INPUT(type=_INPUT_KEYBOARD)
            inp4.u.ki = _KEYBDINPUT(0x20, 0, _KEYEVENTF_KEYUP, 0, 0)
            arr = (_INPUT * 2)(inp3, inp4)
            self.assertEqual(2, ctypes.windll.user32.SendInput(2, arr, ctypes.sizeof(_INPUT)))

        self.assertEqual(
            [
                ('key_down', 'e'),
                ('key_up', 'q'),
                ('key_down', 'lshift'),
                ('key_up', 'space'),
            ],
            backend.events,
        )

    def test_forwards_mouse_buttons_in_place(self):
        backend = FakeLinuxUinputInteraction()
        fake_dm = types.SimpleNamespace(interaction=backend)
        with patch.object(self.ok_mod.og, 'device_manager', fake_dm, create=True):
            for flags in (_MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP, _MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP):
                inp = _INPUT(type=_INPUT_MOUSE)
                inp.u.mi = _MOUSEINPUT(0, 0, 0, flags, 0, 0)
                self.assertEqual(1, ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)))

        self.assertEqual(
            [
                ('mouse_down', 'left', -1, -1),
                ('mouse_up', 'left'),
                ('mouse_down', 'right', -1, -1),
                ('mouse_up', 'right'),
            ],
            backend.events,
        )

    def test_returns_zero_for_postmessage_backend(self):
        backend = FakePostMessageInteraction()
        fake_dm = types.SimpleNamespace(interaction=backend)
        with patch.object(self.ok_mod.og, 'device_manager', fake_dm, create=True):
            inp = _INPUT(type=_INPUT_MOUSE)
            inp.u.mi = _MOUSEINPUT(0, 0, 0, _MOUSEEVENTF_LEFTDOWN, 0, 0)
            self.assertEqual(0, ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)))
        self.assertEqual([], backend.events)

    def test_returns_zero_when_no_active_interaction(self):
        with patch.object(self.ok_mod.og, 'device_manager', None, create=True), \
             patch.object(self.ok_mod.og, 'executor', None, create=True):
            inp = _INPUT(type=_INPUT_MOUSE)
            inp.u.mi = _MOUSEINPUT(0, 0, 0, _MOUSEEVENTF_LEFTDOWN, 0, 0)
            self.assertEqual(0, ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)))


if __name__ == '__main__':
    unittest.main()
