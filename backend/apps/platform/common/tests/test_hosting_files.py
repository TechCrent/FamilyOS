"""The start script, the server file and the settings stay in step, and stay free of any one hosting company."""
import re
from pathlib import Path

import dj_database_url

REPO = Path(__file__).resolve().parents[5]
START = (REPO / "backend" / "start.sh").read_text(encoding="utf-8")
SETTINGS = (REPO / "backend" / "config" / "settings.py").read_text(encoding="utf-8")
ROLES = {"web", "worker", "scheduler", "jobs"}


def test_the_start_script_has_unix_line_endings_and_every_role():
    assert b"\r" not in (REPO / "backend" / "start.sh").read_bytes()
    assert set(re.findall(r"^  (\w+)\)$", START, flags=re.M)) == ROLES


def test_the_image_and_the_server_file_only_start_roles_that_exist():
    compose = (REPO / "deploy" / "compose.prod.yml").read_text(encoding="utf-8")
    used = re.findall(r"command: sh start\.sh (\w+)", compose)
    assert sorted(used) == ["scheduler", "web", "worker"]
    assert 'CMD ["sh", "start.sh", "web"]' in (REPO / "backend" / "Dockerfile").read_text(encoding="utf-8")


def test_every_setting_in_the_platform_guide_is_read_by_something():
    guide = (REPO / "docs" / "hosting-platforms.md").read_text(encoding="utf-8")
    named = set(re.findall(r"^\| `([A-Z][A-Z0-9_]+)`", guide, flags=re.M))
    console = (REPO / "apps" / "console" / "Dockerfile").read_text(encoding="utf-8")
    mail = (REPO / "backend" / "config" / "mail.py").read_text(encoding="utf-8")
    assert len(named) > 12
    assert not [n for n in named if not any(n in text for text in (SETTINGS, START, console, mail))]


def test_nothing_the_server_runs_depends_on_one_hosting_company():
    for text in (START, SETTINGS):
        assert not re.search(r"railway|vercel|render\.com|heroku|fly\.io", text, flags=re.I)


def test_a_database_address_from_a_platform_is_understood():
    found = dj_database_url.parse("postgres://fos:p%40ss@db.example:6543/family?sslmode=require")
    assert found["ENGINE"] == "django.db.backends.postgresql"
    assert (found["USER"], found["PASSWORD"], found["HOST"], found["PORT"], found["NAME"]) == ("fos", "p@ss", "db.example", 6543, "family")
    assert found["OPTIONS"] == {"sslmode": "require"}
