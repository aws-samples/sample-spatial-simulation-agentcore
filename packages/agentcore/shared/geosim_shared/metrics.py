# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Pure-Python metric computations (no numpy dependency)."""


def compute_gini(values: list[float]) -> float:
    """Compute Gini coefficient via sorted cumulative sums. O(n log n)."""
    if not values or len(values) < 2:
        return 0.0
    sorted_vals = sorted(values)
    n = len(sorted_vals)
    total = sum(sorted_vals)
    if total == 0:
        return 0.0
    weighted_sum = sum((2 * (i + 1) - n - 1) * v for i, v in enumerate(sorted_vals))
    return weighted_sum / (n * total)
