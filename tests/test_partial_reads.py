"""Partial session files preserve healthy messages and report unreadable records."""
import json

from helpers import HotmemTest


class PartialReadTest(HotmemTest):
    def test_cut_line_and_bad_role_are_reported_until_repaired(self):
        path = self.session('partial', ('user', 'quokka healthy first'))
        good = path.read_text(encoding='utf-8')
        malformed = json.dumps({'type': 'user', 'message': {'role': ['user'], 'content': 'brokenrole'}})
        second = json.dumps({'role': 'assistant', 'content': 'wombat healthy second'})
        path.write_text(good + malformed + '\n' + second + '\n' + '{"role":"user","content":"cutword', encoding='utf-8')
        out = self.run_cli('ingest')
        self.assertIn('2 unreadable records in 1 session files', out)
        self.assertIn('partial.jsonl', out)
        self.assertIn('partial.jsonl', self.run_cli('search', 'quokka'))
        self.assertIn('partial.jsonl', self.run_cli('search', 'wombat'))
        self.run_cli('search', 'cutword', rc=4)
        report = json.loads(self.run_cli('coverage', '--json', rc=1))
        self.assertEqual(report['verdict'], 'GAPS')
        self.assertIn('2 unreadable records', self.run_cli('ingest'))
        path.write_text(good + second + '\n', encoding='utf-8')
        self.assertNotIn('unreadable records', self.run_cli('ingest'))
        self.run_cli('search', 'cutword', rc=1)
        self.run_cli('coverage', '--json')

