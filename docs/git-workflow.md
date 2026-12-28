# Git workflow

## Branches

| Branch | What it holds | How it changes |
|---|---|---|
| `main` | Released versions. Safe to run | Only by a release from `develop`, or an urgent fix |
| `develop` | Finished work for the next release | Only by pull request |
| Your branch | One change | You commit to it freely |

Name your branch `type/short-name`, in lower case: `feat/shared-shopping-list`, `fix/calendar-time-zone`,
`docs/hosting-guide`.

## From start to finish

Once, after forking:

```bash
git clone https://github.com/<your-account>/FamilyOS.git
cd FamilyOS
git remote add upstream https://github.com/TechCrent/FamilyOS.git
```

For each change:

```bash
git fetch upstream
git switch -c fix/calendar-time-zone upstream/develop
# work, test, then stage the files you meant to change, by name
git add backend/apps/departments/calendars/services.py
git commit -m "fix(calendar): keep the time zone when an event is moved"
git push -u origin fix/calendar-time-zone
```

Then open a pull request **into `develop`**. If `develop` moves on meanwhile, run
`git fetch upstream && git merge upstream/develop` on your branch.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/): `type(area): what it does`, as an instruction and without a
full stop.

| Type | For |
|---|---|
| `feat` | Something new for people using it |
| `fix` | A bug fixed |
| `docs` | Documentation only |
| `test` | Tests only |
| `refactor` | Code changed, behaviour the same |
| `perf` | Faster, behaviour the same |
| `chore`, `ci`, `build` | Tools, automation, dependencies |

Add a body when the reason isn't obvious. If people running a server must do something, start the last paragraph with
`BREAKING CHANGE:` and say what.

## Pull requests

- One change each, as small as makes sense.
- CI must pass and a maintainer must approve.
- Maintainers squash each pull request into one commit, so its title should be a good commit message. The exception is a
  pull request that groups small changes on purpose, such as looks and wording: it is merged with its commits kept.
- Never force-push `main` or `develop`. On your own branch it's fine until someone has started reviewing.

## Never commit

- Settings files with real values, keys, passwords or `google-services.json`.
- Android signing keys (`*.jks`, `*.keystore`).
- Real people's details, database copies or uploaded files.

If a secret slips in, replace it at once: deleting the commit isn't enough. Then tell the maintainers privately
([SECURITY.md](../SECURITY.md)).

## Versions and tracked updates

Versions follow [Semantic Versioning](https://semver.org/). Before 1.0, a minor version may contain breaking changes.

**Every feature and every fix gets its own version**, so anyone can find when something changed and go back to just before it:

- A feature raises the middle number (0.4.0 to 0.5.0). A fix raises the last (0.5.0 to 0.5.1).
- Later fixes to something not yet merged go into the same pull request, not a new one.
- How something new looks belongs with it. Changes to the looks or wording of what was already there are grouped in one pull
  request, with a commit for each.

In the pull request, a maintainer runs `node scripts/release-number.mjs 0.5.0`. It sets the version of the whole project and
raises the build number of the three phone apps. They also give the version its own entry in `CHANGELOG.md`. Once it is
merged into `develop`, that commit is tagged: `git tag -a v0.5.0 -m "FamilyOS 0.5.0"`.

Updates that belong together form a group, with a GitHub milestone. The pinned issue lists them all.

## Releases (maintainers)

A group is released once it is finished:

1. Upgrade a copy of a database from the previous release, and also install from nothing.
2. Bring the README, guides and pictures up to date.
3. Open a pull request from `develop` into `main` and merge it with a merge commit.
4. Create the GitHub release from the group's last tag. List each update with its pull request, what a person running a
   server must do, and the known limits.

**An urgent fix** starts from `main`, goes back into `main` by pull request, is released as a patch version, and is then
merged into `develop`.
