"""The general file page checks a file the same way Documents does."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.platform.files.models import FileAsset

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def _send(account, family_group, name, content):
    client = APIClient()
    client.force_authenticate(account)
    return client.post("/api/v1/files/", {"file": SimpleUploadedFile(name, content)}, format="multipart",
                       HTTP_X_FAMILY_GROUP_ID=str(family_group.id))


def test_a_good_file_is_kept_whole(account, membership, family_group, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    assert _send(account, family_group, "letter.pdf", PDF).status_code == 201
    with FileAsset.objects.get().file.open("rb") as kept:
        assert kept.read() == PDF


@pytest.mark.parametrize(("name", "content"), [
    ("tool.exe", b"MZ\x90\x00"), ("page.html", b"<script>alert(1)</script>"), ("letter.pdf", b"MZ\x90\x00"), ("letter.pdf", b""),
])
def test_programs_unknown_types_and_false_names_are_refused(account, membership, family_group, name, content):
    assert _send(account, family_group, name, content).status_code == 400
    assert not FileAsset.objects.exists()
