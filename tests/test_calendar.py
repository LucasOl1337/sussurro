"""Google Agenda sem rede, chaveiro real, captura ou janela."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import sussurro_calendar as cal
import sussurro_meeting as meeting
import sussurro_meeting_audio as rec
from sussurro_calendar_ui import Agenda
from sussurro_meeting_ui import MeetingPanel


NOW = datetime(2026, 12, 14, 12, 5, tzinfo=timezone.utc)
OWNER = 'eu@example.com'
OTHER = 'outro@example.com'
URL = 'https://calendar.google.com/calendar/ical/eu%40example.com/private-exemplo/basic.ics'
MEET = 'https://meet.google.com/abc-defg-hij'


def event(uid='abc', start='20261214T120000Z', end='20261214T130000Z', extra=''):
    return (f'BEGIN:VEVENT\nUID:{uid}\nDTSTART:{start}\nDTEND:{end}\nSUMMARY:Planejamento\n'
            f'{extra.strip()}\nEND:VEVENT\n')


def feed(*parts):
    return ('BEGIN:VCALENDAR\nVERSION:2.0\n' + ''.join(parts) + 'END:VCALENDAR\n').replace('\n','\r\n').encode()


def parse(*parts):
    return list(cal.parse(feed(*parts), OWNER, {OWNER, OTHER}, {'bia@example.com': 'Bia'}, NOW))


class CalendarTests(unittest.TestCase):
    def test_recurring_timezone_exception(self):
        regular = event(start='20261214T120000Z', extra='RRULE:FREQ=DAILY;COUNT=4\nEXDATE:20261215T120000Z')
        moved = event(start='20261216T140000Z', end='20261216T150000Z', extra='RECURRENCE-ID:20261216T120000Z')
        events = parse(regular, moved)
        dates = sorted(e.start.astimezone(timezone.utc).strftime('%d %H') for e in events)
        self.assertEqual(dates, ['14 12', '16 14', '17 12'])
        self.assertEqual(len({e.key for e in events}), 3)

    def test_ignore_cancelled_declined_all_day_past_and_out_of_range(self):
        self.assertEqual(parse(event('cancel', extra='STATUS:CANCELLED'),
                               event('no', extra='ATTENDEE;PARTSTAT=DECLINED:mailto:eu@example.com'),
                               event('all', '20261214', '20261215'),
                               event('past', '20261214T090000Z', '20261214T100000Z'),
                               event('future', '20270214T090000Z', '20270214T100000Z')), [])

    def test_guests_exclude_self_other_accounts_rooms_declined_and_duplicate_organizer(self):
        invite = event(extra=f"""ORGANIZER;CN=Ana:mailto:ana@example.com
ATTENDEE;CN=Ana:mailto:ana@example.com
ATTENDEE;CN=Eu:mailto:eu@example.com
ATTENDEE:mailto:outro@example.com
ATTENDEE;PARTSTAT=DECLINED:mailto:nao@example.com
ATTENDEE;CUTYPE=RESOURCE:mailto:sala@example.com
ATTENDEE:mailto:bia@example.com
ATTENDEE:mailto:sem.nome@example.com
X-GOOGLE-CONFERENCE:{MEET}?authuser=1""")
        item, = parse(invite)
        self.assertEqual(item.guests, ('Ana', 'Bia', 'sem.nome@example.com'))
        self.assertEqual(item.meet, MEET)
        self.assertEqual(item.recording_title, 'Planejamento — Ana, Bia, sem.nome@example.com')
        self.assertNotIn('meet', item.metadata())

    def test_no_arbitrary_links(self):
        item, = parse(event(extra='DESCRIPTION:https://meet.google.com.example.org/abc-defg-hij'))
        self.assertEqual(item.meet, '')
        self.assertIsNone(cal.current([item], NOW))

    def test_select_only_unique_near_or_current_call(self):
        e, = parse(event(extra='DESCRIPTION:Entrar ' + MEET))
        self.assertEqual(cal.current([e], e.start - timedelta(minutes=5)), e)
        self.assertIsNone(cal.current([e], e.start - timedelta(minutes=6)))
        self.assertIsNone(cal.current([e], e.end))
        self.assertIsNone(cal.current([e, e], NOW))

    def test_deduplicate_two_accounts_and_handle_one_offline(self):
        raw = feed(event(extra='ATTENDEE:mailto:ana@example.com'))
        with patch.object(cal, 'config', return_value=([OWNER, OTHER], {})), \
             patch.object(cal, 'download', side_effect=[raw, raw, OSError(URL), raw]):
            accounts, items, errors = cal.sync(NOW)
            self.assertEqual((accounts, len(items), errors), ([OWNER, OTHER], 1, []))
            _, items, errors = cal.sync(NOW)
            self.assertEqual((len(items), errors), (1, [OWNER]))

    def test_private_feed_only_google_no_secrets_in_config_or_process_arguments(self):
        self.assertEqual(cal.source_account(URL), OWNER)
        for bad in (URL.replace('https:', 'http:'), URL.replace('.com/', '.com.evil/'),
                    URL.replace('private-exemplo', 'public'), URL + '?redirect=x'):
            with self.assertRaises(ValueError):
                cal.source_account(bad)
        with tempfile.TemporaryDirectory() as tmp, patch.object(cal, 'CONFIG', Path(tmp) / 'agenda.json'), \
             patch.object(cal.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='')) as run:
            cal.change_account(OWNER, URL)
            self.assertNotIn(URL, cal.CONFIG.read_text())
            self.assertNotIn(URL, str(run.call_args.args))
            self.assertEqual(run.call_args.kwargs['input'], URL)
            self.assertEqual(cal.config()[0], [OWNER])
            cal.change_account(OWNER)
            self.assertEqual(cal.config()[0], [])


class RecordingTests(unittest.TestCase):
    def test_remote_suggestion_only_in_unambiguous_cases_and_edit_preserved(self):
        data = dict(calendar={'guests': ['Ana']}, lines=[{'speaker': 'Você'}, {'speaker': 'Remoto'}])
        cal.suggest_names(data)
        self.assertEqual(data['names'], {'Remoto': 'Ana'})
        data['lines'].append({'speaker': 'Remoto 2'})
        cal.suggest_names(data)
        self.assertEqual(data['names'], {})
        data['lines'].pop()
        data['calendar']['guests'].append('Bia')
        cal.suggest_names(data)
        self.assertEqual(data['names'], {})
        data['calendar']['guests'].pop()
        for key in ('imported', 'edited_names'):
            other = dict(data, **{key: True}, names={})
            cal.suggest_names(other)
            self.assertEqual(other['names'], {})
        data['names'] = {'Remoto': 'Beatriz'}
        cal.suggest_names(data)
        self.assertEqual(data['names'], {'Remoto': 'Beatriz'})

    def test_link_survives_pending_and_markdown(self):
        e, = parse(event(extra='ATTENDEE;CN=Ana:mailto:ana@example.com'))
        p = MeetingPanel.__new__(MeetingPanel)
        p.invitation = e.metadata()
        p.started = NOW
        p.title_entry, p.language, p.voices = Mock(), Mock(), Mock()
        p.title_entry.get.return_value = e.recording_title
        p.language.get.return_value = 'pt'
        p.voices.get.return_value = True
        p._run_job = lambda _, work: work()
        p._transcribe_folder = lambda folder: True
        with tempfile.TemporaryDirectory() as tmp, patch.object(rec, 'pending_dir', return_value=Path(tmp)), \
             patch.object(rec, 'new_meeting_dir', return_value=Path(tmp)), patch.object(rec, 'export'), \
             patch.object(rec, 'discard_pending'):
            rec.raw_paths()[0].touch()
            p._write_state()
            self.assertEqual(rec.pending_recording()['calendar'], p.invitation)
            p._save_pending()
            data = rec.read_manifest(tmp)
            self.assertEqual(data['title'], 'Planejamento — Ana')
            data['lines'] = [vars(meeting.Line(0, 1000, 'Remoto', 'Oi'))]
            cal.suggest_names(data)
            p._write_markdown(tmp, data)
            md = (Path(tmp) / rec.TRANSCRIPT).read_text()
            self.assertIn('Convidados:** Ana', md)
            self.assertIn('Ana:** Oi', md)
            self.assertNotIn('private-', json.dumps(data))

    def test_reselecting_current_invite_and_manual_title(self):
        now = datetime.now().astimezone()
        e = cal.Event('uid', 'Projeto', now, now + timedelta(hours=1), OWNER, ('Ana',), MEET)
        a = Agenda.__new__(Agenda)
        a.syncing = False
        entry = Mock()
        entry.value = ''
        entry.get = lambda: entry.value
        entry.delete = lambda *_: setattr(entry, 'value', '')
        entry.insert = lambda _, text: setattr(entry, 'value', text)
        a.panel = SimpleNamespace(recording=False, title_entry=entry)
        a.stop_at = None
        a.events, a.errors, a.expanded, a.status = [e], [], False, ''
        a.summary, a.detail, a.join, a.expand = Mock(), Mock(), Mock(), Mock()
        a.reset()
        a.choose(e)
        self.assertEqual(entry.value, 'Projeto — Ana')
        a.reset()
        entry.value = 'Título escolhido'
        self.assertEqual(a.freeze(), e.metadata())
        self.assertEqual(entry.value, 'Título escolhido')
        a.choose(None)
        self.assertIsNone(a.freeze())
        self.assertEqual(entry.value, '')

    def test_timer_never_starts_unplanned_stale_or_conflicting_capture(self):
        e = cal.Event('uid', 'Projeto', NOW, NOW + timedelta(hours=1), OWNER, ('Ana',), MEET)
        a = Agenda.__new__(Agenda)
        a.syncing = False
        a.panel = Mock(recording=False, abort=None)
        a.notice, a.expanded = Mock(), False
        a.events, a.stop_at, a.planned = [e], None, None
        a._due(NOW)
        for busy, elapsed, age in [(True, 0, 1), (False, 30, 1), (False, 0, 500)]:
            a.planned = e
            a.updated = 1000 - age
            a.panel.recording = busy
            with patch('sussurro_calendar_ui.time.monotonic', return_value=1000):
                a._due(NOW + timedelta(seconds=elapsed))
            self.assertIsNone(a.planned)
        a.panel.start.assert_not_called()
        a.panel.stop.assert_not_called()

    def test_one_shot_timer_starts_and_stops_only_its_own_capture(self):
        e = cal.Event('uid', 'Projeto', NOW, NOW + timedelta(hours=1), OWNER, ('Ana',), MEET)
        a = Agenda.__new__(Agenda)
        a.syncing = False
        a.panel = Mock(recording=False, abort=None)
        a.panel.start.return_value = 'ok\n'
        a.notice, a.detail, a.expanded = Mock(), Mock(), False
        a.events, a.stop_at, a.planned = [e], None, e
        a.choose, a.selected, a.updated = Mock(), e, 990
        with patch('sussurro_calendar_ui.time.monotonic', return_value=1000):
            a._due(NOW - timedelta(seconds=1))
            a.panel.start.assert_not_called()
            a._due(NOW)
            a._due(NOW + timedelta(seconds=1))
        a.panel.start.assert_called_once()
        a.choose.assert_called_once_with(e)
        a.panel.stop.assert_not_called()
        a._due(e.end)
        a._due(e.end + timedelta(seconds=1))
        a.panel.stop.assert_called_once()
