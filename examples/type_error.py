"""
Type mismatch — function silently accepts str where int is expected.

INTENDED BEHAVIOR:
  calculate_discount(price, discount_pct) should compute the discounted price:
    discounted = price * (1 - discount_pct / 100)
  It should work with both int and float prices and percentage values.

ACTUAL BEHAVIOR:
  When price or discount_pct is passed as a string (e.g., from user input or JSON),
  the function silently performs string concatenation or string multiplication instead
  of arithmetic, producing completely wrong results without raising any error.
"""

from typing import Union


def calculate_discount(price, discount_pct):
    """Calculate discounted price. price and discount_pct should be numeric."""
    # BUG: No type validation. String * int = repeated string, not multiplication
    # "100" - 10.0 raises TypeError, but "100" * 2 = "100100"
    discounted = price - (price * discount_pct / 100)
    return discounted


def apply_bulk_discounts(items: list[dict]) -> list[dict]:
    """Apply discounts to a list of items from user input / JSON."""
    results = []
    for item in items:
        name = item["name"]
        # BUG: JSON data comes as strings, no conversion done
        price = item["price"]        # Could be "29.99" (str) from JSON
        discount = item["discount"]  # Could be "15" (str) from JSON

        final_price = calculate_discount(price, discount)
        results.append({
            "name": name,
            "original_price": price,
            "discount_pct": discount,
            "final_price": final_price,
        })
    return results


def sum_prices(prices: list) -> float:
    """Sum a list of prices. Should return total."""
    total = 0
    for p in prices:
        total = total + p  # BUG: if p is "9.99", this does "0" + "9.99" → TypeError
    return total


if __name__ == "__main__":
    # Simulating data from an API/JSON where numbers come as strings
    cart_items = [
        {"name": "Widget", "price": "49.99", "discount": "10"},
        {"name": "Gadget", "price": "99.99", "discount": "20"},
        {"name": "Doohickey", "price": "19.99", "discount": "5"},
    ]

    print("Calculating discounts from string input:")
    try:
        results = apply_bulk_discounts(cart_items)
        for r in results:
            print(f"  {r['name']}: ${r['final_price']} (was ${r['original_price']})")
    except TypeError as e:
        print(f"  ERROR: {e}")
