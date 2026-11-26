"""Lista suspensa que o compositor esticou nao pode reabrir esticada (bug do menu branco gigante)."""
import os
import shutil
import subprocess
import unittest

import customtkinter as ctk

import sussurro_widgets

HAS_X = bool(os.environ.get("DISPLAY")) and bool(shutil.which("xdotool")) and bool(shutil.which("xwininfo"))


def _x_size(window_id):
    out = subprocess.run(["xwininfo", "-id", str(window_id)], capture_output=True, text=True).stdout
    values = {}
    for line in out.splitlines():
        line = line.strip()
        if line.startswith(("Width:", "Height:")):
            key, value = line.split(":")
            values[key] = int(value)
    return values.get("Width"), values.get("Height")


@unittest.skipUnless(HAS_X, "precisa de X com xdotool e xwininfo")
class DropdownSizeTest(unittest.TestCase):
    def setUp(self):
        sussurro_widgets.apply()
        self.root = ctk.CTk()

    def tearDown(self):
        self.root.destroy()

    def test_menu_stretched_outside_reopens_at_requested_size(self):
        box = ctk.CTkComboBox(self.root, values=["pt", "en", "auto"], state="readonly", width=66)
        box.pack(pady=100)
        self.root.update()
        box._open_dropdown_menu()
        self.root.update()
        menu = box._dropdown_menu
        subprocess.run(["xdotool", "windowsize", str(menu.winfo_id()), "922", "760"], check=True)
        self.root.update()
        menu.unpost()
        self.root.update()

        box._open_dropdown_menu()
        self.root.update()
        menu = box._dropdown_menu
        self.assertEqual(_x_size(menu.winfo_id()), (menu.winfo_reqwidth(), menu.winfo_reqheight()))
        menu.unpost()

    def test_fresh_dropdown_keeps_values_and_callback(self):
        chosen = []
        box = ctk.CTkComboBox(self.root, values=["pt", "en"], command=chosen.append, state="readonly",
                              dropdown_fg_color="#ffffff")
        old = box._dropdown_menu
        menu = sussurro_widgets.fresh_dropdown(box)
        self.assertIsNot(menu, old)
        self.assertIs(menu, box._dropdown_menu)
        self.assertEqual(menu.index("end"), 1)
        menu.invoke(1)
        self.assertEqual(chosen, ["en"])
        self.assertEqual(box.get(), "en")


if __name__ == "__main__":
    unittest.main()
