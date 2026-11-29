def total_cost(products):
    return sum(product["price"] for product in products)


def apply_discount(cost, discount):
    return cost * (1 - discount / 100)