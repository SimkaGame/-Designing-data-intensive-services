import pytest

from Task_3.cart import total_cost, apply_discount


@pytest.fixture
def products():
    return [
        {"name": "Молоко", "price": 89},
        {"name": "Хлеб", "price": 45},
        {"name": "Сыр", "price": 320},
    ]


def test_total_cost(products):
    assert total_cost(products) == 454


def test_apply_discount(products):
    cost = total_cost(products)

    assert apply_discount(cost, 10) == 408.6


def test_empty_cart():
    assert total_cost([]) == 0