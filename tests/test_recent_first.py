"""search --recent: new sessions first, old ones only when asked or when nothing recent fits."""
import json
import os
import time
import unittest

from helpers import HotmemTest

DAY = 24


class RecentFirstTest(HotmemTest):
    def make(self):
        """One session from today and one from ten days ago, both with file dates of today, as after a sync."""
        self.session('new', ('user', 'quokka invoice export fails'), age_hours=2)
        self.session('old', ('user', 'quokka invoice design'), age_hours=10 * DAY)
        self.run_cli('ingest')

    def test_a_recent_answer_hides_older_sessions_and_says_so(self):
        """Guards the point of the option, and that nothing is left out without a word."""
        self.make()
        out = self.run_cli('search', '--recent', '3', 'quokka invoice')
        self.assertIn('new.jsonl', out)
        self.assertNotIn('old.jsonl', out)
        self.assertIn('at least one word: older sessions: 1. Add --deep', out)
        self.assertIn('last message 2 h ago', out)

    def test_deep_shows_both_with_the_recent_part_on_top(self):
        self.make()
        out = self.run_cli('search', '--recent', '3', '--deep', 'quokka invoice')
        self.assertIn('old.jsonl', out)
        self.assertLess(out.index('new.jsonl'), out.index('older sessions:'))
        self.assertLess(out.index('older sessions:'), out.index('old.jsonl'))
        self.assertNotIn('not shown', out)

    def test_older_sessions_open_when_nothing_recent_fits(self):
        """A recent session with one word of three is not an answer; it must not hide the old one that is."""
        self.make()
        out = self.run_cli('search', '--recent', '3', 'quokka invoice design')      # new holds 2 of 3: enough
        self.assertNotIn('old.jsonl', out)
        out = self.run_cli('search', '--recent', '3', 'quokka design pictures')     # new holds 1 of 3: not enough
        self.assertIn('old.jsonl', out)
        self.session('other', ('user', 'wombat topic'), age_hours=9 * DAY)
        self.run_cli('ingest')
        out = self.run_cli('search', '--recent', '3', 'wombat')
        self.assertIn('  nothing\n', out)
        self.assertIn('other.jsonl', out)

    def test_an_automated_run_is_not_an_answer(self):
        self.session('nightly', ('user', 'quokka invoice check'), first={'entrypoint': 'sdk-cli', 'turnOrigin': 'sdk'})
        self.session('old', ('user', 'quokka invoice design'), age_hours=10 * DAY)
        self.run_cli('ingest')
        self.assertIn('old.jsonl', self.run_cli('search', '--recent', '3', 'quokka invoice'))
        self.assertNotIn('old.jsonl', self.run_cli('search', '--all', '--recent', '3', 'quokka invoice'))

    def test_age_is_the_last_message_not_the_matching_one_and_not_the_file(self):
        lines = [{'role': 'user', 'content': text, 'sessionId': 'long', 'timestamp':
                  time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - days * 86400))}
                 for text, days in (('quokka invoice', 12), ('thanks, all done', 1))]
        path = self.sessions / 'long.jsonl'
        path.write_text('\n'.join(map(json.dumps, lines)), encoding='utf-8')
        os.utime(str(path), (time.time() - 6 * 86400,) * 2)
        self.run_cli('ingest')
        out = self.run_cli('search', '--recent', '3', 'quokka invoice')
        self.assertNotIn('older sessions:', out)
        self.assertIn('last message 24 h ago', out)

    def test_without_timestamps_the_file_date_is_used_and_named(self):
        path = self.sessions / 'bare.jsonl'
        path.write_text(json.dumps({'role': 'user', 'content': 'quokka invoice'}), encoding='utf-8')
        self.run_cli('ingest')
        self.assertIn('file date 0 min ago', self.run_cli('search', '--recent', '3', 'quokka'))

    def test_many_better_old_sessions_do_not_push_the_recent_one_out(self):
        """Each part is cut on its own: with one shared cut the recent session would never be seen."""
        for i in range(30):
            self.session('old%d' % i, ('user', 'quokka quokka'), age_hours=5 * DAY)
        self.session('new', ('user', 'quokka ' + 'unrelated words here ' * 60))
        self.run_cli('ingest')
        self.assertIn('new.jsonl', self.run_cli('search', '--recent', '3', '--deep', 'quokka'))

    def test_printed_recent_group_reports_omitted_matches(self):
        """Guards against silently truncating a group or changing plain output."""
        for i in range(12):
            self.session('recent%d' % i, ('user', 'quokka invoice %d' % i))
        for i in range(10):
            self.session('older%d' % i, ('user', 'quokka invoice %d' % i), age_hours=5 * DAY)
        self.run_cli('ingest')
        out = self.run_cli('search', '--recent', '3', 'quokka invoice')
        self.assertEqual(sum(line.startswith('- [') for line in out.splitlines()), 8)
        self.assertIn('4 more matching sessions', out)
        deep = self.run_cli('search', '--recent', '3', '--deep', 'quokka invoice')
        self.assertLess(deep.index('4 more matching sessions'), deep.index('older sessions:'))
        self.assertIn('2 more matching sessions', deep)
        self.assertNotIn('more matching sessions', self.run_cli('search', 'quokka invoice'))

    def test_exit_codes_and_the_plain_search_stay(self):
        self.make()
        plain = self.run_cli('search', 'quokka invoice')
        self.assertIn('new.jsonl', plain)
        self.assertIn('old.jsonl', plain)
        self.assertNotIn('last message', plain)
        self.run_cli('search', '--recent', '3', 'wombat', rc=1)
        for bad in (['--recent', 'quokka'], ['quokka', '--recent'], ['--deep', 'quokka'], ['--recent', '3']):
            self.run_cli('search', *bad, rc=2)

    def test_one_unreadable_time_does_not_hide_the_readable_ones(self):
        """'unknown' sorts after every date, so an old session looked as fresh as its file."""
        lines = [{'role': 'user', 'content': 'wombat', 'timestamp': t} for t in ('2020-01-01T00:00:00Z', 'unknown')]
        (self.sessions / 'mixed.jsonl').write_text('\n'.join(map(json.dumps, lines)), encoding='utf-8')
        self.run_cli('ingest')
        out = self.run_cli('search', '--recent', '3', 'wombat')
        self.assertLess(out.index('older sessions:'), out.index('mixed.jsonl'))
        self.assertNotIn('file date', out)

    def test_the_equals_form_is_an_option_and_not_a_search_word(self):
        self.make()
        self.assertIn('within 3 days', self.run_cli('search', '--recent=3', 'quokka'))
        self.run_cli('search', '--recent=soon', 'quokka', rc=2)


if __name__ == '__main__':
    unittest.main()
