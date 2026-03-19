"""
Infinite loop — while condition that never terminates.

INTENDED BEHAVIOR:
  collatz(n) should return the number of steps in the Collatz sequence
  starting from n until reaching 1. If n is even: n = n/2. If odd: n = 3n+1.
  The sequence always reaches 1 (Collatz conjecture).

ACTUAL BEHAVIOR:
  The even branch uses integer division (n // 2) correctly, but the odd branch
  uses `n = n * 3 + 1` with a missing assignment — it computes the value but
  never updates n. So when n is odd, n never changes and the loop runs forever.
"""

import signal
import sys


def collatz(n: int) -> int:
    """Return number of Collatz steps from n to 1."""
    if n <= 0:
        raise ValueError(f"n must be positive, got {n}")

    steps = 0
    while n != 1:
        if n % 2 == 0:
            n = n // 2
        else:
            # BUG: the expression is correct but `n` is not updated
            # Should be: n = n * 3 + 1
            n * 3 + 1   # <-- computes but discards result, n stays the same
        steps += 1

    return steps


def count_all_collatz(limit: int) -> dict[int, int]:
    """Return Collatz step counts for all numbers from 1 to limit."""
    results = {}
    for i in range(1, limit + 1):
        results[i] = collatz(i)  # Will hang on first odd number > 1
    return results


def find_max_collatz(limit: int) -> tuple[int, int]:
    """Find the number up to limit with the most Collatz steps."""
    max_steps = 0
    max_n = 1

    for n in range(1, limit + 1):
        steps = collatz(n)
        if steps > max_steps:
            max_steps = steps
            max_n = n

    return max_n, max_steps


if __name__ == "__main__":
    print("Testing Collatz sequence:")

    # collatz(4) should be: 4→2→1 = 2 steps
    # collatz(6) should be: 6→3→10→5→16→8→4→2→1 = 8 steps
    # collatz(3) will loop forever due to bug

    print("collatz(1) =", collatz(1))   # Should be 0
    print("collatz(2) =", collatz(2))   # Should be 1
    print("collatz(4) =", collatz(4))   # Should be 2
    print("collatz(3) = ???")            # This will hang forever!
    print(collatz(3))
