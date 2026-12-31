import unittest
from unittest.mock import Mock

from ok.device.DeviceManager import DeviceManager
from ok.device.capture_methods.linux_window import LinuxWindow


class TestLinuxRequestCloseCapturedWindow(unittest.TestCase):
    def test_only_requests_close_on_verified_bound_linux_window(self):
        for scenario in ('current', 'no_hwnd', 'other_capture', 'not_linux_window'):
            with self.subTest(scenario=scenario):
                window = Mock(spec=LinuxWindow)
                window.hwnd = 0 if scenario == 'no_hwnd' else 12345
                manager = Mock()
                manager.hwnd_window = Mock(hwnd=12345) if scenario == 'not_linux_window' else window
                manager.capture_method.hwnd_window = (
                    Mock(spec=LinuxWindow, hwnd=99999) if scenario == 'other_capture' else manager.hwnd_window
                )

                DeviceManager.request_close_captured_window(manager)

                if scenario == 'current':
                    window.request_close.assert_called_once_with()
                else:
                    window.request_close.assert_not_called()

    def test_linux_window_request_close_skips_unverified_window(self):
        win = LinuxWindow.__new__(LinuxWindow)
        win.exists = True
        win.hwnd = 12345
        win.window_obj = Mock()
        win.display = Mock()
        win.root = Mock()
        win._verify_current_window = Mock(return_value=(None, "", None, False))

        self.assertFalse(win.request_close())
        win.window_obj.send_event.assert_not_called()
        win.root.send_event.assert_not_called()

    def test_linux_window_request_close_sends_delete_and_net_close(self):
        win = LinuxWindow.__new__(LinuxWindow)
        win.exists = True
        win.hwnd = 12345
        win.window_obj = Mock()
        win.display = Mock()
        win.display.intern_atom.side_effect = [101, 102, 103]
        win.root = Mock()
        win._verify_current_window = Mock(return_value=(win.window_obj, "Wuthering Waves", None, True))

        self.assertTrue(win.request_close())
        win.window_obj.send_event.assert_called_once()
        win.root.send_event.assert_called_once()
        win.display.sync.assert_called_once()


if __name__ == '__main__':
    unittest.main()
