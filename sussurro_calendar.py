"""Agenda de leitura. Os endereços iCal ficam no chaveiro, nunca nos arquivos de reunião."""
import http.client
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

CONFIG = Path.home() / '.config' / 'sussurro' / 'agendas.json'
HOST = 'calendar.google.com'
LIMIT = 16 * 1024 * 1024
MEET = re.compile(r'(?<![\w./-])https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}(?![\w-])', re.I)


def config():
    try:
        data = json.loads(CONFIG.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return [], {}
    accounts = data['accounts']
    contacts = data.get('contacts', {})
    if not (isinstance(accounts, list) and all(isinstance(a, str) for a in accounts)
            and isinstance(contacts, dict)):
        raise ValueError('Configuração de agendas inválida')
    return accounts, contacts


def source_account(url):
    match = re.fullmatch(r'https://calendar\.google\.com/calendar/ical/([^/]+)/private-[\w-]+/basic\.ics', url)
    if match:
        email = unquote(match[1]).lower()
        if re.fullmatch(r'[\w.+-]+@[\w.-]+', email):
            return email
    raise ValueError('Use o endereço secreto iCal do Google Agenda.')


def keyring(action, account, url=None):
    args = ['secret-tool', action]
    if action == 'store':
        args.append('--label=Sussurro · Google Agenda · ' + account)
    result = subprocess.run([*args, 'servico', 'sussurro-agenda', 'usuario', account],
                            input=url, text=True, capture_output=True, timeout=15)
    if result.returncode and action != 'clear':
        raise OSError('Chaveiro indisponível')
    return result.stdout.strip()


def change_account(account, url=None):
    accounts, contacts = config()
    if url:
        if source_account(url) != account:
            raise ValueError('Conta inválida')
        keyring('store', account, url)
        if account not in accounts:
            accounts.append(account)
    else:
        accounts.remove(account)
    CONFIG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile('w', dir=CONFIG.parent, encoding='utf-8', delete=False) as out:
        json.dump(dict(accounts=accounts, contacts=contacts), out, ensure_ascii=False)
    os.replace(out.name, CONFIG)
    if not url:
        keyring('clear', account)


def download(account):
    url = keyring('lookup', account)
    if source_account(url) != account:
        raise ValueError('Conta divergente')
    # Não seguir redirects nem registrar a URL privada em logs de clientes HTTP.
    conn = http.client.HTTPSConnection(HOST, timeout=12)
    try:
        conn.request('GET', urlsplit(url).path)
        response = conn.getresponse()
        if response.status != 200:
            raise OSError('Agenda indisponível')
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT or not raw.startswith(b'BEGIN:VCALENDAR'):
            raise ValueError('Agenda inválida ou grande demais')
        return raw
    finally:
        conn.close()


def clean(value):
    return ' '.join(str(value or '').split()).replace('\x00', '')


@dataclass(frozen=True)
class Event:
    uid: str
    title: str
    start: datetime
    end: datetime
    account: str
    guests: tuple
    meet: str

    @property
    def key(self):
        return self.uid, self.start

    @property
    def recording_title(self):
        missing = [name for name in self.guests if name.casefold() not in self.title.casefold()]
        if not missing:
            return self.title
        suffix = ', '.join(missing[:3])
        if len(missing) > 3:
            suffix += f' +{len(missing) - 3}'
        return f'{self.title} — {suffix}'

    def metadata(self):
        return dict(title=self.title, start=self.start.isoformat(), end=self.end.isoformat(),
                    account=self.account, guests=list(self.guests))


def _guests(event, account, own, contacts):
    people = {}
    attendees = event.get('ATTENDEE', [])
    if not isinstance(attendees, list):
        attendees = [attendees]
    organizer = event.get('ORGANIZER')
    for item in attendees + ([organizer] if organizer else []):
        email = re.sub('^mailto:', '', str(item), flags=re.I).strip().lower()
        if item.params.get('PARTSTAT') == 'DECLINED':
            if email == account:
                return None
            continue
        if (email in own or '@' not in email or item.params.get('CUTYPE') in ('RESOURCE', 'ROOM', 'GROUP')
                or email.endswith(('@resource.calendar.google.com', '@group.calendar.google.com'))):
            continue
        name = clean(contacts.get(email) or item.params.get('CN')) or email
        if people.get(email, email) == email:
            people[email] = name
    return tuple(people.values())


def parse(raw, account, own, contacts, now):
    # Importação tardia para o gravador continuar disponível sem o extra iCal.
    import icalendar
    import recurring_ical_events

    calendar = icalendar.Calendar.from_ical(raw)
    until = now + timedelta(days=14)
    for item in recurring_ical_events.of(calendar).between(now, until):
        if item.get('STATUS') == 'CANCELLED' or not isinstance(item.start, datetime):
            continue
        start, end = item.start.astimezone(), item.end.astimezone()
        if end <= now or start >= until or end <= start:
            continue
        guests = _guests(item, account, own, contacts)
        if guests is None:
            continue
        links = '\n'.join(str(item.get(field, '')) for field in
                          ('X-GOOGLE-CONFERENCE', 'CONFERENCE', 'LOCATION', 'URL', 'DESCRIPTION'))
        match = MEET.search(links)
        title = clean(item.get('SUMMARY')) or 'Reunião'
        uid = clean(item.get('UID')) or account + title
        yield Event(uid, title, start, end, account, guests, match[0] if match else '')


def sync(now=None):
    now = now or datetime.now(timezone.utc)
    accounts, contacts = config()
    events, errors = {}, []
    for account in accounts:
        try:
            items = list(parse(download(account), account, set(accounts), contacts, now))
        except Exception:
            # Uma fonte pode estar revogada ou sem rede. Nunca exibir a exceção com a URL.
            errors.append(account)
            continue
        for event in items:
            previous = events.get(event.key)
            if not previous or (bool(event.meet), len(event.guests)) > (bool(previous.meet), len(previous.guests)):
                events[event.key] = event
    return accounts, sorted(events.values(), key=lambda e: e.start), errors


def current(events, now):
    matches = [e for e in events if e.start - timedelta(minutes=5) <= now < e.end and (e.meet or e.guests)]
    return matches[0] if len(matches) == 1 else None


def suggest_names(manifest):
    """Uma única voz remota numa reunião individual. Nunca usar a ordem do convite."""
    guests = (manifest.get('calendar') or {}).get('guests', [])
    labels = {line['speaker'] for line in manifest['lines']}
    remote = [label for label in labels if re.fullmatch(r'Remoto( \d+)?', label)]
    names = manifest.setdefault('names', {})
    previous = manifest.pop('suggested_guest', None)
    if previous and guests and names.get(previous) == guests[0]:
        names.pop(previous)
    if (len(guests) == 1 and len(remote) == 1 and not manifest.get('imported')
            and manifest.get('voices', True) and not manifest.get('edited_names') and remote[0] not in names):
        names[remote[0]] = guests[0]
        manifest['suggested_guest'] = remote[0]
