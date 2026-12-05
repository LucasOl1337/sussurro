"""Testes da Vitrine Cruzada (?ref=sussurro) e do polimento com IA gratis."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
from pathlib import Path

import app
import sussurro_icons as icons
import sussurro_polish as polish
import sussurro_vitrine as vitrine


class _MockGatewayServer:
    """Servidor HTTP local deterministico para validar o contrato real de urllib."""

    def __init__(self, handler_fn):
        self.requests: list[dict] = []
        self._handler_fn = handler_fn
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    body = json.loads(raw) if raw else None
                except json.JSONDecodeError:
                    body = raw
                record = {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                }
                parent.requests.append(record)
                status, resp_headers, resp_body = parent._handler_fn(record)
                encoded = (
                    json.dumps(resp_body, ensure_ascii=False).encode("utf-8")
                    if isinstance(resp_body, (dict, list))
                    else str(resp_body).encode("utf-8")
                )
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                for k, v in (resp_headers or {}).items():
                    self.send_header(k, str(v))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format, *args):
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}/v1/sussurro/polish"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)


class VitrineTests(unittest.TestCase):
    def test_all_projects_present_https_and_carry_ref_sussurro(self):
        names = {p.name for p in vitrine.VITRINE_PROJECTS}
        expected = {
            "Foco",
            "RamDog",
            "Ponte",
            "lucas-ol.com",
            "benchmark.symbiose.si",
            "arrow.symbiose.si",
        }
        self.assertEqual(names, expected)
        for project in vitrine.VITRINE_PROJECTS:
            parsed = urlsplit(project.url)
            self.assertEqual(parsed.scheme, "https", project.name)
            self.assertTrue(parsed.netloc, project.name)
            query = parse_qs(parsed.query)
            self.assertEqual(query.get("ref"), ["sussurro"], project.url)

    def test_support_url_defaults_and_strict_https(self):
        self.assertEqual(vitrine.support_url({}), "https://ia.symbiose.si/support?ref=sussurro")
        self.assertIsNone(vitrine.support_url({"SUSSURRO_SUPPORT_URL": ""}))
        self.assertIsNone(vitrine.support_url({"SUSSURRO_SUPPORT_URL": "off"}))
        self.assertIsNone(vitrine.support_url({"SUSSURRO_SUPPORT_URL": "   "}))
        self.assertIsNone(vitrine.support_url({"SUSSURRO_SUPPORT_URL": "http://buymeacoffee.com/lucas"}))
        self.assertIsNone(vitrine.support_url({"SUSSURRO_SUPPORT_URL": "javascript:alert(1)"}))
        self.assertIsNone(vitrine.support_url({"SUSSURRO_SUPPORT_URL": "https://buymeacoffee.com/lucas ol"}))

        resolved = vitrine.support_url({"SUSSURRO_SUPPORT_URL": "https://buymeacoffee.com/lucasol"})
        self.assertEqual(resolved, "https://buymeacoffee.com/lucasol?ref=sussurro")

        # Preserva query existente e normaliza ref=sussurro
        with_qs = vitrine.support_url({"SUSSURRO_SUPPORT_URL": "https://buymeacoffee.com/lucasol?utm=1"})
        self.assertEqual(with_qs, "https://buymeacoffee.com/lucasol?utm=1&ref=sussurro")

    def test_open_url_validates_https_before_opening_browser(self):
        with patch("sussurro_vitrine.webbrowser.open", return_value=True) as mock_open:
            self.assertFalse(vitrine.open_url("http://example.com"))
            self.assertFalse(vitrine.open_url("file:///etc/passwd"))
            mock_open.assert_not_called()

            self.assertTrue(vitrine.open_url("https://lucas-ol.com/?ref=sussurro"))
            mock_open.assert_called_once_with("https://lucas-ol.com/?ref=sussurro", new=2)


class PolishGatewayTests(unittest.TestCase):
    def test_gateway_200_contract_headers_and_body(self):
        def handler(req):
            return (
                200,
                {"X-Quota-Remaining": "47"},
                {
                    "polished_text": "Texto ditado limpo e pontuado.",
                    "changes_summary": "Pontuação e remoção de hesitações.",
                },
            )

        with _MockGatewayServer(handler) as srv:
            res = polish.polish_text(
                "texto ditado bruto com pausas e repeticoes",
                lang="pt",
                tone="concise",
                endpoint=srv.url,
                app_version="0.12.0",
            )
        self.assertEqual(res.source, "gateway")
        self.assertEqual(res.polished_text, "Texto ditado limpo e pontuado.")
        self.assertEqual(res.changes_summary, "Pontuação e remoção de hesitações.")
        self.assertEqual(res.quota_remaining, 47)
        self.assertIsNone(res.error)

        self.assertEqual(len(srv.requests), 1)
        sent = srv.requests[0]
        self.assertEqual(sent["path"], "/v1/sussurro/polish")
        self.assertIn("application/json", sent["headers"]["content-type"])
        self.assertEqual(sent["headers"]["x-app-version"], "0.12.0")
        self.assertEqual(sent["headers"]["x-app-lang"], "pt")
        self.assertEqual(
            sent["body"],
            {
                "lang": "pt",
                "tone": "concise",
                "text": "texto ditado bruto com pausas e repeticoes",
            },
        )

    def test_env_endpoint_override_used_when_endpoint_is_none(self):
        def handler(_req):
            return 200, {}, {"polished_text": "Ok.", "changes_summary": "Ajuste leve."}

        with _MockGatewayServer(handler) as srv:
            res = polish.polish_text("ok", env={"SUSSURRO_AI_URL": srv.url})
        self.assertEqual(res.source, "gateway")
        self.assertEqual(res.polished_text, "Ok.")
        self.assertEqual(len(srv.requests), 1)

    def test_http_429_triggers_deterministic_local_fallback_preserving_text(self):
        def handler(_req):
            return 429, {"X-Quota-Remaining": "0"}, {"error": "daily_quota_exceeded"}

        original = "  oi pessoal ,  esse   texto   precisa ficar intacto ! "
        with _MockGatewayServer(handler) as srv:
            res = polish.polish_text(original, lang="pt", tone="formal", endpoint=srv.url)
        self.assertEqual(res.source, "fallback")
        self.assertEqual(res.quota_remaining, 0)
        self.assertEqual(res.error, "quota_exceeded")
        self.assertIn("cota", res.changes_summary.lower())
        self.assertEqual(res.polished_text, "Oi pessoal, esse texto precisa ficar intacto!")

    def test_network_error_triggers_local_fallback_without_losing_text(self):
        original = "primeira frase   importante .\n\nsegunda   frase preservada ."
        # Porta 1 em loopback falha de imediato (ConnectionRefusedError) sem sair pra internet
        res = polish.polish_text(
            original,
            lang="pt",
            tone="clean",
            endpoint="http://127.0.0.1:1/v1/sussurro/polish",
            timeout=1.0,
        )
        self.assertEqual(res.source, "fallback")
        self.assertIsNone(res.quota_remaining)
        self.assertIsNotNone(res.error)
        self.assertTrue(res.error.startswith("network_error:"))
        self.assertEqual(res.polished_text, "Primeira frase importante.\n\nsegunda frase preservada.")

    def test_empty_polished_text_from_gateway_falls_back_preserving_original(self):
        def handler(_req):
            return 200, {}, {"polished_text": "   ", "changes_summary": ""}

        with _MockGatewayServer(handler) as srv:
            res = polish.polish_text("meu ditado original", endpoint=srv.url)
        self.assertEqual(res.source, "fallback")
        self.assertEqual(res.error, "empty_polished_text")
        self.assertEqual(res.polished_text, "Meu ditado original")

    def test_invalid_tone_and_lang_are_sanitized(self):
        self.assertEqual(polish.sanitize_tone("FORMAL "), "formal")
        self.assertEqual(polish.sanitize_tone("casual"), "casual")
        self.assertEqual(polish.sanitize_tone("concise"), "concise")
        self.assertEqual(polish.sanitize_tone("clean"), "clean")
        self.assertEqual(polish.sanitize_tone("aggressive"), "clean")
        self.assertEqual(polish.sanitize_tone(""), "clean")
        self.assertEqual(polish.sanitize_tone(None), "clean")

        self.assertEqual(polish.sanitize_lang("en"), "en")
        self.assertEqual(polish.sanitize_lang("pt_BR"), "pt-br")
        self.assertEqual(polish.sanitize_lang("auto"), "pt")
        self.assertEqual(polish.sanitize_lang("???"), "pt")

        def handler(req):
            return 200, {}, {"polished_text": "Limpo.", "changes_summary": "OK"}

        with _MockGatewayServer(handler) as srv:
            res = polish.polish_text("limpo", lang="auto", tone="invalido", endpoint=srv.url)
        self.assertEqual(res.source, "gateway")
        self.assertEqual(srv.requests[0]["body"]["tone"], "clean")
        self.assertEqual(srv.requests[0]["body"]["lang"], "pt")
        self.assertEqual(srv.requests[0]["headers"]["x-app-lang"], "pt")

    def test_oversized_or_empty_text_skips_network_and_preserves_text(self):
        with patch("sussurro_polish.urlrequest.urlopen") as mock_open:
            empty_res = polish.polish_text("   ")
            self.assertEqual(empty_res.source, "fallback")
            self.assertEqual(empty_res.polished_text, "   ")
            self.assertIsNone(empty_res.error)

            big = "palavra " * 1200  # > 8000 chars
            big_res = polish.polish_text(big)
            self.assertEqual(big_res.source, "fallback")
            self.assertEqual(big_res.error, "text_too_long")
            self.assertEqual(big_res.polished_text.lower().count("palavra"), 1200)
            mock_open.assert_not_called()


class AppIntegrationTests(unittest.TestCase):
    def test_ai_polish_defaults_off_and_load_settings_sanitizes_tone(self):
        self.assertFalse(app.DEFAULT_SETTINGS["ai_polish_enabled"])
        self.assertEqual(app.DEFAULT_SETTINGS["ai_polish_tone"], "clean")
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "settings.json"
            cfg.write_text(json.dumps({"ai_polish_tone": "inventado", "ai_polish_enabled": False}), encoding="utf-8")
            with patch.object(app, "SETTINGS_PATH", cfg):
                loaded = app.load_settings()
        self.assertFalse(loaded["ai_polish_enabled"])
        self.assertEqual(loaded["ai_polish_tone"], "clean")

    def test_polish_icon_renders_cleanly(self):
        img = icons.icon_image("polish", "#1a1a1a", 18)
        self.assertEqual(img.size, (18, 18))

    def test_history_list_supports_polish_zone(self):
        entry = {"wav": "saved.wav", "text": "texto pronto"}
        hit = {
            "i": 0, "y0": 0, "y1": 40,
            "play": (268, 0, 298, 40),
            "polish": (300, 0, 330, 40),
            "copy": (332, 0, 362, 40),
            "retry": (-1, -1, -1, -1),
            "text": (60, 0, 264, 40),
        }
        ui = SimpleNamespace(
            _entries=[entry], _hits=[hit],
            on_retry=Mock(), on_play=Mock(), on_copy=Mock(), on_polish=Mock(),
            canvas=Mock(canvasx=lambda x: x, canvasy=lambda y: y),
        )
        ui._hit = lambda x, y: app.HistoryList._hit(ui, x, y)
        self.assertEqual(ui._hit(315, 20)[1], "polish")
        app.HistoryList._on_click(ui, SimpleNamespace(x=315, y=20))
        ui.on_polish.assert_called_once_with(entry)

    def test_app_polish_entry_runs_off_ui_thread_and_updates_entry(self):
        done = threading.Event()
        entry = {"ts": "2026-12-04T15:00:00", "wav": "20261204_150000.wav", "text": "texto bruto"}
        fake_result = polish.PolishResult(
            polished_text="Texto polido.",
            changes_summary="Pontuação ajustada.",
            source="gateway",
            quota_remaining=99,
            error=None,
        )
        ui = SimpleNamespace(
            entries=[entry],
            settings={"ai_polish_tone": "clean", "language": "pt"},
            status=Mock(),
            polish_latest_btn=Mock(),
            transcriber=SimpleNamespace(_replace_history_entry=Mock()),
            _render_history=Mock(),
        )

        def run_ui(fn, *args):
            fn(*args)
            done.set()

        ui._ui = run_ui
        ui._finish_polish_entry = lambda *a: app.App._finish_polish_entry(ui, *a)

        with patch.object(app, "polish_text", return_value=fake_result) as mock_polish:
            app.App._polish_entry(ui, entry)
            self.assertTrue(done.wait(2.0))

        mock_polish.assert_called_once_with("texto bruto", lang="pt", tone="clean")
        self.assertEqual(ui.entries[0]["text"], "Texto polido.")
        self.assertEqual(ui.entries[0]["raw_text"], "texto bruto")
        self.assertEqual(ui.entries[0]["polished_source"], "gateway")
        ui.transcriber._replace_history_entry.assert_called_once()
        self.assertIn("99 restantes hoje", ui.status.configure.call_args.kwargs["text"])


if __name__ == "__main__":
    unittest.main()
