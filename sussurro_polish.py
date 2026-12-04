"""Polimento opcional de texto ditado via Gateway Oficial de IA do Sussurro.

Zero chave de API no app e zero chamadas automaticas sem acao/opt-in explicito
do usuario. Usa apenas stdlib (urllib.request) com timeout curto e fallback
deterministico local em HTTP 429 ou offline para nunca travar ou perder o ditado.
"""
from __future__ import annotations

from dataclasses import dataclass
import http.client
import json
import os
import re
from typing import Mapping
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import urlsplit

from sussurro_vitrine import APP_VERSION

DEFAULT_POLISH_URL = "https://ia.symbiose.si/v1/sussurro/polish"
ENDPOINT_ENV_VAR = "SUSSURRO_AI_URL"
DEFAULT_TIMEOUT_S = 12.0
MAX_TEXT_CHARS = 8000

VALID_TONES: tuple[str, ...] = ("clean", "concise", "formal", "casual")
DEFAULT_TONE = "clean"

TONE_LABELS: dict[str, str] = {
    "clean": "Limpo (padrão)",
    "concise": "Conciso",
    "formal": "Formal",
    "casual": "Casual",
}
TONE_VALUES: dict[str, str] = {label: key for key, label in TONE_LABELS.items()}

_MULTI_SPACE_RE = re.compile(r"[ \t\f\v]+")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"[ \t]+([,.;:!?…])")
_EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")
_LANG_RE = re.compile(r"^[a-z]{2}(?:-[a-z]{2})?$")


@dataclass(frozen=True)
class PolishResult:
    polished_text: str
    changes_summary: str
    source: str  # "gateway" | "fallback"
    quota_remaining: int | None = None
    error: str | None = None


def sanitize_tone(tone: str | None) -> str:
    """Garante tom valido em clean|concise|formal|casual (padrao: clean)."""
    if not isinstance(tone, str):
        return DEFAULT_TONE
    cleaned = tone.strip().lower()
    if cleaned in VALID_TONES:
        return cleaned
    return DEFAULT_TONE


def sanitize_lang(lang: str | None) -> str:
    """Normaliza idioma para cabecalho X-App-Lang e payload JSON (padrao: pt)."""
    if not isinstance(lang, str):
        return "pt"
    cleaned = lang.strip().lower().replace("_", "-")
    if not cleaned or cleaned == "auto":
        return "pt"
    if _LANG_RE.match(cleaned):
        return cleaned
    short = cleaned.split("-", 1)[0]
    if len(short) == 2 and short.isalpha():
        return short
    return "pt"


def resolve_endpoint(endpoint: str | None = None, env: Mapping[str, str] | None = None) -> str:
    """Resolve URL do gateway: parametro explicito > SUSSURRO_AI_URL > oficial."""
    candidates = []
    if isinstance(endpoint, str) and endpoint.strip():
        candidates.append(endpoint.strip())
    source = os.environ if env is None else env
    env_url = (source.get(ENDPOINT_ENV_VAR) or "").strip()
    if env_url:
        candidates.append(env_url)
    for raw in candidates:
        parsed = urlsplit(raw)
        if parsed.scheme.lower() in ("https", "http") and parsed.netloc and not any(ch.isspace() for ch in raw):
            return raw
    return DEFAULT_POLISH_URL


def local_fallback_polish(text: str, *, tone: str = DEFAULT_TONE) -> str:
    """Limpeza deterministica local e segura: jamais descarta conteudo do ditado."""
    _ = sanitize_tone(tone)
    if not isinstance(text, str) or not text:
        return ""
    if not text.strip():
        return text
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = _EXCESS_NEWLINES_RE.sub("\n\n", normalized)
    cleaned_lines: list[str] = []
    for raw_line in normalized.split("\n"):
        line = _MULTI_SPACE_RE.sub(" ", raw_line).strip()
        line = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", line)
        cleaned_lines.append(line)
    result = "\n".join(cleaned_lines).strip()
    if not result:
        return text.strip() or text
    # Capitaliza a primeira letra se o texto comecar em minuscula.
    for idx, ch in enumerate(result):
        if ch.isalpha():
            if ch.islower():
                result = result[:idx] + ch.upper() + result[idx + 1:]
            break
    return result


def _parse_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(str(value).strip())
        return parsed if parsed >= 0 else None
    except (ValueError, TypeError):
        return None


def _extract_quota_remaining(body: dict | None, headers) -> int | None:
    if isinstance(body, dict):
        for key in ("quota_remaining", "remaining", "daily_remaining"):
            val = _parse_int(body.get(key))
            if val is not None:
                return val
    if headers is not None:
        for header_name in ("X-Quota-Remaining", "X-RateLimit-Remaining", "RateLimit-Remaining"):
            val = _parse_int(headers.get(header_name))
            if val is not None:
                return val
    return None


def polish_text(
    text: str,
    lang: str = "pt",
    tone: str = DEFAULT_TONE,
    endpoint: str | None = None,
    *,
    timeout: float = DEFAULT_TIMEOUT_S,
    app_version: str = APP_VERSION,
    env: Mapping[str, str] | None = None,
) -> PolishResult:
    """Chama o Gateway Oficial de IA para polir o texto ditado.

    Em HTTP 429, erro de rede, timeout ou resposta invalida, devolve fallback
    deterministico local preservando integralmente o ditado.
    """
    safe_tone = sanitize_tone(tone)
    safe_lang = sanitize_lang(lang)

    if not isinstance(text, str) or not text.strip():
        return PolishResult(
            polished_text=text if isinstance(text, str) else "",
            changes_summary="Nada para polir.",
            source="fallback",
            quota_remaining=None,
            error=None,
        )

    if len(text) > MAX_TEXT_CHARS:
        return PolishResult(
            polished_text=local_fallback_polish(text, tone=safe_tone),
            changes_summary=f"Limpeza local (texto acima do limite de {MAX_TEXT_CHARS} caracteres).",
            source="fallback",
            quota_remaining=None,
            error="text_too_long",
        )

    url = resolve_endpoint(endpoint=endpoint, env=env)
    payload = json.dumps(
        {"lang": safe_lang, "tone": safe_tone, "text": text},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urlrequest.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": f"Sussurro/{app_version}",
            "X-App-Version": str(app_version),
            "X-App-Lang": safe_lang,
        },
    )

    try:
        with urlrequest.urlopen(req, timeout=float(timeout)) as resp:
            status = getattr(resp, "status", 200)
            raw_body = resp.read().decode("utf-8", errors="replace")
            headers = resp.headers
    except urlerror.HTTPError as exc:
        err_body = None
        exc_headers = getattr(exc, "headers", None)
        exc_code = exc.code
        try:
            raw_err = exc.read().decode("utf-8", errors="replace")
            err_body = json.loads(raw_err) if raw_err.strip() else None
        except Exception:
            err_body = None
        finally:
            try:
                exc.close()
            except Exception:
                pass
        quota = _extract_quota_remaining(err_body, exc_headers)
        if exc_code == 429:
            return PolishResult(
                polished_text=local_fallback_polish(text, tone=safe_tone),
                changes_summary="Limpeza local (cota diária da IA grátis atingida).",
                source="fallback",
                quota_remaining=0 if quota is None else quota,
                error="quota_exceeded",
            )
        return PolishResult(
            polished_text=local_fallback_polish(text, tone=safe_tone),
            changes_summary=f"Limpeza local (serviço indisponível: HTTP {exc_code}).",
            source="fallback",
            quota_remaining=quota,
            error=f"http_{exc_code}",
        )
    except (urlerror.URLError, http.client.HTTPException, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return PolishResult(
            polished_text=local_fallback_polish(text, tone=safe_tone),
            changes_summary="Limpeza local (offline ou sem resposta da IA).",
            source="fallback",
            quota_remaining=None,
            error=f"network_error: {reason}",
        )

    if status != 200:
        return PolishResult(
            polished_text=local_fallback_polish(text, tone=safe_tone),
            changes_summary=f"Limpeza local (resposta inesperada HTTP {status}).",
            source="fallback",
            quota_remaining=_extract_quota_remaining(None, headers),
            error=f"http_{status}",
        )

    try:
        data = json.loads(raw_body)
    except json.JSONDecodeError:
        return PolishResult(
            polished_text=local_fallback_polish(text, tone=safe_tone),
            changes_summary="Limpeza local (resposta JSON inválida da IA).",
            source="fallback",
            quota_remaining=_extract_quota_remaining(None, headers),
            error="invalid_json",
        )

    if not isinstance(data, dict):
        return PolishResult(
            polished_text=local_fallback_polish(text, tone=safe_tone),
            changes_summary="Limpeza local (formato inesperado da IA).",
            source="fallback",
            quota_remaining=_extract_quota_remaining(None, headers),
            error="invalid_payload",
        )

    polished = data.get("polished_text")
    if not isinstance(polished, str) or not polished.strip():
        return PolishResult(
            polished_text=local_fallback_polish(text, tone=safe_tone),
            changes_summary="Limpeza local (IA retornou texto vazio; original preservado).",
            source="fallback",
            quota_remaining=_extract_quota_remaining(data, headers),
            error="empty_polished_text",
        )

    summary = data.get("changes_summary")
    if not isinstance(summary, str) or not summary.strip():
        summary = "Texto polido pela IA grátis."

    return PolishResult(
        polished_text=polished.strip(),
        changes_summary=summary.strip(),
        source="gateway",
        quota_remaining=_extract_quota_remaining(data, headers),
        error=None,
    )
