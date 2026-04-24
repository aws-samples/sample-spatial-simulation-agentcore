# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Simulation orchestration operations (turn execution, termination, results)."""

import json
from typing import Any

from loguru import logger

from geosim_shared.dynamo import DecimalEncoder
from geosim_shared.exceptions import NotFoundError, ValidationError
from geosim_shared.metrics import compute_gini
from geosim_shared.models import (
    AddAgentRequest,
    AgentDecisionInput,
    AgentSnapshot,
    ApplyMovesRequest,
    ApplyTurnRequest,
    CheckTerminationRequest,
    GetAgentsRequest,
    GetWorldStateRequest,
    MoveAgentRequest,
    RecordTimestepRequest,
    RemoveAgentRequest,
    SaveResultsRequest,
    TimestepSnapshot,
    UpdateAgentRequest,
    ValidateMovesRequest,
)
from geosim_shared.scenarios.registry import get_scenario

from world_server.services.agent_service import AgentService
from world_server.services.base import BaseService
from world_server.services.world_service import WorldService


class SimulationService(BaseService):
    """Composes WorldService and AgentService for simulation-level operations."""

    def __init__(
        self,
        world_service: WorldService,
        agent_service: AgentService,
        **kwargs: Any,
    ):
        super().__init__(**kwargs)
        self._world = world_service
        self._agents = agent_service

    @staticmethod
    def _resolve_conflicts(
        decisions: list[AgentDecisionInput],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Resolve move conflicts: first agent to claim a cell wins."""
        target_map: dict[tuple[int, ...], list[str]] = {}
        for decision in decisions:
            target_key = tuple(decision.target_position)
            if target_key not in target_map:
                target_map[target_key] = []
            target_map[target_key].append(decision.agent_id)

        valid_moves: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []

        for decision in decisions:
            target_key = tuple(decision.target_position)

            if len(target_map[target_key]) > 1:
                if target_key not in [tuple(c["cell"]) for c in conflicts]:
                    conflicts.append(
                        {
                            "cell": list(target_key),
                            "agents": target_map[target_key],
                            "winner": target_map[target_key][0],
                            "reason": "First agent wins conflict",
                        }
                    )
                if decision.agent_id == target_map[target_key][0]:
                    valid_moves.append(
                        {
                            "agent_id": decision.agent_id,
                            "target_position": list(target_key),
                        }
                    )
            else:
                valid_moves.append(
                    {
                        "agent_id": decision.agent_id,
                        "target_position": list(target_key),
                    }
                )

        return valid_moves, conflicts

    def validate_moves(self, request: ValidateMovesRequest) -> dict[str, Any]:
        valid_moves, conflicts = self._resolve_conflicts(request.decisions)
        return {
            "valid_moves": valid_moves,
            "invalid_moves": [],
            "conflicts": conflicts,
        }

    def apply_moves(self, request: ApplyMovesRequest) -> dict[str, Any]:
        moves = request.moves

        results: dict[str, list[dict[str, Any]]] = {
            "successful": [],
            "failed": [],
            "conflicts": [],
        }

        target_map: dict[tuple[int, ...], list[str]] = {}
        for move in moves:
            target = tuple(move.target_position)
            if target not in target_map:
                target_map[target] = []
            target_map[target].append(move.agent_id)

        for move in moves:
            agent_id = move.agent_id
            target = tuple(move.target_position)

            if len(target_map[target]) > 1:
                results["conflicts"].append(
                    {
                        "agent_id": agent_id,
                        "target": list(target),
                        "conflicting_agents": target_map[target],
                    }
                )
                continue

            try:
                move_request = MoveAgentRequest(
                    simulation_id=request.simulation_id,
                    agent_id=agent_id,
                    target_position=list(target),
                    validate=True,
                )
                self._agents.move_agent(move_request)
                results["successful"].append(
                    {"agent_id": agent_id, "position": list(target)}
                )
            except (NotFoundError, ValidationError) as e:
                results["failed"].append(
                    {
                        "agent_id": agent_id,
                        "target": list(target),
                        "reason": e.message,
                    }
                )

        return results

    def apply_turn(self, request: ApplyTurnRequest) -> dict[str, Any]:
        from geosim_shared.dynamo import python_to_decimal
        from geosim_shared.models import AdvanceTimestepRequest

        # Get world state and agents
        world_request = GetWorldStateRequest(simulation_id=request.simulation_id)
        world = self._world.get_world_state(world_request)

        agents_request = GetAgentsRequest(
            simulation_id=request.simulation_id,
            active_only=True,
        )
        agents_data = self._agents.get_agents(agents_request)
        active_agents = agents_data["agents"]

        # Get scenario mechanics
        scenario_name = world.get("scenario_name")
        if not scenario_name:
            raise ValidationError(
                "World is missing scenario_name. "
                "All worlds must be initialized with a scenario."
            )
        scenario_config, mechanics = get_scenario(scenario_name)
        effects = mechanics.apply_turn_effects(world, active_agents, request.decisions)

        # Apply moves via the agent service
        if effects.moves:
            apply_request = ApplyMovesRequest(
                simulation_id=request.simulation_id,
                moves=effects.moves,
            )
            self.apply_moves(apply_request)

        # Apply deaths
        for agent_id in effects.deaths:
            reason = effects.death_reasons.get(agent_id, "unknown")
            self._agents.remove_agent(
                RemoveAgentRequest(
                    simulation_id=request.simulation_id,
                    agent_id=agent_id,
                    reason=reason,
                )
            )

        # Apply attribute updates (excluding dead agents)
        for agent_id, updates in effects.attribute_updates.items():
            if agent_id not in effects.deaths:
                self._agents.update_agent(
                    UpdateAgentRequest(
                        simulation_id=request.simulation_id,
                        agent_id=agent_id,
                        updates={"attributes": updates},
                    )
                )

        # Apply spawns (reproduction)
        spawned_agents: list[dict[str, Any]] = []
        for spawn_spec in effects.spawns:
            result = self._agents.add_agent(
                AddAgentRequest(
                    simulation_id=request.simulation_id,
                    position=spawn_spec["position"],
                    type=spawn_spec.get("type", "default"),
                    attributes=spawn_spec.get("attributes", {}),
                )
            )
            spawned_agents.append(result)

        # Apply resource changes
        if effects.resource_changes is not None:
            self._world.world_state_table.update_item(
                Key={
                    "simulation_id": request.simulation_id,
                    "world_id": "main",
                },
                UpdateExpression="SET #res = :res",
                ExpressionAttributeNames={"#res": "resources"},
                ExpressionAttributeValues={
                    ":res": python_to_decimal(effects.resource_changes)
                },
            )

        # Advance timestep
        advance_request = AdvanceTimestepRequest(
            simulation_id=request.simulation_id,
            resource_regrowth_probability=scenario_config.resource_regrowth_probability,
        )
        self._world.advance_timestep(advance_request)

        remaining = len(active_agents) - len(effects.deaths) + len(effects.spawns)
        turn_number = world["timestep"] + 1
        total_harvested = effects.metadata.get("resources_gathered", 0)

        wealth_attr = effects.metadata.get("wealth_attribute", "sugar")
        surviving_wealth = [
            updates.get(wealth_attr, 0)
            for agent_id, updates in effects.attribute_updates.items()
            if agent_id not in effects.deaths
        ]

        death_reason_counts: dict[str, int] = {}
        for agent_id in effects.deaths:
            reason = effects.death_reasons.get(agent_id, "unknown")
            death_reason_counts[reason] = death_reason_counts.get(reason, 0) + 1

        resource_grid = effects.resource_changes or world.get("resources", [])
        total_map_resources = sum(sum(row) for row in resource_grid)

        # Record history snapshot
        snapshot = TimestepSnapshot(
            agents={
                a["agent_id"]: AgentSnapshot(
                    position=a["position"],
                    type=a.get("type", "unknown"),
                    attributes=effects.attribute_updates.get(
                        a["agent_id"], a.get("attributes", {})
                    ),
                    status=(
                        "inactive" if a["agent_id"] in effects.deaths else "active"
                    ),
                )
                for a in active_agents
            },
            resources=effects.resource_changes or world.get("resources", []),
            deaths=effects.deaths,
            spawns=len(effects.spawns),
            resources_gathered=total_harvested,
            active_count=remaining,
        )
        self._world.record_timestep(
            RecordTimestepRequest(
                simulation_id=request.simulation_id,
                timestep=turn_number,
                snapshot=snapshot,
            )
        )

        return {
            "turn_applied": turn_number,
            "moves_executed": len(effects.moves),
            "deaths": effects.deaths,
            "resources_gathered": total_harvested,
            "active_agents": remaining,
            "spawns": len(effects.spawns),
            "spawned_agents": spawned_agents,
            "gini_coefficient": round(compute_gini(surviving_wealth), 4),
            "avg_wealth": (
                round(sum(surviving_wealth) / len(surviving_wealth), 2)
                if surviving_wealth
                else 0.0
            ),
            "min_wealth": min(surviving_wealth) if surviving_wealth else 0,
            "max_wealth": max(surviving_wealth) if surviving_wealth else 0,
            "total_map_resources": total_map_resources,
            "death_reasons": death_reason_counts,
        }

    def check_termination(self, request: CheckTerminationRequest) -> dict[str, Any]:
        world_request = GetWorldStateRequest(
            simulation_id=request.simulation_id,
            include_resources=False,
        )
        world = self._world.get_world_state(world_request)

        agents_request = GetAgentsRequest(
            simulation_id=request.simulation_id,
            active_only=False,
        )
        agents_data = self._agents.get_agents(agents_request)
        all_agents = agents_data["agents"]

        scenario_name = world.get("scenario_name")
        if not scenario_name:
            raise ValidationError(
                "World is missing scenario_name. "
                "All worlds must be initialized with a scenario."
            )
        scenario_config, mechanics = get_scenario(scenario_name)

        should_terminate, reason = mechanics.check_termination(
            timestep=world.get("timestep", 0),
            agents=all_agents,
            world_state=world,
            config=scenario_config,
        )

        active_count = len([a for a in all_agents if a.get("status") == "active"])

        return {
            "should_terminate": should_terminate,
            "reason": reason,
            "turn": world.get("timestep", 0),
            "active_agents": active_count,
        }

    def save_results(self, request: SaveResultsRequest) -> dict[str, Any]:
        world_request = GetWorldStateRequest(
            simulation_id=request.simulation_id,
        )
        world = self._world.get_world_state(world_request)

        agents_request = GetAgentsRequest(
            simulation_id=request.simulation_id,
            active_only=False,
        )
        agents_data = self._agents.get_agents(agents_request)
        all_agents = agents_data["agents"]
        active_agents = [a for a in all_agents if a.get("status") == "active"]

        summary = {
            "simulation_id": request.simulation_id,
            "total_turns": world.get("timestep", 0),
            "final_agents": len(active_agents),
            "total_agents": len(all_agents),
            "mortality_rate": (
                1 - (len(active_agents) / len(all_agents)) if all_agents else 0
            ),
            "duration_seconds": 0,
        }

        results = {
            "world": world,
            "agents": all_agents,
            "summary": summary,
        }

        bucket = self.results_bucket
        location = f"s3://{bucket}/simulations/{request.simulation_id}/results.json"

        self._s3.put_object(
            Bucket=bucket,
            Key=f"simulations/{request.simulation_id}/results.json",
            Body=json.dumps(results, cls=DecimalEncoder),
            ContentType="application/json",
        )

        logger.info(
            f"Saved results for simulation {request.simulation_id} to {location}"
        )

        return {
            "saved": True,
            "location": location,
            "summary": summary,
        }
