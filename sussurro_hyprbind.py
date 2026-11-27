"""Atalhos do Sussurro no Hyprland (Omarchy): ler, validar e reescrever o bind.

No Wayland o app nao ouve o mouse global; quem dispara o ditado e um bind do Hyprland
em ~/.config/hypr/bindings.lua que roda `sussurro toggle` (ou `start`/`stop` no modo
segurar). Este modulo e o que deixa o botao "Alterar" da tela de Configuracoes trocar
esse bind sem o usuario abrir o arquivo:

- `read_binds` acha o atalho de mouse e o de teclado atuais no arquivo;
- `mouse_key_from_x` e `keys_from_tk` traduzem o que o Tk capturou para o nome do Hyprland;
- `apply` reescreve so o bloco do Sussurro, recarrega o Hyprland e volta o arquivo
  antigo se a recarga trouxer erro novo.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, replace
from pathlib import Path

BINDINGS = Path.home() / ".config" / "hypr" / "bindings.lua"
BLOCK_START = "-- >>> Sussurro: atalhos do ditado (o app reescreve este bloco em Configuracoes)"
BLOCK_END = "-- <<< Sussurro"
DESC_TOGGLE = "Sussurro toggle"
DESC_START = "Sussurro gravar"
DESC_STOP = "Sussurro parar"
_DESCS = (DESC_TOGGLE, DESC_START, DESC_STOP)

# Botao do X (XWayland) -> codigo evdev que o Hyprland usa em "mouse:N".
# 2 = meio (BTN_MIDDLE 274); 8 = BTN_SIDE 275, 9 = BTN_EXTRA 276, 10.. seguem a ordem.
_X_MIDDLE = 2
_X_FIRST_SIDE = 8
MOUSE_LABELS = {
    "mouse:274": "botão do meio",
    "mouse:275": "lateral 1 (trás)",
    "mouse:276": "lateral 2 (frente)",
}
# Mesmo botao no modelo antigo de settings.json (Windows/X11 com pynput).
SETTINGS_TO_MOUSE = {"middle": "mouse:274", "x1": "mouse:275", "x2": "mouse:276"}
MOUSE_TO_SETTINGS = {v: k for k, v in SETTINGS_TO_MOUSE.items()}

# Estado do evento X: bit -> nome do modificador no Hyprland, na ordem em que aparece.
_MODS = ((0x40, "SUPER"), (0x4, "CTRL"), (0x8, "ALT"), (0x1, "SHIFT"))
_MODMASK = {"SHIFT": 1, "CTRL": 4, "CONTROL": 4, "ALT": 8, "SUPER": 64, "WIN": 64}
_MODIFIER_KEYSYMS = {
    "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Meta_L", "Meta_R",
    "Super_L", "Super_R", "Hyper_L", "Hyper_R", "ISO_Level3_Shift", "Caps_Lock", "Num_Lock",
}
# Tecla sozinha que pode virar atalho sem tirar nada da digitacao.
_SOLO_OK = re.compile(r"^(F([1-9]|1[0-9]|2[0-4])|Pause|Scroll_Lock|Insert|Menu|XF86\w+)$")

_BIND_RE = re.compile(
    r'^\s*o\.(?:bind|bind_hold)\(\s*"(?P<key>[^"]+)"\s*,\s*"(?P<desc>[^"]+)"\s*,\s*"(?P<cmd>[^"]+)"')


class BindError(RuntimeError):
    """Mensagem pronta para a barra de status."""


@dataclass(frozen=True)
class Binds:
    mouse: str | None      # "mouse:276"
    keys: str | None       # "SUPER + ALT + X"
    hold: bool             # segurar (start no aperto, stop na soltura) em vez de toggle
    command: str           # caminho do cliente `sussurro`


def default_command() -> str:
    found = shutil.which("sussurro")
    return found or str(Path.home() / ".local" / "bin" / "sussurro")


def mouse_label(key: str | None) -> str:
    if not key:
        return "nenhum"
    return MOUSE_LABELS.get(key, f"botão {key.split(':', 1)[-1]}")


def keys_label(keys: str | None) -> str:
    if not keys:
        return "nenhum"
    return " + ".join(p.strip().capitalize() if len(p.strip()) > 1 else p.strip()
                      for p in keys.split("+"))


def _is_mouse(key: str) -> bool:
    return key.strip().lower().startswith("mouse:")


def read_binds(path: Path = BINDINGS) -> Binds | None:
    """Atalhos do Sussurro no arquivo; None se nao houver nenhum."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    mouse = keys = command = None
    hold = False
    for line in text.splitlines():
        m = _BIND_RE.match(line)
        if not m or m["desc"] not in _DESCS:
            continue
        if m["desc"] == DESC_STOP:
            continue
        hold = hold or m["desc"] == DESC_START
        key = m["key"].strip()
        command = command or m["cmd"].rsplit(" ", 1)[0]
        if _is_mouse(key):
            mouse = mouse or key
        else:
            keys = keys or key
    if mouse is None and keys is None:
        return None
    return Binds(mouse, keys, hold, command or default_command())


def mouse_key_from_x(num: int) -> str | None:
    """Botao do evento Tk/X -> "mouse:N". Esquerdo, direito e roda nao servem de atalho."""
    if num == _X_MIDDLE:
        return "mouse:274"
    if num >= _X_FIRST_SIDE:
        return f"mouse:{275 + num - _X_FIRST_SIDE}"
    return None


def keys_from_tk(keysym: str, state: int) -> tuple[str | None, str | None]:
    """(combinacao no formato do Hyprland, motivo da recusa).

    Tecla de modificador sozinha devolve (None, None): ainda esperando a tecla final.
    """
    if keysym in _MODIFIER_KEYSYMS:
        return None, None
    mods = [name for bit, name in _MODS if state & bit]
    if not mods and keysym == "Escape":
        return None, "cancelado"
    if not mods and not _SOLO_OK.match(keysym):
        return None, "Use pelo menos Super, Ctrl ou Alt junto (ou uma tecla F)."
    if mods == ["SHIFT"] and not _SOLO_OK.match(keysym):
        return None, "Só Shift muda a letra: use Super, Ctrl ou Alt junto."
    key = keysym.upper() if len(keysym) == 1 else keysym
    return " + ".join(mods + [key]), None


def _modmask(keys: str) -> tuple[int, str]:
    parts = [p.strip() for p in keys.split("+") if p.strip()]
    mask = 0
    for p in parts[:-1]:
        mask |= _MODMASK.get(p.upper(), 0)
    return mask, parts[-1].lower() if parts else ""


def conflict(keys: str, binds_json: list | None = None) -> str | None:
    """Descricao do bind que ja usa essa combinacao (fora os do Sussurro)."""
    if binds_json is None:
        binds_json = _hyprctl_json("binds") or []
    mask, key = _modmask(keys)
    for b in binds_json:
        if b.get("release") or b.get("description") in _DESCS:
            continue
        if b.get("submap"):
            continue
        if (b.get("key") or "").lower() == key and int(b.get("modmask") or 0) == mask:
            return b.get("description") or b.get("arg") or "outro atalho"
    return None


def render_block(binds: Binds) -> str:
    cmd = binds.command
    lines = [BLOCK_START]
    for key in (binds.mouse, binds.keys):
        if not key:
            continue
        if binds.hold:
            extra = ", { ignore_mods = true }" if not _is_mouse(key) else ""
            lines.append(f'o.bind_hold("{key}", "{DESC_START}", "{cmd} start", '
                         f'"{DESC_STOP}", "{cmd} stop"{extra})')
        else:
            lines.append(f'o.bind("{key}", "{DESC_TOGGLE}", "{cmd} toggle")')
    lines.append(BLOCK_END)
    return "\n".join(lines)


def rewrite(text: str, binds: Binds) -> str:
    """Troca o bloco do Sussurro (ou as linhas soltas de antes do bloco) pelo novo."""
    block = render_block(binds)
    lines = text.splitlines()
    if BLOCK_START in lines and BLOCK_END in lines:
        a, b = lines.index(BLOCK_START), lines.index(BLOCK_END)
        out = lines[:a] + block.splitlines() + lines[b + 1:]
    else:
        out, inserted = [], False
        for line in lines:
            m = _BIND_RE.match(line)
            if m and m["desc"] in _DESCS:
                # comentario antigo colado em cima ("-- Sussurro: ...", "-- mouse:276 = ...")
                while out and re.match(r"^\s*--\s*(Sussurro\b|mouse:\d+)", out[-1]):
                    out.pop()
                if not inserted:
                    out.extend(block.splitlines())
                    inserted = True
                continue
            out.append(line)
        if not inserted:
            if out and out[-1].strip():
                out.append("")
            out.extend(block.splitlines())
    return "\n".join(out) + "\n"


def _hyprctl_json(cmd: str):
    try:
        r = subprocess.run(["hyprctl", "-j", cmd], capture_output=True, text=True, timeout=3)
        return json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _config_errors() -> set[str]:
    errs = _hyprctl_json("configerrors") or []
    return {e for e in errs if isinstance(e, str) and e.strip()}


def _lua_ok(text: str) -> str | None:
    luac = shutil.which("luac")
    if not luac:
        return None
    r = subprocess.run([luac, "-p", "-"], input=text, capture_output=True, text=True, timeout=5)
    return None if r.returncode == 0 else (r.stderr.strip() or "erro de sintaxe")


def _reload():
    subprocess.run(["hyprctl", "reload"], capture_output=True, timeout=5)
    time.sleep(0.4)


def apply(binds: Binds, path: Path = BINDINGS) -> None:
    """Grava o bloco, recarrega o Hyprland e desfaz se a recarga trouxer erro novo."""
    if not binds.mouse and not binds.keys:
        raise BindError("Deixe pelo menos um atalho (mouse ou teclado).")
    try:
        old = path.read_text(encoding="utf-8")
    except OSError as e:
        raise BindError(f"Não consegui ler {path}: {e}") from e
    new = rewrite(old, binds)
    if new == old:
        return
    bad = _lua_ok(new)
    if bad:
        raise BindError(f"O bind novo não passou no Lua: {bad}")
    before = _config_errors()
    backup = path.with_name(path.name + ".bak.sussurro")
    backup.write_text(old, encoding="utf-8")
    tmp = path.with_name(path.name + ".tmp.sussurro")
    tmp.write_text(new, encoding="utf-8")
    os.replace(tmp, path)
    _reload()
    novos = _config_errors() - before
    if novos:
        os.replace(backup, path)
        _reload()
        raise BindError("O Hyprland recusou o atalho e o anterior voltou: " + next(iter(novos)))


def with_mouse(binds: Binds | None, key: str | None) -> Binds:
    base = binds or Binds(None, None, False, default_command())
    return replace(base, mouse=key)


def with_keys(binds: Binds | None, keys: str | None) -> Binds:
    base = binds or Binds(None, None, False, default_command())
    return replace(base, keys=keys)


def with_hold(binds: Binds | None, hold: bool) -> Binds:
    base = binds or Binds(None, None, False, default_command())
    return replace(base, hold=hold)
