"""
Logic error — Fibonacci returns wrong sequence after n=5.

INTENDED BEHAVIOR:
  fibonacci(n) should return the nth Fibonacci number (0-indexed):
    F(0)=0, F(1)=1, F(2)=1, F(3)=2, F(4)=3, F(5)=5, F(6)=8, F(7)=13 ...

  fibonacci_sequence(n) should return the first n Fibonacci numbers as a list.

ACTUAL BEHAVIOR:
  The iterative fibonacci() function has a logic error in the update step:
  it updates `a` before using the old `a` to compute the new `b`, causing
  the sequence to diverge from index 5 onward. The sequence looks correct
  for small n but silently produces wrong values for n >= 5.
"""


def fibonacci(n: int) -> int:
    """Return the nth Fibonacci number (0-indexed)."""
    if n < 0:
        raise ValueError(f"n must be non-negative, got {n}")
    if n == 0:
        return 0
    if n == 1:
        return 1

    a, b = 0, 1
    for _ in range(2, n + 1):
        # BUG: a is updated first, then b uses the ALREADY-UPDATED a
        # This means b gets a + b where a is now the old b (wrong!)
        # Should use a temp variable: a, b = b, a + b
        a = b          # a = old_b (correct so far)
        b = a + b      # BUG: b = old_b + old_b = 2*old_b (wrong! should be old_a + old_b)

    return b


def fibonacci_sequence(count: int) -> list[int]:
    """Return the first `count` Fibonacci numbers."""
    if count <= 0:
        return []
    return [fibonacci(i) for i in range(count)]


def fibonacci_recursive(n: int) -> int:
    """Correct recursive reference implementation for comparison."""
    if n <= 1:
        return n
    return fibonacci_recursive(n - 1) + fibonacci_recursive(n - 2)


def is_fibonacci(num: int) -> bool:
    """Check if a number is in the Fibonacci sequence.

    Uses the property: num is Fibonacci iff 5*num^2 + 4 or 5*num^2 - 4 is a perfect square.
    """
    import math

    def is_perfect_square(x: int) -> bool:
        s = int(math.isqrt(x))
        return s * s == x

    return is_perfect_square(5 * num * num + 4) or is_perfect_square(5 * num * num - 4)


if __name__ == "__main__":
    print("Fibonacci Sequence Test:")
    print("Expected: 0, 1, 1, 2, 3, 5, 8, 13, 21, 34")
    print("Got:     ", fibonacci_sequence(10))

    print("\nElement-by-element comparison:")
    expected = [0, 1, 1, 2, 3, 5, 8, 13, 21, 34]
    for i, exp in enumerate(expected):
        got = fibonacci(i)
        status = "OK" if got == exp else f"BUG (expected {exp})"
        print(f"  F({i}) = {got}  [{status}]")
