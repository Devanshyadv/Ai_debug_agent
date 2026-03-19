"""
Async bug — asyncio task not awaited, silent failure.

INTENDED BEHAVIOR:
  fetch_all_data(urls) should concurrently fetch data from multiple URLs,
  wait for ALL requests to complete, and return a list of results.
  send_notifications(user_ids) should send notifications to all users
  and return the count of successfully sent notifications.

ACTUAL BEHAVIOR:
  In fetch_all_data(), asyncio.create_task() is called but the tasks are
  never awaited — the function returns immediately with an empty result
  while tasks run (or fail) in the background silently.
  In send_notifications(), the coroutine is called without `await`, creating
  a coroutine object that is immediately garbage collected without executing.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any


async def fake_fetch(url: str, delay: float = 0.1) -> dict[str, Any]:
    """Simulate an async HTTP request."""
    await asyncio.sleep(delay)
    return {"url": url, "status": 200, "data": f"content from {url}"}


async def fake_send_notification(user_id: str) -> bool:
    """Simulate sending a notification asynchronously."""
    await asyncio.sleep(0.05)
    return True  # Simulates success


async def fetch_all_data(urls: list[str]) -> list[dict[str, Any]]:
    """Fetch data from multiple URLs concurrently.

    Should wait for all fetches to complete before returning.
    """
    results = []

    for url in urls:
        # BUG: create_task() schedules the coroutine but we never await it
        # The tasks run concurrently but results are never collected
        task = asyncio.create_task(fake_fetch(url))
        # Missing: results.append(await task)
        # Or better: use asyncio.gather(*tasks) outside the loop

    # Returns immediately with empty results — tasks still running!
    return results


async def send_notifications(user_ids: list[str]) -> int:
    """Send notifications to all users. Returns count of successes."""
    success_count = 0

    for user_id in user_ids:
        # BUG: calling coroutine without await — creates coroutine object
        # that is immediately discarded without executing
        result = fake_send_notification(user_id)  # Missing `await`!
        # result is a coroutine object, not a bool
        # This raises RuntimeWarning: coroutine 'fake_send_notification' was never awaited

        if result:  # Always True because coroutine object is truthy!
            success_count += 1

    return success_count


async def process_with_timeout(coros: list, timeout: float = 5.0) -> list[Any]:
    """Run coroutines with a timeout. Returns completed results."""
    results = []

    for coro in coros:
        # BUG: asyncio.wait_for wraps the coro but result is not collected
        asyncio.wait_for(coro, timeout=timeout)  # Missing await!
        # This creates a new coroutine that is also never awaited

    return results


async def batch_process(items: list[str]) -> list[str]:
    """Process items in parallel using gather."""
    # BUG: asyncio.gather is called but not awaited
    # Returns a coroutine object, not the results
    processed = asyncio.gather(*[fake_fetch(item) for item in items])
    # Missing: processed = await asyncio.gather(...)

    return []  # Always returns empty


async def main() -> None:
    urls = [
        "https://api.example.com/data/1",
        "https://api.example.com/data/2",
        "https://api.example.com/data/3",
    ]

    print("Fetching data from URLs (should get 3 results):")
    start = time.time()
    results = await fetch_all_data(urls)
    elapsed = time.time() - start
    print(f"  Got {len(results)} results in {elapsed:.2f}s (expected 3 results)")
    if len(results) == 0:
        print("  BUG: No results returned — tasks were never awaited!")

    print("\nSending notifications to 5 users (should return 5 successes):")
    user_ids = ["u1", "u2", "u3", "u4", "u5"]
    count = await send_notifications(user_ids)
    print(f"  Reported {count} successes (expected 5)")
    if count != len(user_ids):
        print("  Looks correct by count, but notifications were NEVER actually sent!")
    else:
        print("  count=5 but this is a LIE — the coroutines were never executed!")


if __name__ == "__main__":
    asyncio.run(main())
