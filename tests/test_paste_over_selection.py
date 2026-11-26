"""Colar num campo com tudo selecionado troca o texto (bug "Milagros ValdesReuniao 15:02")."""
import os
import unittest

import customtkinter as ctk

import sussurro_widgets


@unittest.skipUnless(os.environ.get("DISPLAY"), "precisa de X")
class PasteOverSelectionTest(unittest.TestCase):
    def setUp(self):
        self.root = ctk.CTk()
        sussurro_widgets.paste_replaces_selection(self.root)
        self.entry = ctk.CTkEntry(self.root)
        self.entry.pack()
        self.entry.insert(0, "Reunião 15:02")
        self.root.clipboard_clear()
        self.root.clipboard_append("Milagros Valdes")
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def test_paste_replaces_selected_title(self):
        inner = self.entry._entry
        inner.focus_force()
        inner.select_range(0, "end")
        inner.icursor("end")
        inner.event_generate("<<Paste>>")
        self.assertEqual(self.entry.get(), "Milagros Valdes")

    def test_paste_without_selection_inserts_at_cursor(self):
        inner = self.entry._entry
        inner.selection_clear()
        inner.icursor(0)
        inner.event_generate("<<Paste>>")
        self.assertEqual(self.entry.get(), "Milagros ValdesReunião 15:02")


if __name__ == "__main__":
    unittest.main()
