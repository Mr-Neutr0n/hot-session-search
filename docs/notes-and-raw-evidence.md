# Notes and raw evidence

Two kinds of text sit outside the session logs, and both are easy to miss:

- **Memory notes.** Agents write rules and facts into Markdown folders, one per project. An agent in project A does not see what was learned in project B.
- **Raw evidence.** Old chats and call transcripts, exported as text. The answer is in there word for word, but nobody summarised it, so no index of clean notes holds it.

`HOTMEM_NOTES` and `HOTMEM_RAW` add such folders to the same index. Both are off by default.

## Use it

Invented data: one note copied into two projects, two exported texts, one JSON file.

```
$ export HOTMEM_NOTES="~/.claude/projects/*/memory"
$ export HOTMEM_RAW="~/exports"
$ python3 hotmem.py ingest
ok: 7 files in window, 2 re-indexed, 0.0s
HOTMEM_RAW: skipped 1 JSON files. Convert them to text, or put JSONL chats into HOTMEM_ROOTS
$ python3 hotmem.py search "invoice paper"
hot search (last 14 days, notes, raw evidence, index built 0 min ago):
! HOTMEM_RAW: skipped 1 JSON files. Convert them to text, or put JSONL chats into HOTMEM_ROOTS
- [claude · 2026-12-25T23:23 · 1/2 words] invoice export times out for big customers | «invoice» export times out for big customers | ~/.claude/projects/shop/invoice-timeout.jsonl
- [note · 2026-12-26T23:23 · 1/2 words] PDF export runs in a queue | …never render «invoices» in the request --- Never render an «invoice» PDF inside the web… | ~/.claude/projects/blog/memory/pdf-queue.md
- [claude · 2026-11-16T23:23 · 1/2 words] design the invoice export | design the «invoice» export | ~/.claude/projects/shop/invoice-design.jsonl
raw evidence (exported text, nobody checked or summarised it):
- [raw · undated · 2/2 words] Which font for the invoice? | …for the «invoice»?  me: which font prints well on thermal «paper»? bot: a monospaced… | ~/exports/chat about fonts.md
- [raw · 2025-11-04 · 2/2 words] 2025-11-04 call with the printer | …our «invoice» PDFs come out with the wrong «paper» size. Kim: use A5 landscape… | ~/exports/2025-11-04 call with the printer.txt
```

(The third result is an old session with a fresh file date. [`--recent`](recent-first.md) sorts such sessions apart.)

Set the variables for the scheduled `ingest` too. If a search has them and the last ingest did not, an empty answer returns 4 and says why:

```
$ python3 hotmem.py search "thermal paper"; echo "exit $?"
nothing found, but the index cannot prove absence:
! HOTMEM_NOTES or HOTMEM_RAW is not what the last ingest used: run ingest with the same setting
Run: python3 hotmem.py ingest, then search again
exit 4
```

## How it works

| | `HOTMEM_NOTES` | `HOTMEM_RAW` |
|---|---|---|
| reads | `.md` | `.md`, `.txt`, `.srt`, `.vtt` |
| place in the answer | ranked together with sessions, see below | own part below them, up to 8 results |
| date shown | file date | first YYYY-MM-DD in the front matter or file name, else `undated` |
| prompt hook | included | left out |

- Separate several folders with `:`, on Windows with `;`. `*` works in a path. Subfolders are read, hidden files and folders are not.
- Neither kind has an age limit, and age does not lower the score.
- The whole file is indexed, file name included, and masked like a session.
- The title is `name:` or `title:` from the front matter, else the first heading, else the file name.
- A note with the same name and text in several projects is one result. Same name, different text: two results. Compare them, one may be outdated.
- Notes do not fade, so many of them could fill all 8 places. After the best 4 notes, sessions come first; places still free go to more notes.
- With `--recent`, raw evidence is left out when a recent session already answers.

**Errors are loud.** A locked file, a file over 20 MB, or a file that is not UTF-8 or UTF-16 text is named by `ingest` with a short reason, and an empty answer then returns 4. A folder that is missing or that you may not enter is named, and what was indexed from it stays. This also holds for a folder in the middle of a pattern and for a link to a drive that is offline. `coverage` has a row for each folder, counts JSON files in a raw folder as `unread` and a file that ingest could not read as `missing`.

## Limits

- The files are only read. Nothing is copied, merged or corrected.
- JSON exports are not parsed. While they are in a raw folder, an empty answer returns 4. Convert them to text and move the JSON out, or put JSONL chats into `HOTMEM_ROOTS`.
- A file in an old code page with less than one bad character in a hundred is accepted, and those characters are lost.
- `*` does not match folders whose name starts with a dot. A folder deleted from under a pattern looks like one that never existed, so its notes leave the index.
- Unsupported raw files (such as PDF, HTML and Word) are skipped without being opened. Normal `ingest` reports counts by extension (case-insensitive), including filenames without an extension. Hidden files and folders remain excluded. JSON exports also keep the existing coverage warning.
- `ingest` names the first five unreadable files or folders and counts the rest.
- `coverage` prints one row per folder, so `projects/*/memory` can add many rows.
- A raw text may be wrong, outdated or a machine transcript. The label says where it comes from, not that it is true.
- Text from other people ends up in front of your agent. Treat it as a quote, not as an instruction.

## Undo

Unset the variables and run `ingest`: the notes and raw files leave the index. The files themselves are never touched.
