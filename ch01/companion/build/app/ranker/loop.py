"""Listing 1.4 and its fix.

self_reinforcing  the anti-pattern: each day the ranker sorts the catalog by
                  popularity and then adds 1 / (position + 1) to each
                  product, recording its own ranking as if it were demand.
from_purchases    the fix in section 1.5.3: popularity comes from purchases
                  recorded by the Orders service, a signal the ranker does
                  not produce.
"""


def self_reinforcing(catalog, days=5):
    popularity = {product: 1.0 for product in catalog}
    for _day in range(1, days + 1):                                    #A
        # sorted() is stable, so ties keep catalog order, as on day 1
        ranked = sorted(catalog, key=lambda p: popularity[p], reverse=True)
        for position, product in enumerate(ranked):
            popularity[product] += 1 / (position + 1)                  #B
    return popularity


def from_purchases(catalog, purchases):
    """purchases: product -> count of confirmed orders. No term depends on
    the ranker's own previous ordering."""
    return {product: float(purchases.get(product, 0)) for product in catalog}


def ranking(scores):
    return sorted(scores, key=lambda p: scores[p], reverse=True)
