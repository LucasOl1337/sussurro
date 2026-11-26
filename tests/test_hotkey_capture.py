"""Botao Alterar do atalho: no Wayland nao ha ouvinte de mouse, entao nao fica esperando."""
import unittest
from unittest.mock import Mock

import app


class HotkeyCaptureTests(unittest.TestCase):
    def ui(self, listener):
        ui = app.App.__new__(app.App)
        ui.hotkey = Mock(_listener=listener, capturing=False)
        ui.status = Mock()
        return ui

    def test_without_listener_explains_hyprland_bind_and_does_not_wait(self):
        ui = self.ui(None)
        ui.capture_hotkey()
        self.assertFalse(ui.hotkey.capturing)
        self.assertIn("Hyprland", ui.status.configure.call_args.kwargs["text"])

    def test_with_listener_waits_for_click(self):
        ui = self.ui(Mock())
        ui.capture_hotkey()
        self.assertTrue(ui.hotkey.capturing)


if __name__ == "__main__":
    unittest.main()
