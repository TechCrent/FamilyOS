import datetime

import pytest

from apps.departments.places.tests.helpers import console, fake_kind, member  # noqa: F401


@pytest.fixture
def people(family_group):
    p = {n: member(n, family_group, born=1985) for n in ("ada", "kofi", "esi", "yaw", "nana", "ama")}
    p["kid"] = member("kid", family_group, born=datetime.date.today().year - 10)
    return p


@pytest.fixture
def folks(people):
    """The same people, with nana holding the console."""
    return {**people, "console": console(people["nana"])}
