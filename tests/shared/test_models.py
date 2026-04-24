# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for geosim_shared.models Pydantic models."""

import pytest
from pydantic import ValidationError

from geosim_shared.models import (
    AgentDecisionInput,
    AgentInView,
    AgentSnapshot,
    AnalysisMetrics,
    AnalysisSummary,
    ApplyMovesRequest,
    ApplyTurnRequest,
    AttributeRange,
    InitializeWorldRequest,
    MoveConflict,
    MoveFailure,
    MoveResult,
    SimulationSummary,
    SpawnAgentsRequest,
    TerrainConfig,
    TerrainTypeConfig,
    TimestepSnapshot,
    ValidateMovesRequest,
    ViewBounds,
)


class TestAttributeRange:
    def test_valid(self):
        r = AttributeRange(min_val=1, max_val=6)
        assert r.min_val == 1
        assert r.max_val == 6

    def test_from_dict(self):
        r = AttributeRange(**{"min_val": 1, "max_val": 6})
        assert r.min_val == 1


class TestTerrainConfig:
    def test_defaults(self):
        tc = TerrainConfig()
        assert tc.empty.walkable is True
        assert tc.obstacle.walkable is False
        assert tc.obstacle.cost == 999999.0

    def test_custom(self):
        tc = TerrainConfig(
            empty=TerrainTypeConfig(walkable=True, cost=0.5),
        )
        assert tc.empty.cost == 0.5
        assert tc.obstacle.walkable is False

    def test_model_dump(self):
        tc = TerrainConfig()
        d = tc.model_dump()
        assert d["empty"]["walkable"] is True
        assert d["obstacle"]["cost"] == 999999.0


class TestAgentDecisionInput:
    def test_valid(self):
        d = AgentDecisionInput(agent_id="agent_0", target_position=[5, 10])
        assert d.agent_id == "agent_0"
        assert d.target_position == [5, 10]

    def test_rejects_short_position(self):
        with pytest.raises(ValidationError):
            AgentDecisionInput(agent_id="agent_0", target_position=[5])

    def test_rejects_long_position(self):
        with pytest.raises(ValidationError):
            AgentDecisionInput(agent_id="agent_0", target_position=[1, 2, 3])


class TestMoveModels:
    def test_move_result(self):
        m = MoveResult(agent_id="a1", position=[3, 4])
        assert m.agent_id == "a1"

    def test_move_failure(self):
        f = MoveFailure(agent_id="a1", target=[3, 4], reason="out of bounds")
        assert f.reason == "out of bounds"

    def test_move_conflict(self):
        c = MoveConflict(
            cell=[3, 4],
            agents=["a1", "a2"],
            winner="a1",
            reason="First agent wins",
        )
        assert c.winner == "a1"
        assert len(c.agents) == 2


class TestViewBounds:
    def test_valid(self):
        v = ViewBounds(min_row=0, max_row=10, min_col=0, max_col=10)
        assert v.max_row == 10


class TestAgentInView:
    def test_valid(self):
        a = AgentInView(
            agent_id="a1",
            position=[5, 5],
            relative_position=[2, 2],
            type="gatherer",
        )
        assert a.type == "gatherer"


class TestSimulationSummary:
    def test_valid(self):
        s = SimulationSummary(
            simulation_id="sim-1",
            total_turns=100,
            final_agents=20,
            total_agents=50,
            mortality_rate=0.6,
            duration_seconds=45.5,
        )
        assert s.mortality_rate == 0.6


class TestInitializeWorldRequest:
    def test_terrain_config_as_model(self):
        req = InitializeWorldRequest(
            scenario_name="sugarscape",
            terrain_config=TerrainConfig(),
        )
        assert req.terrain_config is not None
        assert req.terrain_config.empty.walkable is True

    def test_terrain_config_from_dict(self):
        req = InitializeWorldRequest(
            scenario_name="sugarscape",
            terrain_config={
                "empty": {"walkable": True, "cost": 1.0},
                "obstacle": {"walkable": False, "cost": 999999.0},
                "water": {"walkable": True, "cost": 2.0},
                "forest": {"walkable": True, "cost": 1.5},
            },
        )
        assert req.terrain_config.obstacle.walkable is False

    def test_terrain_config_none(self):
        req = InitializeWorldRequest(scenario_name="sugarscape")
        assert req.terrain_config is None


class TestSpawnAgentsRequest:
    def test_attribute_range_objects(self):
        req = SpawnAgentsRequest(
            simulation_id="sim-1",
            count=50,
            attributes={
                "vision": AttributeRange(min_val=1, max_val=6),
                "metabolism": AttributeRange(min_val=1, max_val=4),
            },
        )
        assert req.attributes["vision"].min_val == 1
        assert req.attributes["metabolism"].max_val == 4

    def test_attribute_range_from_dict(self):
        req = SpawnAgentsRequest(
            simulation_id="sim-1",
            count=50,
            attributes={
                "vision": {"min_val": 1, "max_val": 6},
                "metabolism": {"min_val": 1, "max_val": 4},
            },
        )
        assert req.attributes["vision"].max_val == 6


class TestDecisionRequestModels:
    def test_validate_moves_request(self):
        req = ValidateMovesRequest(
            simulation_id="sim-1",
            decisions=[
                AgentDecisionInput(agent_id="a1", target_position=[1, 2]),
                {"agent_id": "a2", "target_position": [3, 4]},
            ],
        )
        assert len(req.decisions) == 2
        assert req.decisions[1].agent_id == "a2"

    def test_apply_turn_request(self):
        req = ApplyTurnRequest(
            simulation_id="sim-1",
            decisions=[{"agent_id": "a1", "target_position": [1, 2]}],
        )
        assert req.decisions[0].agent_id == "a1"

    def test_apply_moves_request(self):
        req = ApplyMovesRequest(
            simulation_id="sim-1",
            moves=[{"agent_id": "a1", "target_position": [1, 2]}],
        )
        assert req.moves[0].target_position == [1, 2]


class TestAgentSnapshot:
    def test_valid(self):
        s = AgentSnapshot(
            position=[5, 10],
            type="gatherer",
            attributes={"vision": 3, "metabolism": 2, "sugar": 15},
            status="active",
        )
        assert s.position == [5, 10]
        assert s.attributes["sugar"] == 15

    def test_defaults(self):
        s = AgentSnapshot(position=[0, 0])
        assert s.type == "unknown"
        assert s.status == "active"
        assert s.attributes == {}

    def test_rejects_invalid_status(self):
        with pytest.raises(ValidationError):
            AgentSnapshot(position=[0, 0], status="dead")

    def test_rejects_short_position(self):
        with pytest.raises(ValidationError):
            AgentSnapshot(position=[0])


class TestTimestepSnapshot:
    def test_valid(self):
        snap = TimestepSnapshot(
            agents={
                "a0": AgentSnapshot(
                    position=[1, 2],
                    type="gatherer",
                    attributes={"sugar": 10},
                    status="active",
                )
            },
            resources=[[0, 1], [2, 3]],
            deaths=["a1"],
            spawns=0,
            resources_gathered=5,
            active_count=1,
        )
        assert snap.agents["a0"].attributes["sugar"] == 10
        assert snap.deaths == ["a1"]

    def test_defaults(self):
        snap = TimestepSnapshot()
        assert snap.agents == {}
        assert snap.resources == []
        assert snap.deaths == []
        assert snap.spawns == 0
        assert snap.resources_gathered == 0
        assert snap.active_count == 0

    def test_model_dump_nested(self):
        snap = TimestepSnapshot(
            agents={
                "a0": AgentSnapshot(
                    position=[1, 2],
                    attributes={"vision": 3, "sugar": 10},
                )
            },
        )
        d = snap.model_dump()
        assert d["agents"]["a0"]["attributes"]["vision"] == 3


class TestAnalysisSummary:
    def test_valid(self):
        s = AnalysisSummary(
            simulation_id="sim-1",
            total_turns=50,
            initial_agents=100,
            final_agents=30,
            total_deaths=70,
            survival_rate=0.3,
            mean_gini=0.45,
            final_gini=0.52,
        )
        assert s.survival_rate == 0.3
        assert s.mean_gini == 0.45


class TestAnalysisMetrics:
    def test_valid(self):
        summary = AnalysisSummary(
            simulation_id="sim-1",
            total_turns=3,
            initial_agents=10,
            final_agents=8,
            total_deaths=2,
            survival_rate=0.8,
            mean_gini=0.3,
            final_gini=0.35,
        )
        m = AnalysisMetrics(
            simulation_id="sim-1",
            turn_numbers=[1, 2, 3],
            gini_values=[0.25, 0.3, 0.35],
            population=[10, 9, 8],
            survival_curve={"0": 1.0, "1": 0.9, "2": 0.8},
            survival_by_vision={"2": 5, "4": 8},
            survival_by_metabolism={"1": 7, "3": 4},
            summary=summary,
        )
        assert m.summary.final_gini == 0.35
        assert len(m.gini_values) == 3

    def test_model_dump(self):
        summary = AnalysisSummary(
            simulation_id="sim-1",
            total_turns=1,
            initial_agents=5,
            final_agents=5,
            total_deaths=0,
            survival_rate=1.0,
            mean_gini=0.0,
            final_gini=0.0,
        )
        m = AnalysisMetrics(
            simulation_id="sim-1",
            turn_numbers=[1],
            gini_values=[0.0],
            population=[5],
            summary=summary,
        )
        d = m.model_dump()
        assert d["summary"]["simulation_id"] == "sim-1"
        assert d["survival_curve"] == {}
