"""A record id that isn't one gets a clear answer, not a server error."""

import pytest
from django.core.exceptions import ValidationError

from apps.platform.approvals.models import ApprovalRequest
from apps.platform.common.exceptions import api_exception_handler


@pytest.mark.django_db
def test_an_id_that_is_not_one_is_a_clear_answer():
    with pytest.raises(ValidationError) as err:
        ApprovalRequest.objects.filter(pk="not-an-id").first()
    response = api_exception_handler(err.value, {})
    assert response.status_code == 400
    assert response.data["error"]["code"] == "validation_error"
    assert "not-an-id" not in str(response.data)


def test_a_fault_of_our_own_is_still_a_server_error():
    assert api_exception_handler(RuntimeError("broken"), {}) is None
