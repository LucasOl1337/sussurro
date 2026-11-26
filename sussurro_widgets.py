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
