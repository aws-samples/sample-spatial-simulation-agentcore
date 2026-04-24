# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Pure Python simulation runner -- no orchestrator LLM."""

import json
import time
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any

from loguru import logger
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient

from geosim_shared.prompts import PromptService
from geosim_shared.scenarios.base import ScenarioConfig, ScenarioMechanics
from geosim_shared.scenarios.registry import get_scenario

from geosim_runner.config import Settings
from geosim_runner.models import (
    AgentDecision,
    PopulationDecisions,
    SimulationRequest,
    SimulationResult,
    TurnSummary,
)


class SimulationRunner:
    """Deterministic simulation loop. LLM is only used for population move decisions."""

    def __init__(
        self,
        mcp_client: MCPClient,
        prompt_service: PromptService,
        settings: Settings,
    ):
        self._mcp = mcp_client
        self._prompt_service = prompt_service
        self._settings = settings
        self._population_model = BedrockModel(
            model_id=settings.population_model_id,
            temperature=settings.population_temperature,
        )
        self._simulation_id: str | None = None
        self._agent_ids: list[str] = []
        self._agent_ids_by_type: dict[str, list[str]] = {}

    def _call_mcp(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Call MCP tool via Gateway, injecting simulation_id."""
        if self._simulation_id and "simulation_id" not in arguments:
            arguments["simulation_id"] = self._simulation_id
        result = self._mcp.call_tool_sync(
            tool_use_id=f"{tool_name}-{uuid.uuid4().hex[:12]}",
            name=f"{self._settings.tool_prefix}{tool_name}",
            arguments=arguments,
        )

        content = result.get("content", [])
        if not content or not isinstance(content[0], dict):
            raise RuntimeError(
                f"MCP tool '{tool_name}' returned unexpected format: {result}"
            )

        text = content[0].get("text", "")
        parsed = json.loads(text)

        if "error" in parsed:
            error_type = parsed.get("error_type", "UnknownError")
            raise RuntimeError(
                f"MCP tool '{tool_name}' failed ({error_type}): {parsed['error']}"
            )

        return parsed.get("data", parsed)

    def _process_group_llm(
        self,
        group: list[str],
        views: dict[str, Any],
        system_prompt: str,
        turn_template: str,
        turn: int,
        mechanics: ScenarioMechanics,
    ) -> list[AgentDecision]:
        """Run LLM for one agent group with retries. Thread-safe (no MCP calls)."""
        population_agent = Agent(
            model=self._population_model,
            system_prompt=system_prompt,
        )
        turn_prompt_vars = mechanics.get_turn_prompt_variables(
            turn=turn,
            agent_ids=group,
            views=views,
        )
        prompt = self._prompt_service.render(turn_template, **turn_prompt_vars)

        max_attempts = self._settings.population_max_retries + 1
        last_exc: Exception | None = None
        for attempt in range(max_attempts):
            try:
                result = population_agent(
                    prompt,
                    structured_output_model=PopulationDecisions,
                )
                return result.structured_output.decisions
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    f"Population agent attempt {attempt + 1}/{max_attempts} "
                    f"failed for group {group}: {exc}"
                )

        logger.error(f"Population agent failed for group {group} after all retries")
        raise last_exc  # type: ignore[misc]

    def _collect_decisions(
        self,
        scenario_config: ScenarioConfig,
        system_prompts: dict[str, str],
        turn_templates: dict[str, str],
        mechanics: ScenarioMechanics,
        turn: int,
        group_size: int,
    ) -> list[AgentDecision]:
        """Collect all agent decisions for a turn using concurrent LLM calls.

        Phase 1: Fetch agent views sequentially via MCP (single connection).
        Phase 2: Run LLM calls concurrently via ThreadPoolExecutor.
        """
        group_tasks: list[tuple[list[str], dict[str, Any], str, str]] = []
        for agent_type in scenario_config.agent_types:
            type_ids = self._agent_ids_by_type.get(agent_type.name, [])
            if not type_ids:
                continue
            for i in range(0, len(type_ids), group_size):
                group = type_ids[i : i + group_size]
                views_data = self._call_mcp("get_agent_views", {"agent_ids": group})
                views = views_data.get("views", {})
                group_tasks.append(
                    (
                        group,
                        views,
                        system_prompts[agent_type.name],
                        turn_templates[agent_type.name],
                    )
                )

        if not group_tasks:
            return []

        max_workers = min(self._settings.max_concurrent_llm_calls, len(group_tasks))

        if max_workers <= 1:
            return [
                decision
                for group, views, sys_prompt, turn_tmpl in group_tasks
                for decision in self._process_group_llm(
                    group,
                    views,
                    sys_prompt,
                    turn_tmpl,
                    turn,
                    mechanics,
                )
            ]

        all_decisions: list[AgentDecision] = []
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(
                    self._process_group_llm,
                    group,
                    views,
                    sys_prompt,
                    turn_tmpl,
                    turn,
                    mechanics,
                ): group
                for group, views, sys_prompt, turn_tmpl in group_tasks
            }
            for future in as_completed(futures):
                all_decisions.extend(future.result())

        return all_decisions

    def run(self, request: SimulationRequest) -> SimulationResult:
        """Execute the full simulation pipeline."""
        with self._mcp:
            return self._run_simulation(request)

    def _run_turn(
        self,
        turn: int,
        scenario_config: ScenarioConfig,
        system_prompts: dict[str, str],
        turn_templates: dict[str, str],
        mechanics: ScenarioMechanics,
        group_size: int,
    ) -> tuple[TurnSummary, int, bool, str]:
        """Execute one simulation turn.

        Returns (summary, death_count, should_terminate, termination_reason).
        """
        turn_start = time.time()

        all_decisions = self._collect_decisions(
            scenario_config,
            system_prompts,
            turn_templates,
            mechanics,
            turn,
            group_size,
        )

        turn_data = self._call_mcp(
            "apply_turn",
            {
                "decisions": [
                    {"agent_id": d.agent_id, "target_position": d.target_position}
                    for d in all_decisions
                ]
            },
        )

        deaths = turn_data.get("deaths", [])
        if deaths:
            death_set = set(deaths)
            self._agent_ids = [aid for aid in self._agent_ids if aid not in death_set]
            for type_name in self._agent_ids_by_type:
                self._agent_ids_by_type[type_name] = [
                    aid
                    for aid in self._agent_ids_by_type[type_name]
                    if aid not in death_set
                ]

        for agent_info in turn_data.get("spawned_agents", []):
            new_id = agent_info["agent_id"]
            agent_type_name = agent_info.get("type", "default")
            self._agent_ids.append(new_id)
            if agent_type_name in self._agent_ids_by_type:
                self._agent_ids_by_type[agent_type_name].append(new_id)

        elapsed = time.time() - turn_start
        active = turn_data.get("active_agents", len(self._agent_ids))
        gathered = turn_data.get("resources_gathered", 0)
        turn_num = turn_data.get("turn_applied", turn + 1)

        logger.info(
            f"Turn {turn_num}: active={active}, deaths={len(deaths)}, "
            f"gathered={gathered}, elapsed={elapsed:.1f}s"
        )

        summary = TurnSummary(
            turn=turn_num,
            active_agents=active,
            deaths=len(deaths),
            resources_gathered=gathered,
            elapsed_seconds=round(elapsed, 2),
            spawns=turn_data.get("spawns", 0),
            gini_coefficient=turn_data.get("gini_coefficient", 0.0),
            avg_wealth=turn_data.get("avg_wealth", 0.0),
            min_wealth=turn_data.get("min_wealth", 0),
            max_wealth=turn_data.get("max_wealth", 0),
            total_map_resources=turn_data.get("total_map_resources", 0),
            death_reasons=turn_data.get("death_reasons", {}),
            population_by_type={
                t: len(ids) for t, ids in self._agent_ids_by_type.items()
            },
        )

        term_data = self._call_mcp("check_termination", {})
        should_stop = term_data.get("should_terminate", False)
        reason = term_data.get("reason", "unknown")

        return summary, len(deaths), should_stop, reason

    def _init_world(self, request: SimulationRequest) -> None:
        """Initialize world and spawn agents via MCP."""
        logger.info(f"Initializing world: scenario={request.scenario_name}")
        init_args: dict[str, Any] = {
            "scenario_name": request.scenario_name,
            "config": {},
        }
        if request.simulation_id:
            init_args["simulation_id"] = request.simulation_id
        init_data = self._call_mcp("initialize_world", init_args)
        self._simulation_id = init_data.get("simulation_id")
        logger.info(f"World initialized: simulation_id={self._simulation_id}")

    def _spawn_agents(
        self, scenario_config: ScenarioConfig, agent_count: int | None
    ) -> None:
        """Spawn agents for all types via MCP."""
        agent_counts = scenario_config.get_agent_counts(agent_count)
        for agent_type in scenario_config.agent_types:
            count = agent_counts[agent_type.name]
            logger.info(f"Spawning {count} {agent_type.name} agents")
            spawn_data = self._call_mcp(
                "spawn_agents",
                {
                    "count": count,
                    "agent_type": agent_type.name,
                    "attributes": {
                        name: {"min_val": r.min_val, "max_val": r.max_val}
                        for name, r in agent_type.attributes.items()
                    },
                },
            )
            ids = spawn_data.get("agent_ids", [])
            self._agent_ids_by_type[agent_type.name] = ids
            self._agent_ids.extend(ids)
        logger.info(f"Spawned {len(self._agent_ids)} agents total")

    def _build_prompts(
        self,
        scenario_config: ScenarioConfig,
        mechanics: ScenarioMechanics,
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Build per-type system prompts and turn templates."""
        system_prompts: dict[str, str] = {}
        turn_templates: dict[str, str] = {}
        for agent_type in scenario_config.agent_types:
            prompt_vars = mechanics.get_prompt_variables(agent_type.name)
            system_prompts[agent_type.name] = self._prompt_service.render(
                agent_type.prompt_template,
                **prompt_vars,
            )
            turn_templates[agent_type.name] = agent_type.turn_prompt_template
        return system_prompts, turn_templates

    def _finalize(
        self,
        request: SimulationRequest,
        last_turn: int,
        total_deaths: int,
        termination_reason: str,
        turn_summaries: list[TurnSummary],
    ) -> SimulationResult:
        """Save results and build final SimulationResult."""
        logger.info("Saving results")
        self._call_mcp("save_results", {})
        return SimulationResult(
            simulation_id=self._simulation_id or "unknown",
            scenario_name=request.scenario_name,
            total_turns=last_turn,
            final_active_agents=len(self._agent_ids),
            total_deaths=total_deaths,
            termination_reason=termination_reason,
            turn_summaries=turn_summaries,
        )

    def _run_simulation(self, request: SimulationRequest) -> SimulationResult:
        """Run simulation with an already-open MCP connection."""
        self._simulation_id = None
        self._agent_ids = []
        self._agent_ids_by_type = {}
        total_deaths = 0
        turn_summaries: list[TurnSummary] = []
        termination_reason = "max_turns_reached"
        last_turn = 0

        scenario_config, mechanics = get_scenario(request.scenario_name)
        self._init_world(request)
        self._spawn_agents(scenario_config, request.agent_count)
        system_prompts, turn_templates = self._build_prompts(scenario_config, mechanics)

        for turn in range(request.max_turns):
            last_turn = turn + 1
            if not self._agent_ids:
                termination_reason = "all_agents_dead"
                logger.info(f"Turn {turn}: No active agents, stopping.")
                break

            summary, deaths, should_stop, reason = self._run_turn(
                turn,
                scenario_config,
                system_prompts,
                turn_templates,
                mechanics,
                request.group_size,
            )
            total_deaths += deaths
            turn_summaries.append(summary)

            if should_stop:
                termination_reason = reason
                logger.info(f"Simulation terminated: {termination_reason}")
                break

        return self._finalize(
            request,
            last_turn,
            total_deaths,
            termination_reason,
            turn_summaries,
        )

    def run_streaming(
        self, request: SimulationRequest
    ) -> Generator[dict[str, Any], None, None]:
        """Execute simulation, yielding progress after each turn."""
        with self._mcp:
            yield from self._run_simulation_streaming(request)

    def _run_simulation_streaming(
        self, request: SimulationRequest
    ) -> Generator[dict[str, Any], None, None]:
        """Run simulation, yielding turn events and final result."""
        self._simulation_id = None
        self._agent_ids = []
        self._agent_ids_by_type = {}
        total_deaths = 0
        turn_summaries: list[TurnSummary] = []
        termination_reason = "max_turns_reached"
        last_turn = 0

        scenario_config, mechanics = get_scenario(request.scenario_name)

        def _ts() -> str:
            return datetime.now(tz=timezone.utc).isoformat()

        yield {
            "type": "status",
            "phase": "initializing_world",
            "scenario": request.scenario_name,
            "timestamp": _ts(),
        }
        self._init_world(request)
        yield {
            "type": "status",
            "phase": "world_initialized",
            "simulation_id": self._simulation_id,
            "timestamp": _ts(),
        }

        self._spawn_agents(scenario_config, request.agent_count)
        yield {
            "type": "status",
            "phase": "spawning_agents",
            "count": len(self._agent_ids),
            "timestamp": _ts(),
        }

        system_prompts, turn_templates = self._build_prompts(scenario_config, mechanics)

        yield {
            "type": "status",
            "phase": "simulation_starting",
            "max_turns": request.max_turns,
            "timestamp": _ts(),
        }
        for turn in range(request.max_turns):
            last_turn = turn + 1
            if not self._agent_ids:
                termination_reason = "all_agents_dead"
                logger.info(f"Turn {turn}: No active agents, stopping.")
                break

            summary, deaths, should_stop, reason = self._run_turn(
                turn,
                scenario_config,
                system_prompts,
                turn_templates,
                mechanics,
                request.group_size,
            )
            total_deaths += deaths
            turn_summaries.append(summary)

            yield {"type": "turn", **summary.model_dump(), "timestamp": _ts()}

            if should_stop:
                termination_reason = reason
                logger.info(f"Simulation terminated: {termination_reason}")
                break

        final_result = self._finalize(
            request,
            last_turn,
            total_deaths,
            termination_reason,
            turn_summaries,
        )

        yield {"type": "result", "data": final_result.model_dump(), "timestamp": _ts()}
