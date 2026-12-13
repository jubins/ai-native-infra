"""Listing 1.4 Anti-pattern: a ranker that learns from its own decisions.

The runnable version is ../build/app/ranker/loop.py.
"""
from build_helpers import (catalog, sort)  # noqa: F401


def simulate_ranker():
    popularity = {product.id: 1.0 for product in catalog}

    for day in range(1, 6):              #A
        ranked = sort(catalog, by=popularity, descending=True)
        for position, product in enumerate(ranked):
            popularity[product.id] += 1 / (position + 1)          #B

# #A Five simulated days with no customer activity of any kind.
# #B The bug. The ranker records its own ranking as if it were customer demand, so
#    yesterday's order decides today's.
