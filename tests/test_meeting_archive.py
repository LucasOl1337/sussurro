"""Reuniao: arquivar, desarquivar, apagar (lixeira) e titulo automatico."""
import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import sussurro_meeting_audio as rec
import sussurro_titles as titles


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patch = patch.object(rec, "meetings_root", return_value=self.root)
        self.patch.start()
        self.folder = rec.new_meeting_dir("Reunião 15:02", datetime(2026, 11, 26, 15, 2))
        rec.write_manifest(self.folder, {"title": "Reunião 15:02", "started_at": "2026-11-26T15:02:00",
                                         "lines": []})

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_archive_hides_from_list_and_unarchive_brings_back(self):
        archived = rec.archive_meeting(self.folder)
        self.assertEqual(rec.list_meetings(), [])
        self.assertEqual([f for f, _ in rec.list_meetings(archived=True)], [archived])
        back = rec.unarchive_meeting(archived)
        self.assertEqual([f for f, _ in rec.list_meetings()], [back])
        self.assertEqual(rec.list_meetings(archived=True), [])

    def test_archive_folder_itself_is_not_listed_as_meeting(self):
        rec.archive_meeting(self.folder)
        self.assertTrue((self.root / rec.ARCHIVE).is_dir())
        self.assertEqual(rec.list_meetings(), [])

    def test_delete_without_trash_removes_folder(self):
        with patch.object(rec.shutil, "which", return_value=None):
            self.assertFalse(rec.delete_meeting(self.folder))
        self.assertFalse(self.folder.exists())

    def test_delete_refuses_folder_without_manifest(self):
        other = self.root / "qualquer"
        other.mkdir()
        with self.assertRaises(ValueError):
            rec.delete_meeting(other)
        self.assertTrue(other.exists())


class TitleTests(unittest.TestCase):
    LINES = [{"speaker": "Você", "text": "Oi, tudo bem? Pode me ouvir?"},
             {"speaker": "Remoto", "text": "Sim, sou a Milagros, recrutadora da Taller, vamos falar da vaga."}]
    ENV = {"NINEROUTER_HOSTINGER_BASE_URL": "http://router/v1", "NINEROUTER_HOSTINGER_API_KEY": "k"}

    def test_default_title_pattern(self):
        self.assertTrue(titles.is_default_title("Reunião 15:02"))
        self.assertTrue(titles.is_default_title("Reunião 9h05"))
        self.assertFalse(titles.is_default_title("Milagros ValdesReunião 15:02"))
        self.assertFalse(titles.is_default_title("Renan"))

    def test_clean_strips_quotes_prefix_and_extra_lines(self):
        self.assertEqual(titles.clean('Título: "Entrevista com Milagros na Taller."\nmais'),
                         "Entrevista com Milagros na Taller")

    def test_suggest_posts_excerpt_and_returns_clean_title(self):
        seen = {}

        def opener(request, timeout):
            seen["url"], seen["body"] = request.full_url, json.loads(request.data)
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "“Vaga na Taller”"}}]}).encode())

        title = titles.suggest(self.LINES, {"Remoto": "Milagros"}, env=self.ENV, opener=opener)
        self.assertEqual(title, "Vaga na Taller")
        self.assertEqual(seen["url"], "http://router/v1/chat/completions")
        self.assertIn("Milagros: Sim", seen["body"]["messages"][1]["content"])

    def test_suggest_gives_up_quietly(self):
        def broken(request, timeout):
            raise OSError("sem rede")
        self.assertIsNone(titles.suggest(self.LINES, env=self.ENV, opener=broken))
        self.assertIsNone(titles.suggest(self.LINES, env={}))
        self.assertIsNone(titles.suggest([], env=self.ENV))


if __name__ == "__main__":
    unittest.main()
