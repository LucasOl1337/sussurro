"""Botao Alterar do atalho: no Omarchy reescreve o bind do Hyprland; sem ouvinte nem arquivo, nao fica esperando."""
import unittest
from unittest.mock import Mock, patch

import app
import sussurro_hyprbind as hb


class HotkeyCaptureTests(unittest.TestCase):
    def ui(self, listener, hypr=False):
        ui = app.App.__new__(app.App)
        ui.hotkey = Mock(_listener=listener, capturing=False)
        ui.status = Mock()
        ui._hypr_binds = hypr
        ui._capture_kind = None
        ui._capture_timer = None
        ui.root = Mock()
        ui.set_hotkey_btn = Mock()
        ui.set_keys_btn = Mock()
        ui.hotkey_var = Mock()
        ui.keys_var = Mock()
        ui.settings = {"trigger_mode": "alternar", "mouse_button": "x2"}
        ui._save = Mock()
        return ui

    def test_without_listener_or_bindings_explains_and_does_not_wait(self):
        ui = self.ui(None)
        ui.capture_hotkey()
        self.assertFalse(ui.hotkey.capturing)
        self.assertIn("sussurro toggle", ui.status.configure.call_args.kwargs["text"])

    def test_with_listener_waits_for_click(self):
        ui = self.ui(Mock())
        ui.capture_hotkey()
        self.assertTrue(ui.hotkey.capturing)

    def test_omarchy_capture_listens_for_mouse_and_escape(self):
        ui = self.ui(None, hypr=True)
        ui.capture_hotkey("mouse")
        self.assertEqual(ui._capture_kind, "mouse")
        seqs = [c.args[0] for c in ui.root.bind_all.call_args_list]
        self.assertEqual(seqs, ["<ButtonPress>", "<KeyPress>"])

    def test_left_click_does_not_become_shortcut(self):
        ui = self.ui(None, hypr=True)
        ui._capture_kind = "mouse"
        with patch.object(hb, "apply") as apply:
            ui._on_capture_button(Mock(num=1))
        apply.assert_not_called()
        self.assertEqual(ui._capture_kind, "mouse")

    def test_side_button_rewrites_bind(self):
        ui = self.ui(None, hypr=True)
        ui._capture_kind = "mouse"
        cur = hb.Binds("mouse:276", "SUPER + ALT + X", False, "/x/sussurro")
        with patch.object(hb, "conflict", return_value=None), \
                patch.object(hb, "read_binds", return_value=cur), \
                patch.object(hb, "apply") as apply:
            ui._on_capture_button(Mock(num=8))
        apply.assert_called_once_with(cur.__class__("mouse:275", "SUPER + ALT + X", False, "/x/sussurro"))
        self.assertIsNone(ui._capture_kind)
        self.assertEqual(ui.settings["mouse_button"], "x1")

    def test_current_shortcut_via_socket_ends_capture(self):
        ui = self.ui(None, hypr=True)
        ui._capture_kind = "keys"
        ui._capture_hit_current()
        self.assertIsNone(ui._capture_kind)
        self.assertIn("já é", ui.status.configure.call_args.kwargs["text"])


LIVE = '''-- hl.unbind("SUPER + SHIFT + B")

-- Sussurro: pynput nao ve o botao lateral no Wayland se a janela nao tem foco.
-- mouse:276 = BTN_EXTRA (lateral 2 / "frente"), o atalho padrao do app.
o.bind("mouse:276", "Sussurro toggle", "/home/u/.local/bin/sussurro toggle", { mouse = true })
o.bind("SUPER + ALT + X", "Sussurro toggle", "/home/u/.local/bin/sussurro toggle")

-- Logitech
o.bind("SUPER + SHIFT + ESCAPE", "Cancelar ditado", "/home/u/.local/bin/sussurro cancel")
'''


class HyprBindTests(unittest.TestCase):
    def test_reads_live_file(self):
        with patch("pathlib.Path.read_text", return_value=LIVE):
            b = hb.read_binds()
        self.assertEqual(b, hb.Binds("mouse:276", "SUPER + ALT + X", False, "/home/u/.local/bin/sussurro"))

    def test_rewrite_migrates_loose_lines_into_one_block(self):
        b = hb.Binds("mouse:275", "SUPER + ALT + X", False, "/home/u/.local/bin/sussurro")
        out = hb.rewrite(LIVE, b)
        self.assertNotIn("pynput", out)
        self.assertNotIn("mouse:276", out)
        self.assertEqual(out.count(hb.BLOCK_START), 1)
        self.assertIn('o.bind("mouse:275", "Sussurro toggle", "/home/u/.local/bin/sussurro toggle")', out)
        self.assertIn("Cancelar ditado", out)
        self.assertIn("-- Logitech", out)
        # segunda troca mexe so dentro do bloco
        again = hb.rewrite(out, hb.with_keys(b, "CTRL + F9"))
        self.assertEqual(again.count(hb.BLOCK_START), 1)
        self.assertIn('"CTRL + F9"', again)
        self.assertEqual(hb.rewrite(again, hb.with_keys(b, "CTRL + F9")), again)

    def test_hold_mode_uses_bind_hold(self):
        b = hb.Binds("mouse:276", "SUPER + ALT + X", True, "/s")
        block = hb.render_block(b)
        self.assertIn('o.bind_hold("mouse:276", "Sussurro gravar", "/s start", "Sussurro parar", "/s stop")', block)
        self.assertIn('o.bind_hold("SUPER + ALT + X", "Sussurro gravar", "/s start", "Sussurro parar", "/s stop", { ignore_mods = true })', block)
        with patch("pathlib.Path.read_text", return_value=hb.rewrite(LIVE, b)):
            self.assertEqual(hb.read_binds(), b)

    def test_block_is_valid_lua(self):
        b = hb.Binds("mouse:276", "SUPER + ALT + X", True, "/s")
        self.assertIsNone(hb._lua_ok(hb.rewrite(LIVE, b)))

    def test_x_buttons(self):
        self.assertEqual(hb.mouse_key_from_x(2), "mouse:274")
        self.assertEqual(hb.mouse_key_from_x(8), "mouse:275")
        self.assertEqual(hb.mouse_key_from_x(9), "mouse:276")
        self.assertEqual(hb.mouse_key_from_x(10), "mouse:277")
        for n in (1, 3, 4, 5):
            self.assertIsNone(hb.mouse_key_from_x(n))

    def test_keys(self):
        self.assertEqual(hb.keys_from_tk("x", 0x40 | 0x8), ("SUPER + ALT + X", None))
        self.assertEqual(hb.keys_from_tk("F9", 0), ("F9", None))
        self.assertEqual(hb.keys_from_tk("Super_L", 0x40), (None, None))
        self.assertEqual(hb.keys_from_tk("Escape", 0), (None, "cancelado"))
        self.assertIsNotNone(hb.keys_from_tk("a", 0)[1])
        self.assertIsNotNone(hb.keys_from_tk("A", 0x1)[1])
        self.assertEqual(hb.keys_label("SUPER + ALT + X"), "Super + Alt + X")

    def test_conflict_ignores_sussurro_and_release(self):
        binds = [
            {"key": "X", "modmask": 72, "description": "Sussurro toggle"},
            {"key": "W", "modmask": 64, "description": "Close window"},
            {"key": "mouse:275", "modmask": 0, "release": True, "description": "x"},
        ]
        self.assertIsNone(hb.conflict("SUPER + ALT + X", binds))
        self.assertEqual(hb.conflict("SUPER + W", binds), "Close window")
        self.assertIsNone(hb.conflict("mouse:275", binds))

    def test_apply_rolls_back_on_new_config_error(self):
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "bindings.lua"
            path.write_text(LIVE)
            errs = iter([set(), {"bindings.lua:5: bad key"}])
            with patch.object(hb, "_reload"), patch.object(hb, "_config_errors", side_effect=lambda: next(errs)):
                with self.assertRaises(hb.BindError):
                    hb.apply(hb.Binds("mouse:275", None, False, "/s"), path)
            self.assertEqual(path.read_text(), LIVE)

    def test_apply_writes_and_reloads(self):
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "bindings.lua"
            path.write_text(LIVE)
            with patch.object(hb, "_reload") as reload, patch.object(hb, "_config_errors", return_value=set()):
                hb.apply(hb.Binds("mouse:275", "SUPER + ALT + X", False, "/s"), path)
            reload.assert_called_once()
            self.assertIn('"mouse:275"', path.read_text())


if __name__ == "__main__":
    unittest.main()
