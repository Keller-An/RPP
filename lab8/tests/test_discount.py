
import pytest

from app.discount import final_price


@pytest.mark.parametrize(
    "amount, expected",
    [
        (1000, 1000),
        (4999, 4999),
        (5000, 4750),
    ],
)
def test_final_price(amount, expected):
    assert final_price(amount) == expected


@pytest.mark.parametrize("amount", [0, -1])
def test_invalid_amount(amount):
    with pytest.raises(ValueError):
        final_price(amount)
