"""
Race condition — threading with shared state and no synchronization.

INTENDED BEHAVIOR:
  BankAccount should safely support concurrent deposits and withdrawals from
  multiple threads. The final balance should equal the sum of all deposits
  minus all withdrawals (assuming sufficient funds), regardless of thread order.

ACTUAL BEHAVIOR:
  Multiple threads read the balance simultaneously, compute a new value locally,
  then write it back — causing lost updates. For example, two threads both read
  balance=100, both add 50, and both write 150 instead of 200.
  The final balance is nondeterministic and almost always incorrect.
"""

from __future__ import annotations

import threading
import time
from typing import Optional


class BankAccount:
    """Simple bank account — NOT thread-safe."""

    def __init__(self, initial_balance: float = 0.0) -> None:
        self.balance = initial_balance
        self.transaction_count = 0
        # BUG: No lock! These should be protected by threading.Lock()

    def deposit(self, amount: float) -> float:
        """Deposit amount. Returns new balance."""
        if amount <= 0:
            raise ValueError(f"Deposit amount must be positive, got {amount}")

        # BUG: Race condition — read-modify-write without lock
        # Thread A reads balance=100
        # Thread B reads balance=100
        # Thread A computes 100 + 50 = 150, writes 150
        # Thread B computes 100 + 75 = 175, writes 175 (overwrites Thread A's work!)
        current = self.balance
        time.sleep(0.0001)  # Simulate processing time — makes race more likely
        self.balance = current + amount
        self.transaction_count += 1  # BUG: also not atomic
        return self.balance

    def withdraw(self, amount: float) -> Optional[float]:
        """Withdraw amount. Returns new balance or None if insufficient funds."""
        if amount <= 0:
            raise ValueError(f"Withdrawal amount must be positive, got {amount}")

        # BUG: Race condition in balance check + update
        # Two threads can both pass the balance check and overdraw the account
        if self.balance < amount:
            return None

        current = self.balance
        time.sleep(0.0001)  # Makes race condition more visible
        self.balance = current - amount
        self.transaction_count += 1
        return self.balance

    def get_balance(self) -> float:
        """Get current balance."""
        return self.balance  # BUG: reading without lock is also unsafe


class SharedCounter:
    """A shared counter incremented by multiple threads."""

    def __init__(self) -> None:
        self.count = 0
        # BUG: No lock

    def increment(self) -> None:
        """Increment counter by 1."""
        # BUG: Not atomic — classic race condition
        temp = self.count
        time.sleep(0.00001)
        self.count = temp + 1

    def get(self) -> int:
        return self.count


def run_concurrent_deposits(account: BankAccount, n_threads: int = 10) -> float:
    """Deposit $100 from n_threads threads simultaneously."""
    threads = []
    for _ in range(n_threads):
        t = threading.Thread(target=account.deposit, args=(100.0,))
        threads.append(t)

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    return account.get_balance()


if __name__ == "__main__":
    print("Race Condition Demo:")
    print("Expected: 10 threads × $100 = $1000 total")

    for trial in range(3):
        account = BankAccount(initial_balance=0.0)
        final = run_concurrent_deposits(account, n_threads=10)
        expected = 1000.0
        status = "CORRECT" if abs(final - expected) < 0.01 else f"WRONG (lost ${expected - final:.2f})"
        print(f"  Trial {trial + 1}: ${final:.2f} — {status}")

    print("\nCounter Race Condition Demo:")
    print("Expected: 1000 after 1000 increments")
    counter = SharedCounter()
    threads = [threading.Thread(target=counter.increment) for _ in range(1000)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print(f"  Got: {counter.get()} — {'CORRECT' if counter.get() == 1000 else 'WRONG (race condition!)'}")
