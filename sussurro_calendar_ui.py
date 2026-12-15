"""Seleção de compromissos e sincronização em segundo plano para a aba Reunião."""
import subprocess
import threading
import time
from datetime import datetime
from tkinter import messagebox

import customtkinter as ctk

import sussurro_calendar as calendar


class Agenda(ctk.CTkFrame):
    def __init__(self, parent, panel):
        super().__init__(parent, fg_color='#f0f5fa', corner_radius=10)
        self.panel = panel
        self.accounts, self.events, self.errors = [], [], []
        self.syncing = False
        self.updated = 0
        self.status = 'Sincronizando…'
        self.choice = None  # None = automático, False = avulsa, ou chave escolhida
        self.selected = None
        self.generated = ''
        self.expanded = False
        self.planned = None
        self.stop_at = None
        self.ui = panel.host.FONT_UI
        head = ctk.CTkFrame(self, fg_color='transparent')
        head.pack(fill='x', padx=10, pady=6)
        self.expand = self._button(head, 'Agenda', self.toggle)
        self.expand.pack(side='right', padx=(5, 0))
        self.join = self._button(head, 'Abrir Meet', self.open_meet)
        self.summary = self._label(head, '', 13, '#204d71', bold=True)
        self.summary.pack(fill='x', padx=(2, 0))
        self.detail = self._label(head, '', 12, '#45637e')
        self.detail.pack(fill='x', padx=(2, 0))
        self.notice = ctk.CTkFrame(self, fg_color='transparent')
        self.cancel = self._button(self.notice, 'Cancelar', self._cancel)
        self.cancel.pack(side='right')
        self.notice_text = self._label(self.notice, '', 12, '#97530b', bold=True)
        self.notice_text.pack(fill='x')
        self.body = ctk.CTkFrame(self, fg_color='transparent')
        self.render()
        self.after(100, self.refresh)
        self.after(1000, self._timer)
        self.after(15000, self._poll)

    def _label(self, parent, text, size=12, color='#373f44', bold=False):
        return ctk.CTkLabel(parent, text=text, anchor='w', height=20, text_color=color,
                            font=(self.ui, size, 'bold' if bold else 'normal'))

    def _button(self, parent, text, command, primary=False):
        return ctk.CTkButton(parent, text=text, command=command, width=60, height=29,
                             font=(self.ui, 12, 'bold'), corner_radius=7,
                             text_color='white' if primary else '#204d71',
                             fg_color='#255b87' if primary else '#dfeaf4',
                             hover_color='#18476d' if primary else '#cfdfed')

    def _plan(self, event):
        if self.syncing or self.planned or event.start <= datetime.now().astimezone():
            return
        if not messagebox.askyesno('Programar gravação', (
                f'{event.title} · {self._when(event)}\n\n'
                'Com o Sussurro aberto, o microfone e o áudio do PC serão gravados nesse horário, '
                'mesmo se você não entrar na chamada. Ao final, o app transcreve com o motor selecionado. '
                'Avise os participantes antes de gravar.\n\nProgramar apenas esta reunião?'), parent=self):
            return
        if event not in self.events or self.panel.recording or event.start <= datetime.now().astimezone():
            return
        self.planned = event
        self.notice_text.configure(text=f'Gravação programada · {self._when(event)} · {event.title}')
        self.notice.pack(fill='x', padx=10, pady=(0, 6), before=self.body)
        self.toggle()

    def _cancel(self, reason=None):
        self.planned = None
        self.notice.pack_forget()
        if reason:
            self.panel.ready_status.configure(text=reason)
        if self.expanded:
            self._rows()

    def _timer(self):
        if self.panel.closed:
            return
        self.after(1000, self._timer)
        self._due(datetime.now().astimezone())

    def _due(self, now):
        if self.stop_at and now >= self.stop_at:
            self.panel.stop()
            self.stop_at = None
        event = self.planned
        if not event or now < event.start:
            return
        if self.syncing and (now - event.start).total_seconds() < 15:
            return
        if (self.syncing or event not in self.events or self.panel.recording or self.panel.abort is not None
                or now >= event.end or (now - event.start).total_seconds() > 15
                or time.monotonic() - self.updated > 360):
            self._cancel('A gravação programada não iniciou. Confira o horário, a agenda e o gravador.')
            return
        self._cancel()
        self.panel._new()
        self.choose(event)
        if self.selected and self.panel.start() == 'ok\n':
            self.stop_at = event.end
            self.detail.configure(text=f'Gravação programada até {event.end.astimezone():%H:%M} · '
                                       'Use Parar para encerrar antes.')

    def _poll(self):
        if self.panel.closed:
            return
        if self.accounts and time.monotonic() - self.updated >= 300:
            self.refresh()
        if not self.panel.recording:
            self.render()
        self.after(15000, self._poll)

    def refresh(self, change=None):
        if self.syncing or self.panel.closed:
            return
        self.syncing = True
        self.status = 'Sincronizando…'
        if self.expanded:
            self._rows()
        self.render()

        def worker():
            try:
                if change:
                    calendar.change_account(*change)
                result = calendar.sync()
            except Exception:
                result = None
            self.panel.events.put(('calendar', result))
        threading.Thread(target=worker, name='sussurro-agenda', daemon=True).start()

    def received(self, result):
        self.syncing = False
        self.updated = time.monotonic()
        self.accounts, self.events, self.errors = result or ([], [], [])
        if self.planned and self.planned not in self.events:
            self._cancel('Programação cancelada. O convite mudou ou ficou indisponível.')
        if result is None:
            self.status = 'Falha ao acessar a configuração ou o chaveiro'
        elif self.errors:
            self.status = 'Falha em ' + ', '.join(self.errors)
        elif not self.accounts:
            self.status = 'Conecte uma agenda para ver seus convites'
        else:
            count = '1 conta' if len(self.accounts) == 1 else f'{len(self.accounts)} contas'
            self.status = f'{count} · atualizado às {datetime.now():%H:%M}'
        self.render()
        if self.expanded:
            self._rows()

    def toggle(self):
        self.expanded = not self.expanded
        self.expand.configure(text='Fechar' if self.expanded else 'Agenda')
        if self.expanded:
            self._rows()
            self.body.pack(fill='x', padx=10, pady=(0, 8))
        else:
            self.body.pack_forget()

    def choose(self, event):
        self.selected = None
        self.choice = event.key if event else False
        self.panel.title_entry.delete(0, 'end')
        self.generated = ''
        if self.expanded:
            self.toggle()
        self.render()

    def reset(self):
        self.selected = None
        self.choice = None
        self.generated = ''
        self.panel.title_entry.delete(0, 'end')
        self.render()

    def _when(self, event):
        start = event.start.astimezone()
        day = 'Hoje' if start.date() == datetime.now().date() else f'{start:%d/%m}'
        return f'{day} {start:%H:%M}–{event.end.astimezone():%H:%M}'

    def render(self):
        if self.panel.recording:
            return
        now = datetime.now().astimezone()
        valid = [e for e in self.events if now < e.end]
        entry = self.panel.title_entry
        manual = entry.get().strip() not in ('', self.generated)
        if self.choice is None:
            event = None if self.errors else calendar.current(valid, now)
            if manual and (not self.selected or not event or event.key != self.selected.key):
                event = None
        else:
            event = next((e for e in valid if e.key == self.choice), None)
        if not manual and event != self.selected:
            entry.delete(0, 'end')
            self.generated = event.recording_title if event else ''
            if self.generated:
                entry.insert(0, self.generated)
        self.selected = event
        if event:
            detail = ', '.join(event.guests) or event.account
            summary = f'{self._when(event)}   ·   {event.title}'
        else:
            summary = 'Google Agenda'
            detail = self.status
            if valid:
                when = 'Em andamento' if valid[0].start <= now else 'Próxima'
                summary = f'{when}   ·   {self._when(valid[0])}   ·   {valid[0].title}'
                detail = 'Abra a agenda para escolher um compromisso'
                if self.choice is False:
                    detail = 'Gravação sem vínculo com a agenda'
            if self.errors:
                detail = self.status
        self.summary.configure(text=summary)
        self.detail.configure(text=detail)
        if event and event.meet:
            self.join.pack(side='right', before=self.summary)
        else:
            self.join.pack_forget()

    def freeze(self):
        self.render()
        if self.expanded:
            self.toggle()
        if self.selected and not self.panel.title_entry.get().strip():
            self.panel.title_entry.insert(0, self.selected.recording_title)
        self.expand.configure(state='disabled')
        return self.selected.metadata() if self.selected else None

    def started(self):
        # Se a pessoa já começou a reunião antes da hora, não reiniciar depois de Parar.
        if self.planned and self.planned == self.selected:
            self._cancel()

    def unfreeze(self):
        self.stop_at = None
        self.expand.configure(state='normal')

    def open_meet(self):
        if self.selected and self.selected.meet:
            try:
                subprocess.Popen(['xdg-open', self.selected.meet])
            except OSError:
                self.panel.ready_status.configure(text='Não foi possível abrir o navegador.')

    def _rows(self):
        for child in self.body.winfo_children():
            child.destroy()
        tools = ctk.CTkFrame(self.body, fg_color='transparent')
        tools.pack(fill='x', pady=(0, 6))
        self._button(tools, 'Sem agenda', lambda: self.choose(None)).pack(side='right')
        self._button(tools, 'Atualizar', self.refresh).pack(side='right', padx=5)
        self._label(tools, self.status, 11).pack(fill='x')
        now = datetime.now().astimezone()
        events = [e for e in self.events if now < e.end]
        if not events:
            self._label(self.body, 'Nenhum compromisso nos próximos 14 dias.').pack(anchor='w')
        for event in events:
            row = ctk.CTkFrame(self.body, fg_color='white', corner_radius=8)
            row.pack(fill='x', pady=(0, 4))
            self._button(row, 'Gravar', lambda e=event: self._record(e), True).pack(side='right', padx=6)
            self._button(row, 'Usar', lambda e=event: self.choose(e)).pack(side='right')
            if event.start > now and not self.planned and not self.syncing:
                self._button(row, 'Programar', lambda e=event: self._plan(e)).pack(side='right', padx=(0, 6))
            title = self._when(event) + ('   ·   Meet' if event.meet else '') + '   ·   ' + event.title
            heading = self._label(row, title, 13, bold=True)
            heading.configure(wraplength=350, justify='left')
            heading.pack(fill='x', padx=10, pady=(5, 0))
            detail = ' · '.join(filter(None, [event.account, ', '.join(event.guests)]))
            guests = self._label(row, detail, 11, '#526271')
            guests.configure(wraplength=370, justify='left')
            guests.pack(fill='x', padx=10, pady=(0, 5))
        for account in self.accounts:
            line = ctk.CTkFrame(self.body, fg_color='transparent')
            line.pack(fill='x', pady=2)
            self._label(line, account).pack(side='left')
            self._button(line, 'Desconectar', lambda a=account: self._remove(a)).pack(side='right')
        add = ctk.CTkFrame(self.body, fg_color='transparent')
        add.pack(fill='x', pady=(4, 0))
        connect = self._button(add, '+ Conectar', self._add)
        connect.pack(side='right', padx=(6, 0))
        if self.syncing:
            connect.configure(state='disabled')
        self.url = ctk.CTkEntry(add, placeholder_text='Google Agenda · endereço secreto iCal', show='•',
                                fg_color='white', border_width=1, text_color='#222222')
        self.url.pack(fill='x')
        self.url.bind('<Return>', lambda _: self._add())

    def _add(self):
        if self.syncing:
            return
        url = self.url.get().strip()
        try:
            account = calendar.source_account(url)
        except ValueError as error:
            messagebox.showinfo('Conectar agenda', f'{error}\nConfigurações → sua agenda → Integrar agenda.',
                                parent=self)
            return
        self.url.delete(0, 'end')
        self.refresh((account, url))

    def _remove(self, account):
        if not self.syncing and messagebox.askyesno('Desconectar agenda',
                f'Remover {account} deste Sussurro? As reuniões salvas serão mantidas.', parent=self):
            self.refresh((account, None))

    def _record(self, event):
        self.choose(event)
        if self.selected:
            self.panel.start()
