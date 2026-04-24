# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Sugarscape scenario implementation."""

import json
import math
from typing import Any

from geosim_shared.metrics import compute_gini
from geosim_shared.models import AgentDecisionInput, AttributeRange, TerrainConfig
from geosim_shared.scenarios.base import (
    AgentTypeConfig,
    ScenarioConfig,
    ScenarioMechanics,
    TurnEffects,
    WorldData,
)
from geosim_shared.scenarios.registry import register_scenario

SUGARSCAPE_CONFIG = ScenarioConfig(
    name="sugarscape",
    display_name="Sugarscape",
    description="Classic agent-based model with sugar resource gathering",
    agent_types=[
        AgentTypeConfig(
            name="gatherer",
            default_count=50,
            attributes={
                "vision": AttributeRange(min_val=1, max_val=6),
                "metabolism": AttributeRange(min_val=1, max_val=4),
                "sugar": AttributeRange(min_val=5, max_val=25),
            },
            prompt_template="sugarscape/population_agent.md",
            turn_prompt_template="sugarscape/turn_prompt.md",
        ),
    ],
)


class SugarscapeMechanics(ScenarioMechanics):
    """Sugarscape simulation mechanics."""

    def generate_world(
        self, width: int, height: int, config: dict[str, Any]
    ) -> WorldData:
        max_sugar = config.get("max_sugar", 4)

        grid = [[0 for _ in range(width)] for _ in range(height)]
        resources = [[0 for _ in range(width)] for _ in range(height)]
        max_resources = [[0 for _ in range(width)] for _ in range(height)]

        peak1 = (height // 4, width // 4)
        peak2 = (3 * height // 4, 3 * width // 4)
        peak_radius = min(width, height) // 4

        for r in range(height):
            for c in range(width):
                dist1 = math.sqrt((r - peak1[0]) ** 2 + (c - peak1[1]) ** 2)
                dist2 = math.sqrt((r - peak2[0]) ** 2 + (c - peak2[1]) ** 2)
                min_dist = min(dist1, dist2)

                if min_dist <= peak_radius / 4:
                    sugar_level = max_sugar
                elif min_dist <= peak_radius / 2:
                    sugar_level = max_sugar - 1
                elif min_dist <= 3 * peak_radius / 4:
                    sugar_level = max_sugar - 2
                elif min_dist <= peak_radius:
                    sugar_level = max(1, max_sugar - 3)
                else:
                    sugar_level = 0

                resources[r][c] = sugar_level
                max_resources[r][c] = sugar_level

        return WorldData(
            grid=grid,
            resources=resources,
            max_resources=max_resources,
        )

    def get_terrain_config(self) -> TerrainConfig:
        return TerrainConfig()

    def get_prompt_variables(self, agent_type: str) -> dict[str, Any]:
        gatherer = SUGARSCAPE_CONFIG.agent_types[0]
        return {
            "scenario_name": "Sugarscape",
            "group_size": 10,
            "vision_range": [
                gatherer.attributes["vision"].min_val,
                gatherer.attributes["vision"].max_val,
            ],
            "metabolism_range": [
                gatherer.attributes["metabolism"].min_val,
                gatherer.attributes["metabolism"].max_val,
            ],
        }

    def get_turn_prompt_variables(
        self,
        turn: int,
        agent_ids: list[str],
        views: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "turn": turn,
            "agent_ids": agent_ids,
            "views_json": json.dumps(views, indent=2),
            "agent_count": len(agent_ids),
            "decision_criteria": (
                "- Current sugar reserves\n"
                "- Visible resources\n"
                "- Nearby agents (competition)\n"
                "- Agent's vision and metabolism"
            ),
        }

    def apply_turn_effects(
        self,
        world_state: dict[str, Any],
        agents: list[dict[str, Any]],
        decisions: list[AgentDecisionInput],
    ) -> TurnEffects:
        valid_moves = self.resolve_conflicts(decisions)

        resources = world_state.get("resources", [])
        max_resources = world_state.get("max_resources", resources)

        agent_map = {a["agent_id"]: a for a in agents}

        # Apply moves
        for move in valid_moves:
            if move.agent_id in agent_map:
                agent_map[move.agent_id]["position"] = move.target_position

        # Harvest resources
        total_harvested = 0
        attribute_updates: dict[str, dict[str, Any]] = {}
        for agent in agents:
            r, c = agent["position"]
            attrs = agent.get("attributes", {})
            sugar = attrs.get("sugar", 0)

            if resources and r < len(resources) and c < len(resources[r]):
                harvested = resources[r][c]
                if harvested > 0:
                    sugar += harvested
                    resources[r][c] = 0
                    total_harvested += harvested

            # Deduct metabolism
            metabolism = attrs.get("metabolism", 1)
            sugar -= metabolism

            attribute_updates[agent["agent_id"]] = {**attrs, "sugar": sugar}

        # Determine deaths
        deaths: list[str] = []
        death_reasons: dict[str, str] = {}
        for agent_id, updates in attribute_updates.items():
            if updates["sugar"] <= 0:
                deaths.append(agent_id)
                death_reasons[agent_id] = "starvation"

        # Regrow resources
        if resources and max_resources:
            for r in range(len(resources)):
                for c in range(len(resources[r])):
                    current = resources[r][c]
                    max_val = (
                        max_resources[r][c]
                        if isinstance(max_resources[r], list)
                        else max_resources
                    )
                    if isinstance(max_val, (int, float)) and current < max_val:
                        resources[r][c] = min(current + 1, int(max_val))

        return TurnEffects(
            moves=valid_moves,
            deaths=deaths,
            death_reasons=death_reasons,
            attribute_updates=attribute_updates,
            resource_changes=resources,
            metadata={
                "resources_gathered": total_harvested,
            },
        )

    def check_termination(
        self,
        timestep: int,
        agents: list[dict[str, Any]],
        world_state: dict[str, Any],
        config: ScenarioConfig,
    ) -> tuple[bool, str | None]:
        active = [a for a in agents if a.get("status") == "active"]
        if len(active) == 0:
            return True, "all_agents_dead"
        if timestep >= config.max_turns:
            return True, "max_turns_reached"
        return False, None

    def format_turn_display(
        self,
        timestep: int,
        snapshot: dict[str, Any],
        elapsed_seconds: int,
    ) -> str:
        active_count = snapshot.get("active_count", 0)
        deaths = len(snapshot.get("deaths", []))
        gathered = snapshot.get("resources_gathered", 0)

        agents = snapshot.get("agents", {})
        sugars = [
            a.get("attributes", {}).get("sugar", 0)
            for a in agents.values()
            if a.get("status") == "active"
        ]
        gini = compute_gini(sugars) if sugars else 0.0
        avg_sugar = sum(sugars) / len(sugars) if sugars else 0.0

        return (
            f"[{elapsed_seconds}s] Turn {timestep} | "
            f"Agents: {active_count} | "
            f"Deaths: {deaths} | "
            f"Gathered: {gathered} | "
            f"Gini: {gini:.3f} | "
            f"Avg Wealth: {avg_sugar:.1f}"
        )


register_scenario(SUGARSCAPE_CONFIG, SugarscapeMechanics)
