"""Where the family lives is a setting (docs/setup/region.md), not a fixed country."""
from apps.departments.finance.models import FinancialEntity
from apps.platform.assistant.actions.phone import international


def test_new_records_start_in_the_family_s_currency(settings):
    settings.HOME_CURRENCY = "KES"
    assert FinancialEntity().primary_currency == "KES"


def test_a_local_number_gets_the_family_s_country_code(settings):
    settings.HOME_DIAL_CODE = "44"
    assert international("07700 900123") == "447700900123"
    assert international("+233 24 412 3456") == "233244123456"
    assert international("00233 24 412 3456") == "233244123456"


def test_without_a_country_code_a_local_number_is_left_as_written(settings):
    settings.HOME_DIAL_CODE = ""
    assert international("024 412 3456") == "0244123456"
