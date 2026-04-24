# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Base abstractions for simulation scenarios."""

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel

from geosim_shared.models import AgentDecisionInput, AttributeRange, TerrainConfig

OBSTACLE_TERRAIN = 1


class AgentTypeConfig(BaseModel):
    """Defines one type of agent a scenario can spawn."""

    name: str
    default_count: int
    attributes: dict[str, AttributeRange]
    prompt_template: str
    turn_prompt_template: str = ""


class ScenarioConfig(BaseModel):
    """Static configuration describing what a scenario needs."""

    name: str
    display_name: str
    description: str
    default_width: int = 50
    default_height: int = 50
    max_turns: int = 200
    resource_regrowth_probability: float = 1.0
    agent_types: list[AgentTypeConfig]

    def get_agent_counts(self, total: int | None = None) -> dict[str, int]:
        """Return per-type agent counts, optionally scaled to a total.

        When *total* is None, each type's default_count is used as-is.
        When *total* is given, it is distributed proportionally based on
        the default_count ratios so the scenario's intended balance is preserved.
        """
        if total is None:
            return {t.name: t.default_count for t in self.agent_types}
        default_total = sum(t.default_count for t in self.agent_types)
        counts: dict[str, int] = {}
        allocated = 0
        for i, t in enumerate(self.agent_types):
            if i == len(self.agent_types) - 1:
                counts[t.name] = total - allocated
            else:
                c = round(total * t.default_count / default_total)
                counts[t.name] = c
                allocated += c
        return counts


class WorldData(BaseModel):
    """World generation output."""

    grid: list[list[int]]
    resources: list[list[int]]
    max_resources: list[list[int]] | None = None
    extra: dict[str, Any] = {}


class TurnEffects(BaseModel):
    """What changed this turn -- returned by apply_turn_effects()."""

    moves: list[AgentDecisionInput]
    deaths: list[str]
    death_reasons: dict[str, str] = {}
    spawns: list[dict[str, Any]] = []
    attribute_updates: dict[str, dict[str, Any]] = {}
    resource_changes: list[list[int]] | None = None
    metadata: dict[str, Any] = {}


class ScenarioMechanics(ABC):
    """Scenario-specific simulation logic."""

    @abstractmethod
    def generate_world(
        self, width: int, height: int, config: dict[str, Any]
    ) -> WorldData:
        """Generate initial world state (grid, resources, etc.)."""

    @abstractmethod
    def get_terrain_config(self) -> TerrainConfig:
        """Return terrain type definitions."""

    @abstractmethod
    def get_prompt_variables(self, agent_type: str) -> dict[str, Any]:
        """Return template variables for the LLM prompt, per agent type."""

    @abstractmethod
    def apply_turn_effects(
        self,
        world_state: dict[str, Any],
        agents: list[dict[str, Any]],
        decisions: list[AgentDecisionInput],
    ) -> TurnEffects:
        """Apply all scenario-specific turn logic."""

    @abstractmethod
    def get_turn_prompt_variables(
        self,
        turn: int,
        agent_ids: list[str],
        views: dict[str, Any],
    ) -> dict[str, Any]:
        """Return scenario-specific variables for the per-turn LLM prompt."""

    @abstractmethod
    def check_termination(
        self,
        timestep: int,
        agents: list[dict[str, Any]],
        world_state: dict[str, Any],
        config: ScenarioConfig,
    ) -> tuple[bool, str | None]:
        """Check if simulation should end. Return (should_terminate, reason)."""

    def resolve_conflicts(
        self,
        decisions: list[AgentDecisionInput],
    ) -> list[AgentDecisionInput]:
        """Default conflict resolution: first-come-first-served."""
        seen: dict[tuple[int, ...], str] = {}
        valid: list[AgentDecisionInput] = []
        for d in decisions:
            key = tuple(d.target_position)
            if key not in seen:
                seen[key] = d.agent_id
                valid.append(d)
        return valid

    def format_turn_display(
        self,
        timestep: int,
        snapshot: dict[str, Any],
        elapsed_seconds: int,
    ) -> str:
        """Format a turn's metrics for CLI display. Override per scenario."""
        active_count = snapshot.get("active_count", 0)
        deaths = len(snapshot.get("deaths", []))
        return (
            f"[{elapsed_seconds}s] Turn {timestep} | "
            f"Agents: {active_count} | "
            f"Deaths: {deaths}"
        )
