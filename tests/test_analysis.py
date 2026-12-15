"""Analise da reuniao pelo agy/Gemini: sem rede, sem agy real e sem janela."""
import json
import subprocess
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import sussurro_analysis as analysis
import sussurro_meeting_audio as rec
from sussurro_meeting_ui import MeetingPanel

LINES = [{"start_ms": 0, "end_ms": 4000, "speaker": "Você", "text": "Vamos fechar a data do lançamento."},
         {"start_ms": 65000, "end_ms": 70000, "speaker": "Remoto", "text": "Eu atualizo a tabela de frete até quarta."}]
MANIFEST = {"title": "Lançamento", "started_at": "2026-12-14T10:00:00", "duration_secs": 70,
            "calendar": {"guests": ["Marina"]}, "names": {"Remoto": "Marina"}, "lines": LINES}


CONVERSATION = "35cdd9d3-0d57-41ab-9fc9-9da88b0cfd91"


def stream(response="## Resumo\nTudo certo.", status="SUCCESS", error=None):
    result = {"status": status, "response": response, "conversation_id": CONVERSATION}
    if error:
        result["error"] = error
    return "\n".join([json.dumps({"event": "init", "conversation_id": CONVERSATION,
                                  "init": {"permission_mode": "strict"}}),
                      json.dumps({"event": "step_update", "step_update": {"text_delta": "## Res"}}),
                      json.dumps({"event": "result", "result": result})]) + "\n"


class FakeProcess:
    """Popen de mentira: responde na hora, ou nunca (hang) ate ser morto."""
    pid = 0

    def __init__(self, output="", errors="", hang=False):
        self.output, self.errors, self.hang = output, errors, hang
        self.received = None
        self.killed = False

    def communicate(self, data=None, timeout=None):
        if data is not None:
            self.received = data
        if self.hang and not self.killed:
            raise subprocess.TimeoutExpired("agy", timeout)
        return self.output, self.errors

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0


class PromptTests(unittest.TestCase):
    def test_label_reads_like_the_agy_model_list(self):
        self.assertEqual(analysis.label("gemini-4-neon-high"), "Gemini 4 Neon (High)")
        self.assertEqual(analysis.label("gemini-4-neon-xhigh"), "Gemini 4 Neon (XHigh)")
        self.assertEqual(analysis.label("gemini-pro-orchestrator"), "Gemini Pro Orchestrator")

    def test_transcript_has_time_and_given_names(self):
        text, cut = analysis.transcript_text(LINES, {"Remoto": "Marina"})
        self.assertEqual(text.splitlines(), ["[00:00] Você: Vamos fechar a data do lançamento.",
                                             "[01:05] Marina: Eu atualizo a tabela de frete até quarta."])
        self.assertFalse(cut)

    def test_huge_transcript_keeps_start_and_end(self):
        lines = [{"start_ms": i * 1000, "speaker": "Você", "text": f"fala numero {i} " + "x" * 80} for i in range(200)]
        text, cut = analysis.transcript_text(lines, limit=4000)
        self.assertTrue(cut)
        self.assertLess(len(text), 4200)
        self.assertIn("fala numero 0 ", text)
        self.assertIn("fala numero 199 ", text)
        self.assertIn("omitido por tamanho", text)

    def test_prompt_carries_meeting_data_and_fences_the_transcript(self):
        prompt = analysis.build_prompt(MANIFEST)
        self.assertIn("Título: Lançamento", prompt)
        self.assertIn("Data: 14/12/2026 10:00", prompt)
        self.assertIn("Convidados no convite: Marina", prompt)
        body = prompt.split("<transcricao>\n", 1)[1]
        self.assertTrue(body.startswith("[00:00] Você:"))
        self.assertTrue(body.rstrip().endswith("</transcricao>"))
        for section in ("## Resumo", "## Decisões", "## Tarefas", "## Pontos em aberto", "## Próximos passos"):
            self.assertIn(section, prompt)

    def test_no_speech_no_request(self):
        self.assertIsNone(analysis.build_prompt({"title": "Reunião 10:00", "lines": []}))
        self.assertIsNone(analysis.build_prompt({"lines": [{"speaker": "Você", "text": "Oi"}]}))
        runner = Mock()
        with self.assertRaises(analysis.AnalysisError):
            analysis.analyze({"lines": []}, runner=runner)
        runner.assert_not_called()


class AgyTests(unittest.TestCase):
    def test_command_runs_without_tools_and_without_the_transcript_in_argv(self):
        cmd = analysis.command("/bin/agy", "gemini-4-neon-high", 600)
        self.assertEqual(cmd[:2], ["/bin/agy", "--print="])
        self.assertIn("--model=gemini-4-neon-high", cmd)
        self.assertIn("--sandbox", cmd)  # sem ele o agyacc poe --dangerously-skip-permissions
        self.assertIn("--disable-slash-commands", cmd)
        self.assertNotIn("--dangerously-skip-permissions", cmd)
        settings = json.loads(next(arg for arg in cmd if arg.startswith("--settings=")).split("=", 1)[1])
        self.assertEqual(settings["toolPermission"], "strict")
        self.assertFalse(settings["allowNonWorkspaceAccess"])
        self.assertFalse(any("lançamento" in arg for arg in cmd))

    def test_payload_is_one_ndjson_user_event(self):
        row = analysis.payload("linha um\nlinha dois")
        self.assertEqual(row.count("\n"), 1)
        self.assertEqual(json.loads(row), {"event": "user", "message": {"role": "user",
                                                                         "content": "linha um\nlinha dois"}})

    def test_parse_result_event(self):
        self.assertEqual(analysis.parse(stream()), "## Resumo\nTudo certo.")
        with self.assertRaisesRegex(analysis.AnalysisError, "quota exceeded"):
            analysis.parse(stream("", "ERROR", "quota exceeded"))
        with self.assertRaisesRegex(analysis.AnalysisError, "login trocado"):
            analysis.parse("", "aviso qualquer\nagyacc: login trocado\n")
        with self.assertRaisesRegex(analysis.AnalysisError, "não devolveu resposta"):
            analysis.parse("lixo que nao e json\n", "")

    def test_clean_drops_wrapping_fence_only(self):
        self.assertEqual(analysis.clean("```markdown\n## Resumo\nOk\n```"), "## Resumo\nOk")
        self.assertEqual(analysis.clean("## Resumo\n```\ncodigo\n```\nfim"), "## Resumo\n```\ncodigo\n```\nfim")

    def test_run_sends_prompt_on_stdin_in_an_empty_folder(self):
        process = FakeProcess(stream("```\n## Resumo\nOk\n```"))
        popen, cleanup = Mock(return_value=process), Mock()
        with tempfile.TemporaryDirectory() as tmp:
            text = analysis.run("pedido", agy="/bin/agy", popen=popen, cwd=tmp, cleanup=cleanup)
            self.assertEqual(popen.call_args.kwargs["cwd"], tmp)
            cleanup.assert_called_once_with("/bin/agy", CONVERSATION, cwd=tmp)
        self.assertEqual(text, "## Resumo\nOk")
        self.assertEqual(json.loads(process.received)["message"]["content"], "pedido")
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertNotIn("pedido", popen.call_args.args[0])

    def test_run_without_agy_or_with_broken_agy_explains(self):
        with patch.object(analysis, "find_agy", return_value=None):
            with self.assertRaisesRegex(analysis.AnalysisError, "agy não encontrado"):
                analysis.run("pedido", cwd="/tmp")
        with self.assertRaisesRegex(analysis.AnalysisError, "não deu pra abrir"):
            analysis.run("pedido", agy="/bin/agy", popen=Mock(side_effect=OSError("sem permissão")), cwd="/tmp")

    def test_saved_conversation_is_deleted_by_exact_id_even_on_error(self):
        cleanup = Mock()
        with self.assertRaises(analysis.AnalysisError):
            analysis.run("pedido", agy="/bin/agy", cwd="/tmp", cleanup=cleanup,
                         popen=Mock(return_value=FakeProcess(stream("", "ERROR", "quota exceeded"))))
        cleanup.assert_called_once_with("/bin/agy", CONVERSATION, cwd="/tmp")
        runner = Mock(return_value=Mock(returncode=0))
        self.assertTrue(analysis.forget("/bin/agy", CONVERSATION, runner=runner, env={}))
        self.assertEqual(runner.call_args.args[0], ["/bin/agy", "conversations", "clean", "--yes", CONVERSATION])

    def test_never_cleans_without_a_valid_id(self):
        # `agy conversations clean --yes` sem id casaria com o historico inteiro do dono
        runner = Mock()
        for bad in (None, "", "--older-than", "35cdd9d3", CONVERSATION + " outra", "../x"):
            self.assertFalse(analysis.forget("/bin/agy", bad, runner=runner, env={}))
        self.assertFalse(analysis.forget("/bin/agy", CONVERSATION, runner=runner, env={"SUSSURRO_ANALYSIS_KEEP": "1"}))
        runner.assert_not_called()
        self.assertIsNone(analysis.conversation_id('{"event": "init", "conversation_id": "--yes"}\nlixo\n'))
        self.assertIsNone(analysis.conversation_id(""))
        self.assertFalse(analysis.forget("/bin/agy", CONVERSATION, env={},
                                         runner=Mock(side_effect=subprocess.TimeoutExpired("agy", 30))))

    def test_abort_kills_the_agy_and_timeout_gives_up(self):
        abort = threading.Event()
        abort.set()
        process = FakeProcess(stream().splitlines()[0] + "\n", hang=True)  # so o init saiu antes do corte
        cleanup = Mock()
        with patch.object(analysis.os, "killpg", side_effect=OSError):
            with self.assertRaises(analysis.Cancelled):
                analysis.run("pedido", agy="/bin/agy", popen=Mock(return_value=process), abort=abort, cwd="/tmp",
                             cleanup=cleanup)
            self.assertTrue(process.killed)
            cleanup.assert_called_once_with("/bin/agy", CONVERSATION, cwd="/tmp")
            late = FakeProcess(hang=True)
            with self.assertRaisesRegex(analysis.AnalysisError, "sem responder"):
                analysis.run("pedido", agy="/bin/agy", popen=Mock(return_value=late), timeout=-31, cwd="/tmp",
                             cleanup=cleanup)
            self.assertTrue(late.killed)
            cleanup.assert_called_with("/bin/agy", None, cwd="/tmp")


class DocumentTests(unittest.TestCase):
    def test_document_says_where_it_came_from(self):
        text = analysis.document("## Resumo\nOk\n", "gemini-4-neon-high", datetime(2026, 12, 14, 11, 40))
        self.assertTrue(text.startswith("## Resumo\nOk\n\n---\n"))
        self.assertIn("Gemini 4 Neon (High), pelo agy, em 14/12/2026 11:40", text)

    def test_stamp_to_ms(self):
        self.assertEqual(analysis.stamp_ms("[02:06]"), 126000)
        self.assertEqual(analysis.stamp_ms("[1:02:03]"), 3723000)
        self.assertIsNone(analysis.stamp_ms("[x]"))

    def test_segments_for_the_text_widget(self):
        parts = analysis.segments("## Decisões\n\n- **Marina**: frete até quarta [01:05].\n- [ ] conferir\n\n---\n\n_Rodapé._\n")
        self.assertEqual(parts[0], ("Decisões\n", "head"))
        self.assertIn(("Marina", "bold"), parts)
        self.assertIn(("[01:05]", "stamp"), parts)
        self.assertIn(("☐ ", None), parts)
        self.assertEqual(parts[-1], ("Rodapé.\n", "note"))
        self.assertEqual([text for text, style in parts if style == "gap"], ["\n", "\n"])
        self.assertNotEqual(analysis.segments("## Resumo\n\nOk\n\n\n")[-1][1], "gap")
        self.assertEqual("".join(text for text, _ in parts),
                         "Decisões\n\n• Marina: frete até quarta [01:05].\n☐ conferir\n\nRodapé.\n")


class PanelTests(unittest.TestCase):
    """O que a tela faz com o resultado, sem Tk: pasta que muda de nome, cancelamento e erro."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        patcher = patch.object(rec, "meetings_root", return_value=root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.folder = rec.new_meeting_dir("Reunião 10:00", datetime(2026, 12, 14, 10, 0))
        rec.write_manifest(self.folder, dict(MANIFEST, title="Reunião 10:00"))
        self.panel = p = MeetingPanel.__new__(MeetingPanel)
        p.analysis_jobs, p.analysis_seq, p.view_mode = {}, 0, "transcript"
        p.folder, p.manifest = self.folder, rec.read_manifest(self.folder)
        p.player = Mock()
        p.player.playing.return_value = False
        p._render = Mock()

    def job(self, folder=None, auto=True):
        self.panel.analysis_seq += 1
        self.panel.analysis_jobs[self.panel.analysis_seq] = {
            "folder": folder or self.folder, "abort": threading.Event(), "auto": auto}
        return self.panel.analysis_seq

    def test_result_is_saved_next_to_the_transcript_and_shown(self):
        number = self.job()
        self.panel._analysis_done(number, "## Resumo\nOk", None, 25.4)
        self.assertIn("## Resumo\nOk", (self.folder / analysis.FILE).read_text(encoding="utf-8"))
        saved = rec.read_manifest(self.folder)["analysis"]
        self.assertEqual((saved["model"], saved["seconds"]), (analysis.MODEL, 25.4))
        self.assertEqual(self.panel.view_mode, "analysis")
        self.assertEqual(self.panel.analysis_jobs, {})

    def test_listening_keeps_the_transcript_on_screen(self):
        self.panel.player.playing.return_value = True
        self.panel._analysis_done(self.job(), "## Resumo\nOk", None, 3)
        self.assertEqual(self.panel.view_mode, "transcript")
        self.assertTrue((self.folder / analysis.FILE).is_file())

    def test_follows_the_folder_renamed_by_the_automatic_title(self):
        number = self.job()
        old = self.panel.folder
        self.panel.folder = rec.rename_meeting(old, "Lançamento da loja")
        self.panel._analysis_moved(old, self.panel.folder)
        self.assertNotEqual(old, self.panel.folder)
        self.panel._analysis_done(number, "## Resumo\nOk", None, 3)
        self.assertTrue((self.panel.folder / analysis.FILE).is_file())
        self.assertFalse(old.exists())

    def test_meeting_not_on_screen_is_saved_without_touching_the_open_one(self):
        other = rec.new_meeting_dir("Outra", datetime(2026, 12, 13, 9, 0))
        rec.write_manifest(other, dict(MANIFEST, title="Outra"))
        self.panel._analysis_done(self.job(other), "## Resumo\nDa outra", None, 3)
        self.assertIn("Da outra", (other / analysis.FILE).read_text(encoding="utf-8"))
        self.assertIn("analysis", rec.read_manifest(other))
        self.assertNotIn("analysis", self.panel.manifest)
        self.assertEqual(self.panel.view_mode, "transcript")
        self.panel._render.assert_not_called()

    def test_cancelled_or_replaced_job_is_ignored(self):
        number = self.job()
        abort = self.panel.analysis_jobs[number]["abort"]
        self.panel._cancel_analysis(self.folder)
        self.assertTrue(abort.is_set())
        self.panel._analysis_done(number, "## Resumo\nVelha", None, 3)
        self.assertFalse((self.folder / analysis.FILE).exists())
        self.assertNotIn("analysis", rec.read_manifest(self.folder))

    def test_error_goes_to_the_manifest_and_keeps_the_old_analysis(self):
        (self.folder / analysis.FILE).write_text("antiga", encoding="utf-8")
        self.panel._analysis_done(self.job(auto=False), None, "quota exceeded", 2)
        self.assertEqual(rec.read_manifest(self.folder)["analysis_error"], "quota exceeded")
        self.assertEqual((self.folder / analysis.FILE).read_text(encoding="utf-8"), "antiga")
        self.assertEqual(self.panel.view_mode, "transcript")

    def test_deleted_folder_does_not_raise(self):
        other = Path(self.tmp.name) / "sumiu"
        self.panel._analysis_done(self.job(other), "## Resumo\nOk", None, 3)
        self.assertEqual(self.panel.analysis_jobs, {})

    def test_analyze_sends_a_snapshot_and_replaces_the_running_job(self):
        p = self.panel
        p.events = Mock()
        first = self.job()
        first_abort = p.analysis_jobs[first]["abort"]
        seen = {}

        def fake(manifest, abort=None):
            seen.update(manifest=manifest, abort=abort)
            return "## Resumo\nOk"

        started = []
        with patch.object(analysis, "analyze", side_effect=fake), \
             patch("sussurro_meeting_ui.threading.Thread", side_effect=lambda target, **_: started.append(target) or Mock()):
            p._analyze(auto=True)
            started[0]()
        self.assertTrue(first_abort.is_set())
        self.assertEqual(list(p.analysis_jobs), [first + 1])
        self.assertEqual(seen["manifest"]["names"], {"Remoto": "Marina"})
        self.assertIsNot(seen["manifest"]["lines"], p.manifest["lines"])
        kind, (number, text, error, _seconds) = p.events.put.call_args.args[0]
        self.assertEqual((kind, number, text, error), ("analysis", first + 1, "## Resumo\nOk", None))
        self.assertEqual(p.view_mode, "transcript")  # automatica: a tela so muda quando a analise chega

    def test_transcription_end_asks_for_analysis_only_when_enabled(self):
        p = self.panel
        p.open_meeting, p._suggest_title, p._analyze = Mock(), Mock(), Mock()
        p.manifest["title"] = "Lançamento"
        for enabled, lines, expected in ((True, LINES, 1), (False, LINES, 0), (True, [], 0)):
            p._analyze.reset_mock()
            p.manifest["lines"] = lines
            p.auto_analysis = Mock()
            p.auto_analysis.get.return_value = enabled
            p._handle("done", self.folder)
            self.assertEqual(p._analyze.call_count, expected)
        p._analyze = Mock()
        p.manifest["lines"] = LINES
        p.auto_analysis.get.return_value = True
        p._handle("done", self.folder)
        p._analyze.assert_called_once_with(auto=True)


if __name__ == "__main__":
    unittest.main()
