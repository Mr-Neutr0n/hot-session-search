"""coverage compares the disk with the index and names every hole."""
import json
import os
import sqlite3
import time
import unittest
from contextlib import closing

from helpers import HotmemTest


class CoverageTest(HotmemTest):
    def report(self, *args, rc=0):
        r = json.loads(self.run_cli('coverage', '--json', *args, rc=rc))
        return r, {row['agent']: row for row in r['rows']}

    def test_everything_indexed(self):
        self.session('a', ('user', 'quokka one'), folder=self.home / '.claude' / 'projects' / 'demo')
        self.session('b', ('user', 'quokka two'))
        self.run_cli('coverage', rc=3)
        self.run_cli('ingest')
        r, rows = self.report()
        self.assertEqual(r['verdict'], 'COVERED')
        self.assertEqual((rows['claude']['on_disk'], rows['claude']['indexed']), (1, 1))
        self.assertEqual(rows['codex']['status'], 'no folder')

    def test_mistral_vibe_legacy_session_is_searchable(self):
        # Legacy Vibe stores one role/content object per line in a session directory:
        # https://github.com/mistralai/mistral-vibe/blob/41cad90b80efbb33d2f6f6d23acca4cdef74d737/tests/app_server/test_legacy_import.py
        # All message text and metadata below are invented.
        session = self.home / '.vibe' / 'logs' / 'session' / 'session_20261228_abcdef12'
        session.mkdir(parents=True)
        (session / 'meta.json').write_text(json.dumps({
            'session_id': 'abcdef12-3456-7890-abcd-ef1234567890',
            'total_messages': 4,
        }), encoding='utf-8')
        messages = [
            {'role': 'system', 'content': 'hiddenplatypus instruction'},
            {'role': 'user', 'content': 'quokka migration plan'},
            {'role': 'assistant', 'content': 'quokka migration verified'},
            {'role': 'tool', 'name': 'shell', 'tool_call_id': 'call-1',
             'content': 'hiddenplatypus tool output'},
        ]
        (session / 'messages.jsonl').write_text(
            '\n'.join(json.dumps(m) for m in messages) + '\n', encoding='utf-8')
        self.env['HOTMEM_ROOTS'] = str(session.parent)
        self.run_cli('ingest')
        result = self.run_cli('search', 'quokka')
        self.assertIn('quokka migration plan', result)
        self.assertIn('migration «verified»', self.run_cli('search', 'verified'))
        with closing(sqlite3.connect(str(self.db))) as con:
            rows = con.execute('SELECT source, role, text FROM rows JOIN fts ON rows.rid = fts.rowid ORDER BY rows.rid').fetchall()
        self.assertEqual(rows, [('extra', 'user', 'quokka migration plan'),
                                ('extra', 'assistant', 'quokka migration verified')])
        _, coverage = self.report()
        self.assertEqual((coverage['extra']['on_disk'],
                          coverage['extra']['indexed']), (1, 1))

    def test_file_that_ingest_should_have_read_is_missing(self):
        path = self.session('a', ('user', 'quokka one'))
        self.session('b', ('user', 'quokka two'))
        self.run_cli('ingest')
        con = sqlite3.connect(str(self.db))
        con.execute('DELETE FROM files WHERE path = ?', (str(path),))
        con.commit()
        con.close()
        os.utime(str(path), (time.time() - 600, time.time() - 600))
        r, rows = self.report(rc=1)
        self.assertEqual((r['verdict'], rows['extra']['missing'], rows['extra']['indexed']), ('GAPS', 1, 1))

    def test_newer_file_is_pending_not_missing(self):
        self.session('a', ('user', 'quokka one'))
        self.run_cli('ingest')
        path = self.session('b', ('user', 'quokka two'))
        os.utime(str(path), (time.time() + 5, time.time() + 5))
        _, rows = self.report()
        self.assertEqual((rows['extra']['pending'], rows['extra']['missing']), (1, 0))

    def test_agent_that_is_not_indexed(self):
        self.session('a', ('user', 'quokka one'))
        chats = self.home / '.cursor' / 'chats' / 'x'
        chats.mkdir(parents=True)
        (chats / 'store.db').write_bytes(b'')
        self.run_cli('ingest')
        _, rows = self.report(rc=1)
        self.assertEqual(rows['cursor']['status'], 'NOT INDEXED (sqlite)')
        self.report('--ignore', 'cursor', rc=0)

    def test_compressed_and_not_understood_files(self):
        codex = self.home / '.codex' / 'sessions'
        codex.mkdir(parents=True)
        (codex / 'rollout-1.jsonl.zst').write_bytes(b'x')
        (self.sessions / 'odd.jsonl').write_text('{"who": "me", "said": "quokka"}\n', encoding='utf-8')
        self.run_cli('ingest')
        _, rows = self.report(rc=1)
        self.assertEqual((rows['codex']['unread'], rows['codex']['status']), (1, 'GAP'))
        self.assertEqual(rows['extra']['status'], 'NO TEXT')

    def test_offline_folder_and_nothing_to_judge(self):
        self.run_cli('ingest')
        self.assertEqual(self.report(rc=4)[0]['verdict'], 'CANNOT JUDGE')
        self.session('a', ('user', 'quokka one'))
        self.env['HOTMEM_ROOTS'] += os.pathsep + str(self.home / 'unplugged')
        self.run_cli('ingest')
        r, _ = self.report(rc=1)
        self.assertIn('OFFLINE', [row['status'] for row in r['rows']])


if __name__ == '__main__':
    unittest.main()
