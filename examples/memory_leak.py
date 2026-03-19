"""
Memory leak — list grows unbounded in a long-running generator/service.

INTENDED BEHAVIOR:
  EventProcessor should process a stream of events, maintain a bounded history
  of recent events for replay/debugging, and evict old entries to stay within
  a memory limit. The cache should never grow beyond max_size entries.

ACTUAL BEHAVIOR:
  The event history list is appended to indefinitely — there is no eviction logic.
  Over time (especially in long-running services), this list grows to consume
  all available memory. Similarly, the subscriber set retains references to
  removed subscribers, preventing garbage collection.
"""

from __future__ import annotations

import time
import weakref
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator


@dataclass
class Event:
    """A single event in the stream."""
    event_id: int
    event_type: str
    payload: dict[str, Any]
    timestamp: float = field(default_factory=time.time)


class EventProcessor:
    """Processes events and maintains history for replay."""

    MAX_HISTORY = 1000  # Intended maximum history size

    def __init__(self) -> None:
        # BUG: This list grows unbounded — .append() with no eviction
        self._history: list[Event] = []

        # BUG: Subscribers are stored as strong references
        # Even after unsubscribe(), the reference keeps the object alive
        self._subscribers: list[Callable] = []

        self._processed_count = 0
        self._start_time = time.time()

    def process(self, event: Event) -> None:
        """Process an event and add to history."""
        self._processed_count += 1

        # BUG: Unconditional append, no size limit enforced
        self._history.append(event)
        # Should be: if len(self._history) >= self.MAX_HISTORY: self._history.pop(0)
        # Better: use collections.deque(maxlen=self.MAX_HISTORY)

        # Notify subscribers
        for subscriber in self._subscribers:
            try:
                subscriber(event)
            except Exception:
                pass  # BUG: failed subscribers are never removed

    def subscribe(self, callback: Callable) -> None:
        """Add a subscriber callback."""
        self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable) -> None:
        """Remove a subscriber callback."""
        try:
            self._subscribers.remove(callback)
        except ValueError:
            pass
        # BUG: If the same callback was added multiple times, only first removed

    def get_history(self, limit: int = 100) -> list[Event]:
        """Get recent event history."""
        return self._history[-limit:]  # Returns last N, but list is still huge

    def get_memory_usage(self) -> int:
        """Approximate memory usage of history in bytes."""
        return len(self._history) * 200  # rough estimate

    @property
    def history_size(self) -> int:
        return len(self._history)


class LRUCache:
    """Least-recently-used cache with a maximum size."""

    def __init__(self, max_size: int) -> None:
        self.max_size = max_size
        # BUG: Using a plain dict with no eviction policy
        # Should use collections.OrderedDict or functools.lru_cache
        self._cache: dict[str, Any] = {}

    def get(self, key: str) -> Any | None:
        return self._cache.get(key)

    def set(self, key: str, value: Any) -> None:
        # BUG: No eviction — cache grows unbounded
        self._cache[key] = value
        # Should check: if len(self._cache) > self.max_size: evict oldest


def event_stream(n: int) -> Iterator[Event]:
    """Generate n test events."""
    for i in range(n):
        yield Event(
            event_id=i,
            event_type="click" if i % 3 == 0 else "view",
            payload={"user_id": i % 100, "data": "x" * 100},
        )


if __name__ == "__main__":
    print("Memory Leak Demo:")

    processor = EventProcessor()

    # Process events — in a real service this runs forever
    print("Processing 5000 events (should cap at 1000 in history)...")
    for event in event_stream(5000):
        processor.process(event)

    actual_size = processor.history_size
    expected_max = EventProcessor.MAX_HISTORY

    print(f"  History size: {actual_size} events")
    print(f"  Expected max: {expected_max} events")
    print(f"  Estimated memory: ~{processor.get_memory_usage() // 1024} KB")

    if actual_size > expected_max:
        print(f"  BUG: History grew to {actual_size} instead of capping at {expected_max}!")
    else:
        print(f"  OK: History correctly bounded at {actual_size}")

    # LRU cache test
    cache = LRUCache(max_size=100)
    print("\nLRU Cache test (max_size=100):")
    for i in range(500):
        cache.set(f"key_{i}", "x" * 1000)
    print(f"  Cache size: {len(cache._cache)} (expected: ≤100)")
    if len(cache._cache) > 100:
        print(f"  BUG: Cache grew to {len(cache._cache)} without eviction!")
