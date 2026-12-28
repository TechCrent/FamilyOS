"""The question bank run without any AI: the tools themselves must return the complete, right facts (and nothing
a person may not see). The real-provider run is the `assistant_question_bank --live` command, never started here."""

import pytest

from apps.platform.assistant import question_bank as bank


@pytest.fixture
def world(family_group):
    return bank.build_world(family_group)


@pytest.mark.django_db
def test_the_bank_score(world, capsys):
    results = bank.run_tools(world)
    with capsys.disabled():
        print("\nQUESTION BANK (tools only):", bank.summary(results))
    assert len(results) == len(bank.CASES) == 60
    failed = [r for r in results if not r.passed]
    assert not failed, bank.summary(results)
