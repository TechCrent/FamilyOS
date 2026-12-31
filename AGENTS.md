# Instructions for every AI agent in this repository

These rules apply to every AI agent and coding assistant working here: Claude Code, opencode, Kilo Code, Cursor,
Codex, Copilot and any other.

## Hard rule: never read or write `.env` files

**No AI agent ever reads, writes, edits, searches, copies, prints or summarises any `.env` file in this project.**
This covers `.env`, `backend/.env`, `.env.local`, `.env.*.local`, `deploy/.env.production`,
`deploy/backup.env` and any other env or secrets file, by any route: file tools, shell commands (`cat`, `type`,
`Get-Content`, `grep`, `echo >>`, `sed`), scripts, or asking another agent to do it.

- **Setting names** are documented in `.env.example`, which agents may read and edit. It must never hold a real
  value.
- **Only the person running it edits `.env`.** When a new setting is needed, add its name to `.env.example` and tell them
  what to put in `.env`.
- **Never print a value loaded from `.env`** (keys, passwords, tokens), even when running the app's own code.
  Checks report "set" or "not set", never the value.
- **Never ask anyone to paste a secret into a chat.**

For Claude Code this is also enforced by a hook (`.claude/hooks/block_env.py`) and deny rules
(`.claude/settings.json`).

## Working with other people

Before answering a contributor, reviewing their work or handling a security report, read
[docs/working-with-contributors.md](docs/working-with-contributors.md). Afterwards, add what was learned to its log. The file is
public: no names, and nothing from a private report.
