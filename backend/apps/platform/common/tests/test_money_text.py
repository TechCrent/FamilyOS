from decimal import Decimal

from apps.platform.common.text import money_text


def test_amounts_read_with_commas_and_two_decimals():
    assert money_text("GHS", "1234.5") == "GHS 1,234.50"
    assert money_text("GHS", Decimal("1500")) == "GHS 1,500.00"
    assert money_text("USD", 1234567.891) == "USD 1,234,567.89"
    assert money_text("GHS", "0") == "GHS 0.00"
    assert money_text("GHS", "-2500.5") == "GHS -2,500.50"
    assert money_text("", "1000") == "1,000.00"
    assert money_text(None, "999.999") == "1,000.00"


def test_what_is_not_a_number_is_shown_as_it_came():
    assert money_text("GHS", "lots") == "GHS lots"
    assert money_text("GHS", None) == "GHS None"
    assert money_text("GHS", "1,234.50") == "GHS 1,234.50"
