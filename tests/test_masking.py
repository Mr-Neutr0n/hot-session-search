"""Secrets must not reach the index file. Fake keys are assembled at run time so scanners do not flag this file."""
import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

import hotmem
from helpers import HotmemTest

BODY = 'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8'
SECRETS = {
    'model key': 'sk-' + BODY,
    **{f'GitHub {prefix} token': prefix + '_' + BODY for prefix in ('ghp', 'gho', 'ghs', 'ghu', 'ghr')},
    'model hub token': 'hf_' + BODY,
    'payment secret': 'sk_live_' + BODY,
    'payment restricted key': 'rk_live_' + BODY,
    'temporary cloud key id': 'ASIA' + 'Q1W2E3R4T5Y6U7I8',
    'chat platform token': 'xoxa-' + BODY,
    'generic private key': '-----BEGIN PRIVATE KEY-----\n' + BODY + '\n-----END PRIVATE KEY-----',
    'cloud key id': 'AKIA' + 'Q1W2E3R4T5Y6U7I8',
    'chat bot token': '123456789' + ':AA' + BODY,
    'jwt': 'eyJhbGciOiJIUzI1' + '.eyJzdWIiOiIxMjM0' + '.' + BODY,
    'private key': '-----BEGIN RSA PRIVATE KEY-----\n' + BODY + '\n-----END RSA PRIVATE KEY-----',
    'no known prefix': BODY + BODY[::-1],
}
NAMED = {
    'password: %s': 'hunter2horse',
    'DB_PASSWORD="%s"': 'hunter2horse',
    'export access_token=%s': 'deadbeefdeadbeef',
    'deploy --token %s --dry-run': 'deadbeefdeadbeef',
    'Authorization: Bearer %s': 'abc123def456ghi789',
    'Bearer %s': 'abc123def456ghi789',
    'bAsIc %s': 'abc123def456ghi789',
    '--password %s': 'hunter2horse',
    'postgres://app:%s@db.example.com/shop': 'hunter2horse',
    'https://files.example.com/x?signature=%s&n=1': 'deadbeefdeadbeef',
    'redis://:%s@cache.example.com:6379': 'hunter2horse',
    'password=%s now': '12345678',                                     # all digits is still a password
    'password: %s': '1234-hunter',
    'token=%s': '12345678-hunter',
    'password: "%s"': 'correct horse battery',
    '{"password": "%s"}': 'ab&cd,efgh',
    '**Password:** %s': 'hunter2horse',
    'AWS_SECRET_ACCESS_KEY=%s': 'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY',     # the example key from the AWS docs
    '"SecretAccessKey": "%s"': 'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY',
    '"accessToken": "%s"': 'opaque99value',
    'clientSecret: %s': 'opaque99value',
    'SHOP_SECRET_KEY=%s': 'opaque99value',
    'PAYMENTS_KEY=%s': 'opaque99value',
    'DB_PASS=%s': 'hunter2horse',
}
KEPT = [
    'max_tokens: 4000 and token: 4000',
    'fixed in commit 3f786850e387550fdab836ed7e6dc881de23001b',
    'session 1b4e28ba-2fa1-4d3b-a3f5-ef19b5a7633b is done',
    'see src/components/checkout/PaymentMethodSelectorContainer.test.tsx',
    'password = get_password(user)',
    'the token bucket limits requests',
    'import hf_hub_download',
    'token: `4000`, token: "4000", (token: 4000).',
    'sorted(rows, key=lambda r: r.id) and cache_key=user_profile',
]


class MaskingTest(HotmemTest):
    def test_known_and_random_keys_are_masked(self):
        for name, secret in SECRETS.items():
            with self.subTest(name):
                out = hotmem.mask_secrets('before %s after' % secret)
                self.assertNotIn(BODY[:20], out)
                self.assertIn('[secret]', out)
                self.assertTrue(out.startswith('before ') and out.endswith(' after'), out)

    def test_named_secrets_are_masked_by_name(self):
        for template, value in NAMED.items():
            with self.subTest(template):
                self.assertEqual(hotmem.mask_secrets(template % value), template % '[secret]')

    def test_bearer_and_basic_are_masked_after_rule_reordering(self):
        # Adding a named separator rule ahead of Bearer/Basic must not skip those secrets.
        rules = hotmem.NAMED_SECRETS[1:] + hotmem.NAMED_SECRETS[:1]
        with patch.object(hotmem, 'NAMED_SECRETS', rules):
            for prefix in ('Bearer', 'bAsIc'):
                with self.subTest(prefix=prefix):
                    text = prefix + ' ' + 'abc123' + 'def456ghi789'
                    self.assertEqual(hotmem.mask_secrets(text), prefix + ' [secret]')

    def test_ordinary_text_is_kept(self):
        for text in KEPT:
            with self.subTest(text):
                self.assertEqual(hotmem.mask_secrets(text), text)

    def test_secret_is_not_in_the_index_file_even_after_an_upgrade(self):
        secret = 'hunter2horse'
        self.session('s', ('user', 'quokka staging password: ' + secret))
        self.run_cli('ingest')
        self.assertNotIn(secret.encode(), self.db.read_bytes())
        con = sqlite3.connect(str(self.db))          # what version 1.0 would have stored
        con.execute('UPDATE fts SET text = ?', ('quokka staging password: ' + secret + ' filler' * 20000,))
        con.execute("UPDATE meta SET value='2' WHERE key='index_version'")
        con.commit()
        con.close()
        self.assertIn(secret.encode(), self.db.read_bytes())
        self.assertNotIn(secret, self.run_cli('search', 'quokka'))     # masked on output before the re-ingest
        self.run_cli('ingest')
        self.assertNotIn(secret.encode(), self.db.read_bytes())
        con = sqlite3.connect(str(self.db))          # free pages could still hold old text on some SQLite builds
        self.assertEqual(con.execute('PRAGMA freelist_count').fetchone()[0], 0)
        con.close()

    def test_all_known_formats_are_absent_after_reindexing(self):
        text = 'quokka synthetic keys\n' + '\n'.join(SECRETS.values())
        self.session('s', ('user', text))
        self.run_cli('ingest')
        for name, secret in SECRETS.items():
            with self.subTest(name=name):
                self.assertNotIn(secret.encode(), self.db.read_bytes())
        with closing(sqlite3.connect(str(self.db))) as con, con:
            con.execute('UPDATE fts SET text = ?', (text,))
            con.execute("UPDATE meta SET value='2' WHERE key='index_version'")
        self.run_cli('ingest')
        for name, secret in SECRETS.items():
            with self.subTest(name=name):
                self.assertNotIn(secret.encode(), self.db.read_bytes())
        with closing(sqlite3.connect(str(self.db))) as con, con:
            self.assertEqual(con.execute('PRAGMA freelist_count').fetchone()[0], 0)
            self.assertIn('[secret]', con.execute('SELECT text FROM fts').fetchone()[0])

    def test_compaction_is_repeated_when_it_was_interrupted(self):
        self.session('s', ('user', 'quokka notes'))
        self.run_cli('ingest')
        con = sqlite3.connect(str(self.db))
        con.execute("UPDATE meta SET value='2' WHERE key='index_version'")
        con.commit()
        con.close()
        die = '''
import os, hotmem
real = hotmem.connect
def connect():
    con = real()
    con.set_trace_callback(lambda sql: os._exit(9) if sql.startswith('VACUUM') else None)
    return con
hotmem.connect = connect
hotmem.ingest()
'''
        self.run_cli(code=die, rc=9)
        con = sqlite3.connect(str(self.db))
        self.assertEqual(con.execute("SELECT value FROM meta WHERE key='compact'").fetchall(), [('1',)])
        con.close()

    def test_title_is_masked(self):
        self.session('s', ('user', 'quokka api_key=' + SECRETS['model key']))
        self.run_cli('ingest')
        self.assertNotIn(BODY[:20], self.run_cli('search', 'quokka'))
        self.assertNotIn(BODY[:20], json.dumps(hotmem.parse_file(self.sessions / 's.jsonl')))


if __name__ == '__main__':
    unittest.main()
