import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import app
from sussurro_cloud import keyterms


class LibraryTests(unittest.TestCase):
    def test_add_from_dictionary_accepts_a_word_without_variants(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "library.json"
            legacy = {"certo": "Grok", "erros": ["groque"]}
            path.write_text(json.dumps([legacy]), encoding="utf-8")
            with patch.object(app, "LIBRARY_PATH", path):
                ui = app.App.__new__(app.App)
                ui.library = app.Library()
                ui.lib_right = Mock()
                ui.lib_right.get.return_value = "  grilling  "
                ui.lib_wrong = Mock()
                ui.lib_wrong.get.return_value = ""
                ui.status = Mock()
                ui._render_library = Mock()

                ui._lib_add()

                expected = [{"certo": "grilling", "erros": []}, legacy]
                self.assertEqual(ui.library.entries, expected)
                self.assertEqual(keyterms(ui.library.hotwords), ["grilling", "Grok"])
                self.assertEqual(ui.library.apply("Vamos de grilling com groque"),
                                 ("Vamos de grilling com Grok", 1))
                self.assertEqual(app.Library().entries, expected)
                ui._render_library.assert_called_once_with()
                self.assertIn("próximo ditado", ui.status.configure.call_args.kwargs["text"])
