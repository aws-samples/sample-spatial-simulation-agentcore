# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for scenario registry and mechanics."""

from typing import Any

import pytest

from geosim_shared.exceptions import ValidationError
from geosim_shared.models import AgentDecisionInput, AttributeRange, TerrainConfig
from geosim_shared.scenarios.base import (
    AgentTypeConfig,
    ScenarioConfig,
    ScenarioMechanics,
    TurnEffects,
    WorldData,
)
from geosim_shared.scenarios.registry import (
    _REGISTRY,
    get_scenario,
    list_scenarios,
    register_scenario,
)
from geosim_shared.scenarios.sugarscape import (
    SUGARSCAPE_CONFIG,
    SugarscapeMechanics,
)


class TestScenarioRegistry:
    def test_sugarscape_registered(self):
        assert "sugarscape" in _REGISTRY

    def test_get_scenario_returns_config_and_mechanics(self):
        config, mechanics = get_scenario("sugarscape")
        assert config.name == "sugarscape"
        assert isinstance(mechanics, SugarscapeMechanics)

    def test_get_scenario_unknown_raises(self):
        with pytest.raises(ValidationError, match="Unknown scenario"):
            get_scenario("nonexistent")

    def test_list_scenarios_includes_sugarscape(self):
        scenarios = list_scenarios()
        names = [s.name for s in scenarios]
        assert "sugarscape" in names

    def test_register_custom_scenario(self):
        class NoOpMechanics(ScenarioMechanics):
            def generate_world(
                self, width: int, height: int, config: dict[str, Any]
            ) -> WorldData:
                return WorldData(
                    grid=[[0] * width for _ in range(height)],
                    resources=[[0] * width for _ in range(height)],
                )

            def get_terrain_config(self) -> TerrainConfig:
                return TerrainConfig()

            def get_prompt_variables(self, agent_type: str) -> dict[str, Any]:
                return {}

            def get_turn_prompt_variables(
                self, turn: int, agent_ids: list[str], views: dict[str, Any]
            ) -> dict[str, Any]:
                return {"turn": turn, "agent_ids": agent_ids}

            def apply_turn_effects(
                self,
                world_state: dict[str, Any],
                agents: list[dict[str, Any]],
                decisions: list[AgentDecisionInput],
            ) -> TurnEffects:
                return TurnEffects(moves=[], deaths=[])

            def check_termination(
                self,
                timestep: int,
                agents: list[dict[str, Any]],
                world_state: dict[str, Any],
                config: ScenarioConfig,
            ) -> tuple[bool, str | None]:
                return timestep >= 10, "max_turns_reached" if timestep >= 10 else None

        noop_config = ScenarioConfig(
            name="noop_test",
            display_name="NoOp Test",
            description="Minimal test scenario",
            agent_types=[
                AgentTypeConfig(
                    name="idle",
                    default_count=5,
                    attributes={},
                    prompt_template="test.md",
                )
            ],
        )
        register_scenario(noop_config, NoOpMechanics)

        config, mechanics = get_scenario("noop_test")
        assert config.name == "noop_test"
        assert isinstance(mechanics, NoOpMechanics)

        # Test world generation
        world = mechanics.generate_world(10, 10, {})
        assert len(world.grid) == 10
        assert len(world.grid[0]) == 10

        # Test turn effects
        effects = mechanics.apply_turn_effects({}, [], [])
        assert effects.moves == []
        assert effects.deaths == []

        # Test termination
        assert mechanics.check_termination(5, [], {}, config) == (False, None)
        assert mechanics.check_termination(10, [], {}, config) == (
            True,
            "max_turns_reached",
        )

        # Clean up
        del _REGISTRY["noop_test"]


class TestGetAgentCounts:
    def test_defaults_no_total(self):
        counts = SUGARSCAPE_CONFIG.get_agent_counts()
        assert counts == {"gatherer": 50}

    def test_single_type_scaled(self):
        counts = SUGARSCAPE_CONFIG.get_agent_counts(100)
        assert counts == {"gatherer": 100}

    def test_multi_type_defaults(self):
        from geosim_shared.scenarios.predator_prey import PREDATOR_PREY_CONFIG

        counts = PREDATOR_PREY_CONFIG.get_agent_counts()
        assert counts == {"prey": 30, "predator": 8}

    def test_multi_type_scaled_proportional(self):
        from geosim_shared.scenarios.predator_prey import PREDATOR_PREY_CONFIG

        counts = PREDATOR_PREY_CONFIG.get_agent_counts(76)
        assert counts["prey"] + counts["predator"] == 76
        assert counts["prey"] == 60
        assert counts["predator"] == 16

    def test_remainder_goes_to_last_type(self):
        config = ScenarioConfig(
            name="test",
            display_name="Test",
            description="Test",
            agent_types=[
                AgentTypeConfig(
                    name="a", default_count=1, attributes={}, prompt_template="t.md"
                ),
                AgentTypeConfig(
                    name="b", default_count=1, attributes={}, prompt_template="t.md"
                ),
                AgentTypeConfig(
                    name="c", default_count=1, attributes={}, prompt_template="t.md"
                ),
            ],
        )
        counts = config.get_agent_counts(10)
        assert sum(counts.values()) == 10


class TestSugarscapeConfig:
    def test_config_values(self):
        assert SUGARSCAPE_CONFIG.name == "sugarscape"
        assert len(SUGARSCAPE_CONFIG.agent_types) == 1
        assert SUGARSCAPE_CONFIG.agent_types[0].name == "gatherer"

    def test_attribute_ranges(self):
        attrs = SUGARSCAPE_CONFIG.agent_types[0].attributes
        assert attrs["vision"] == AttributeRange(min_val=1, max_val=6)
        assert attrs["metabolism"] == AttributeRange(min_val=1, max_val=4)
        assert attrs["sugar"] == AttributeRange(min_val=5, max_val=25)


class TestSugarscapeMechanics:
    def setup_method(self):
        self.mechanics = SugarscapeMechanics()

    def test_generate_world_dimensions(self):
        world = self.mechanics.generate_world(20, 20, {})
        assert len(world.grid) == 20
        assert len(world.grid[0]) == 20
        assert len(world.resources) == 20
        assert len(world.resources[0]) == 20
        assert world.max_resources is not None
        assert len(world.max_resources) == 20

    def test_generate_world_has_resources(self):
        world = self.mechanics.generate_world(50, 50, {})
        total = sum(sum(row) for row in world.resources)
        assert total > 0

    def test_terrain_config(self):
        tc = self.mechanics.get_terrain_config()
        assert tc.empty.walkable is True
        assert tc.obstacle.walkable is False

    def test_prompt_variables(self):
        pvars = self.mechanics.get_prompt_variables("gatherer")
        assert pvars["scenario_name"] == "Sugarscape"
        assert "vision_range" in pvars
        assert "metabolism_range" in pvars

    def test_apply_turn_effects_basic(self):
        world = self.mechanics.generate_world(10, 10, {})
        agents = [
            {
                "agent_id": "a0",
                "position": [5, 5],
                "attributes": {"vision": 2, "metabolism": 1, "sugar": 10},
                "status": "active",
            },
        ]
        decisions = [
            AgentDecisionInput(agent_id="a0", target_position=[5, 6]),
        ]
        world_state = {
            "resources": world.resources,
            "max_resources": world.max_resources,
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)

        assert len(effects.moves) == 1
        assert effects.moves[0].agent_id == "a0"
        assert "a0" in effects.attribute_updates

    def test_apply_turn_effects_preserves_all_attributes(self):
        agents = [
            {
                "agent_id": "a0",
                "position": [0, 0],
                "attributes": {"vision": 4, "metabolism": 2, "sugar": 10},
                "status": "active",
            },
        ]
        decisions = [
            AgentDecisionInput(agent_id="a0", target_position=[0, 1]),
        ]
        world_state = {
            "resources": [[0, 3], [0, 0]],
            "max_resources": [[0, 3], [0, 0]],
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)

        updates = effects.attribute_updates["a0"]
        assert "vision" in updates, "vision must be preserved in attribute_updates"
        assert (
            "metabolism" in updates
        ), "metabolism must be preserved in attribute_updates"
        assert "sugar" in updates, "sugar must be present in attribute_updates"
        assert updates["vision"] == 4
        assert updates["metabolism"] == 2

    def test_apply_turn_effects_death(self):
        agents = [
            {
                "agent_id": "a0",
                "position": [0, 0],
                "attributes": {"vision": 1, "metabolism": 5, "sugar": 3},
                "status": "active",
            },
        ]
        decisions = [
            AgentDecisionInput(agent_id="a0", target_position=[0, 1]),
        ]
        world_state = {
            "resources": [[0, 0], [0, 0]],
            "max_resources": [[0, 0], [0, 0]],
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)

        assert "a0" in effects.deaths
        assert effects.death_reasons["a0"] == "starvation"

    def test_check_termination_all_dead(self):
        agents = [{"agent_id": "a0", "status": "dead"}]
        should_stop, reason = self.mechanics.check_termination(
            5, agents, {}, SUGARSCAPE_CONFIG
        )
        assert should_stop is True
        assert reason == "all_agents_dead"

    def test_check_termination_max_turns(self):
        agents = [{"agent_id": "a0", "status": "active"}]
        should_stop, reason = self.mechanics.check_termination(
            200, agents, {}, SUGARSCAPE_CONFIG
        )
        assert should_stop is True
        assert reason == "max_turns_reached"

    def test_check_termination_continue(self):
        agents = [{"agent_id": "a0", "status": "active"}]
        should_stop, reason = self.mechanics.check_termination(
            5, agents, {}, SUGARSCAPE_CONFIG
        )
        assert should_stop is False
        assert reason is None

    def test_resolve_conflicts(self):
        decisions = [
            AgentDecisionInput(agent_id="a0", target_position=[1, 1]),
            AgentDecisionInput(agent_id="a1", target_position=[1, 1]),
            AgentDecisionInput(agent_id="a2", target_position=[2, 2]),
        ]
        valid = self.mechanics.resolve_conflicts(decisions)
        assert len(valid) == 2
        ids = [d.agent_id for d in valid]
        assert "a0" in ids
        assert "a2" in ids
        assert "a1" not in ids

    def test_get_turn_prompt_variables(self):
        views = {"agent_0": {"position": [1, 1]}}
        result = self.mechanics.get_turn_prompt_variables(
            turn=5,
            agent_ids=["agent_0", "agent_1"],
            views=views,
        )
        assert result["turn"] == 5
        assert result["agent_count"] == 2
        assert "agent_0" in result["views_json"]
        assert "sugar reserves" in result["decision_criteria"]

    def test_turn_prompt_template_set(self):
        agent_type = SUGARSCAPE_CONFIG.agent_types[0]
        assert agent_type.turn_prompt_template == "sugarscape/turn_prompt.md"
        assert agent_type.prompt_template == "sugarscape/population_agent.md"

    def test_format_turn_display(self):
        snapshot = {
            "active_count": 40,
            "deaths": ["a0", "a1"],
            "resources_gathered": 50,
            "agents": {
                "a0": {"status": "inactive", "attributes": {"sugar": 0}},
                "a2": {"status": "active", "attributes": {"sugar": 15}},
                "a3": {"status": "active", "attributes": {"sugar": 8}},
            },
        }
        result = self.mechanics.format_turn_display(5, snapshot, 120)
        assert "Turn 5" in result
        assert "Gini" in result
        assert "Avg Wealth" in result
        assert "120s" in result


class TestMultiTypeSpawning:
    def test_type_prefixed_ids_no_collisions(self):
        """Agent IDs from different types should not collide."""
        ids_type_a = [f"predator_{i:03d}" for i in range(10)]
        ids_type_b = [f"prey_{i:03d}" for i in range(10)]
        all_ids = ids_type_a + ids_type_b
        assert len(set(all_ids)) == 20
