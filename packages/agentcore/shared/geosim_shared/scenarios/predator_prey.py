# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Predator-prey scenario implementation."""

import json
import random
from typing import Any

from geosim_shared.models import AgentDecisionInput, AttributeRange, TerrainConfig
from geosim_shared.scenarios.base import (
    OBSTACLE_TERRAIN,
    AgentTypeConfig,
    ScenarioConfig,
    ScenarioMechanics,
    TurnEffects,
    WorldData,
)
from geosim_shared.scenarios.registry import register_scenario

ENERGY_GAIN_FROM_PREY = 15
HUNTING_RANGE = 1
GRASS_MAX_LEVEL = 2
ROCK_TERRAIN = OBSTACLE_TERRAIN
GRASS_TERRAIN = 0

PREDATOR_PREY_CONFIG = ScenarioConfig(
    name="predator_prey",
    display_name="Predator-Prey",
    description="Lotka-Volterra inspired predator-prey ecosystem simulation",
    default_width=30,
    default_height=30,
    max_turns=300,
    resource_regrowth_probability=0.1,
    agent_types=[
        AgentTypeConfig(
            name="prey",
            default_count=30,
            attributes={
                "vision": AttributeRange(min_val=2, max_val=5),
                "metabolism": AttributeRange(min_val=1, max_val=2),
                "energy": AttributeRange(min_val=5, max_val=15),
                "reproduction_threshold": AttributeRange(min_val=15, max_val=15),
            },
            prompt_template="predator_prey/prey_agent.md",
            turn_prompt_template="predator_prey/turn_prompt.md",
        ),
        AgentTypeConfig(
            name="predator",
            default_count=8,
            attributes={
                "vision": AttributeRange(min_val=3, max_val=7),
                "metabolism": AttributeRange(min_val=1, max_val=2),
                "energy": AttributeRange(min_val=10, max_val=20),
                "reproduction_threshold": AttributeRange(min_val=20, max_val=20),
            },
            prompt_template="predator_prey/predator_agent.md",
            turn_prompt_template="predator_prey/turn_prompt.md",
        ),
    ],
)


class PredatorPreyMechanics(ScenarioMechanics):
    """Predator-prey ecosystem simulation mechanics."""

    def generate_world(
        self, width: int, height: int, config: dict[str, Any]
    ) -> WorldData:
        rock_pct = config.get("rock_percentage", 0.05)

        grid = [[GRASS_TERRAIN for _ in range(width)] for _ in range(height)]
        resources = [[0 for _ in range(width)] for _ in range(height)]
        max_resources = [[0 for _ in range(width)] for _ in range(height)]

        for r in range(height):
            for c in range(width):
                if random.random() < rock_pct:
                    grid[r][c] = ROCK_TERRAIN
                    resources[r][c] = 0
                    max_resources[r][c] = 0
                else:
                    grass_level = random.randint(0, GRASS_MAX_LEVEL)
                    resources[r][c] = grass_level
                    max_resources[r][c] = GRASS_MAX_LEVEL

        return WorldData(
            grid=grid,
            resources=resources,
            max_resources=max_resources,
        )

    def get_terrain_config(self) -> TerrainConfig:
        return TerrainConfig()

    def get_prompt_variables(self, agent_type: str) -> dict[str, Any]:
        type_config = next(
            t for t in PREDATOR_PREY_CONFIG.agent_types if t.name == agent_type
        )
        return {
            "scenario_name": "Predator-Prey",
            "group_size": 10,
            "vision_range": [
                type_config.attributes["vision"].min_val,
                type_config.attributes["vision"].max_val,
            ],
            "metabolism_range": [
                type_config.attributes["metabolism"].min_val,
                type_config.attributes["metabolism"].max_val,
            ],
        }

    def get_turn_prompt_variables(
        self,
        turn: int,
        agent_ids: list[str],
        views: dict[str, Any],
    ) -> dict[str, Any]:
        is_predator = any("predator" in aid for aid in agent_ids)
        if is_predator:
            criteria = (
                "- Visible prey (location and distance)\n"
                "- Current energy level\n"
                "- Metabolism cost per turn\n"
                "- Nearby predators (competition for prey)"
            )
        else:
            criteria = (
                "- Visible predators (threat assessment)\n"
                "- Visible grass resources\n"
                "- Current energy level\n"
                "- Metabolism cost per turn\n"
                "- Escape routes from predators"
            )
        return {
            "turn": turn,
            "agent_ids": agent_ids,
            "views_json": json.dumps(views, indent=2),
            "agent_count": len(agent_ids),
            "decision_criteria": criteria,
        }

    def resolve_conflicts(
        self,
        decisions: list[AgentDecisionInput],
    ) -> list[AgentDecisionInput]:
        """Allow cross-type cell sharing; block same-type conflicts."""
        type_cells: dict[str, dict[tuple[int, ...], str]] = {}
        valid: list[AgentDecisionInput] = []

        for d in decisions:
            agent_type = "predator" if "predator" in d.agent_id else "prey"
            key = tuple(d.target_position)

            if agent_type not in type_cells:
                type_cells[agent_type] = {}

            if key not in type_cells[agent_type]:
                type_cells[agent_type][key] = d.agent_id
                valid.append(d)

        return valid

    def apply_turn_effects(
        self,
        world_state: dict[str, Any],
        agents: list[dict[str, Any]],
        decisions: list[AgentDecisionInput],
    ) -> TurnEffects:
        valid_moves = self.resolve_conflicts(decisions)
        resources = world_state.get("resources", [])

        agent_map: dict[str, dict[str, Any]] = {a["agent_id"]: a for a in agents}

        # 1. Apply moves
        for move in valid_moves:
            if move.agent_id in agent_map:
                agent_map[move.agent_id]["position"] = move.target_position

        # Build position index for hunting
        position_agents: dict[tuple[int, int], list[str]] = {}
        for agent in agents:
            pos = tuple(agent["position"])
            if pos not in position_agents:
                position_agents[pos] = []
            position_agents[pos].append(agent["agent_id"])

        deaths: list[str] = []
        death_reasons: dict[str, str] = {}
        attribute_updates: dict[str, dict[str, Any]] = {}
        eaten_set: set[str] = set()
        prey_eaten_count = 0

        # Initialize attribute updates from current state
        for agent in agents:
            attribute_updates[agent["agent_id"]] = dict(agent.get("attributes", {}))

        # 2. Predator hunting (within HUNTING_RANGE Manhattan distance)
        predators = [a for a in agents if a.get("type") == "predator"]
        for predator in predators:
            p_r, p_c = predator["position"]
            nearby_prey: list[tuple[int, str]] = []
            for dr in range(-HUNTING_RANGE, HUNTING_RANGE + 1):
                for dc in range(-HUNTING_RANGE, HUNTING_RANGE + 1):
                    if abs(dr) + abs(dc) > HUNTING_RANGE:
                        continue
                    pos = (p_r + dr, p_c + dc)
                    for aid in position_agents.get(pos, []):
                        if (
                            aid != predator["agent_id"]
                            and agent_map[aid].get("type") == "prey"
                            and aid not in eaten_set
                        ):
                            dist = abs(dr) + abs(dc)
                            nearby_prey.append((dist, aid))

            if nearby_prey:
                nearby_prey.sort()
                victim_id = nearby_prey[0][1]
                eaten_set.add(victim_id)
                deaths.append(victim_id)
                death_reasons[victim_id] = "eaten"
                prey_eaten_count += 1
                attribute_updates[predator["agent_id"]]["energy"] = (
                    attribute_updates[predator["agent_id"]].get("energy", 0)
                    + ENERGY_GAIN_FROM_PREY
                )

        # 3. Prey grazing (only surviving prey)
        grass_consumed = 0
        prey_agents = [
            a
            for a in agents
            if a.get("type") == "prey" and a["agent_id"] not in eaten_set
        ]
        for prey in prey_agents:
            r, c = prey["position"]
            if resources and r < len(resources) and c < len(resources[r]):
                grass = resources[r][c]
                if grass > 0:
                    attribute_updates[prey["agent_id"]]["energy"] = (
                        attribute_updates[prey["agent_id"]].get("energy", 0) + grass
                    )
                    resources[r][c] = 0
                    grass_consumed += grass

        # 4. Metabolism
        for agent in agents:
            if agent["agent_id"] in eaten_set:
                continue
            attrs = attribute_updates[agent["agent_id"]]
            metabolism = attrs.get("metabolism", 1)
            attrs["energy"] = attrs.get("energy", 0) - metabolism

        # 5. Starvation deaths
        prey_starved = 0
        predators_starved = 0
        for agent in agents:
            aid = agent["agent_id"]
            if aid in eaten_set:
                continue
            if attribute_updates[aid].get("energy", 0) <= 0:
                deaths.append(aid)
                death_reasons[aid] = "starvation"
                if agent.get("type") == "predator":
                    predators_starved += 1
                else:
                    prey_starved += 1

        dead_set = set(deaths)

        # 6. Reproduction
        spawns: list[dict[str, Any]] = []
        width = world_state.get("width", len(resources[0]) if resources else 0)
        height = world_state.get("height", len(resources))
        for agent in agents:
            aid = agent["agent_id"]
            if aid in dead_set:
                continue
            attrs = attribute_updates[aid]
            threshold = attrs.get("reproduction_threshold", 999)
            energy = attrs.get("energy", 0)
            if energy >= threshold:
                spawn_pos = self._find_adjacent_open(
                    agent["position"], width, height, world_state.get("grid", [])
                )
                if spawn_pos:
                    half_energy = energy // 2
                    attrs["energy"] = half_energy
                    spawn_attrs = dict(attrs)
                    spawn_attrs["energy"] = energy - half_energy
                    spawns.append(
                        {
                            "position": spawn_pos,
                            "type": agent.get("type", "default"),
                            "attributes": spawn_attrs,
                        }
                    )

        # Grass regrowth is handled by advance_timestep (world_service)

        return TurnEffects(
            moves=valid_moves,
            deaths=deaths,
            death_reasons=death_reasons,
            spawns=spawns,
            attribute_updates=attribute_updates,
            resource_changes=resources,
            metadata={
                "resources_gathered": grass_consumed,
                "prey_eaten": prey_eaten_count,
                "prey_starved": prey_starved,
                "predators_starved": predators_starved,
                "reproductions": len(spawns),
                "wealth_attribute": "energy",
            },
        )

    def _find_adjacent_open(
        self,
        position: list[int],
        width: int,
        height: int,
        grid: list[list[int]],
    ) -> list[int] | None:
        """Find an adjacent walkable cell for spawning."""
        r, c = position
        neighbors = [
            (r - 1, c),
            (r + 1, c),
            (r, c - 1),
            (r, c + 1),
            (r - 1, c - 1),
            (r - 1, c + 1),
            (r + 1, c - 1),
            (r + 1, c + 1),
        ]
        random.shuffle(neighbors)
        for nr, nc in neighbors:
            if 0 <= nr < height and 0 <= nc < width:
                if not grid or grid[nr][nc] != ROCK_TERRAIN:
                    return [nr, nc]
        return None

    def check_termination(
        self,
        timestep: int,
        agents: list[dict[str, Any]],
        world_state: dict[str, Any],
        config: ScenarioConfig,
    ) -> tuple[bool, str | None]:
        active = [a for a in agents if a.get("status") == "active"]
        if len(active) == 0:
            return True, "ecosystem_collapse"

        active_prey = [a for a in active if a.get("type") == "prey"]
        active_predators = [a for a in active if a.get("type") == "predator"]

        if len(active_predators) == 0:
            return True, "predators_extinct"
        if len(active_prey) == 0:
            return True, "prey_extinct"
        if timestep >= config.max_turns:
            return True, "max_turns_reached"
        return False, None

    def format_turn_display(
        self,
        timestep: int,
        snapshot: dict[str, Any],
        elapsed_seconds: int,
    ) -> str:
        agents = snapshot.get("agents", {})
        active = [a for a in agents.values() if a.get("status") == "active"]

        prey_count = sum(1 for a in active if a.get("type") == "prey")
        pred_count = sum(1 for a in active if a.get("type") == "predator")

        death_ids = snapshot.get("deaths", [])
        eaten = sum(1 for d in death_ids if agents.get(d, {}).get("type") == "prey")
        starved = len(death_ids) - eaten
        spawns = snapshot.get("spawns", 0)

        ratio = f"{prey_count / pred_count:.1f}:1" if pred_count > 0 else "N/A"

        prey_energies = [
            a.get("attributes", {}).get("energy", 0)
            for a in active
            if a.get("type") == "prey"
        ]
        pred_energies = [
            a.get("attributes", {}).get("energy", 0)
            for a in active
            if a.get("type") == "predator"
        ]
        avg_prey = sum(prey_energies) / len(prey_energies) if prey_energies else 0
        avg_pred = sum(pred_energies) / len(pred_energies) if pred_energies else 0

        return (
            f"[{elapsed_seconds}s] Turn {timestep} | "
            f"Prey: {prey_count} | Predators: {pred_count} | "
            f"Deaths: {len(death_ids)} ({eaten} eaten, {starved} starved) | "
            f"Spawns: {spawns} | "
            f"Ratio: {ratio} | "
            f"Avg Energy: prey={avg_prey:.0f}, pred={avg_pred:.0f}"
        )


register_scenario(PREDATOR_PREY_CONFIG, PredatorPreyMechanics)
