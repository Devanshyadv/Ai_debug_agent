"""
Off-by-one error in binary search.

INTENDED BEHAVIOR:
  binary_search(arr, target) should return the INDEX of `target` in a sorted list `arr`,
  or -1 if not found. It must correctly locate any element including the first and last.

ACTUAL BEHAVIOR:
  The mid-point calculation overflows for large integers in some languages, but more
  critically the right boundary is set incorrectly — it excludes the last element,
  so any target that happens to be at the last index is never found.
"""


def binary_search(arr: list[int], target: int) -> int:
    """Search for target in a sorted list. Returns index or -1."""
    left = 0
    right = len(arr) - 1  # Bug: should be len(arr) - 1, but the loop condition below
                           # uses < instead of <=, cutting off the last element

    while left < right:   # BUG: should be `left <= right` — misses arr[right] entirely
        mid = (left + right) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            left = mid + 1
        else:
            right = mid - 1

    return -1


def find_insertion_point(arr: list[int], target: int) -> int:
    """Return index where target should be inserted to keep arr sorted."""
    left = 0
    right = len(arr)   # BUG: should be len(arr) - 1 for last element access

    while left < right:
        mid = left + (right - left) // 2  # Correct mid calculation
        if arr[mid] <= target:
            left = mid + 1
        else:
            right = mid

    return left


if __name__ == "__main__":
    data = [1, 3, 5, 7, 9, 11, 13, 15, 17, 19]

    print("Binary Search Tests:")
    for val in [1, 9, 19, 7, 4]:
        idx = binary_search(data, val)
        print(f"  search({val}) = {idx} (expected: {data.index(val) if val in data else -1})")

    # This will fail — 19 is the last element but never found
    result = binary_search(data, 19)
    assert result != -1, f"BUG: 19 is at index 9 but got {result}"
