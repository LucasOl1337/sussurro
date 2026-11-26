"""Remendos nos widgets do CustomTkinter que o Hyprland/XWayland quebra.

Lista suspensa gigante: o DropdownMenu do CTkComboBox e um `tk.Menu` criado uma vez e
reaproveitado. Quando o compositor estica a janela do menu por fora (no Omarchy ela
ja apareceu com 922x760, o tamanho exato do seletor "Importar audio" aberto antes), o
Tk guarda esse tamanho e toda abertura seguinte desenha um retangulo branco enorme
com "pt/en/auto" no canto, por cima da tela. Nem `wm geometry` nem refazer as
entradas devolvem o tamanho; so um menu novo nasce com o tamanho pedido. Entao cada
abertura cria a lista de novo (custa microssegundos: sao poucas entradas).
"""
import customtkinter as ctk
from customtkinter.windows.widgets.core_widget_classes import DropdownMenu

_APPLIED = False


def fresh_dropdown(box):
    """Troca a lista do combo por uma nova com as mesmas cores, fonte e valores."""
    old = box._dropdown_menu
    menu = DropdownMenu(master=box, values=box._values, command=box._dropdown_callback,
                        fg_color=old.cget("fg_color"), hover_color=old.cget("hover_color"),
                        text_color=old.cget("text_color"), font=old.cget("font"))
    box._dropdown_menu = menu
    try:
        old.destroy()
    except Exception:  # menu ja destruido junto com a janela: nada a soltar
        pass
    return menu


# Colar por cima da selecao. No X11 (XWayland incluso) o <<Paste>> padrao do Entry do Tk
# insere no cursor sem apagar o que esta selecionado: o campo que seleciona tudo ao
# focar (titulo da reuniao, nomes de quem falou) virava "Milagros ValdesReuniao 15:02"
# quando o nome chegava colado (o ditado do Sussurro cola com Ctrl+V). Windows e macOS
# ja trocam a selecao; aqui fica igual.
ENTRY_PASTE = """
    catch {
        catch {%W delete sel.first sel.last}
        %W insert insert [::tk::GetSelection %W CLIPBOARD]
        tk::EntrySeeInsert %W
    }
"""


def paste_replaces_selection(root):
    """Liga, para todo Entry do app, o colar que substitui o texto selecionado."""
    root.tk.call("bind", "Entry", "<<Paste>>", ENTRY_PASTE)


def apply():
    """Liga o remendo em todo CTkComboBox (uma vez por processo)."""
    global _APPLIED
    if _APPLIED:
        return
    original = ctk.CTkComboBox._open_dropdown_menu

    def _open_dropdown_menu(self):
        fresh_dropdown(self)
        original(self)

    ctk.CTkComboBox._open_dropdown_menu = _open_dropdown_menu
    _APPLIED = True


def ui_scale(settings=None, hypr=None, env=None):
    """Escala da interface no Linux/XWayland.

    Com `xwayland:force_zero_scaling` (padrao do Omarchy) o Hyprland entrega o app X11
    em pixels crus e o Tk acha que a tela e 96 dpi: num notebook em escala 1,5 tudo
    saia com 2/3 do tamanho (texto miudo, botoes pequenos, a "resolucao errada").
    Ordem: `SUSSURRO_SCALE` no ambiente, `ui_scale` nas configuracoes, a maior escala
    dos monitores do Hyprland quando o force_zero_scaling esta ligado, senao 1.
    """
    import os
    env = os.environ if env is None else env
    for raw in (env.get("SUSSURRO_SCALE"), (settings or {}).get("ui_scale")):
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if 0.5 <= value <= 4:
            return value
    if hypr is None or not getattr(hypr, "available", False):
        return 1.0
    option = hypr._query("getoption xwayland:force_zero_scaling")
    if not (isinstance(option, dict) and (option.get("int") or option.get("bool"))):
        return 1.0  # o proprio Hyprland ja amplia a janela X11
    monitors = hypr._query("monitors")
    scales = [float(m.get("scale") or 1) for m in monitors or [] if isinstance(m, dict)]
    focused = [float(m.get("scale") or 1) for m in monitors or []
               if isinstance(m, dict) and m.get("focused")]
    value = (focused or scales or [1.0])[0]
    return value if 0.5 <= value <= 4 else 1.0


def apply_ui_scale(value):
    """Aplica a escala nos widgets e janelas do CustomTkinter (antes de criar a raiz)."""
    if abs(value - 1.0) < 0.01:
        return
    ctk.set_widget_scaling(value)
    ctk.set_window_scaling(value)


def scale_tk_fonts(root, value):
    """Fontes em pontos dos widgets Tk puros (transcricao da reuniao, menus, dialogos)
    seguem a mesma escala; as do CTk ja vem em pixels escalados."""
    if abs(value - 1.0) >= 0.01:
        root.tk.call("tk", "scaling", float(root.tk.call("tk", "scaling")) * value)
