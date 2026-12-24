"""End-to-end: the real web vault cryptography against the real API.

Runs apps/console/tests/vault-e2e.mjs with Node against a live test server. It
needs the web app's dependencies installed, so it runs only when
VAULT_E2E_WEB_DIR points at a web app folder with node_modules (for example a
copy outside OneDrive). Otherwise it is skipped.
"""

import datetime
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from django.test import RequestFactory

PASSWORD = "CorrectHorseBattery1!"
WEB_DIR = os.environ.get("VAULT_E2E_WEB_DIR", "")


@pytest.mark.skipif(
    not (WEB_DIR and (Path(WEB_DIR) / "node_modules" / "libsodium-wrappers-sumo").exists() and shutil.which("node")),
    reason="Set VAULT_E2E_WEB_DIR to a web app folder with node_modules installed.",
)
@pytest.mark.django_db(transaction=True)
def test_web_vault_crypto_against_live_api(live_server, family_group):
    from apps.platform.authn.services import login_with_password
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name="Ada", date_of_birth=datetime.date(1990, 1, 1))
    UserAccount.objects.create_user(username="ada", password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request, username="ada", password=PASSWORD,
        device_fingerprint="ada-e2e", family_group_id=str(family_group.id),
    )
    script = Path(WEB_DIR) / "tests" / "vault-e2e.mjs"
    result = subprocess.run(
        ["node", "--experimental-strip-types", "--no-warnings", str(script),
         f"{live_server.url}/api/v1", token, str(family_group.id)],
        cwd=WEB_DIR, capture_output=True, text=True, timeout=180,
        env={**os.environ, "VAULT_E2E_PASSWORD": PASSWORD},
    )
    assert result.returncode == 0, result.stderr[-3000:]
    outcome = json.loads(result.stdout.strip().splitlines()[-1])
    assert outcome["steps"] == ["setup", "unlock", "secrets", "high-risk reveal", "edit", "recovery"]
