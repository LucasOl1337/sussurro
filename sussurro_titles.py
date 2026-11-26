"""Titulo automatico da reuniao: um modelo de texto le o comeco da transcricao e devolve
um nome curto ("Entrevista com Milagros, Taller"), no lugar do "Reunião 15:02".

Vai pelo 9Router da Hostinger (`NINEROUTER_HOSTINGER_BASE_URL`/`_API_KEY`, ja no
ambiente da sessao pelo environment.d), modelo `cx/gpt-5.6-luna`. Sem router, sem chave
ou com erro, o titulo fica como esta: e um extra, nunca trava a reuniao.
Titulo que a pessoa escreveu (nao bate com o padrao "Reunião HH:MM") nunca e trocado.
"""
import json
import os
import re
import urllib.error
import urllib.request

MODEL = os.environ.get("SUSSURRO_TITLE_MODEL", "cx/gpt-5.6-luna")
MAX_CHARS = 6000   # comeco da conversa basta pra saber do que se trata
TITLE_MAX = 60
DEFAULT_TITLE = re.compile(r"^(Reunião|Reuniao|Meeting) \d{1,2}[:h]\d{2}$", re.IGNORECASE)

PROMPT = ("Você recebe o começo da transcrição de uma reunião. Responda só com um título curto "
          "(3 a 7 palavras, sem aspas, sem ponto final, sem data nem hora) que diga do que se trata "
          "e com quem, no idioma da conversa. Ex.: Entrevista com Milagros na Taller; "
          "Alinhamento do deploy do NexSales.")


def is_default_title(title):
    return bool(DEFAULT_TITLE.match((title or "").strip()))


def excerpt(lines, names=None, limit=MAX_CHARS):
    names = names or {}
    out, size = [], 0
    for line in lines:
        text = f"{names.get(line['speaker'], line['speaker'])}: {line['text']}"
        if size + len(text) > limit:
            break
        out.append(text)
        size += len(text) + 1
    return "\n".join(out)


def clean(text):
    title = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    title = re.sub(r"^(t[ií]tulo|title)\s*:\s*", "", title, flags=re.IGNORECASE)
    title = title.strip(" \"'“”‘’`*#.").strip()
    title = re.sub(r"\s+", " ", title)
    if len(title) > TITLE_MAX:
        title = title[:TITLE_MAX].rsplit(" ", 1)[0]
    return title


def _endpoint(env):
    base = env.get("NINEROUTER_HOSTINGER_BASE_URL")
    key = env.get("NINEROUTER_HOSTINGER_API_KEY")
    if not base or not key:
        return None, None
    return base.rstrip("/") + "/chat/completions", key


def suggest(lines, names=None, *, env=None, opener=urllib.request.urlopen, timeout=40):
    """Titulo sugerido, ou None (sem fala, sem router, erro de rede ou resposta vazia)."""
    text = excerpt(lines, names)
    if len(text) < 40:
        return None
    url, key = _endpoint(os.environ if env is None else env)
    if not url:
        return None
    body = json.dumps({"model": MODEL, "max_tokens": 40, "temperature": 0.2,
                       "messages": [{"role": "system", "content": PROMPT},
                                    {"role": "user", "content": text}]}).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Authorization": f"Bearer {key}",
                                              "Content-Type": "application/json"})
    try:
        with opener(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        title = clean(data["choices"][0]["message"]["content"])
    except (OSError, urllib.error.URLError, ValueError, KeyError, IndexError, TypeError):
        return None
    return title or None
