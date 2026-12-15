"""Aba REUNIAO: grava voce e o audio do PC em duas trilhas, transcreve (local na GPU ou
na nuvem, pelo seletor MOTOR) com quem falou o que, e abre reunioes antigas. Toda chamada
de widget acontece na thread do Tk."""
import gc
import json
import queue
import subprocess
import threading
import time
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

import sussurro_analysis as analysis
import sussurro_calendar as calendar
from sussurro_calendar_ui import Agenda
import sussurro_meeting as meeting
import sussurro_meeting_audio as rec
import sussurro_titles as titles
from sussurro_cloud import is_cloud
from sussurro_models import LOCAL_DEFAULT, MEETING_ENGINES, normalize_meeting_engine
from sussurro_widgets import ComboBox

# paleta clara do Hub (mesmos tons do app.py)
BG = '#fcfcfb'
FIELD = '#f5f4f0'
FIELD_HOVER = '#eeebe3'
BORDER = '#dedad0'
INK = '#1a1a1a'
INK_2 = '#3f3f3c'
MUTED = '#71716e'
ACCENT = '#1a1a1a'
ACCENT_HOVER = '#383835'
GRAPHITE = '#fcfcfb'
WAVE_YOU = '#c2561f'
WAVE_PC = '#2f6f9f'
SPEAKER_COLORS = ('#b4531a', '#2f6f9f', '#3c7d34', '#8a4fa3', '#9a7412', '#1a7a70', '#b23c3c', '#5c6670')
LANG_CHOICES = ('pt', 'en', 'auto')
SPEAKER_CHOICES = ('Automático', '1', '2', '3', '4', '5', '6', '7', '8')
ENGINE_VALUES = {label: key for key, label in MEETING_ENGINES.items()}
ABOUT = {
    'local': 'Grava o microfone padrão e o que o PC toca, em trilhas separadas. Nenhum bot entra na call e nada '
             'sai da máquina. Tudo é transcrito no PC com o modelo escolhido (na GPU, se houver).',
    'cloud': 'Grava o microfone padrão e o que o PC toca, em trilhas separadas. Nenhum bot entra na call. Ao parar, '
             'só os trechos com som de cada lado vão para {name}, que transcreve e separa as vozes; o áudio e a '
             'transcrição ficam no PC.',
    # com a analise ligada o texto da transcricao vai pro Gemini: a tela nao pode dizer "nada sai"
    'local_analysis': 'Grava o microfone padrão e o que o PC toca, em trilhas separadas. Nenhum bot entra na call '
                      'e o áudio não sai da máquina: tudo é transcrito no PC com o modelo escolhido (na GPU, se '
                      'houver). Com a análise ligada, só o texto da transcrição vai para o {model}, pelo agy.',
    'cloud_analysis': ' Com a análise ligada, o texto da transcrição também vai para o {model}, pelo agy.',
}
HINT = {
    'transcript': 'Clique numa linha para ouvir dali. Renomeie quem falou nos campos acima.',
    'analysis': 'Clique num horário para ouvir a reunião dali.',
}
SIDE_W = 190                 # coluna da lista de reunioes
TITLE_CHARS = 24             # titulo maior que isso vira reticencias na lista


def _select_on_focus(entry):
    """Clicar no campo ja seleciona o nome todo (Ctrl+A do Tk vai pro inicio da linha)."""
    entry.bind('<FocusIn>', lambda _e: entry.after_idle(lambda: entry.select_range(0, 'end')))


class MeetingPanel(ctk.CTkFrame):
    def __init__(self, parent, host):
        super().__init__(parent, fg_color='transparent')
        self.host = host
        self.font = (host.FONT_UI, 14)
        self.events = queue.Queue()
        self.sources = None          # (mic, pc) enquanto a aba esta aberta ou gravando
        self.invitation = None
        self.recording = False
        self.paused = False
        self.elapsed = 0.0           # segundos gravados, sem as pausas
        self.resumed_at = None
        self.started = None
        self.abort = None            # threading.Event da transcricao em curso
        self.folder = None           # reuniao aberta na tela de pronta
        self.manifest = None
        self.player = rec.Player()
        self.line_at = []            # (linha do texto, inicio em ms)
        self.visible = False
        self.closed = False
        self.job_engine = None       # motor do trabalho em curso (fixo do inicio ao fim)
        self.analysis_jobs = {}      # numero -> {folder, abort, auto}: analises do Gemini em curso
        self.analysis_seq = 0
        self.view_mode = 'transcript'  # o que a tela de pronta mostra: 'transcript' ou 'analysis'

        self.side = self._build_side()
        self.side.pack(side='left', fill='y', padx=(12, 0), pady=12)
        self.main = ctk.CTkFrame(self, fg_color='transparent')
        self.main.pack(side='left', fill='both', expand=True)
        self.ready_view = self._build_ready()
        self.work_view = self._build_work()
        self.done_view = self._build_done()
        self._show(self.ready_view)
        self._offer_recovery()
        self.after(50, self._tick)

    # -- construcao ---------------------------------------------------------
    def _button(self, master, text, command, accent=False, width=None):
        opts = dict(text=text, command=command, height=34, corner_radius=8, font=self.font)
        if accent:
            opts.update(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=GRAPHITE,
                        text_color_disabled=GRAPHITE)
        else:
            opts.update(fg_color=FIELD_HOVER, hover_color='#e4e0d5', text_color=INK,
                        border_width=0)
        if width:
            opts['width'] = width
        return ctk.CTkButton(master, **opts)

    def _combo(self, master, values, current, width, command=None):
        box = ComboBox(master, values=list(values), state='readonly', width=width, height=36,
                              font=self.font, fg_color='#ffffff', border_color=BORDER, border_width=1,
                              button_color='#ffffff', button_hover_color=FIELD_HOVER,
                              dropdown_fg_color='#ffffff', dropdown_hover_color=FIELD_HOVER,
                              dropdown_text_color=INK, text_color=INK, command=command)
        box.set(current)
        return box

    def _caption(self, master, text):
        return ctk.CTkLabel(master, text=text, text_color=MUTED, anchor='w',
                            font=(self.host.FONT_SEMI, 12))

    def _build_side(self):
        side = ctk.CTkFrame(self, fg_color=BG, corner_radius=10, width=SIDE_W)
        side.pack_propagate(False)
        self.side_caption = self._caption(side, 'REUNIÕES')
        self.side_caption.pack(fill='x', padx=12, pady=(10, 6))
        self.new_btn = self._button(side, '+ Nova reunião', self._new)
        self.new_btn.pack(fill='x', padx=8)
        self.side_note = ctk.CTkLabel(side, text='', text_color=MUTED, font=(self.host.FONT_UI, 10),
                                      anchor='w', justify='left', wraplength=SIDE_W - 24)
        self.side_note.pack(side='bottom', fill='x', padx=12, pady=(0, 8))
        self.show_archived = False
        self.archived_btn = ctk.CTkButton(side, text='Ver arquivadas', command=self._toggle_archived, height=26,
                                          fg_color='transparent', hover_color=FIELD_HOVER, text_color=MUTED,
                                          font=(self.host.FONT_UI, 11), anchor='w')
        self.archived_btn.pack(side='bottom', fill='x', padx=8, pady=(0, 2))
        self.list_frame = ctk.CTkScrollableFrame(side, fg_color='transparent', corner_radius=0)
        self.list_frame.pack(fill='both', expand=True, padx=(2, 0), pady=(8, 4))
        self.rows = []  # (pasta, frame da linha)
        return side

    def _build_ready(self):
        view = ctk.CTkScrollableFrame(self.main, fg_color='transparent')
        top = ctk.CTkFrame(view, fg_color='transparent')
        top.pack(fill='x', padx=16, pady=(12, 0))
        top.grid_columnconfigure(0, weight=1)
        self._caption(top, 'NOME DA REUNIÃO').grid(row=0, column=0, sticky='w')
        self._caption(top, 'IDIOMA').grid(row=0, column=1, sticky='w', padx=(8, 0))
        # sem textvariable: com ela o CTkEntry nao mostra o placeholder
        self.title_entry = ctk.CTkEntry(top, height=32, font=self.font, fg_color=FIELD,
                                        border_color=FIELD_HOVER, text_color=INK,
                                        placeholder_text='Reunião HH:MM (dá pra mudar durante a call)')
        self.title_entry.grid(row=1, column=0, sticky='ew', pady=(4, 0))
        lang = self.host.settings.get('language', 'pt')
        self.language = self._combo(top, LANG_CHOICES, lang if lang in LANG_CHOICES else 'pt', 80)
        self.language.grid(row=1, column=1, padx=(8, 0), pady=(4, 0))

        self.agenda = Agenda(view, self)
        self.agenda.pack(fill='x', padx=16, pady=(10, 0), before=top)
        self.recovery = ctk.CTkFrame(view, fg_color=FIELD, corner_radius=8)
        self.recovery_label = ctk.CTkLabel(self.recovery, text='', text_color=INK, font=self.font,
                                           anchor='w', justify='left')
        self.recovery_label.pack(side='left', padx=12, pady=8)
        self._button(self.recovery, 'Descartar', self._discard_recovery, width=90).pack(side='right', padx=(4, 8))
        self._button(self.recovery, 'Salvar como reunião', self._save_recovery, accent=True,
                     width=170).pack(side='right')

        meters = ctk.CTkFrame(view, fg_color=BG, corner_radius=10)
        meters.pack(fill='x', padx=16, pady=(12, 0))
        self.canvases = []
        for label, color in (('VOCÊ (MICROFONE)', WAVE_YOU), ('ÁUDIO DO PC (OS OUTROS)', WAVE_PC)):
            self._caption(meters, label).pack(fill='x', padx=12, pady=(10, 2))
            canvas = tk.Canvas(meters, height=46, bg=FIELD, highlightthickness=0, bd=0)
            canvas.pack(fill='x', padx=12)
            self.canvases.append((canvas, color))
        ctk.CTkFrame(meters, fg_color='transparent', height=10).pack()

        clock = ctk.CTkFrame(view, fg_color='transparent')
        clock.pack(fill='x', padx=16, pady=(12, 0))
        self.clock = ctk.CTkLabel(clock, text='00:00', text_color=INK, font=(self.host.FONT_DISPLAY, 30))
        self.clock.pack(side='left')
        self.state_label = ctk.CTkLabel(clock, text='', text_color=MUTED, font=self.font, anchor='w',
                                        justify='left', wraplength=340)
        self.state_label.pack(side='left', padx=14)

        buttons = ctk.CTkFrame(view, fg_color='transparent')
        buttons.pack(fill='x', padx=16, pady=(12, 0))
        self.start_btn = self._button(buttons, 'Iniciar gravação', self.start, accent=True, width=170)
        self.start_btn.pack(side='left')
        self.pause_btn = self._button(buttons, 'Pausar', self.pause, width=100)
        self.stop_btn = self._button(buttons, 'Parar e transcrever', self.stop, width=170)
        # aparece so quando o indicador flutuante foi escondido durante a gravacao
        self.pill_btn = self._button(buttons, 'Mostrar indicador', self._show_pill, width=140)
        self.voices = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(view, text='Separar vozes do mesmo lado', variable=self.voices,
                        font=self.font, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                        text_color=INK_2).pack(anchor='w', padx=16, pady=(10, 0))
        has_agy = bool(analysis.find_agy())
        self.auto_analysis = ctk.BooleanVar(value=bool(self.host.settings.get('meeting_analysis', True)) and has_agy)
        ctk.CTkCheckBox(view, text=f'Analisar com IA ao terminar ({analysis.label().split(" (")[0]}, pelo agy)' if has_agy
                        else 'Analisar com IA ao terminar (agy não encontrado)',
                        variable=self.auto_analysis, command=self._on_auto_analysis, font=self.font,
                        fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=INK_2,
                        state='normal' if has_agy else 'disabled').pack(anchor='w', padx=16, pady=(8, 0))

        imports = ctk.CTkFrame(view, fg_color='transparent')
        imports.pack(fill='x', padx=16, pady=(16, 0))
        self.import_btn = self._button(imports, 'Importar áudio…', self.import_file, width=150)
        self.import_btn.pack(side='left')
        ctk.CTkLabel(imports, text='Falantes:', text_color=MUTED, font=self.font).pack(side='left', padx=(12, 6))
        self.speakers = self._combo(imports, SPEAKER_CHOICES, 'Automático', 120)
        self.speakers.pack(side='left')
        engine_row = ctk.CTkFrame(view, fg_color='transparent')
        engine_row.pack(fill='x', padx=16, pady=(10, 0))
        ctk.CTkLabel(engine_row, text='MOTOR', text_color=MUTED, font=(self.host.FONT_SEMI, 12)).pack(
            side='left', padx=(0, 6))
        engine = normalize_meeting_engine(self.host.settings.get('meeting_engine'))
        self.engine = self._combo(engine_row, list(ENGINE_VALUES), MEETING_ENGINES[engine], 230,
                                  command=self._on_engine)
        self.engine.pack(side='left')
        self.about = ctk.CTkLabel(view, text='', text_color=MUTED, font=(self.host.FONT_UI, 11), anchor='w',
                                  justify='left', wraplength=470)
        self.about.pack(fill='x', padx=16, pady=(16, 0))
        self._describe_engine(engine)
        self.ready_status = ctk.CTkLabel(view, text='', text_color=INK_2, font=self.font, anchor='w',
                                         justify='left', wraplength=470)
        self.ready_status.pack(fill='x', padx=16, pady=(8, 0))
        return view

    def selected_engine(self):
        return ENGINE_VALUES.get(self.engine.get(), 'local')

    def _describe_engine(self, engine):
        analyzing = self.auto_analysis.get()
        model = analysis.label().split(' (')[0]
        if is_cloud(engine):
            text = ABOUT['cloud'].format(name=MEETING_ENGINES[engine].split(' · ')[0])
            if analyzing:
                text += ABOUT['cloud_analysis'].format(model=model)
        else:
            text = ABOUT['local_analysis'].format(model=model) if analyzing else ABOUT['local']
        self.about.configure(text=text)

    def _on_auto_analysis(self):
        self.host.settings['meeting_analysis'] = bool(self.auto_analysis.get())
        self.host._save()
        self._describe_engine(self.selected_engine())

    def _on_engine(self, _label=None):
        engine = self.selected_engine()
        self.host.settings['meeting_engine'] = engine
        self.host._save()
        self._describe_engine(engine)

    def _build_work(self):
        view = ctk.CTkFrame(self.main, fg_color='transparent')
        self.work_stage = ctk.CTkLabel(view, text='', text_color=INK, font=(self.host.FONT_DISPLAY, 20), anchor='w')
        self.work_stage.pack(fill='x', padx=16, pady=(16, 6))
        self.work_bar = ctk.CTkProgressBar(view, progress_color=ACCENT, fg_color=FIELD, height=10)
        self.work_bar.pack(fill='x', padx=16)
        self.work_bar.set(0)
        self.work_lines = ctk.CTkTextbox(view, fg_color=BG, text_color=INK_2, font=(self.host.FONT_MONO, 12),
                                         wrap='word', state='disabled')
        self.work_lines.pack(fill='both', expand=True, padx=16, pady=12)
        self.cancel_btn = self._button(view, 'Cancelar transcrição', self._cancel_job, width=180)
        self.cancel_btn.pack(anchor='w', padx=16, pady=(0, 12))
        return view

    def _build_done(self):
        view = ctk.CTkFrame(self.main, fg_color='transparent')
        head = ctk.CTkFrame(view, fg_color='transparent')
        head.pack(fill='x', padx=16, pady=(12, 0))
        head.grid_columnconfigure(0, weight=1)
        self.done_title = tk.StringVar()
        title = ctk.CTkEntry(head, textvariable=self.done_title, height=34, font=(self.host.FONT_DISPLAY, 18),
                             fg_color=FIELD, border_color=FIELD_HOVER, text_color=INK)
        title.grid(row=0, column=0, sticky='ew')
        title.bind('<Return>', lambda _e: self._rename())
        title.bind('<FocusOut>', lambda _e: self._rename())
        _select_on_focus(title)
        self.done_meta = ctk.CTkLabel(head, text='', text_color=MUTED, font=(self.host.FONT_MONO, 11), anchor='w',
                                      justify='left', wraplength=470)
        self.done_meta.grid(row=1, column=0, sticky='ew', pady=(4, 0))

        # Sem falantes (transcricao vazia ou que falhou) o quadro some: vazio, o CTkFrame
        # fica com a altura padrao de 200 px e abria um vao entre o titulo e os botoes.
        self.names_frame = ctk.CTkFrame(view, fg_color='transparent', height=1)
        self.name_vars = {}

        actions = self.done_actions = ctk.CTkFrame(view, fg_color='transparent')
        actions.pack(fill='x', padx=16, pady=(8, 0))
        self._button(actions, 'Copiar', self._copy, accent=True, width=90).pack(side='left')
        self.play_btn = self._button(actions, 'Ouvir', self._toggle_play, width=70)
        self.play_btn.pack(side='left', padx=(8, 0))
        self._button(actions, 'Abrir pasta', self._open_folder, width=100).pack(side='left', padx=(8, 0))
        self.title_btn = self._button(actions, 'Título automático', self._suggest_title, width=130)
        self.title_btn.pack(side='left', padx=(8, 0))
        self.archive_btn = self._button(actions, 'Arquivar', self._archive, width=90)
        self.archive_btn.pack(side='left', padx=(8, 0))
        self._button(actions, 'Apagar', self._delete, width=80).pack(side='left', padx=(8, 0))

        again = ctk.CTkFrame(view, fg_color='transparent')
        again.pack(fill='x', padx=16, pady=(8, 0))
        self.again_btn = self._button(again, 'Refazer com', self._again, width=104)
        self.again_btn.pack(side='left')
        self.again_engine = self._combo(again, list(ENGINE_VALUES), MEETING_ENGINES[LOCAL_DEFAULT], 210)
        self.again_engine.pack(side='left', padx=(8, 0))
        self.again_language = self._combo(again, LANG_CHOICES, 'pt', 66)
        self.again_language.pack(side='left', padx=(8, 0))

        views = ctk.CTkFrame(view, fg_color='transparent')
        views.pack(fill='x', padx=16, pady=(10, 0))
        self.view_btns = {}
        for mode, text, width in (('transcript', 'Transcrição', 104), ('analysis', 'Análise', 84)):
            button = self._button(views, text, lambda m=mode: self._set_view(m), width=width)
            button.pack(side='left', padx=(0, 6))
            self.view_btns[mode] = button
        self.analysis_btn = self._button(views, 'Analisar', self._analysis_action, width=130)
        self.analysis_btn.pack(side='right')
        self.analysis_note = ctk.CTkLabel(views, text='', text_color=MUTED, font=(self.host.FONT_UI, 11),
                                          anchor='w', justify='left', wraplength=300)
        self.analysis_note.pack(side='left', fill='x', expand=True, padx=(6, 8))

        self.transcript = tk.Text(view, bg=BG, fg=INK, insertbackground=INK, relief='flat', wrap='word',
                                  font=(self.host.FONT_UI, 12), padx=12, pady=10, cursor='hand2',
                                  highlightthickness=0, spacing3=8)
        self.transcript.pack(fill='both', expand=True, padx=16, pady=(8, 12))
        self.transcript.tag_configure('time', foreground=MUTED, font=(self.host.FONT_MONO, 11))
        self.transcript.tag_configure('head', foreground=INK, font=(self.host.FONT_DISPLAY, 15), spacing1=6)
        self.transcript.tag_configure('bold', font=(self.host.FONT_UI, 12, 'bold'))
        self.transcript.tag_configure('stamp', foreground=WAVE_PC, font=(self.host.FONT_MONO, 11))
        self.transcript.tag_configure('note', foreground=MUTED, font=(self.host.FONT_UI, 11))
        self.transcript.tag_configure('gap', font=(self.host.FONT_UI, 3), spacing3=0)  # respiro curto entre blocos
        self.transcript.tag_configure('now', background='#f6e7d8')
        for i, color in enumerate(SPEAKER_COLORS):
            self.transcript.tag_configure(f'who{i}', foreground=color, font=(self.host.FONT_UI, 12, 'bold'))
        self.transcript.bind('<Button-1>', self._click_line)
        self.transcript.configure(state='disabled')
        self.hint = ctk.CTkLabel(view, text=HINT['transcript'], text_color=MUTED, font=(self.host.FONT_UI, 10),
                                 anchor='w')
        self.hint.pack(fill='x', padx=16, pady=(0, 8))
        return view

    def _show(self, view):
        for v in (self.ready_view, self.work_view, self.done_view):
            if v is not view:
                v.pack_forget()
        view.pack(fill='both', expand=True)
        self._refresh_list()

    # -- ciclo da aba --------------------------------------------------------
    def shown(self):
        """A aba abriu: liga os medidores (abrir o mic so com alguem olhando)."""
        self.visible = True
        if self.sources is None:
            self.sources = (rec.Source(rec.MIC), rec.Source(rec.PC))
        self._set_ready_text()

    def hidden(self):
        self.visible = False
        if not self.recording and self.sources is not None:
            for source in self.sources:
                source.close()
            self.sources = None

    def close(self):
        self.closed = True
        if self.recording:
            self._stop_capture()  # o bruto fica no cache: a proxima abertura oferece salvar
        if self.sources is not None:
            for source in self.sources:
                source.close()
        self.player.stop()
        if self.abort is not None:
            self.abort.set()
        for job in self.analysis_jobs.values():
            job['abort'].set()

    # -- gravacao ------------------------------------------------------------
    def start(self):
        if self.recording:
            return 'ok\n'
        if self.closed or self.abort is not None:
            return 'err Aguarde o trabalho da reuniao terminar.\n'
        if rec.pending_recording() is not None:
            self.ready_status.configure(text='Há uma gravação interrompida: salve ou descarte antes de começar outra.')
            return 'err Ha uma gravacao interrompida: salve ou descarte antes de comecar outra.\n'
        try:
            if self.sources is None:
                self.sources = []
                for device in (rec.MIC, rec.PC):
                    self.sources.append(rec.Source(device))
            mic, pc, _ = rec.raw_paths()
            self.started = datetime.now()
            if hasattr(self, 'agenda'):
                if self.folder is not None:
                    self._new()
                self.invitation = self.agenda.freeze()
            self._write_state()
            self.sources[0].start_recording(mic)
            self.sources[1].start_recording(pc)
        except Exception as error:
            for source in self.sources or ():
                source.close()
            self.sources = None
            # sem pendente antes desta tentativa: o que ficou na pasta e so dela, nao uma queda
            for path in rec.raw_paths():
                Path(path).unlink(missing_ok=True)
            if hasattr(self, 'agenda'):
                self.agenda.unfreeze()
            message = f'ERRO ao iniciar reuniao: {error}'
            self.ready_status.configure(text=message)
            return 'err ' + message.replace('\n', ' ') + '\n'
        self.recording, self.paused = True, False
        if hasattr(self, 'agenda'):
            self.agenda.started()
        self.elapsed, self.resumed_at = 0.0, time.monotonic()
        self.start_btn.pack_forget()
        self.pause_btn.configure(text='Pausar')
        self.pause_btn.pack(side='left')
        self.stop_btn.pack(side='left', padx=(8, 0))
        self.import_btn.configure(state='disabled')
        self._refresh_list()
        self._set_ready_text()
        return 'ok\n'

    def _write_state(self):
        """Nome e idioma valem no momento em que para: dao pra mudar durante a call."""
        title = self.title_entry.get().strip() or f'Reunião {self.started:%H:%M}'
        rec.raw_paths()[2].write_text(json.dumps({
            'title': title, 'started_at': self.started.isoformat(timespec='seconds'),
            'language': self.language.get(), 'voices': self.voices.get(),
            'calendar': self.invitation}, ensure_ascii=False), encoding='utf-8')

    def pause(self):
        if not self.recording:
            return
        self.paused = not self.paused
        for source in self.sources:
            source.set_paused(self.paused)
        if self.paused:
            self.elapsed += time.monotonic() - self.resumed_at
        else:
            self.resumed_at = time.monotonic()
        self.pause_btn.configure(text='Retomar' if self.paused else 'Pausar')
        self._set_ready_text()

    def pill_dismissed(self):
        """O indicador flutuante foi escondido: oferece trazer de volta daqui."""
        if self.recording:
            self.pill_btn.pack(side='left', padx=(8, 0))

    def _show_pill(self):
        self.pill_btn.pack_forget()
        show = getattr(self.host, 'show_meeting_pill', None)
        if show:
            show()

    def _stop_capture(self):
        for source in self.sources:
            source.stop_recording()
        self.recording = False
        if hasattr(self, 'agenda'):
            self.agenda.unfreeze()
            self.agenda.reset()
        self.pause_btn.pack_forget()
        self.stop_btn.pack_forget()
        self.pill_btn.pack_forget()
        self.start_btn.pack(side='left')
        self.import_btn.configure(state='normal')
        self._refresh_list()
        if not self.visible:
            self.hidden()

    def stop(self):
        if not self.recording:
            return
        self._write_state()
        self._stop_capture()
        self._save_pending()

    def _save_pending(self):
        info = rec.pending_recording()
        if info is None:
            self._set_ready_text('Nada foi gravado.')
            return
        started = datetime.fromisoformat(info['started_at']) if info.get('started_at') else datetime.now()
        title = info.get('title') or f'Reunião {started:%H:%M}'

        def work():
            # A pasta so nasce aqui: se o modelo nao estiver pronto, o bruto segue no cache.
            folder = rec.new_meeting_dir(title, started)
            rec.write_manifest(folder, {'app': 'sussurro', 'version': 1, 'title': title,
                                        'started_at': started.isoformat(timespec='seconds'),
                                        'duration_secs': info['duration_secs'],
                                        'language': info.get('language', 'pt'), 'imported': None,
                                        'speakers': None, 'voices': info.get('voices', True),
                                        'calendar': info.get('calendar'),
                                        'names': {}, 'lines': []})
            mic, pc, _ = rec.raw_paths()
            rec.export(mic, pc, folder)
            rec.discard_pending()  # os Opus da pasta ja guardam tudo
            return self._transcribe_folder(folder)

        if not self._run_job('Salvando o áudio...', work):
            self._offer_recovery()

    # -- transcricao ---------------------------------------------------------
    def _run_job(self, stage, work, engine=None):
        """Roda `work` numa thread com `engine` (o do seletor MOTOR, se nenhum). Motor local:
        o modelo da reuniao fica reservado (o do ditado nao troca no meio). Motor de nuvem:
        modelo proprio, o ditado segue livre."""
        transcriber = self.host.transcriber
        engine = engine or self.selected_engine()
        cloud = is_cloud(engine)
        try:
            transcriber.begin_meeting_job(cloud=cloud)
        except RuntimeError as error:
            self._set_ready_text(f'{error} O áudio está guardado; tente de novo em seguida.')
            return False
        self.job_engine = engine
        self.abort = threading.Event()
        self._show(self.work_view)
        self.work_stage.configure(text=stage)
        self.work_bar.set(0)
        self.work_lines.configure(state='normal')
        self.work_lines.delete('1.0', 'end')
        self.work_lines.configure(state='disabled')

        def run():
            try:
                self.events.put(('done', work()))
            except meeting.Cancelled:
                self.events.put(('cancelled', None))
            except Exception as error:  # a gravacao fica na pasta; o erro vai pra tela
                self.events.put(('error', f'{type(error).__name__}: {error}'))
            finally:
                transcriber.end_meeting_job(cloud=cloud)

        threading.Thread(target=run, name='sussurro-reuniao', daemon=True).start()
        return True

    def _report(self, kind, value):
        self.events.put((kind, value))

    def _transcribe_folder(self, folder):
        """Transcreve a pasta (gravacao com duas trilhas ou arquivo importado) e grava o resultado."""
        manifest = rec.read_manifest(folder)
        transcriber = self.host.transcriber
        self._report('stage', f'Preparando {MEETING_ENGINES[self.job_engine].split(" · ")[0]}...')
        # O modelo do ditado (ou o Turbo emprestado) vai sob o lock dele; modelo so desta
        # reuniao e CloudModel nao seguram o ditado.
        model, config = transcriber.meeting_model(self.job_engine)
        cloud = is_cloud(self.job_engine)
        lock = transcriber._model_lock if transcriber.shares_dictation_model(model) else None
        try:
            return self._transcribe_with(folder, manifest, model, config, lock)
        except meeting.Cancelled:
            raise
        except Exception as error:
            # sem isso a reuniao aparecia na lista como "Nenhuma fala reconhecida"
            manifest['error'] = f'{type(error).__name__}: {error}'
            manifest['engine'] = self.job_engine
            rec.write_manifest(folder, manifest)
            raise
        finally:
            if cloud:
                model.close()
            elif lock is None:
                model = None
                gc.collect()  # solta a VRAM do modelo desta reuniao

    def _transcribe_with(self, folder, manifest, model, config, lock):
        transcriber = self.host.transcriber
        language = manifest.get('language', 'pt')
        started = time.perf_counter()
        if manifest.get('imported'):
            track = meeting.load_track(folder / 'audio.ogg')
            transcript = meeting.transcribe_single(track, language, manifest.get('speakers'), model,
                                                   report=self._report, abort=self.abort, lock=lock,
                                                   hotwords=transcriber.library.hotwords)
        else:
            mic = meeting.load_track(folder / rec.TRACKS / 'mic.ogg')
            pc = meeting.load_track(folder / rec.TRACKS / 'pc.ogg')
            transcript = meeting.transcribe_meeting(mic, pc, language, model, find_voices=manifest.get('voices', True),
                                                    report=self._report, abort=self.abort, lock=lock,
                                                    hotwords=transcriber.library.hotwords)
        for line in transcript.lines:
            line.text, _ = transcriber.library.apply(line.text)  # Biblioteca tambem vale aqui
        manifest.pop('error', None)
        if manifest.get('analysis'):
            manifest['analysis']['stale'] = True  # era de outra transcricao; a nova sai em seguida
        manifest.update(duration_secs=transcript.duration_secs, language=language,
                        detected_language=transcript.language, engine=self.job_engine,
                        model=config.label if config else None,
                        transcribe_s=round(time.perf_counter() - started, 1),
                        lines=[vars(line) for line in transcript.lines])
        calendar.suggest_names(manifest)
        rec.write_manifest(folder, manifest)
        self._write_markdown(folder, manifest)
        return folder

    def _write_markdown(self, folder, manifest):
        transcript = meeting.Transcript([meeting.Line(**line) for line in manifest['lines']],
                                        manifest.get('detected_language') or manifest.get('language', 'pt'),
                                        manifest.get('duration_secs', 0))
        started = datetime.fromisoformat(manifest['started_at'])
        text = meeting.to_markdown(manifest['title'], f'{started:%d/%m/%Y %H:%M}', transcript,
                                   manifest.get('names') or {}, invitation=manifest.get('calendar'),
                                   suggested=bool(manifest.get('suggested_guest')))
        (Path(folder) / rec.TRANSCRIPT).write_text(text, encoding='utf-8')

    def _cancel_job(self):
        if self.abort is not None:
            self.abort.set()
            self.work_stage.configure(text='Cancelando... o áudio fica salvo na pasta.')

    def _again(self):
        if self.folder is None or self.abort is not None:
            return
        self.player.stop()
        folder = self.folder
        self.manifest['language'] = self.again_language.get()
        rec.write_manifest(folder, self.manifest)
        engine = ENGINE_VALUES.get(self.again_engine.get(), self.selected_engine())
        if self._run_job(f'Transcrevendo de novo com {self.again_engine.get().split(" · ")[0]}...',
                         lambda: self._transcribe_folder(folder), engine):
            self._cancel_analysis(folder)  # era da transcricao antiga; a nova pede outra ao terminar

    def import_file(self):
        if self.recording or self.abort is not None:
            return
        path = filedialog.askopenfilename(parent=self, title='Importar áudio para transcrever',
                                          filetypes=[('Áudio', '*.mp3 *.m4a *.ogg *.opus *.wav *.flac *.webm *.mp4 *.aac'),
                                                     ('Todos', '*')])
        if not path:
            return
        source = Path(path)
        started = datetime.fromtimestamp(source.stat().st_mtime)
        title = self.title_entry.get().strip()
        if not title or title == self.agenda.generated:
            title = source.stem
        speakers = self.speakers.get()
        language = self.language.get()

        def work():
            folder = rec.new_meeting_dir(title, started)
            rec.write_manifest(folder, {'app': 'sussurro', 'version': 1, 'title': title,
                                        'started_at': started.isoformat(timespec='seconds'), 'duration_secs': 0,
                                        'language': language, 'imported': source.name,
                                        'speakers': None if speakers == 'Automático' else int(speakers),
                                        'names': {}, 'lines': []})
            rec.import_audio(source, folder)
            return self._transcribe_folder(folder)
        self._run_job(f'Importando {source.name}...', work)

    # -- recuperacao ---------------------------------------------------------
    def _offer_recovery(self):
        info = rec.pending_recording()
        if info is None or self.recording:
            self.recovery.pack_forget()
            return
        minutes, seconds = divmod(info['duration_secs'], 60)
        self.recovery_label.configure(text=f'Gravação interrompida encontrada: {info.get("title", "sem nome")} '
                                           f'({minutes:02}:{seconds:02}).')
        self.recovery.pack(fill='x', padx=16, pady=(12, 0), after=self.ready_view.winfo_children()[0])

    def _save_recovery(self):
        self.recovery.pack_forget()
        self._save_pending()

    def _discard_recovery(self):
        rec.discard_pending()
        self.recovery.pack_forget()
        self._set_ready_text('Gravação interrompida descartada.')

    # -- tela de pronta ------------------------------------------------------
    def open_meeting(self, folder):
        self.player.stop()
        self.folder = Path(folder)
        self.manifest = rec.read_manifest(self.folder)
        m = self.manifest
        self.done_title.set(m['title'])
        self.again_language.set(m.get('language', 'pt'))
        self.again_engine.set(MEETING_ENGINES[self.selected_engine()])
        started = datetime.fromisoformat(m['started_at'])
        language = meeting.LANGUAGES.get(m.get('detected_language') or m.get('language'), m.get('language'))
        extra = f' · {m["model"]}' if m.get('model') else ''
        took = f' · transcrito em {m["transcribe_s"]:.0f} s' if m.get('transcribe_s') else ''
        invite = m.get('calendar') or {}
        guests = invite.get('guests', [])
        detail = '\nConvite · ' + ', '.join(guests[:5]) if guests else ''
        if len(guests) > 5:
            detail += f' +{len(guests) - 5}'
        if m.get('suggested_guest'):
            detail += '  ·  Nome sugerido pelo convite'
        self.done_meta.configure(text=f'{started:%d/%m/%Y %H:%M} · {meeting.clock(m.get("duration_secs", 0) * 1000)}'
                                      f' · {language}{extra}{took}{detail}')
        for child in self.names_frame.winfo_children():
            child.destroy()
        self.name_vars = {}
        labels = list(dict.fromkeys(line['speaker'] for line in m['lines']))
        names = m.get('names') or {}
        for i, label in enumerate(labels):
            var = tk.StringVar(value=names.get(label, label))
            if guests and label.startswith('Remoto'):
                entry = ComboBox(self.names_frame, variable=var, values=[label, *guests], width=142,
                                 height=30, font=self.font, fg_color=FIELD, text_color=INK,
                                 border_color=SPEAKER_COLORS[i % len(SPEAKER_COLORS)],
                                 button_color=FIELD_HOVER, button_hover_color=BORDER,
                                 dropdown_fg_color=BG, dropdown_text_color=INK,
                                 command=lambda _: self._apply_names())
            else:
                entry = ctk.CTkEntry(self.names_frame, textvariable=var, width=112, height=28, font=self.font,
                                     fg_color=FIELD, border_color=SPEAKER_COLORS[i % len(SPEAKER_COLORS)],
                                     text_color=INK)
                _select_on_focus(entry)
            columns = 3 if guests else 4
            entry.grid(row=i // columns, column=i % columns, padx=(0, 6), pady=(0, 4), sticky='w')
            entry.bind('<Return>', lambda _e: self._apply_names())
            entry.bind('<FocusOut>', lambda _e: self._apply_names())
            self.name_vars[label] = var
        if self.name_vars:
            self.names_frame.pack(fill='x', padx=16, pady=(8, 0), before=self.done_actions)
        else:
            self.names_frame.pack_forget()
        fresh = m.get('analysis') and not m['analysis'].get('stale') and (self.folder / analysis.FILE).is_file()
        self.view_mode = 'analysis' if fresh else 'transcript'
        self._render()
        self._show(self.done_view)

    def _render_transcript(self):
        m = self.manifest
        names = m.get('names') or {}
        order = {label: i for i, label in enumerate(self.name_vars)}
        text = self.transcript
        text.configure(state='normal')
        text.delete('1.0', 'end')
        self.line_at = []
        if not m['lines'] and m.get('error'):
            text.insert('end', f'A transcrição falhou: {m["error"]}\n\nO áudio está salvo. '
                               'Use "Refazer com" para tentar de novo.')
        elif not m['lines']:
            text.insert('end', 'Nenhuma fala reconhecida.')
        for line in m['lines']:
            row = int(text.index('end-1c').split('.')[0])
            self.line_at.append((row, line['start_ms']))
            text.insert('end', meeting.clock(line['start_ms']) + '  ', 'time')
            who = order.get(line['speaker'], 0) % len(SPEAKER_COLORS)
            text.insert('end', names.get(line['speaker'], line['speaker']) + ': ', f'who{who}')
            text.insert('end', line['text'] + '\n')
        text.configure(state='disabled')

    def _apply_names(self):
        if self.manifest is None:
            return
        names = {label: var.get().strip() for label, var in self.name_vars.items()
                 if var.get().strip() and var.get().strip() != label}
        if names == (self.manifest.get('names') or {}):
            return
        self.manifest['names'] = names
        self.manifest['edited_names'] = True
        if self.manifest.pop('suggested_guest', None):
            self.done_meta.configure(text=self.done_meta.cget('text').replace('  ·  Nome sugerido pelo convite', ''))
        rec.write_manifest(self.folder, self.manifest)
        self._write_markdown(self.folder, self.manifest)
        self._render()

    def _rename(self):
        title = self.done_title.get().strip()
        if self.manifest is None or not title or title == self.manifest['title']:
            return
        self.player.stop()
        self.manifest['title'] = title
        old = self.folder
        self.folder = rec.rename_meeting(self.folder, title)
        self._analysis_moved(old, self.folder)
        rec.write_manifest(self.folder, self.manifest)
        self._write_markdown(self.folder, self.manifest)
        self._refresh_list()

    def _copy(self):
        what, name = ('Análise', analysis.FILE) if self.view_mode == 'analysis' else ('Transcrição', rec.TRANSCRIPT)
        try:
            text = (self.folder / name).read_text(encoding='utf-8')
        except OSError:
            what, text = 'Transcrição', (self.folder / rec.TRANSCRIPT).read_text(encoding='utf-8')
        meta = self.done_meta.cget('text')

        def done(ok):
            self.done_meta.configure(text=f'✓ {what} copiada ({len(text)} caracteres).' if ok
                                     else 'Não deu pra copiar: wl-copy/xclip falhou.')
            self.after(1600, lambda: self.done_meta.configure(text=meta))
        self.host._copy_text(text, done)

    def _open_folder(self):
        subprocess.Popen(['xdg-open', str(self.folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _toggle_play(self):
        if self.player.playing():
            self.player.stop()
        else:
            self._play_from(0)

    def _play_from(self, ms):
        audio = self.folder / 'audio.ogg'
        if audio.is_file():
            self.player.play(audio, ms)

    def _click_line(self, event):
        index = self.transcript.index(f'@{event.x},{event.y}')
        if self.view_mode == 'analysis':
            span = self.transcript.tag_prevrange('stamp', f'{index}+1c')
            if span and self.transcript.compare(span[0], '<=', index) and self.transcript.compare(index, '<', span[1]):
                ms = analysis.stamp_ms(self.transcript.get(*span))
                if ms is not None:
                    self._play_from(ms)
            return
        row = int(index.split('.')[0])
        for line_row, start_ms in reversed(self.line_at):
            if line_row <= row:
                self._play_from(start_ms)
                return

    def _new(self):
        if self.recording or self.abort is not None:
            return
        self.player.stop()
        self.folder = self.manifest = None
        self.agenda.reset()
        self._show(self.ready_view)
        self._set_ready_text()

    # -- lista de reunioes ---------------------------------------------------
    def _busy_note(self):
        if self.recording:
            return 'Gravando: pare para abrir outra reunião.'
        if self.abort is not None:
            return 'Transcrevendo: espere terminar para abrir outra.'
        return ''

    def _refresh_list(self):
        """Redesenha a coluna: todas as reunioes, a aberta em destaque."""
        try:
            meetings = rec.list_meetings(archived=self.show_archived)
        except OSError:
            meetings = []
        for _folder, row in self.rows:
            row.destroy()
        self.rows = []
        busy = bool(self._busy_note())
        caption = 'ARQUIVADAS' if self.show_archived else 'REUNIÕES'
        self.side_caption.configure(text=f'{caption} · {len(meetings)}' if meetings else caption)
        empty = 'Nenhuma reunião arquivada.' if self.show_archived else 'Nenhuma reunião salva ainda.'
        self.side_note.configure(text=self._busy_note() or ('' if meetings else empty))
        self.archived_btn.configure(text='← Voltar às reuniões' if self.show_archived else 'Ver arquivadas')
        if self.manifest is not None:
            self.archive_btn.configure(text='Desarquivar' if self._is_archived(self.folder) else 'Arquivar')
        self.new_btn.configure(state='disabled' if busy else 'normal')
        for folder, manifest in meetings:
            self.rows.append((folder, self._list_row(folder, manifest, busy)))

    def _list_row(self, folder, manifest, busy):
        current = self.folder is not None and folder == self.folder
        base = FIELD_HOVER if current else 'transparent'
        row = ctk.CTkFrame(self.list_frame, fg_color=base, corner_radius=8)
        row.pack(fill='x', pady=(0, 2))
        title = manifest.get('title') or folder.name
        if len(title) > TITLE_CHARS:
            title = title[:TITLE_CHARS - 1].rstrip() + '…'
        name = ctk.CTkLabel(row, text=title, text_color=INK if current or not busy else MUTED, anchor='w',
                            font=(self.host.FONT_UI, 12, 'bold' if current else 'normal'))
        name.pack(fill='x', padx=10, pady=(6, 0))
        meta = ctk.CTkLabel(row, text=self._when(manifest), text_color=MUTED, anchor='w',
                            font=(self.host.FONT_MONO, 10))
        meta.pack(fill='x', padx=10, pady=(0, 6))
        widgets = (row, name, meta)
        if not busy and not current:
            def hover(color):
                return lambda _e: row.configure(fg_color=color)
            for widget in widgets:
                widget.bind('<Enter>', hover(FIELD))
                widget.bind('<Leave>', hover(base))
                widget.configure(cursor='hand2')
        for widget in widgets:
            widget.bind('<Button-1>', lambda _e, f=folder: self._open_from_list(f))
            widget.bind('<Button-3>', lambda e, f=folder: self._row_menu(e, f))
        return row

    def _row_menu(self, event, folder):
        if self._busy_note():
            return
        menu = tk.Menu(self, tearoff=0, bg='#ffffff', fg=INK, activebackground=FIELD_HOVER,
                       activeforeground=INK, relief='flat', bd=1, font=(self.host.FONT_UI, 11))
        menu.add_command(label='Abrir', command=lambda: self._open_from_list(folder))
        menu.add_command(label='Desarquivar' if self.show_archived else 'Arquivar',
                         command=lambda: self._archive(folder))
        menu.add_separator()
        menu.add_command(label='Apagar…', command=lambda: self._delete(folder))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # -- analise com IA ------------------------------------------------------
    def _render(self):
        if self.view_mode == 'analysis':
            self._render_analysis()
        else:
            self._render_transcript()
        self._refresh_analysis()

    def _analysis_job(self, folder=None):
        """Numero da analise em curso desta pasta (a aberta, se nenhuma), ou None."""
        folder = folder or self.folder
        for number, job in self.analysis_jobs.items():
            if folder is not None and job['folder'] == Path(folder):
                return number
        return None

    def _read_analysis(self):
        try:
            return (self.folder / analysis.FILE).read_text(encoding='utf-8')
        except OSError:
            return ''

    def _render_analysis(self):
        m = self.manifest
        text = self.transcript
        text.configure(state='normal')
        text.delete('1.0', 'end')
        self.line_at = []  # sem linhas de fala: o destaque do audio nao marca nada aqui
        content = self._read_analysis()
        if content:
            for piece, style in analysis.segments(content):
                text.insert('end', piece, style or ())
        elif self._analysis_job() is not None:
            text.insert('end', f'Analisando com {analysis.label()}...\n\nA transcrição já está pronta na outra aba; '
                               'a análise aparece aqui quando chegar.', 'note')
        elif m.get('analysis_error'):
            text.insert('end', f'A análise falhou: {m["analysis_error"]}\n\nA transcrição está salva. '
                               'Use "Analisar" para tentar de novo.')
        elif not m['lines']:
            text.insert('end', 'Sem fala transcrita para analisar.')
        else:
            text.insert('end', 'Esta reunião ainda não tem análise. Use "Analisar" para pedir uma ao '
                               f'{analysis.label()}: o texto da transcrição vai para o Gemini, pelo agy.')
        text.configure(state='disabled')

    def _refresh_analysis(self):
        """Botoes e nota da linha Transcricao | Analise, conforme o estado da reuniao aberta."""
        if self.manifest is None:
            return
        for mode, button in self.view_btns.items():
            active = mode == self.view_mode
            button.configure(fg_color=ACCENT if active else FIELD_HOVER, text_color=GRAPHITE if active else INK,
                             hover_color=ACCENT_HOVER if active else '#e4e0d5')
        self.hint.configure(text=HINT[self.view_mode])
        info = self.manifest.get('analysis') or {}
        running = self._analysis_job() is not None
        has_file = (self.folder / analysis.FILE).is_file()
        if running:
            note, action = f'Analisando com {analysis.label()}...', 'Cancelar análise'
        elif self.manifest.get('analysis_error'):
            note, action = f'Análise falhou: {self.manifest["analysis_error"]}', 'Analisar de novo'
        elif has_file:
            try:
                when = f' · {datetime.fromisoformat(info["at"]):%d/%m %H:%M}'
            except (KeyError, TypeError, ValueError):
                when = ''
            took = f' · {info["seconds"]:.0f} s' if info.get('seconds') else ''
            note = f'{analysis.label(info.get("model"))}{when}{took}' if info else ''
            if info.get('stale'):
                note += ' · de antes de refazer a transcrição'
            action = 'Refazer análise'
        else:
            note, action = '', 'Analisar'
        self.analysis_note.configure(text=note)
        self.analysis_btn.configure(text=action, state='normal' if running or self.manifest.get('lines')
                                    else 'disabled')

    def _set_view(self, mode):
        if self.manifest is None or mode == self.view_mode:
            return
        self.view_mode = mode
        self._render()

    def _analysis_action(self):
        if self._analysis_job() is not None:
            self._cancel_analysis(self.folder)
            self._render()
        else:
            self._analyze()

    def _analyze(self, auto=False):
        """Pede a analise da reuniao aberta ao Gemini (pelo agy), numa thread. `auto`: veio do
        fim da transcricao, nao de um clique; quando chega, a tela muda sozinha pra ela."""
        if self.manifest is None or not self.manifest.get('lines'):
            return
        folder = self.folder
        self._cancel_analysis(folder)
        self.analysis_seq += 1
        number = self.analysis_seq
        job = self.analysis_jobs[number] = {'folder': folder, 'abort': threading.Event(), 'auto': auto}
        # copia: a pessoa pode renomear falantes ou abrir outra reuniao enquanto o modelo pensa
        snapshot = {key: self.manifest.get(key) for key in ('title', 'started_at', 'duration_secs', 'calendar')}
        snapshot.update(lines=list(self.manifest['lines']), names=dict(self.manifest.get('names') or {}))
        self.manifest.pop('analysis_error', None)

        def work():
            started = time.perf_counter()
            text = error = None
            try:
                text = analysis.analyze(snapshot, abort=job['abort'])
            except analysis.Cancelled:
                pass
            except analysis.AnalysisError as failure:
                error = str(failure)
            except Exception as failure:  # extra nunca derruba a reuniao: o motivo vai pra tela
                error = f'{type(failure).__name__}: {failure}'
            self.events.put(('analysis', (number, text, error, round(time.perf_counter() - started, 1))))

        threading.Thread(target=work, name='sussurro-analise', daemon=True).start()
        if not auto:
            self.view_mode = 'analysis'
        self._render()

    def _cancel_analysis(self, folder):
        number = self._analysis_job(folder)
        if number is not None:
            self.analysis_jobs.pop(number)['abort'].set()  # o resultado que chegar depois e ignorado

    def _analysis_moved(self, old, new):
        """A pasta mudou de nome ou de lugar (titulo automatico, arquivar): a analise em curso vai junto."""
        for job in self.analysis_jobs.values():
            if job['folder'] == Path(old):
                job['folder'] = Path(new)

    def _analysis_done(self, number, text, error, seconds):
        job = self.analysis_jobs.pop(number, None)
        if job is None:
            return  # cancelada, ou a transcricao foi refeita no meio
        folder = job['folder']
        is_open = self.folder is not None and folder == self.folder and self.manifest is not None
        try:
            manifest = self.manifest if is_open else rec.read_manifest(folder)
            if text:
                (folder / analysis.FILE).write_text(analysis.document(text), encoding='utf-8')
                manifest['analysis'] = {'model': analysis.MODEL, 'seconds': seconds,
                                        'at': datetime.now().isoformat(timespec='seconds')}
                manifest.pop('analysis_error', None)
            elif error:
                manifest['analysis_error'] = error
            else:
                return  # abortada pelo fechamento do app
            rec.write_manifest(folder, manifest)
        except (OSError, ValueError) as failure:  # pasta apagada ou disco cheio: nada a mostrar
            if is_open:
                self.manifest['analysis_error'] = f'não deu pra gravar a análise: {failure}'
                self._render()
            return
        if is_open:
            # chegou sozinha: mostra, a menos que a pessoa esteja ouvindo e seguindo as linhas
            if text and job['auto'] and not self.player.playing():
                self.view_mode = 'analysis'
            self._render()

    # -- arquivar, apagar e titulo -------------------------------------------
    def _is_archived(self, folder):
        return folder is not None and Path(folder).parent.name == rec.ARCHIVE

    def _toggle_archived(self):
        self.show_archived = not self.show_archived
        self._refresh_list()

    def _forget_if_open(self, folder):
        if self.folder is not None and Path(folder) == self.folder:
            self.player.stop()
            self.folder = self.manifest = None
            self._show(self.ready_view)
            self._set_ready_text()

    def _archive(self, folder=None):
        folder = Path(folder or self.folder) if (folder or self.folder) else None
        if folder is None or self._busy_note():
            return
        was_open = self.folder is not None and folder == self.folder
        try:
            if self._is_archived(folder):
                target, note = rec.unarchive_meeting(folder), 'Reunião de volta na lista.'
            else:
                target, note = rec.archive_meeting(folder), 'Arquivada. Está em "Ver arquivadas".'
        except OSError as error:
            self.side_note.configure(text=f'Não deu pra arquivar: {error}')
            return
        self._analysis_moved(folder, target)
        if was_open:
            self.player.stop()
            self.folder = target
        self._refresh_list()
        self.side_note.configure(text=note)

    def _delete(self, folder=None):
        folder = Path(folder or self.folder) if (folder or self.folder) else None
        if folder is None or self._busy_note():
            return
        try:
            title = rec.read_manifest(folder).get('title') or folder.name
        except (OSError, ValueError):
            title = folder.name
        if not messagebox.askyesno('Apagar reunião', f'Apagar "{title}"?\n\nO áudio e a transcrição vão '
                                   'para a lixeira.', parent=self, icon='warning'):
            return
        self._cancel_analysis(folder)
        self._forget_if_open(folder)
        try:
            trashed = rec.delete_meeting(folder)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.side_note.configure(text=f'Não deu pra apagar: {error}')
            return
        self._refresh_list()
        self.side_note.configure(text='Apagada (está na lixeira).' if trashed else 'Apagada.')

    def _suggest_title(self, quiet=False):
        if self.manifest is None:
            return
        folder, lines, names = self.folder, list(self.manifest.get('lines') or []), dict(self.manifest.get('names') or {})
        if not lines:
            if not quiet:
                self.side_note.configure(text='Sem fala transcrita para dar título.')
            return
        self.title_btn.configure(state='disabled', text='Pensando...')

        def work():
            self.events.put(('title', (folder, titles.suggest(lines, names), quiet)))
        threading.Thread(target=work, name='sussurro-titulo', daemon=True).start()

    def _apply_suggested(self, folder, title, quiet):
        self.title_btn.configure(state='normal', text='Título automático')
        if not title:
            if not quiet:
                self.side_note.configure(text='Não consegui sugerir um título agora.')
            return
        if self.folder is None or Path(folder) != self.folder or self.manifest is None:
            return  # a pessoa ja abriu outra reuniao: nao mexe por tras
        if quiet and not titles.is_default_title(self.manifest.get('title')):
            return  # renomeou na mao enquanto o modelo pensava
        self.done_title.set(title)
        self._rename()

    @staticmethod
    def _when(manifest):
        try:
            started = datetime.fromisoformat(manifest['started_at'])
        except (KeyError, TypeError, ValueError):
            return ''
        today = datetime.now().date()
        if started.date() == today:
            day = 'hoje'
        elif started.date() == today - timedelta(days=1):
            day = 'ontem'
        else:
            day = f'{started:%d/%m}'
        duration = manifest.get('duration_secs') or 0
        return f'{day} {started:%H:%M}' + (f' · {meeting.clock(duration * 1000)}' if duration else '')

    def _open_from_list(self, folder):
        if self._busy_note() or folder == self.folder:
            return
        try:
            self.open_meeting(folder)
        except (OSError, ValueError, KeyError) as error:
            self.side_note.configure(text=f'Não abriu: {error}')

    # -- laco da interface ---------------------------------------------------
    def _set_ready_text(self, message=None):
        if self.recording:
            state = 'Pausado: nada é gravado até retomar.' if self.paused else 'Gravando os dois lados.'
        else:
            state = 'Pronto. Confira se os dois medidores mexem antes de começar.'
        self.state_label.configure(text=state)
        if message is not None:
            self.ready_status.configure(text=message)

    def _draw_meters(self):
        for (canvas, color), source in zip(self.canvases, self.sources or (None, None)):
            canvas.delete('all')
            width, height = max(canvas.winfo_width(), 10), max(canvas.winfo_height(), 10)
            mid = height / 2
            canvas.create_line(0, mid, width, mid, fill='#dedad0')
            if source is None:
                continue
            levels = source.levels()
            step = width / len(levels)
            fill = MUTED if (self.recording and self.paused) else color
            for i, peak in enumerate(levels):
                h = rec.to_meter(peak) * (mid - 3)
                if h > 0.5:
                    x = i * step
                    canvas.create_rectangle(x, mid - h, x + max(step - 1, 1), mid + h, fill=fill, width=0)

    def _tick(self):
        if self.closed:
            return
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            self._handle(kind, value)
        if self.recording or self.visible:
            seconds = self.elapsed + (time.monotonic() - self.resumed_at if self.recording and not self.paused else 0)
            if self.recording:
                self.clock.configure(text=meeting.clock(seconds * 1000))
            if self.visible:
                self._draw_meters()
        playing = self.folder is not None and self.player.playing()
        if playing:
            self._highlight(self.player.position_ms())
        self.play_btn.configure(text='Parar' if playing else 'Ouvir')
        self.after(60, self._tick)

    def _highlight(self, ms):
        self.transcript.tag_remove('now', '1.0', 'end')
        current = None
        for row, start in self.line_at:
            if start <= ms:
                current = row
        if current is not None:
            self.transcript.tag_add('now', f'{current}.0', f'{current}.end')

    def _handle(self, kind, value):
        if kind == 'calendar':
            self.agenda.received(value)
        elif kind == 'stage':
            self.work_stage.configure(text=value)
        elif kind == 'progress':
            self.work_bar.set(max(0.0, min(1.0, value)))
        elif kind == 'line':
            self.work_lines.configure(state='normal')
            self.work_lines.insert('end', value + '\n')
            self.work_lines.see('end')
            self.work_lines.configure(state='disabled')
        elif kind == 'done':
            self.abort = None
            self.open_meeting(value)
            if (not self.manifest.get('calendar') and titles.is_default_title(self.manifest.get('title'))
                    and self.manifest.get('lines')):
                self._suggest_title(quiet=True)
            if self.auto_analysis.get() and self.manifest.get('lines'):
                self._analyze(auto=True)
        elif kind == 'title':
            self._apply_suggested(*value)
        elif kind == 'analysis':
            self._analysis_done(*value)
        elif kind in ('cancelled', 'error'):
            self.abort = None
            self._show(self.ready_view)
            self._refresh_list()
            self._offer_recovery()
            self._set_ready_text('Transcrição cancelada; o áudio ficou na pasta da reunião.' if kind == 'cancelled'
                                 else f'ERRO na reunião: {value}. O áudio ficou salvo.')

    # -- atalhos (IPC) -------------------------------------------------------
    def command(self, verb):
        """`sussurro meeting-start|meeting-stop|meeting-pause`: para atalhos do Hyprland."""
        if verb == 'start':
            return self.start()
        elif verb == 'stop':
            if not self.recording:
                return 'err Nenhuma reuniao gravando.\n'
            self.stop()
        elif verb == 'pause':
            if not self.recording:
                return 'err Nenhuma reuniao gravando.\n'
            self.pause()
        else:
            return 'err Comando de reuniao desconhecido.\n'
        return 'ok\n'
