# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Pydantic models for geospatial simulation data structures."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# ============================================================================
# BASE RESPONSE MODELS
# ============================================================================


class ToolResponse(BaseModel):
    """Base response format for all MCP tools."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"data": {"simulation_id": "sim-123", "status": "active"}}
        }
    )

    data: dict[str, Any]


class ErrorResponse(BaseModel):
    """Error response format."""

    error: str
    error_type: str | None = None


# ============================================================================
# SHARED VALUE MODELS
# ============================================================================


class AttributeRange(BaseModel):
    """Range for randomized agent attributes."""

    min_val: int
    max_val: int


class TerrainTypeConfig(BaseModel):
    """Configuration for a single terrain type."""

    walkable: bool
    cost: float


class TerrainConfig(BaseModel):
    """Terrain type definitions for a world."""

    empty: TerrainTypeConfig = TerrainTypeConfig(walkable=True, cost=1.0)
    obstacle: TerrainTypeConfig = TerrainTypeConfig(walkable=False, cost=999999.0)
    water: TerrainTypeConfig = TerrainTypeConfig(walkable=True, cost=2.0)
    forest: TerrainTypeConfig = TerrainTypeConfig(walkable=True, cost=1.5)


class ViewBounds(BaseModel):
    """Bounds of an agent's visible area."""

    min_row: int
    max_row: int
    min_col: int
    max_col: int


class AgentInView(BaseModel):
    """Another agent visible within an agent's view."""

    agent_id: str
    position: list[int]
    relative_position: list[int]
    type: str


class AgentDecisionInput(BaseModel):
    """A single agent's move decision."""

    agent_id: str
    target_position: list[int] = Field(min_length=2, max_length=2)


class MoveResult(BaseModel):
    """Successful move result."""

    agent_id: str
    position: list[int] = Field(min_length=2, max_length=2)


class MoveFailure(BaseModel):
    """Failed move result."""

    agent_id: str
    target: list[int] = Field(min_length=2, max_length=2)
    reason: str


class MoveConflict(BaseModel):
    """Move conflict where multiple agents targeted the same cell."""

    cell: list[int]
    agents: list[str]
    winner: str
    reason: str


class SimulationSummary(BaseModel):
    """Summary statistics for a completed simulation."""

    simulation_id: str
    total_turns: int
    final_agents: int
    total_agents: int
    mortality_rate: float
    duration_seconds: float


# ============================================================================
# SNAPSHOT MODELS
# ============================================================================


class AgentSnapshot(BaseModel):
    """Agent state within a timestep snapshot."""

    position: list[int] = Field(min_length=2, max_length=2)
    type: str = "unknown"
    attributes: dict[str, Any] = Field(default_factory=dict)
    status: str = Field(default="active", pattern="^(active|inactive)$")


class TimestepSnapshot(BaseModel):
    """Full snapshot of simulation state at a timestep."""

    agents: dict[str, AgentSnapshot] = Field(default_factory=dict)
    resources: list[list[int]] = Field(default_factory=list)
    deaths: list[str] = Field(default_factory=list)
    spawns: int = 0
    resources_gathered: int = 0
    active_count: int = 0


# ============================================================================
# ANALYSIS MODELS
# ============================================================================


class AnalysisSummary(BaseModel):
    """Summary statistics from the analysis pipeline."""

    simulation_id: str
    total_turns: int
    initial_agents: int
    final_agents: int
    total_deaths: int
    survival_rate: float
    mean_gini: float
    final_gini: float


class AnalysisMetrics(BaseModel):
    """Full metrics output from analysis pipeline."""

    simulation_id: str
    turn_numbers: list[int]
    gini_values: list[float]
    population: list[int]
    survival_curve: dict[str, float] = Field(default_factory=dict)
    survival_by_vision: dict[str, float] = Field(default_factory=dict)
    survival_by_metabolism: dict[str, float] = Field(default_factory=dict)
    summary: AnalysisSummary


# ============================================================================
# AGENT MODELS
# ============================================================================


# ============================================================================
# WORLD MODELS
# ============================================================================


class WorldState(BaseModel):
    """World initialization response."""

    simulation_id: str
    world_id: str
    width: int = Field(gt=0, le=200, description="World grid width")
    height: int = Field(gt=0, le=200, description="World grid height")
    timestep: int = Field(ge=0, default=0)
    status: str = Field(default="active", pattern="^(active|paused|completed)$")
    created_at: str | None = None
    updated_at: str | None = None


# ============================================================================
# TOOL RESPONSE MODELS
# ============================================================================


class SpawnAgentsResponse(BaseModel):
    """Agent spawning response."""

    agent_ids: list[str]
    count: int = Field(gt=0)
    simulation_id: str


class ValidateMoveResult(BaseModel):
    """Single move validation result."""

    agent_id: str
    target: list[int]
    valid: bool
    reason: str | None = None


class ValidateMovesResponse(BaseModel):
    """Move validation response."""

    valid_moves: list[MoveResult]
    invalid_moves: list[MoveFailure]
    conflicts: list[MoveConflict]


class TurnResult(BaseModel):
    """Turn execution result."""

    turn: int
    deaths: list[str]
    resources_gathered: int
    active_agents: int
    elapsed_time_ms: float | None = None


class TerminationCheck(BaseModel):
    """Termination condition check."""

    should_terminate: bool
    reason: str
    turn: int
    active_agents: int


class SaveResultsResponse(BaseModel):
    """Results save response."""

    saved: bool
    location: str
    simulation_id: str
    summary: SimulationSummary | None = None


class ApplyMovesResult(BaseModel):
    """Result of applying multiple moves."""

    successful: list[MoveResult]
    failed: list[MoveFailure]
    conflicts: list[MoveConflict]


class AgentViewResponse(BaseModel):
    """Agent's view of surrounding environment."""

    agent_id: str
    position: list[int]
    view_radius: int
    view_bounds: ViewBounds
    visible_grid: list[list[int]]
    visible_resources: list[list[int]]
    agents_in_view: list[AgentInView]
    center_position: list[int]


# ============================================================================
# REQUEST MODELS
# ============================================================================


class InitializeWorldRequest(BaseModel):
    """Create a new simulation world from scenario."""

    scenario_name: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    simulation_id: str | None = None
    world_id: str = "main"
    width: int = Field(default=50, gt=0, le=200)
    height: int = Field(default=50, gt=0, le=200)
    grid: list[list[int]] | None = None
    resources: list[list[int]] | None = None
    terrain_config: TerrainConfig | None = None


class GetWorldStateRequest(BaseModel):
    """Request to get world state."""

    simulation_id: str
    world_id: str = "main"
    include_resources: bool = True


class AgentViewRequest(BaseModel):
    """Request to get a single agent's view."""

    simulation_id: str
    agent_id: str
    view_radius: int = 4


class AddAgentRequest(BaseModel):
    """Request to add a new agent."""

    simulation_id: str
    agent_id: str | None = None
    position: list[int] = Field(min_length=2, max_length=2)
    type: str = "default"
    attributes: dict[str, Any] = Field(default_factory=dict)


class UpdateAgentRequest(BaseModel):
    """Request to update an agent's state."""

    simulation_id: str
    agent_id: str
    updates: dict[str, Any] = Field(default_factory=dict)


class MoveAgentRequest(BaseModel):
    """Request to move an agent."""

    simulation_id: str
    agent_id: str
    target_position: list[int] = Field(min_length=2, max_length=2)
    validate_move: bool = Field(default=True, alias="validate")

    model_config = {"populate_by_name": True}


class RemoveAgentRequest(BaseModel):
    """Request to remove an agent."""

    simulation_id: str
    agent_id: str
    reason: str = "removed"


class GetAgentsRequest(BaseModel):
    """Request to get agents in a simulation."""

    simulation_id: str
    active_only: bool = True


class SpawnAgentsRequest(BaseModel):
    """Create agents in the simulation world."""

    simulation_id: str
    count: int = Field(gt=0, le=1000)
    agent_type: str = Field(default="gatherer")
    attributes: dict[str, AttributeRange]


class AgentViewsRequest(BaseModel):
    """Get perception data for multiple agents."""

    simulation_id: str
    agent_ids: list[str]


class ValidateMovesRequest(BaseModel):
    """Validate proposed moves and detect conflicts."""

    simulation_id: str
    decisions: list[AgentDecisionInput]


class ApplyTurnRequest(BaseModel):
    """Apply a simulation turn with raw decisions."""

    simulation_id: str
    decisions: list[AgentDecisionInput]


class ApplyMovesRequest(BaseModel):
    """Request to apply multiple moves."""

    simulation_id: str
    moves: list[AgentDecisionInput]


class CheckTerminationRequest(BaseModel):
    """Check if simulation should end."""

    simulation_id: str


class SaveResultsRequest(BaseModel):
    """Save final simulation results to S3."""

    simulation_id: str


class AdvanceTimestepRequest(BaseModel):
    """Request to advance the simulation timestep."""

    simulation_id: str
    resource_regrowth_rate: int = 1
    resource_regrowth_probability: float = 1.0


class RecordTimestepRequest(BaseModel):
    """Request to record a timestep snapshot."""

    simulation_id: str
    timestep: int
    snapshot: TimestepSnapshot | dict[str, Any] = Field(
        default_factory=TimestepSnapshot
    )


class GetHistoryRequest(BaseModel):
    """Request to get simulation history."""

    simulation_id: str
    start_timestep: int = 0
    end_timestep: int | None = None
