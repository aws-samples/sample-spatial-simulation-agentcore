# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for geosim_shared.metrics."""

import pytest

from geosim_shared.metrics import compute_gini


class TestComputeGini:
    def test_perfect_equality(self):
        assert compute_gini([10, 10, 10, 10]) == 0.0

    def test_empty_list(self):
        assert compute_gini([]) == 0.0

    def test_single_value(self):
        assert compute_gini([5]) == 0.0

    def test_all_zeros(self):
        assert compute_gini([0, 0, 0]) == 0.0

    def test_perfect_inequality(self):
        result = compute_gini([0, 0, 0, 100])
        assert result == pytest.approx(0.75, abs=0.01)

    def test_moderate_inequality(self):
        result = compute_gini([1, 2, 3, 4, 5])
        assert 0.1 < result < 0.5

    def test_known_distribution(self):
        # [1, 1, 1, 1, 1, 1, 1, 1, 1, 91] -> high inequality
        result = compute_gini([1, 1, 1, 1, 1, 1, 1, 1, 1, 91])
        assert result > 0.7

    def test_two_values_equal(self):
        assert compute_gini([5, 5]) == 0.0

    def test_two_values_unequal(self):
        result = compute_gini([0, 10])
        assert result == pytest.approx(0.5, abs=0.01)

    def test_matches_numpy_pairwise(self):
        """Verify our O(n log n) result matches the O(n^2) pairwise formula."""
        import numpy as np

        values = [3, 7, 1, 15, 4, 9, 2, 11]
        arr = np.array(values, dtype=float)
        n = len(arr)
        mean = arr.mean()
        diff_sum = np.sum(np.abs(arr[:, None] - arr[None, :]))
        numpy_gini = float(diff_sum / (2 * n * n * mean))

        assert compute_gini(values) == pytest.approx(numpy_gini, abs=1e-10)
