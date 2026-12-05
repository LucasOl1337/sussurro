"""Kit Vitrine Cruzada do Sussurro (?ref=sussurro) e dialogo Sobre.

Sem chamadas de rede automaticas: abre links apenas quando o usuario clica
explicitamente, via webbrowser.open. O link de apoio (Buy me a coffee) fica
oculto por padrao ate SUSSURRO_SUPPORT_URL ser definido com uma URL https://.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Callable, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import webbrowser

APP_REF = "sussurro"
APP_VERSION = "0.12.0"
SUPPORT_ENV_VAR = "SUSSURRO_SUPPORT_URL"


@dataclass(frozen=True)
class VitrineProject:
    slug: str
    name: str
    tagline: str
    url: str


def is_safe_https_url(url: str | None) -> bool:
    """Aceita apenas URLs https:// validas e sem espacos ou quebras de linha."""
    if not isinstance(url, str):
        return False
    raw = url.strip()
    if not raw or any(ch.isspace() for ch in raw):
        return False
    parsed = urlsplit(raw)
    return parsed.scheme.lower() == "https" and bool(parsed.netloc)


def with_ref(url: str, ref: str = APP_REF) -> str:
    """Anexa ?ref=<ref> preservando caminho, parametros existentes e fragmento."""
    parsed = urlsplit(url.strip())
    params = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k != "ref"]
    params.append(("ref", ref))
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(params), parsed.fragment))


VITRINE_PROJECTS: tuple[VitrineProject, ...] = (
    VitrineProject(
        slug="foco",
        name="Foco",
        tagline="Player de música com DJ adaptativo e sprints de foco no terminal.",
        url=with_ref("https://lucasol1337.github.io/foco/"),
    ),
    VitrineProject(
        slug="ramdog",
        name="RamDog",
        tagline="Monitor leve de memória e processos para liberar RAM sem susto.",
        url=with_ref("https://lucasol1337.github.io/RamDog/"),
    ),
    VitrineProject(
        slug="ponte",
        name="Ponte",
        tagline="Terminal remoto e controle ágil da sua máquina pelo celular.",
        url=with_ref("https://lucasol1337.github.io/ponte/"),
    ),
    VitrineProject(
        slug="lucas-ol",
        name="lucas-ol.com",
        tagline="Portfólio, cases técnicos e projetos abertos de Lucas OL.",
        url=with_ref("https://lucas-ol.com/"),
    ),
    VitrineProject(
        slug="benchmark",
        name="benchmark.symbiose.si",
        tagline="Benchmarks visuais e modelos 3D interativos no navegador.",
        url=with_ref("https://benchmark.symbiose.si/"),
    ),
    VitrineProject(
        slug="arrow",
        name="arrow.symbiose.si",
        tagline="The Last Arrow — experiência 3D jogável direto no navegador.",
        url=with_ref("https://arrow.symbiose.si/"),
    ),
)


DEFAULT_SUPPORT_URL = "https://ia.symbiose.si/support"


def support_url(env: Mapping[str, str] | None = None, *, ref: str = APP_REF) -> str | None:
    """Retorna a URL de apoio com ?ref=sussurro (padrao ia.symbiose.si/support), ou None quando oculta/invalida."""
    source = os.environ if env is None else env
    if SUPPORT_ENV_VAR not in source:
        return with_ref(DEFAULT_SUPPORT_URL, ref=ref)
    raw = (source.get(SUPPORT_ENV_VAR) or "").strip()
    if not raw or raw.lower() in {"off", "none", "0"} or not is_safe_https_url(raw):
        return None
    return with_ref(raw, ref=ref)


def vitrine_items(env: Mapping[str, str] | None = None) -> tuple[tuple[VitrineProject, ...], str | None]:
    """Devolve (projetos_gratuitos, url_de_apoio_ou_None)."""
    return VITRINE_PROJECTS, support_url(env)


def open_url(url: str) -> bool:
    """Abre uma URL https:// no navegador padrao do sistema sem levantar excecao."""
    if not is_safe_https_url(url):
        return False
    try:
        return bool(webbrowser.open(url, new=2))
    except Exception:
        return False


def open_vitrine_dialog(
    parent,
    *,
    font_fn: Callable[..., tuple],
    colors: Mapping[str, str],
    version: str = APP_VERSION,
    env: Mapping[str, str] | None = None,
    opener: Callable[[str], bool] = open_url,
):
    """Abre um dialogo discreto 'Mais projetos gratuitos · Sobre' no tema do Hub."""
    import customtkinter as ctk
    import tkinter as tk

    existing = getattr(parent, "_vitrine_dialog", None)
    if existing is not None:
        try:
            if existing.winfo_exists():
                existing.deiconify()
                existing.lift()
                existing.focus_set()
                return existing
        except tk.TclError:
            pass

    dlg = ctk.CTkToplevel(parent)
    parent._vitrine_dialog = dlg
    dlg.title("Sussurro · Sobre e mais projetos gratuitos")
    dlg.configure(fg_color=colors["BG"])
    dlg.geometry("560x560")
    dlg.minsize(480, 440)
    try:
        dlg.transient(parent)
    except tk.TclError:
        pass

    wrap = ctk.CTkScrollableFrame(dlg, fg_color="transparent")
    wrap.pack(fill="both", expand=True, padx=24, pady=20)

    ctk.CTkLabel(
        wrap,
        text=f"Sussurro v{version}",
        text_color=colors["INK"],
        anchor="w",
        font=font_fn(22, "semibold"),
    ).pack(fill="x")
    ctk.CTkLabel(
        wrap,
        text=(
            "Ditado por voz 100% local e privado, sem telemetria nem rastreio. "
            "O polimento opcional com IA grátis (ia.symbiose.si) só roda quando "
            "você ativa ou aciona manualmente."
        ),
        text_color=colors["INK_2"],
        anchor="w",
        justify="left",
        wraplength=480,
        font=font_fn(14),
    ).pack(fill="x", pady=(6, 18))

    ctk.CTkLabel(
        wrap,
        text="Mais projetos gratuitos de Lucas OL",
        text_color=colors["INK"],
        anchor="w",
        font=font_fn(16, "semibold"),
    ).pack(fill="x", pady=(0, 8))

    card = ctk.CTkFrame(wrap, fg_color=colors["SURFACE"], corner_radius=14,
                        border_width=1, border_color=colors["BORDER_STRONG"])
    card.pack(fill="x")
    card.grid_columnconfigure(0, weight=1)

    projects, sup_url = vitrine_items(env)
    for idx, proj in enumerate(projects):
        r = idx * 2
        if idx:
            tk.Frame(card, bg=colors["BORDER"], height=1, bd=0, highlightthickness=0).grid(
                row=r - 1, column=0, columnspan=2, sticky="ew", padx=16
            )
        info = ctk.CTkFrame(card, fg_color="transparent")
        info.grid(row=r, column=0, sticky="ew", padx=(16, 10), pady=11)
        ctk.CTkLabel(
            info,
            text=proj.name,
            text_color=colors["INK"],
            anchor="w",
            font=font_fn(14, "semibold"),
        ).pack(fill="x")
        ctk.CTkLabel(
            info,
            text=proj.tagline,
            text_color=colors["INK_3"],
            anchor="w",
            justify="left",
            wraplength=340,
            font=font_fn(13),
        ).pack(fill="x", pady=(2, 0))
        ctk.CTkButton(
            card,
            text="Abrir ↗",
            width=82,
            height=32,
            corner_radius=8,
            fg_color=colors["SURFACE_3"],
            hover_color=colors["SURFACE_4"],
            text_color=colors["INK"],
            font=font_fn(13, "semibold"),
            command=lambda u=proj.url: opener(u),
        ).grid(row=r, column=1, sticky="e", padx=(0, 16), pady=11)

    if sup_url:
        sup_row = ctk.CTkFrame(wrap, fg_color=colors["SURFACE_2"], corner_radius=12,
                               border_width=1, border_color=colors["BORDER_STRONG"])
        sup_row.pack(fill="x", pady=(14, 0))
        ctk.CTkLabel(
            sup_row,
            text="Curtiu os projetos gratuitos?",
            text_color=colors["INK_2"],
            anchor="w",
            font=font_fn(14),
        ).pack(side="left", padx=14, pady=12)
        ctk.CTkButton(
            sup_row,
            text="☕ Apoiar o projeto",
            height=34,
            corner_radius=8,
            fg_color=colors["ACCENT"],
            hover_color=colors["ACCENT_HOVER"],
            text_color=colors["GRAPHITE"],
            font=font_fn(13, "semibold"),
            command=lambda u=sup_url: opener(u),
        ).pack(side="right", padx=14, pady=10)

    footer = ctk.CTkFrame(dlg, fg_color="transparent")
    footer.pack(fill="x", padx=24, pady=(0, 16))
    ctk.CTkButton(
        footer,
        text="Fechar",
        width=96,
        height=34,
        corner_radius=8,
        fg_color=colors["SURFACE_3"],
        hover_color=colors["SURFACE_4"],
        text_color=colors["INK"],
        font=font_fn(14, "semibold"),
        command=dlg.destroy,
    ).pack(side="right")

    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    return dlg
