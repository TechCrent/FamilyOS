"""Hard rule (owner, 17 Dec 2026): no AI agent reads or writes any .env file in this project.

Pre-tool hook shared by Claude Code (.claude/settings.json) and Cursor (.cursor/hooks.json).
Blocks any file or shell tool call that names a real env file
(.env, .env.local, .env.production, backend/.env, deploy/.env.production, deploy/backup.env, ...).
.env.example (and *.env.example) stays allowed: it holds no secrets.

Both tools treat exit code 2 as "block", so a denial always exits 2 with the reason on stderr.
With --cursor it also prints Cursor's JSON answer ({"permission": "deny", ...}) on stdout.
"""

import json
import re
import sys

# A path segment that is an env file: ".env" or ".env.<something>", or "<name>.env" (backup.env).
ENV_FILE = re.compile(
    r"""(?:^|[\s/\\'"=:;,(<>|&`])"""        # start, or a separator before the file name
    r"""(?P<name>[\w-]*\.env(?:\.[\w.-]+)?)"""  # .env / .env.local / backup.env / .env.production
    r"""(?=$|[\s'";,)<>|&`*])""",
    re.IGNORECASE,
)

FIELDS = ("file_path", "path", "notebook_path", "glob", "pattern", "command")

REASON = (
    "Blocked by the project's hard rule: AI agents never read or write .env files "
    "(owner, 17 Dec 2026). Use .env.example for setting names; the owner edits .env."
)


def names_env_file(text: str) -> bool:
    for m in ENV_FILE.finditer(text or ""):
        name = m.group("name").lower()
        if name.endswith(".example") or ".example" in name:
            continue
        if name in {".envrc"}:
            continue
        return True
    return False


def candidate_texts(payload: dict) -> list:
    """Claude Code nests arguments under tool_input; Cursor puts them at the top level."""
    sources = [payload]
    tool_input = payload.get("tool_input")
    if isinstance(tool_input, dict):
        sources.append(tool_input)
    return [str(src.get(k, "")) for src in sources for k in FIELDS]


def main() -> None:
    cursor = "--cursor" in sys.argv[1:]
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        if cursor:
            print(json.dumps({"permission": "allow"}))
        return

    if any(names_env_file(t) for t in candidate_texts(payload)):
        if cursor:
            print(json.dumps({"permission": "deny", "user_message": REASON, "agent_message": REASON}))
        print(REASON, file=sys.stderr)
        sys.exit(2)

    if cursor:
        print(json.dumps({"permission": "allow"}))


if __name__ == "__main__":
    main()
