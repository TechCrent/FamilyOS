# Contributing to FamilyOS

Thank you for helping. You don't need to write code: clear bug reports, better instructions and testing on different
phones help just as much.

## Before you start

- **Something small** (a typo, a clear bug): open a pull request.
- **Something bigger** (a feature, a new library, a change to how data is stored): open an issue first, so nobody spends a
  week on something that doesn't fit.
- **A security problem:** never in an issue. Follow [SECURITY.md](SECURITY.md).

## Make a change

1. Fork the repository and set it up with [docs/setup.md](docs/setup.md).
2. Make a branch from `develop` ([docs/git-workflow.md](docs/git-workflow.md)).
3. Write a test that fails, then make it pass.
4. Run the checks below.
5. Open a pull request into `develop` and fill in the template.

## Rules that keep a family's data safe

1. **No secrets or real personal data**, in code, tests, screenshots or issues. The settings file `.env` stays out of git.
   A new setting gets its name in `.env.example`, without a real value. Test people are made up
   (`backend/apps/platform/common/devdata/`).
2. **Permissions live on the server.** The apps only hide what the server already refuses. Every new endpoint checks who
   may read or change the record, and has a test where the wrong person is refused.
3. **Private means private.** The person managing the system doesn't get into private records by default
   ([ADR 0003](docs/adr/0003-three-surfaces-and-console-identity.md)), and the server can never read the vault
   ([ADR 0002](docs/adr/0002-d12-vault-encryption-and-recovery.md)).
4. **FamilyAI follows its limits.** New actions go through the confirm step
   ([ADR 0004](docs/adr/0004-familyai-acting-after-confirmation.md)) and respect the blocked apps and the never-read list.
5. **Nobody's personal choice is built in.** Host, email service, AI provider, country and currency are settings.
   Examples should make sense to a family anywhere.

## Run the checks

Backend, from `backend/` with the virtual environment active:

```bash
python -m pytest -q
python manage.py makemigrations --check --dry-run
```

Set `USE_SQLITE=true` to test without PostgreSQL. CI uses PostgreSQL.

Each app you changed, from its folder in `apps/`:

```bash
npm ci
npx tsc --noEmit
npm test
```

For the console, also run `npm run build`. Some files are deliberately the same in several apps, for example
`lib/answerFormat.ts` and the vault's `core.ts`. A test fails if you change only one copy.

CI runs these checks on your pull request.

## Style

- Match the code around you. Prefer small files and clear names.
- Words on screen are short and plain. Say what the person can do, not how the system works.
- New screens follow [docs/design/interface.md](docs/design/interface.md).
- A decision that is hard to undo gets a short record in `docs/adr/`: the context, the decision, the consequences.
- Don't edit a database migration that has been released. Add a new one.

## Using an AI assistant

That's fine. You are responsible for what you submit: read it, test it, and be able to explain it. Assistants must follow
[AGENTS.md](AGENTS.md). Above all, they never open a settings or secrets file.

## Licence of your contribution

By contributing, you agree that your work is published under the [Apache License 2.0](LICENSE), and you confirm that you
have the right to share it.
