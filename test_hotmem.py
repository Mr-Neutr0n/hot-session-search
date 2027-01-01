"""Tests for hotmem.py. Stdlib unittest, no network: python -m unittest"""
import importlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class HotmemCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.sessions = self.tmp / 'sessions'
        self.sessions.mkdir()
        (self.tmp / 'db').mkdir()
        self.env = dict(os.environ, HOTMEM_DB=str(self.tmp / 'db' / 'hotmem.db'),
                        HOTMEM_ROOTS=str(self.sessions), HOME=str(self.tmp / 'home'),
                        USERPROFILE=str(self.tmp / 'home'))

    def write_session(self, name, messages):
        lines = []
        for i, (role, text) in enumerate(messages):
            lines.append(json.dumps({'type': role, 'sessionId': name,
                                     'timestamp': '2026-12-01T10:%02d:00Z' % i,
                                     'message': {'role': role, 'content': text}}))
        (self.sessions / (name + '.jsonl')).write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def run_cli(self, *args, rc=0):
        p = subprocess.run([sys.executable, str(HERE / 'hotmem.py'), *args], env=self.env,
                           capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(p.returncode, rc, p.stderr)
        return p.stdout


class TestSearchUsage(HotmemCase):
    def test_query_validation_precedes_index_lookup(self):
        for args in [("--all",), ("--recent=7", "--deep"), ("... ",)]:
            with self.subTest(args=args):
                self.assertIn("no searchable words", self.run_cli("search", *args, rc=2))
        self.assertIn("no index", self.run_cli("search", "invoice", rc=3))


class TestLongMessages(HotmemCase):
    def test_word_after_the_first_4000_chars_is_found(self):
        # the reproduction from issue #3: 4845 chars, the unique word only at the tail
        text = 'Use helm. ' + 'filler word ' * 400 + 'the zanzibar marker is at the tail'
        self.assertGreater(len(text), 4000)
        self.write_session('long', [('user', 'how do I deploy'), ('assistant', text)])
        self.run_cli('ingest')
        self.assertIn('long.jsonl', self.run_cli('search', 'zanzibar'))
        self.assertIn('long.jsonl', self.run_cli('search', 'helm'))

    def test_chunks_are_cut_between_words(self):
        sys.path.insert(0, str(HERE))
        hotmem = importlib.import_module('hotmem')
        words = ['word%04d' % i for i in range(2000)]
        chunks = hotmem._chunks(' '.join(words))
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= hotmem.MAX_TEXT for c in chunks))
        self.assertEqual(' '.join(chunks).split(), words)

    def test_secret_straddling_a_chunk_boundary_is_still_masked(self):
        secret = 'sk-' + 'A' * 40
        text = 'x' * 3990 + ' ' + secret + ' tail'
        self.write_session('sec', [('user', 'hello there'), ('assistant', text)])
        self.run_cli('ingest')
        self.assertNotIn('AAAAAAAAAAAA', self.run_cli('search', 'AAAAAAAAAAAAAAAAAAAA', rc=1))

    def test_chunk_cap_is_enforced(self):
        sys.path.insert(0, str(HERE))
        hotmem = importlib.import_module('hotmem')
        chunks = hotmem._chunks('word ' * (hotmem.MAX_TEXT * hotmem.MAX_CHUNKS))
        self.assertEqual(len(chunks), hotmem.MAX_CHUNKS)

    def test_short_message_is_one_chunk_and_title_is_unchanged(self):
        self.write_session('short', [('user', 'first line of the question\nsecond line'),
                                     ('assistant', 'a short answer about quokka')])
        self.run_cli('ingest')
        out = self.run_cli('search', 'quokka')
        self.assertIn('first line of the question', out)
        self.assertIn('short.jsonl', out)


class TestUpgradeAndCrowding(HotmemCase):
    def test_index_built_before_chunking_is_rebuilt(self):
        text = 'Use helm. ' + 'filler word ' * 400 + 'the zanzibar marker is at the tail'
        self.write_session('long', [('user', 'how do I deploy'), ('assistant', text)])
        self.run_cli('ingest')
        # pretend the index was built by the truncating version: stale rows, no index_version
        import sqlite3
        con = sqlite3.connect(self.env['HOTMEM_DB'])
        con.execute("DELETE FROM meta WHERE key='index_version'")
        con.execute("DELETE FROM fts WHERE rowid IN (SELECT rid FROM rows)")
        con.execute("DELETE FROM rows")
        con.execute("INSERT INTO rows(rid, path, source, session, role, ts, title) SELECT 1, path, source, 'long', 'assistant', '', '' FROM files")
        con.execute("INSERT INTO fts(rowid, text) VALUES(1, 'Use helm.')")
        con.commit()
        con.close()
        self.assertNotIn('long.jsonl', self.run_cli('search', 'zanzibar', rc=4))
        self.run_cli('ingest')                       # file is unchanged, but the index is old
        self.assertIn('long.jsonl', self.run_cli('search', 'zanzibar'))

    def test_one_session_with_many_chunks_does_not_hide_others(self):
        big = ' '.join(['quokka'] * 3000)             # 18000 chars -> 5 chunks per message, all matching
        self.write_session('big', [('assistant', big)] * 100)
        self.write_session('small', [('assistant', 'one short quokka note')])
        self.run_cli('ingest')
        out = self.run_cli('search', 'quokka')
        self.assertIn('small.jsonl', out)
        self.assertIn('big.jsonl', out)

    def test_cap_keeps_the_best_age_decayed_hit_of_a_session(self):
        import time
        old = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(time.time() - 13 * 86400))
        new = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime())
        lines = [json.dumps({'type': 'assistant', 'sessionId': 's', 'timestamp': old,
                             'message': {'role': 'assistant', 'content': 'quokka ' * 30}}) for _ in range(10)]
        lines.append(json.dumps({'type': 'assistant', 'sessionId': 's', 'timestamp': new,
                                 'message': {'role': 'assistant',
                                             'content': 'quokka recent details ' + 'filler ' * 40}}))
        (self.sessions / 's.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        self.run_cli('ingest')
        self.assertIn('recent details', self.run_cli('search', 'quokka'))

    def load_hotmem(self):
        os.environ.update(HOTMEM_DB=self.env['HOTMEM_DB'], HOTMEM_ROOTS=self.env['HOTMEM_ROOTS'])
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ('HOTMEM_DB', 'HOTMEM_ROOTS')])
        sys.path.insert(0, str(HERE))
        self.addCleanup(sys.path.remove, str(HERE))
        sys.modules.pop('hotmem', None)
        return importlib.import_module('hotmem')

    def test_snippets_are_read_in_the_candidate_snapshot(self):
        import sqlite3
        self.write_session('s', [('assistant', 'quokka note one'), ('assistant', 'quokka note two')])
        self.run_cli('ingest')
        hotmem = self.load_hotmem()
        seen = {}
        real = hotmem.heapq.nlargest

        def between_candidates_and_snippets(*a, **kw):
            other = sqlite3.connect(self.env['HOTMEM_DB'], timeout=0)
            try:
                other.execute('DELETE FROM rows')
                other.commit()
                seen['deleted'] = True
            except sqlite3.OperationalError:
                seen['deleted'] = False                  # the search still holds its read transaction
            finally:
                other.close()
            return real(*a, **kw)

        hotmem.heapq.nlargest = between_candidates_and_snippets
        self.addCleanup(setattr, hotmem.heapq, 'nlargest', real)
        hits, _ = hotmem.search('quokka')
        self.assertFalse(seen['deleted'])
        self.assertEqual(len(hits), 1)

    def test_snippets_are_computed_only_for_returned_sessions(self):
        for i in range(6):
            self.write_session('s%d' % i, [('assistant', 'quokka note %d' % i)])
        self.run_cli('ingest')
        hotmem = self.load_hotmem()
        statements = []
        real = hotmem.connect

        def traced():
            con = real()
            con.set_trace_callback(statements.append)
            return con

        hotmem.connect = traced
        self.addCleanup(setattr, hotmem, 'connect', real)
        hits, _ = hotmem.search('quokka', n=2)
        self.assertEqual(len(hits), 2)
        self.assertEqual(sum('snippet(' in s for s in statements), 2)

    def test_timestamps_of_chunks_are_parsed_once(self):
        big = ' '.join(['quokka'] * 3000)             # several chunks share one timestamp
        self.write_session('big', [('assistant', big)])
        self.run_cli('ingest')
        hotmem = self.load_hotmem()
        hotmem._ts_epoch.cache_clear()
        hotmem.search('quokka')
        info = hotmem._ts_epoch.cache_info()
        self.assertEqual(info.misses, 1)
        self.assertGreater(info.hits, 1)


class TestFreshInstall(HotmemCase):
    def test_ingest_creates_missing_index_directory(self):
        # issue #1: HOTMEM_DB in a directory that does not exist yet
        db = self.tmp / 'fresh' / 'nested' / 'hotmem.db'
        self.env['HOTMEM_DB'] = str(db)
        self.write_session('s1', [('user', 'hello zanzibar world')])
        self.run_cli('ingest')
        self.assertTrue(db.exists())
        self.assertFalse(Path(str(db) + '.lock').exists())
        self.assertIn('s1.jsonl', self.run_cli('search', 'zanzibar'))


class TestAntigravity(HotmemCase):
    def transcript(self, uuid, cli=False):
        root = Path('.gemini') / ('antigravity-cli' if cli else 'antigravity') / 'brain'
        return self.tmp / 'home' / root / uuid / '.system_generated' / 'logs'

    def rows(self):
        con = sqlite3.connect(self.env['HOTMEM_DB'])
        try:
            return con.execute('SELECT role, ts, session FROM rows ORDER BY rid').fetchall()
        finally:
            con.close()

    def test_transcript_messages_timestamps_and_masking(self):
        uuid = '11111111-2222-3333-4444-555555555555'
        logs = self.transcript(uuid)
        logs.mkdir(parents=True)
        secret = 'sk-' + 'A' * 40
        old = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 20 * 86400))
        lines = [
            {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'status': 'done',
             'created_at': old, 'content': 'quokka antigravity plan ' + secret},
            {'step_index': 1, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'done',
             'created_at': '2026-12-02T23:01:10Z', 'content': 'antigravity planner chose mangos'},
            {'step_index': 2, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'done',
             'created_at': '2026-12-02T23:01:20Z'},                    # tool-only step: no content
            {'step_index': 3, 'source': 'TOOL', 'type': 'TOOL_RESULT', 'status': 'done',
             'created_at': '2026-12-02T23:01:30Z', 'content': 'zanzibar tool output'},
        ]
        (logs / 'transcript.jsonl').write_text('\n'.join(map(json.dumps, lines)) + '\n', encoding='utf-8')
        full = dict(lines[0], content='wombat duplicate of the whole transcript')
        (logs / 'transcript_full.jsonl').write_text(json.dumps(full) + '\n', encoding='utf-8')
        self.run_cli('ingest')

        out = self.run_cli('search', 'antigravity')
        self.assertIn('[antigravity · ' + old[:16], out)
        self.assertIn('mangos', self.run_cli('search', 'mangos'))
        self.assertNotIn('AAAAAAAAAAAA', out)
        self.assertNotIn(secret.encode(), Path(self.env['HOTMEM_DB']).read_bytes())
        self.assertNotIn('transcript_full.jsonl', out)
        self.assertNotIn('wombat', out)
        self.assertNotIn('zanzibar', out)
        self.assertEqual(self.rows(), [('user', old, uuid),
                                       ('assistant', '2026-12-02T23:01:10Z', uuid)])
        # the age comes from created_at, not from the fresh file's mtime
        out = self.run_cli('search', '--recent', '3', 'quokka')
        self.assertIn('older sessions:', out)
        self.assertIn('last message', out)
        self.assertNotIn('file date', out)

    def test_antigravity_cli_brain_root_is_indexed(self):
        uuid = '22222222-3333-4444-5555-666666666666'
        logs = self.transcript(uuid, cli=True)
        logs.mkdir(parents=True)
        created = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3600))
        line = {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'status': 'done',
                'created_at': created, 'content': 'quokka cli brain note'}
        (logs / 'transcript.jsonl').write_text(json.dumps(line) + '\n', encoding='utf-8')
        self.run_cli('ingest')
        out = self.run_cli('search', 'quokka cli')
        self.assertIn('[antigravity · ' + created[:16], out)
        self.assertIn('transcript.jsonl', out)
        self.assertEqual(self.rows(), [('user', created, uuid)])


class TestCursor(HotmemCase):
    def test_agent_transcript_messages_and_file_age(self):
        uuid = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
        folder = self.tmp / 'home' / '.cursor' / 'projects' / 'demo' / 'agent-transcripts' / uuid
        folder.mkdir(parents=True)
        path = folder / (uuid + '.jsonl')
        lines = [
            {'role': 'user', 'message': {'content': [{'type': 'text', 'text': 'quokka cursor question'}]}},
            {'role': 'assistant', 'message': {'content': [
                {'type': 'text', 'text': 'cursor answer about pineapples'},
                {'type': 'tool_use', 'name': 'read_file', 'input': {'path': 'zanzibar'}}]}},
            {'message': {'content': [{'type': 'text', 'text': 'wombat without a role'}]}},
        ]
        path.write_text('\n'.join(map(json.dumps, lines)) + '\n', encoding='utf-8')
        # settings next to the transcripts are .json and must not be indexed
        mcps = self.tmp / 'home' / '.cursor' / 'projects' / 'demo' / 'mcps'
        mcps.mkdir()
        (mcps / 'chat.json').write_text(json.dumps({'role': 'user', 'content': 'xylophone settings'}), encoding='utf-8')
        three_days = time.time() - 3 * 86400
        os.utime(str(path), (three_days, three_days))
        self.run_cli('ingest')

        out = self.run_cli('search', '--recent', '4', 'quokka cursor')
        self.assertIn('[cursor ·', out)
        self.assertIn(uuid + '.jsonl', out)
        self.assertIn('file date 3 days ago', out)
        self.assertIn('pineapples', self.run_cli('search', 'pineapples'))
        self.run_cli('search', 'zanzibar', rc=1)
        self.run_cli('search', 'wombat', rc=1)
        self.run_cli('search', 'xylophone', rc=1)
        con = sqlite3.connect(self.env['HOTMEM_DB'])
        try:
            rows = con.execute('SELECT role, ts, session FROM rows ORDER BY rid').fetchall()
        finally:
            con.close()
        self.assertEqual(rows, [('user', '', uuid), ('assistant', '', uuid)])


if __name__ == '__main__':
    unittest.main()
