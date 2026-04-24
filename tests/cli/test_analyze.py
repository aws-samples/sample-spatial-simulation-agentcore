# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for geosim_cli.analyze metric computations."""


from geosim_cli.analyze import (
    analyze_survival_by_attribute,
    compute_all_metrics,
    compute_gini,
    compute_survival_curve,
)
from geosim_shared.models import AnalysisMetrics


class TestComputeGini:
    def test_equal_values_zero(self):
        assert compute_gini([10, 10, 10, 10]) == 0.0

    def test_empty_zero(self):
        assert compute_gini([]) == 0.0

    def test_single_value_zero(self):
        assert compute_gini([5]) == 0.0

    def test_all_zeros(self):
        assert compute_gini([0, 0, 0]) == 0.0

    def test_unequal_values_nonzero(self):
        gini = compute_gini([1, 1, 1, 1, 100])
        assert gini > 0.0

    def test_perfect_inequality(self):
        gini = compute_gini([0, 0, 0, 100])
        assert gini > 0.7


class TestComputeSurvivalCurve:
    def test_no_deaths(self):
        curve = compute_survival_curve([], 10, 5)
        assert all(v == 1.0 for v in curve.values())

    def test_all_die_turn_one(self):
        curve = compute_survival_curve([1, 1, 1], 3, 2)
        assert curve[0] == 1.0
        assert curve[1] == 0.0

    def test_zero_agents(self):
        assert compute_survival_curve([], 0, 5) == {}


class TestAnalyzeSurvivalByAttribute:
    def test_groups_by_vision(self):
        agents = [
            {"attributes": {"vision": 2}, "death_turn": 5},
            {"attributes": {"vision": 2}, "death_turn": 7},
            {"attributes": {"vision": 4}, "death_turn": 10},
        ]
        result = analyze_survival_by_attribute(agents, "vision")
        assert 2 in result
        assert 4 in result
        assert result[4] == 10

    def test_missing_attribute_skipped(self):
        agents = [
            {"attributes": {}, "death_turn": 5},
            {"attributes": {"vision": 2}, "death_turn": 7},
        ]
        result = analyze_survival_by_attribute(agents, "vision")
        assert len(result) == 1


class TestComputeAllMetrics:
    def _make_turn_state(self, timestep: int, agents: dict) -> dict:
        return {
            "timestep": timestep,
            "width": 10,
            "height": 10,
            "agents": agents,
            "resources": [[0] * 10 for _ in range(10)],
            "deaths": [],
            "resources_gathered": 0,
            "active_count": len(agents),
        }

    def test_reads_nested_sugar_for_gini(self):
        agents = {
            "a0": {
                "position": [0, 0],
                "type": "gatherer",
                "attributes": {"vision": 2, "metabolism": 1, "sugar": 100},
                "status": "active",
            },
            "a1": {
                "position": [1, 1],
                "type": "gatherer",
                "attributes": {"vision": 3, "metabolism": 2, "sugar": 1},
                "status": "active",
            },
        }
        turn_states = [self._make_turn_state(1, agents)]
        results = {
            "world": {"width": 10, "height": 10},
            "agents": [
                {"agent_id": "a0", "attributes": {"vision": 2, "metabolism": 1}},
                {"agent_id": "a1", "attributes": {"vision": 3, "metabolism": 2}},
            ],
        }
        metrics = compute_all_metrics(turn_states, results, "sim-test")
        assert metrics.gini_values[0] > 0.0, "Gini should be non-zero for unequal sugar"

    def test_returns_analysis_metrics(self):
        agents = {
            "a0": {
                "position": [0, 0],
                "type": "gatherer",
                "attributes": {"sugar": 10},
                "status": "active",
            },
        }
        turn_states = [self._make_turn_state(1, agents)]
        results = {
            "world": {"width": 10, "height": 10},
            "agents": [{"agent_id": "a0", "attributes": {"sugar": 10}}],
        }
        metrics = compute_all_metrics(turn_states, results, "sim-test")
        assert isinstance(metrics, AnalysisMetrics)
        assert metrics.summary.simulation_id == "sim-test"

    def test_tracks_deaths(self):
        agents_t1 = {
            "a0": {
                "position": [0, 0],
                "attributes": {"sugar": 5},
                "status": "active",
            },
            "a1": {
                "position": [1, 1],
                "attributes": {"sugar": 5},
                "status": "active",
            },
        }
        agents_t2 = {
            "a0": {
                "position": [0, 0],
                "attributes": {"sugar": 3},
                "status": "active",
            },
            "a1": {
                "position": [1, 1],
                "attributes": {"sugar": 0},
                "status": "inactive",
            },
        }
        turn_states = [
            {**self._make_turn_state(1, agents_t1), "deaths": []},
            {**self._make_turn_state(2, agents_t2), "deaths": ["a1"]},
        ]
        results = {
            "world": {"width": 10, "height": 10},
            "agents": [
                {"agent_id": "a0", "attributes": {"vision": 2}},
                {"agent_id": "a1", "attributes": {"vision": 3}},
            ],
        }
        metrics = compute_all_metrics(turn_states, results, "sim-test")
        assert metrics.summary.total_deaths == 1
