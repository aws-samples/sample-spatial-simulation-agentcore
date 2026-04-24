# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

from pydantic import BaseModel, Field


class SimulationRequest(BaseModel):
    scenario_name: str = "sugarscape"
    simulation_id: str | None = None
    agent_count: int | None = Field(default=None, gt=0)
    max_turns: int = Field(default=20, gt=0)
    group_size: int = Field(default=10, gt=0)


class AgentDecision(BaseModel):
    agent_id: str = Field(description="Agent ID (e.g. agent_0)")
    target_position: list[int] = Field(
        min_length=2, max_length=2, description="Target [row, col]"
    )
    reasoning: str = Field(description="Brief reasoning for the move")


class PopulationDecisions(BaseModel):
    decisions: list[AgentDecision] = Field(
        description="Move decisions for all agents in the group"
    )


class TurnSummary(BaseModel):
    turn: int
    active_agents: int
    deaths: int
    resources_gathered: int
    elapsed_seconds: float
    spawns: int = 0
    gini_coefficient: float = 0.0
    avg_wealth: float = 0.0
    min_wealth: int = 0
    max_wealth: int = 0
    total_map_resources: int = 0
    death_reasons: dict[str, int] = Field(default_factory=dict)
    population_by_type: dict[str, int] = Field(default_factory=dict)


class SimulationResult(BaseModel):
    simulation_id: str
    scenario_name: str
    total_turns: int
    final_active_agents: int
    total_deaths: int
    termination_reason: str
    turn_summaries: list[TurnSummary]
