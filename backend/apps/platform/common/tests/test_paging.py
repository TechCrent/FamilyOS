"""Page numbers for long lists."""

import pytest
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.platform.common.paging import paged


def _req(**params):
    return Request(APIRequestFactory().get("/x/", params))


ROWS = list(range(1, 24))  # 23 rows: pages of 10, 10, 3


def test_without_a_page_the_old_answer_is_the_whole_list():
    assert paged(_req(), ROWS).data == ROWS


def test_pages_have_ten_rows_and_the_totals():
    first = paged(_req(page=1), ROWS).data
    assert first == {"results": ROWS[:10], "count": 23, "page": 1, "pages": 3, "page_size": 10}
    last = paged(_req(page=3), ROWS).data
    assert last["results"] == [21, 22, 23] and last["page"] == 3


def test_a_page_past_the_end_is_the_last_page():
    assert paged(_req(page=99), ROWS).data["page"] == 3


def test_an_empty_list_is_one_empty_page():
    assert paged(_req(page=1), []).data == {"results": [], "count": 0, "page": 1, "pages": 1, "page_size": 10}


def test_page_size_is_capped_at_fifty():
    data = paged(_req(page=1, page_size=500), list(range(120))).data
    assert data["page_size"] == 50 and len(data["results"]) == 50 and data["pages"] == 3


@pytest.mark.parametrize("bad", ["0", "-1", "two"])
def test_a_bad_page_is_refused(bad):
    with pytest.raises(ValidationError):
        paged(_req(page=bad), ROWS)


def test_rows_are_serialized():
    assert paged(_req(page=2), ROWS, lambda n: {"n": n}).data["results"][0] == {"n": 11}
