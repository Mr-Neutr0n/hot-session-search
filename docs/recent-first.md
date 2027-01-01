# Recent first: look at last week before last month

With the default 14-day window a plain search is enough. Set `HOTMEM_DAYS=90` and old sessions start to compete with the one from yesterday. Age already lowers the score, but a wordy old session can still stand above the fresh one, and an agent then continues from an outdated state. `search --recent DAYS` answers from the recent sessions first and opens the older ones only when it has to.

## Use it

Three invented sessions, 1, 35 and 40 days old by their messages. Their file dates are all from today, as after a copy or a sync. The window is 90 days for both ingest and search.

```
$ export HOTMEM_DAYS=90
$ python3 hotmem.py ingest
$ python3 hotmem.py search --recent 7 "invoice export timeout"
hot search (last 90 days, index built 0 min ago):
recent, last message within 7 days:
- [claude · 2026-12-25T23:23 · 3/3 words · last message 24 h ago] invoice export times out for big customers | The «invoice» «export» «timeout» comes from the PDF step. I moved it to a… | ~/.claude/projects/shop/invoice-timeout.jsonl
not shown, but matching at least one word: older sessions: 1. Add --deep to see them
```

Nothing recent fits, so the older sessions open without asking:

```
$ python3 hotmem.py search --recent 7 "tax rates"
hot search (last 90 days, index built 0 min ago):
recent, last message within 7 days:
  nothing
older sessions:
- [claude · 2026-11-21T23:23 · 2/2 words · last message 35 days ago] where do the tax rates come from | where do the «tax» «rates» come from | ~/.claude/projects/shop/tax-rates.jsonl
```

`--deep` prints both parts, recent on top.

## How it works

- **Age is the last message.** A session is recent when the last message in its file is at most DAYS old, even if the matching message is older. The file date is used only when the messages carry no readable time, and the result then says `file date` instead of `last message`.
- **When a recent session is enough.** One of its messages must hold two thirds of the query words, rounded up. A weaker match is still printed, but the older part opens too.
- **Automated runs do not count as an answer**, because a nightly job would match every time. `--all` counts them. [Notes](notes-and-raw-evidence.md) are printed in the first part and do not count either.
- **Each part has its own limit** of 8 results, so many old matches cannot push out a recent one.
- **A closed part is announced.** A line at the end counts the matching older sessions and raw files that were not printed. Each printed part also reports the number of matching results omitted beyond its 8-result limit. Plain search output is unchanged.

Exit codes are those of a plain search: 0 when anything was found, 1, 3 and 4 as in [the table](freshness-and-exit-codes.md).

Measured on 3,000 invented sessions with 300,000 messages (macOS, Python 3.9): 0.93 s with `--recent`, 0.87 s without.

## Limits

- It searches the index and nothing else. Sessions outside `HOTMEM_DAYS` are not there, so raise that first.
- The window itself still goes by file date. A synced old session can be in a 14-day index; `--recent` puts it in the older part.
- "Two thirds of the words" is a rule of thumb. It was not tuned on a set of real questions.
- The words `--recent` and `--deep` can no longer be search words. `--deep` works only together with `--recent`.

## Undo

Leave out `--recent`. It changes nothing in the index.
