"""Escala da interface: notebook em 1,5 com force_zero_scaling nao pode sair em 2/3."""
import unittest

import sussurro_widgets as widgets


class FakeHypr:
    available = True

    def __init__(self, zero=True, monitors=()):
        self.zero, self.mons = zero, list(monitors)

    def _query(self, cmd):
        if cmd.startswith("getoption"):
            return {"option": "xwayland:force_zero_scaling", "bool": self.zero, "set": True}
        if cmd == "monitors":
            return self.mons
        return None


class UiScaleTest(unittest.TestCase):
    def test_follows_focused_monitor_when_xwayland_is_unscaled(self):
        hypr = FakeHypr(monitors=[{"scale": 1, "focused": False}, {"scale": 1.5, "focused": True}])
        self.assertEqual(widgets.ui_scale({}, hypr, env={}), 1.5)

    def test_one_when_hyprland_already_scales_x11(self):
        hypr = FakeHypr(zero=False, monitors=[{"scale": 1.5, "focused": True}])
        self.assertEqual(widgets.ui_scale({}, hypr, env={}), 1.0)

    def test_env_and_setting_win_over_monitor(self):
        hypr = FakeHypr(monitors=[{"scale": 1.5, "focused": True}])
        self.assertEqual(widgets.ui_scale({"ui_scale": 1.25}, hypr, env={}), 1.25)
        self.assertEqual(widgets.ui_scale({"ui_scale": 1.25}, hypr, env={"SUSSURRO_SCALE": "2"}), 2.0)

    def test_without_hyprland_or_with_bad_values(self):
        self.assertEqual(widgets.ui_scale({}, None, env={}), 1.0)
        self.assertEqual(widgets.ui_scale({"ui_scale": "x"}, None, env={"SUSSURRO_SCALE": "9"}), 1.0)


if __name__ == "__main__":
    unittest.main()
