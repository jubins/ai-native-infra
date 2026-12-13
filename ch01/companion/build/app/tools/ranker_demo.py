"""Listing 1.4 and its fix, side by side.

    python -m tools.ranker_demo

Five simulated days with no customer activity. The self-reinforcing ranker
ends with scores of 6 and 3.5 for the first two products; the ranker that
reads purchases from Orders leaves them all where the customers put them.
"""
from ranker.loop import from_purchases, ranking, self_reinforcing

CATALOG = ["sku-101", "sku-102", "sku-103", "sku-104", "sku-105"]


def main():
    scores = self_reinforcing(CATALOG, days=5)
    print("Listing 1.4, self-reinforcing ranker, 5 days, no customer activity:")
    for product in ranking(scores):
        print(f"  {product}  popularity {scores[product]:.2f}")

    print("Fix: popularity from purchases recorded by Orders (none yet):")
    fixed = from_purchases(CATALOG, purchases={})
    for product in ranking(fixed):
        print(f"  {product}  popularity {fixed[product]:.2f}")

    print("Fix, after customers buy sku-104 three times and sku-102 once:")
    fixed = from_purchases(CATALOG, purchases={"sku-104": 3, "sku-102": 1})
    for product in ranking(fixed):
        print(f"  {product}  popularity {fixed[product]:.2f}")


if __name__ == "__main__":
    main()
