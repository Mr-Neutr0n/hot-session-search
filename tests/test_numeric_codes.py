"""Short authentication codes must be masked without swallowing ordinary counters."""
import sqlite3

import hotmem
from helpers import HotmemTest


class NumericCodeTest(HotmemTest):
    def test_explicit_credentials_and_ordinary_numbers(self):
        code = '721' + '593'
        masked = (
            'OTP: %s', 'totp=%s', 'one-time code: %s',
            '"verification_code": "%s"', 'mfa-code=%s', '2fa code: %s',
            'accessToken=%s', 'api_key=%s', 'deploy --token %s --dry-run',
            'deploy --otp=%s', 'deploy --api-key %s',
        )
        for template in masked:
            with self.subTest(template=template):
                out = hotmem.mask_secrets(template % code)
                self.assertEqual(out, template % '[secret]')
                self.assertEqual(hotmem.mask_secrets(out), out)
        for template in ('port: %s', 'count: %s', 'id: %s', 'token: %s',
                         'key: %s', 'max_tokens: %s', 'deploy --port %s',
                         'deploy --token-limit %s', 'api_key_id=%s'):
            with self.subTest(template=template):
                self.assertEqual(hotmem.mask_secrets(template % code), template % code)

    def test_reingest_masks_old_numeric_code(self):
        code = '721' + '593'
        text = 'quokka verification_code: ' + code
        self.session('s', ('user', text))
        self.run_cli('ingest')
        con = sqlite3.connect(str(self.db))
        con.execute('UPDATE fts SET text = ?', (text,))
        con.execute("UPDATE meta SET value='4' WHERE key='index_version'")
        con.commit()
        con.close()
        self.assertIn(code.encode(), self.db.read_bytes())
        self.run_cli('ingest')
        self.assertNotIn(code, self.run_cli('search', 'quokka'))
        self.assertNotIn(code.encode(), self.db.read_bytes())
