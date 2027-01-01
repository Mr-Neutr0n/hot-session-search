"""Skipped raw-file extensions are counted without exposing file names."""
from helpers import HotmemTest


class SkippedRawExtensions(HotmemTest):
    def test_counts_per_extension(self):
        raw = self.home / 'exports'
        raw.mkdir()
        self.env['HOTMEM_RAW'] = str(raw)
        for name in ('a.PDF', 'b.pdf', 'page.html', 'book.docx', 'README',
                     'chat.json', 'trace.jsonl.gz', '.hidden.pdf', 'indexed.txt'):
            (raw / name).write_text('quokka synthetic data', encoding='utf-8')
        hidden = raw / '.hidden'
        hidden.mkdir()
        (hidden / 'other.pdf').touch()
        out = self.run_cli('ingest')
        self.assertIn("'.pdf': 2", out)
        self.assertIn("'.html': 1", out)
        self.assertIn("'.docx': 1", out)
        self.assertIn("'.json': 1", out)
        self.assertIn("'.jsonl.gz': 1", out)
        self.assertIn('(no extension): 1', out)
        self.assertNotIn("'.txt':", out)
        self.assertNotIn('a.PDF', out)
        self.assertIn('indexed.txt', self.run_cli('search', 'quokka'))
        self.assertIn("'.pdf': 2", self.run_cli('ingest'))
