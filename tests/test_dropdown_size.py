"""Regression tests for the dropdown that escaped the Sussurro window on XWayland."""
import gc
import os
import sys
import unittest

import customtkinter as ctk

from sussurro_widgets import ComboBox


@unittest.skipUnless(sys.platform.startswith("linux") and os.environ.get("DISPLAY"),
                     "requires a Linux X display")
class DropdownSizeTest(unittest.TestCase):
    def setUp(self):
        self.root = ctk.CTk()
        self.root.geometry("420x300+250+100")
        self.root.update()
        self.root.focus_force()
        self.chosen = []

    def tearDown(self):
        for timer in self.root.tk.call("after", "info"):
            self.root.after_cancel(timer)
        self.root.destroy()
        self.root = None
        gc.collect()

    def make_box(self, x, y, values=None):
        box = ComboBox(self.root, values=values or ["pt", "en", "auto"],
                       width=120, state="readonly", command=self.chosen.append)
        box.place(x=x, y=y)
        self.root.update()
        return box

    def click_box(self, box):
        box._entry.event_generate("<ButtonPress-1>", x=10, y=5)
        self.root.update()
        return self.root.nametowidget("sussurro_dropdown")

    def test_popup_is_anchored_inside_window_and_can_open_above(self):
        box = self.make_box(290, 265, ["Automático", "GPU NVIDIA GeForce RTX", "CPU"])
        popup = self.click_box(box)
        self.assertIs(popup.master, self.root)
        self.assertIs(popup.winfo_toplevel(), self.root)
        self.assertFalse(box._dropdown_menu.winfo_ismapped())
        self.assertGreater(popup.winfo_width(), box.winfo_width())
        self.assertLessEqual(popup.winfo_x() + popup.winfo_width(), self.root.winfo_width())
        self.assertLessEqual(popup.winfo_y() + popup.winfo_height(), box.winfo_y())

        box.place_configure(y=30)
        self.root.update()
        self.click_box(box)
        self.click_box(box)
        self.assertGreaterEqual(popup.winfo_y(), box.winfo_y() + box.winfo_height())

    def test_click_and_keyboard_apply_options_and_escape_only_dismisses(self):
        box = self.make_box(50, 30)
        box.set("pt")
        popup = self.click_box(box)
        _, y, _, height = popup.bbox(1)
        popup.event_generate("<ButtonRelease-1>", x=10, y=y + height // 2)
        self.root.update()
        self.assertEqual(box.get(), "en")
        self.assertEqual(self.chosen, ["en"])
        self.assertFalse(popup.winfo_ismapped())

        box._entry.event_generate("<space>")
        self.root.update()
        popup.event_generate("<Down>")
        popup.event_generate("<Return>")
        self.root.update()
        self.assertEqual(box.get(), "auto")
        self.assertEqual(self.chosen, ["en", "auto"])

        self.click_box(box)
        popup.event_generate("<Escape>")
        self.root.update()
        self.assertFalse(popup.winfo_ismapped())
        self.assertEqual(self.chosen, ["en", "auto"])

    def test_switching_boxes_and_hiding_anchor_dismisses_the_right_list(self):
        first = self.make_box(20, 30)
        second = self.make_box(20, 110, ["CPU", "GPU"])
        popup = self.click_box(first)
        second._entry.event_generate("<ButtonPress-1>", x=10, y=5)
        second._canvas.focus_set()
        self.root.update()
        self.assertIs(popup.owner, second)
        self.assertIs(self.root.focus_get(), popup)
        self.assertEqual(popup.get(0, "end"), ("CPU", "GPU"))

        self.root.event_generate("<ButtonPress-1>", x=220, y=50)
        self.root.update()
        self.assertFalse(popup.winfo_ismapped())

        self.click_box(second)
        second.place_forget()
        self.root.update()
        self.assertFalse(popup.winfo_ismapped())


if __name__ == "__main__":
    unittest.main()
