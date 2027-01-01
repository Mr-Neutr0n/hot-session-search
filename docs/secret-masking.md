# Secret masking

People paste passwords into agent chats, and agents print tokens. A search index copies that text into one more file, and the hook puts snippets into new sessions. hotmem.py replaces secrets with `[secret]` before the text enters the index.

## See it

An invented session contains `DB_PASSWORD=correct-horse-battery`:

```
$ python3 hotmem.py search "staging migration"
hot search (last 14 days, index built 0 min ago):
- [claude · 2026-12-24T20:26 · 2/2 words] connect to staging, DB_PASSWORD=[secret] and run the migration | connect to «staging», DB_PASSWORD=[secret] and run the «migration» | ~/.claude/projects/shop/staging.jsonl
```

There is nothing to switch on.

## What is masked

1. **Known shapes**: common model, code host, cloud, chat and package registry tokens, JWTs, PEM private key blocks.
2. **Named values**: `password: ...`, `"accessToken": "..."`, `AWS_SECRET_ACCESS_KEY=...`, `DB_PASS=...`, `--api-key ...`, `Bearer ...`, `?signature=...`, `scheme://user:password@host`. The name decides, so a weak or purely hexadecimal value is masked too. A quoted value is masked up to the closing quote, spaces included. Counters (`token: 4000`), booleans and function calls are left alone.
3. **Random-looking runs**: 40 or more characters containing a piece that switches between digits, lower case and upper case the way generated keys do.

Paths, UUIDs and 40-character git hashes stay searchable.

## How it works

`mask_secrets()` runs on the whole message before it is split into rows, so a key cannot survive by lying across a cut. Titles are taken from the masked text.

The first `ingest` after an upgrade from 1.0 reads every file again and then compacts the database, because deleted text can stay in free pages of a SQLite file. Until that ingest has run, search results are masked on output.

## Limits

- This is a filter, not a guarantee. It misses a password in plain prose ("the password is swordfish"), short codes, without an explicit authentication label, and keys without a name or a known prefix that are shorter than 40 characters.
- Without quotes only the first word of a passphrase is masked. A numeric value of up to 9 digits is masked after `password:` and similar names. Four-to-nine-digit codes are also masked after explicit authentication fields (such as `otp`, `verification_code`, `accessToken` and `api_key`) and credential flags such as `--token` and `--otp`. Bare `token` and `key` assignments still leave short numbers alone because they may be counters or IDs. A value that looks like a function call, such as `abc(123`, is kept.
- It also hides some harmless text, such as SHA-256 sums, `password: required` and `token = tokens[0]`.
- It does not hide names, addresses or other personal data.
- The original transcripts are not touched. A leaked key is still in them: rotate it.
- Keep `hotmem.db` private and out of git.

## Undo

Masking has no off switch. To change the rules, edit `SECRET_RE` and `NAMED_SECRETS` in `hotmem.py`, raise `INDEX_VERSION` and run `ingest`.
