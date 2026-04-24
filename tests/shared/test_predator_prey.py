# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for predator-prey scenario."""

from geosim_shared.models import AgentDecisionInput, AttributeRange
from geosim_shared.scenarios.predator_prey import (
    PREDATOR_PREY_CONFIG,
    PredatorPreyMechanics,
)
from geosim_shared.scenarios.registry import get_scenario


class TestPredatorPreyConfig:
    def test_config_name(self):
        assert PREDATOR_PREY_CONFIG.name == "predator_prey"
        assert PREDATOR_PREY_CONFIG.display_name == "Predator-Prey"

    def test_two_agent_types(self):
        assert len(PREDATOR_PREY_CONFIG.agent_types) == 2
        names = [t.name for t in PREDATOR_PREY_CONFIG.agent_types]
        assert "prey" in names
        assert "predator" in names

    def test_prey_attributes(self):
        prey = next(t for t in PREDATOR_PREY_CONFIG.agent_types if t.name == "prey")
        assert prey.attributes["vision"] == AttributeRange(min_val=2, max_val=5)
        assert prey.attributes["metabolism"] == AttributeRange(min_val=1, max_val=2)
        assert prey.attributes["energy"] == AttributeRange(min_val=5, max_val=15)
        assert prey.attributes["reproduction_threshold"] == AttributeRange(
            min_val=15, max_val=15
        )

    def test_predator_attributes(self):
        pred = next(t for t in PREDATOR_PREY_CONFIG.agent_types if t.name == "predator")
        assert pred.attributes["vision"] == AttributeRange(min_val=3, max_val=7)
        assert pred.attributes["metabolism"] == AttributeRange(min_val=1, max_val=2)
        assert pred.attributes["energy"] == AttributeRange(min_val=10, max_val=20)

    def test_prompt_templates(self):
        prey = next(t for t in PREDATOR_PREY_CONFIG.agent_types if t.name == "prey")
        pred = next(t for t in PREDATOR_PREY_CONFIG.agent_types if t.name == "predator")
        assert prey.prompt_template == "predator_prey/prey_agent.md"
        assert pred.prompt_template == "predator_prey/predator_agent.md"
        assert prey.turn_prompt_template == "predator_prey/turn_prompt.md"
        assert pred.turn_prompt_template == "predator_prey/turn_prompt.md"


class TestPredatorPreyRegistry:
    def test_registered(self):
        config, mechanics = get_scenario("predator_prey")
        assert config.name == "predator_prey"
        assert isinstance(mechanics, PredatorPreyMechanics)


class TestPredatorPreyMechanics:
    def setup_method(self):
        self.mechanics = PredatorPreyMechanics()

    def test_generate_world_dimensions(self):
        world = self.mechanics.generate_world(20, 15, {})
        assert len(world.grid) == 15
        assert len(world.grid[0]) == 20
        assert len(world.resources) == 15
        assert len(world.resources[0]) == 20
        assert world.max_resources is not None

    def test_generate_world_has_grass(self):
        world = self.mechanics.generate_world(40, 40, {"rock_percentage": 0.0})
        total = sum(sum(row) for row in world.resources)
        assert total > 0

    def test_generate_world_has_rocks(self):
        world = self.mechanics.generate_world(40, 40, {"rock_percentage": 1.0})
        rock_count = sum(cell for row in world.grid for cell in row)
        assert rock_count == 40 * 40

    def test_terrain_config(self):
        tc = self.mechanics.get_terrain_config()
        assert tc.empty.walkable is True
        assert tc.obstacle.walkable is False

    def test_prompt_variables_prey(self):
        pvars = self.mechanics.get_prompt_variables("prey")
        assert pvars["scenario_name"] == "Predator-Prey"
        assert pvars["vision_range"] == [2, 5]
        assert pvars["metabolism_range"] == [1, 2]

    def test_prompt_variables_predator(self):
        pvars = self.mechanics.get_prompt_variables("predator")
        assert pvars["scenario_name"] == "Predator-Prey"
        assert pvars["vision_range"] == [3, 7]
        assert pvars["metabolism_range"] == [1, 2]

    def test_apply_turn_prey_eats_grass(self):
        agents = [
            {
                "agent_id": "prey_000",
                "position": [1, 1],
                "attributes": {
                    "vision": 3,
                    "metabolism": 1,
                    "energy": 10,
                    "reproduction_threshold": 20,
                },
                "type": "prey",
                "status": "active",
            },
        ]
        decisions = [
            AgentDecisionInput(agent_id="prey_000", target_position=[1, 2]),
        ]
        world_state = {
            "resources": [[0, 0, 3], [0, 0, 3], [0, 0, 0]],
            "max_resources": [[3, 3, 3], [3, 3, 3], [3, 3, 3]],
            "grid": [[0, 0, 0], [0, 0, 0], [0, 0, 0]],
            "width": 3,
            "height": 3,
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)

        energy = effects.attribute_updates["prey_000"]["energy"]
        # Started with 10, ate 3 grass, lost 1 metabolism = 12
        assert energy == 12

    def test_apply_turn_predator_eats_prey(self):
        agents = [
            {
                "agent_id": "predator_000",
                "position": [1, 1],
                "attributes": {
                    "vision": 5,
                    "metabolism": 2,
                    "energy": 15,
                    "reproduction_threshold": 25,
                },
                "type": "predator",
                "status": "active",
            },
            {
                "agent_id": "prey_000",
                "position": [1, 2],
                "attributes": {
                    "vision": 3,
                    "metabolism": 1,
                    "energy": 10,
                    "reproduction_threshold": 20,
                },
                "type": "prey",
                "status": "active",
            },
        ]
        # Predator moves to prey's cell
        decisions = [
            AgentDecisionInput(agent_id="predator_000", target_position=[1, 2]),
            AgentDecisionInput(agent_id="prey_000", target_position=[1, 2]),
        ]
        world_state = {
            "resources": [[0, 0, 0], [0, 0, 0], [0, 0, 0]],
            "max_resources": [[3, 3, 3], [3, 3, 3], [3, 3, 3]],
            "grid": [[0, 0, 0], [0, 0, 0], [0, 0, 0]],
            "width": 3,
            "height": 3,
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)

        assert "prey_000" in effects.deaths
        assert effects.death_reasons["prey_000"] == "eaten"
        # Predator: 15 + 15 (eating) - 2 (metabolism) = 28, then reproduce (28 >= 25): 28 // 2 = 14
        assert effects.attribute_updates["predator_000"]["energy"] == 14
        assert len(effects.spawns) == 1
        assert effects.spawns[0]["type"] == "predator"

    def test_apply_turn_metabolism_deduction(self):
        agents = [
            {
                "agent_id": "prey_000",
                "position": [0, 0],
                "attributes": {
                    "vision": 2,
                    "metabolism": 2,
                    "energy": 10,
                    "reproduction_threshold": 20,
                },
                "type": "prey",
                "status": "active",
            },
        ]
        decisions = [
            AgentDecisionInput(agent_id="prey_000", target_position=[0, 0]),
        ]
        world_state = {
            "resources": [[0]],
            "max_resources": [[3]],
            "grid": [[0]],
            "width": 1,
            "height": 1,
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)
        # 10 - 2 (metabolism) = 8
        assert effects.attribute_updates["prey_000"]["energy"] == 8

    def test_apply_turn_starvation(self):
        agents = [
            {
                "agent_id": "predator_000",
                "position": [0, 0],
                "attributes": {
                    "vision": 3,
                    "metabolism": 3,
                    "energy": 2,
                    "reproduction_threshold": 25,
                },
                "type": "predator",
                "status": "active",
            },
        ]
        decisions = [
            AgentDecisionInput(agent_id="predator_000", target_position=[0, 0]),
        ]
        world_state = {
            "resources": [[0]],
            "max_resources": [[3]],
            "grid": [[0]],
            "width": 1,
            "height": 1,
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)

        assert "predator_000" in effects.deaths
        assert effects.death_reasons["predator_000"] == "starvation"

    def test_apply_turn_reproduction(self):
        agents = [
            {
                "agent_id": "prey_000",
                "position": [1, 1],
                "attributes": {
                    "vision": 3,
                    "metabolism": 1,
                    "energy": 14,
                    "reproduction_threshold": 12,
                },
                "type": "prey",
                "status": "active",
            },
        ]
        decisions = [
            AgentDecisionInput(agent_id="prey_000", target_position=[1, 1]),
        ]
        world_state = {
            "resources": [[0, 0, 0], [0, 0, 0], [0, 0, 0]],
            "max_resources": [[3, 3, 3], [3, 3, 3], [3, 3, 3]],
            "grid": [[0, 0, 0], [0, 0, 0], [0, 0, 0]],
            "width": 3,
            "height": 3,
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)

        # Energy after metabolism: 14 - 1 = 13, >= 12 threshold -> reproduce
        assert len(effects.spawns) == 1
        spawn = effects.spawns[0]
        assert spawn["type"] == "prey"
        # Parent gets half (6), offspring gets other half (7)
        parent_energy = effects.attribute_updates["prey_000"]["energy"]
        offspring_energy = spawn["attributes"]["energy"]
        assert parent_energy + offspring_energy == 13

    def test_resolve_conflicts_cross_type_allowed(self):
        decisions = [
            AgentDecisionInput(agent_id="predator_000", target_position=[1, 1]),
            AgentDecisionInput(agent_id="prey_000", target_position=[1, 1]),
        ]
        valid = self.mechanics.resolve_conflicts(decisions)
        assert len(valid) == 2

    def test_resolve_conflicts_same_type_blocked(self):
        decisions = [
            AgentDecisionInput(agent_id="prey_000", target_position=[1, 1]),
            AgentDecisionInput(agent_id="prey_001", target_position=[1, 1]),
        ]
        valid = self.mechanics.resolve_conflicts(decisions)
        assert len(valid) == 1
        assert valid[0].agent_id == "prey_000"

    def test_check_termination_predators_extinct(self):
        agents = [
            {"agent_id": "prey_000", "status": "active", "type": "prey"},
            {"agent_id": "predator_000", "status": "dead", "type": "predator"},
        ]
        should_stop, reason = self.mechanics.check_termination(
            5, agents, {}, PREDATOR_PREY_CONFIG
        )
        assert should_stop is True
        assert reason == "predators_extinct"

    def test_check_termination_prey_extinct(self):
        agents = [
            {"agent_id": "prey_000", "status": "dead", "type": "prey"},
            {"agent_id": "predator_000", "status": "active", "type": "predator"},
        ]
        should_stop, reason = self.mechanics.check_termination(
            5, agents, {}, PREDATOR_PREY_CONFIG
        )
        assert should_stop is True
        assert reason == "prey_extinct"

    def test_check_termination_ecosystem_collapse(self):
        agents = [
            {"agent_id": "prey_000", "status": "dead", "type": "prey"},
            {"agent_id": "predator_000", "status": "dead", "type": "predator"},
        ]
        should_stop, reason = self.mechanics.check_termination(
            5, agents, {}, PREDATOR_PREY_CONFIG
        )
        assert should_stop is True
        assert reason == "ecosystem_collapse"

    def test_check_termination_max_turns(self):
        agents = [
            {"agent_id": "prey_000", "status": "active", "type": "prey"},
            {"agent_id": "predator_000", "status": "active", "type": "predator"},
        ]
        should_stop, reason = self.mechanics.check_termination(
            300, agents, {}, PREDATOR_PREY_CONFIG
        )
        assert should_stop is True
        assert reason == "max_turns_reached"

    def test_check_termination_continue(self):
        agents = [
            {"agent_id": "prey_000", "status": "active", "type": "prey"},
            {"agent_id": "predator_000", "status": "active", "type": "predator"},
        ]
        should_stop, reason = self.mechanics.check_termination(
            5, agents, {}, PREDATOR_PREY_CONFIG
        )
        assert should_stop is False
        assert reason is None

    def test_grass_regrowth(self):
        agents: list[dict] = []
        decisions: list[AgentDecisionInput] = []
        world_state = {
            "resources": [[0, 0], [0, 0]],
            "max_resources": [[3, 3], [3, 3]],
            "grid": [[0, 0], [0, 0]],
            "width": 2,
            "height": 2,
        }
        effects = self.mechanics.apply_turn_effects(world_state, agents, decisions)
        assert effects.resource_changes is not None
        # Regrowth is handled by advance_timestep, not apply_turn_effects
        for row in effects.resource_changes:
            for val in row:
                assert val == 0

    def test_get_turn_prompt_variables_prey(self):
        result = self.mechanics.get_turn_prompt_variables(
            turn=5,
            agent_ids=["prey_000", "prey_001"],
            views={"prey_000": {}},
        )
        assert result["turn"] == 5
        assert result["agent_count"] == 2
        assert "grass" in result["decision_criteria"].lower()

    def test_get_turn_prompt_variables_predator(self):
        result = self.mechanics.get_turn_prompt_variables(
            turn=5,
            agent_ids=["predator_000", "predator_001"],
            views={"predator_000": {}},
        )
        assert "prey" in result["decision_criteria"].lower()

    def test_metadata_has_wealth_attribute(self):
        effects = self.mechanics.apply_turn_effects(
            {
                "resources": [[0]],
                "max_resources": [[3]],
                "grid": [[0]],
                "width": 1,
                "height": 1,
            },
            [],
            [],
        )
        assert effects.metadata["wealth_attribute"] == "energy"

    def test_format_turn_display(self):
        snapshot = {
            "active_count": 98,
            "deaths": ["prey_001", "predator_005"],
            "spawns": 3,
            "agents": {
                "prey_000": {
                    "status": "active",
                    "type": "prey",
                    "attributes": {"energy": 10},
                },
                "prey_001": {
                    "status": "inactive",
                    "type": "prey",
                    "attributes": {"energy": 0},
                },
                "predator_000": {
                    "status": "active",
                    "type": "predator",
                    "attributes": {"energy": 18},
                },
                "predator_005": {
                    "status": "inactive",
                    "type": "predator",
                    "attributes": {"energy": 0},
                },
            },
        }
        result = self.mechanics.format_turn_display(5, snapshot, 120)
        assert "Prey: 1" in result
        assert "Predators: 1" in result
        assert "Ratio:" in result
        assert "Avg Energy:" in result
        assert "eaten" in result
        assert "Spawns: 3" in result
