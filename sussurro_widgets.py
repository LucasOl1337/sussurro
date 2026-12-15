"""Widgets e ajustes do CustomTkinter para o Sussurro."""
import sys
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk


class _DropdownList(tk.Listbox):
    """Lista dentro da janela: o XWayland pode deslocar ou esticar um tk.Menu."""

    NAME = "sussurro_dropdown"

    def __init__(self, window):
        super().__init__(window, name=self.NAME, borderwidth=0, highlightthickness=1,
                         activestyle="none", exportselection=False, takefocus=False)
        self.owner = None
        self.bind("<ButtonRelease-1>", self._choose_at_pointer)
        self.bind("<Return>", lambda _: self._choose(self.index(tk.ACTIVE)))
        self.bind("<Escape>", lambda _: self.close(restore_focus=True))
        self.bind("<FocusOut>", lambda _: self.after_idle(self._close_if_unfocused))
        for event in ("<ButtonPress-1>", "<Button-4>", "<Button-5>", "<MouseWheel>"):
            window.bind(event, self._close_outside, add=True)
        window.bind("<Configure>", self._window_changed, add=True)

    def open_for(self, box):
        window = self.master
        values = box.cget("values")
        font = tkfont.Font(root=window, font=box._apply_font_scaling(box.cget("dropdown_font")))
        text_color = box._apply_appearance_mode(box.cget("dropdown_text_color"))
        border_color = box._apply_appearance_mode(box.cget("border_color"))
        self.configure(font=font, fg=text_color, selectforeground=text_color,
                       highlightbackground=border_color, highlightcolor=border_color,
                       bg=box._apply_appearance_mode(box.cget("dropdown_fg_color")),
                       selectbackground=box._apply_appearance_mode(box.cget("dropdown_hover_color")))
        self._font = font
        self.delete(0, tk.END)
        self.insert(tk.END, *values)
        current = box.get()
        selected = values.index(current) if current in values else 0
        self.activate(selected)
        self.selection_set(selected)

        # Coordenadas relativas à janela, inclusive dentro de um frame rolável.
        x = box.winfo_rootx() - window.winfo_rootx()
        y = box.winfo_rooty() - window.winfo_rooty()
        gap = max(1, round(box._apply_widget_scaling(3)))
        bottom = y + box.winfo_height() + gap
        below = window.winfo_height() - bottom
        above = y - gap
        self.configure(height=len(values))
        height = self.winfo_reqheight()
        opens_below = below >= height or below >= above
        height = min(height, below if opens_below else above)
        width = min(window.winfo_width(),
                    max(box.winfo_width(), max(map(font.measure, values)) + 4 * gap))
        self.owner = box
        self.place(x=max(0, min(x, window.winfo_width() - width)),
                   y=bottom if opens_below else above - height, width=width, height=height)
        self.lift()
        self.see(selected)
        # O canvas da seta pode receber foco enquanto o clique ainda é processado.
        self.after_idle(lambda: self.focus_set() if self.owner is box else None)

    def close(self, restore_focus=False):
        owner, self.owner = self.owner, None
        self.place_forget()
        if owner is not None and restore_focus:
            owner.focus()
        return "break"

    def _close_outside(self, event):
        if self.owner is not None and event.widget is not self:
            if event.num != 1 or not str(event.widget).startswith(f"{self.owner}."):
                self.close()

    def _window_changed(self, event):
        if event.widget is self.master and self.owner is not None:
            self.close()

    def _close_if_unfocused(self):
        if self.owner is not None and self.focus_get() is not self:
            self.close()

    def _choose_at_pointer(self, event):
        index = self.nearest(event.y)
        bounds = self.bbox(index)
        if bounds and bounds[1] <= event.y < bounds[1] + bounds[3]:
            return self._choose(index)

    def _choose(self, index):
        if self.owner is not None:
            owner, value = self.owner, self.get(index)
            self.close(restore_focus=True)
            if owner.cget("state") != tk.DISABLED and value in owner.cget("values"):
                owner._dropdown_callback(value)
        return "break"


class _LinuxComboBox(ctk.CTkComboBox):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._entry.bind("<Alt-Down>", self._entry_toggle, add=True)
        if self.cget("state") == "readonly":
            for event in ("<ButtonPress-1>", "<Return>", "<space>"):
                self._entry.bind(event, self._entry_toggle, add=True)
        tk.Misc.bind(self, "<Unmap>", self._close_on_unmap, add=True)

    def _clicked(self, event=None):
        popup = self.winfo_toplevel().children.get(_DropdownList.NAME)
        if popup is not None and popup.owner is self:
            popup.close(restore_focus=True)
        elif self.cget("state") != tk.DISABLED and self.cget("values"):
            self._open_dropdown_menu()

    def _entry_toggle(self, event):
        self._clicked()
        return "break"

    def _open_dropdown_menu(self):
        window = self.winfo_toplevel()
        popup = window.children.get(_DropdownList.NAME) or _DropdownList(window)
        popup.open_for(self)

    def _close_on_unmap(self, event):
        popup = self.winfo_toplevel().children.get(_DropdownList.NAME)
        if popup is not None and popup.owner is self:
            popup.close()


ComboBox = _LinuxComboBox if sys.platform.startswith("linux") else ctk.CTkComboBox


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
