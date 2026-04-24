# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for concurrent LLM call processing in SimulationRunner."""

import json
import time
from unittest.mock import MagicMock, patch

import pytest

from geosim_runner.models import AgentDecision, PopulationDecisions
from geosim_runner.runner import SimulationRunner
from geosim_shared.scenarios.sugarscape import SugarscapeMechanics


def _make_runner(*, max_concurrent: int = 5, max_retries: int = 0) -> SimulationRunner:
    mcp_client = MagicMock()
    prompt_service = MagicMock()
    prompt_service.render.return_value = "test prompt"

    settings = MagicMock()
    settings.population_model_id = "test-model"
    settings.population_temperature = 0.8
    settings.population_max_retries = max_retries
    settings.max_concurrent_llm_calls = max_concurrent
    settings.tool_prefix = "test___"

    runner = SimulationRunner(mcp_client, prompt_service, settings)
    return runner


def _mock_mcp_response(data: dict) -> dict:
    return {"content": [{"text": json.dumps({"data": data})}]}


class TestProcessGroupLlm:
    def test_returns_decisions_on_success(self):
        runner = _make_runner()
        decisions = [
            AgentDecision(agent_id="a0", target_position=[0, 1], reasoning="test"),
            AgentDecision(agent_id="a1", target_position=[1, 0], reasoning="test"),
        ]
        mock_result = MagicMock()
        mock_result.structured_output = PopulationDecisions(decisions=decisions)

        mock_agent_instance = MagicMock(return_value=mock_result)
        mechanics = SugarscapeMechanics()

        with patch("geosim_runner.runner.Agent", return_value=mock_agent_instance):
            result = runner._process_group_llm(
                group=["a0", "a1"],
                views={"a0": {"position": [0, 0]}, "a1": {"position": [1, 1]}},
                system_prompt="test system",
                turn_template="sugarscape/turn_prompt.md",
                turn=0,
                mechanics=mechanics,
            )

        assert len(result) == 2
        assert result[0].agent_id == "a0"
        assert result[1].agent_id == "a1"

    def test_retries_on_failure_then_succeeds(self):
        runner = _make_runner(max_retries=2)
        decisions = [
            AgentDecision(agent_id="a0", target_position=[0, 1], reasoning="test"),
        ]
        mock_result = MagicMock()
        mock_result.structured_output = PopulationDecisions(decisions=decisions)

        call_count = 0

        def agent_call(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise RuntimeError("transient error")
            return mock_result

        mock_agent_instance = MagicMock(side_effect=agent_call)
        mechanics = SugarscapeMechanics()

        with patch("geosim_runner.runner.Agent", return_value=mock_agent_instance):
            result = runner._process_group_llm(
                group=["a0"],
                views={"a0": {"position": [0, 0]}},
                system_prompt="test",
                turn_template="sugarscape/turn_prompt.md",
                turn=0,
                mechanics=mechanics,
            )

        assert len(result) == 1
        assert call_count == 3

    def test_raises_after_all_retries_exhausted(self):
        runner = _make_runner(max_retries=1)

        mock_agent_instance = MagicMock(side_effect=RuntimeError("permanent error"))
        mechanics = SugarscapeMechanics()

        with patch("geosim_runner.runner.Agent", return_value=mock_agent_instance):
            with pytest.raises(RuntimeError, match="permanent error"):
                runner._process_group_llm(
                    group=["a0"],
                    views={"a0": {"position": [0, 0]}},
                    system_prompt="test",
                    turn_template="sugarscape/turn_prompt.md",
                    turn=0,
                    mechanics=mechanics,
                )


class TestCollectDecisions:
    def _setup_runner_with_agents(
        self, *, agent_ids: list[str], max_concurrent: int = 5
    ) -> SimulationRunner:
        runner = _make_runner(max_concurrent=max_concurrent)
        runner._simulation_id = "sim-test"
        runner._agent_ids = list(agent_ids)
        runner._agent_ids_by_type = {"gatherer": list(agent_ids)}
        return runner

    def _get_scenario(self):
        from geosim_shared.scenarios.sugarscape import (
            SUGARSCAPE_CONFIG,
            SugarscapeMechanics,
        )

        return SUGARSCAPE_CONFIG, SugarscapeMechanics()

    def test_single_group_skips_threading(self):
        """With 1 group, should use sequential path (no ThreadPoolExecutor)."""
        runner = self._setup_runner_with_agents(
            agent_ids=["a0", "a1"], max_concurrent=5
        )
        scenario_config, mechanics = self._get_scenario()

        runner._mcp.call_tool_sync.return_value = _mock_mcp_response(
            {"views": {"a0": {"position": [0, 0]}, "a1": {"position": [1, 1]}}}
        )

        decisions = [
            AgentDecision(agent_id="a0", target_position=[0, 1], reasoning="test"),
            AgentDecision(agent_id="a1", target_position=[1, 0], reasoning="test"),
        ]
        mock_result = MagicMock()
        mock_result.structured_output = PopulationDecisions(decisions=decisions)
        mock_agent = MagicMock(return_value=mock_result)

        with patch("geosim_runner.runner.Agent", return_value=mock_agent):
            result = runner._collect_decisions(
                scenario_config,
                {"gatherer": "system prompt"},
                {"gatherer": "sugarscape/turn_prompt.md"},
                mechanics,
                turn=0,
                group_size=10,
            )

        assert len(result) == 2

    def test_multiple_groups_run_concurrently(self):
        """With multiple groups and max_concurrent > 1, LLM calls should overlap."""
        agent_ids = [f"a{i}" for i in range(30)]
        runner = self._setup_runner_with_agents(agent_ids=agent_ids, max_concurrent=5)
        scenario_config, mechanics = self._get_scenario()

        def fake_mcp(tool_use_id, name, arguments):
            agent_ids_in_request = arguments.get("agent_ids", [])
            views = {aid: {"position": [0, 0]} for aid in agent_ids_in_request}
            return _mock_mcp_response({"views": views})

        runner._mcp.call_tool_sync.side_effect = fake_mcp

        call_times: list[float] = []

        def slow_agent_call(*args, **kwargs):
            start = time.monotonic()
            time.sleep(0.1)
            call_times.append(time.monotonic() - start)
            decisions = []
            return MagicMock(structured_output=PopulationDecisions(decisions=decisions))

        mock_agent = MagicMock(side_effect=slow_agent_call)

        start = time.monotonic()
        with patch("geosim_runner.runner.Agent", return_value=mock_agent):
            runner._collect_decisions(
                scenario_config,
                {"gatherer": "system prompt"},
                {"gatherer": "sugarscape/turn_prompt.md"},
                mechanics,
                turn=0,
                group_size=10,
            )
        elapsed = time.monotonic() - start

        # 3 groups x 0.1s each. Sequential would take ~0.3s+.
        # Concurrent should be ~0.1s+.
        assert elapsed < 0.25, f"Expected concurrent execution but took {elapsed:.2f}s"

    def test_max_concurrent_1_runs_sequentially(self):
        """With max_concurrent=1, should run sequentially without ThreadPoolExecutor."""
        agent_ids = [f"a{i}" for i in range(20)]
        runner = self._setup_runner_with_agents(agent_ids=agent_ids, max_concurrent=1)
        scenario_config, mechanics = self._get_scenario()

        def fake_mcp(tool_use_id, name, arguments):
            agent_ids_in_request = arguments.get("agent_ids", [])
            views = {aid: {"position": [0, 0]} for aid in agent_ids_in_request}
            return _mock_mcp_response({"views": views})

        runner._mcp.call_tool_sync.side_effect = fake_mcp

        mock_result = MagicMock(structured_output=PopulationDecisions(decisions=[]))
        mock_agent = MagicMock(return_value=mock_result)

        with patch("geosim_runner.runner.Agent", return_value=mock_agent):
            result = runner._collect_decisions(
                scenario_config,
                {"gatherer": "system prompt"},
                {"gatherer": "sugarscape/turn_prompt.md"},
                mechanics,
                turn=0,
                group_size=10,
            )

        assert isinstance(result, list)
        # 20 agents / 10 group_size = 2 groups, each called once
        assert mock_agent.call_count == 2

    def test_empty_agents_returns_empty(self):
        runner = self._setup_runner_with_agents(agent_ids=[])
        scenario_config, mechanics = self._get_scenario()

        result = runner._collect_decisions(
            scenario_config,
            {"gatherer": "system prompt"},
            {"gatherer": "sugarscape/turn_prompt.md"},
            mechanics,
            turn=0,
            group_size=10,
        )

        assert result == []

    def test_error_in_one_group_propagates(self):
        """If one concurrent group fails after retries, the error should propagate."""
        agent_ids = [f"a{i}" for i in range(20)]
        runner = self._setup_runner_with_agents(agent_ids=agent_ids, max_concurrent=5)
        runner._settings.population_max_retries = 0
        scenario_config, mechanics = self._get_scenario()

        def fake_mcp(tool_use_id, name, arguments):
            agent_ids_in_request = arguments.get("agent_ids", [])
            views = {aid: {"position": [0, 0]} for aid in agent_ids_in_request}
            return _mock_mcp_response({"views": views})

        runner._mcp.call_tool_sync.side_effect = fake_mcp

        call_count = 0

        def failing_agent(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise RuntimeError("group failed")
            return MagicMock(structured_output=PopulationDecisions(decisions=[]))

        mock_agent = MagicMock(side_effect=failing_agent)

        with patch("geosim_runner.runner.Agent", return_value=mock_agent):
            with pytest.raises(RuntimeError, match="group failed"):
                runner._collect_decisions(
                    scenario_config,
                    {"gatherer": "system prompt"},
                    {"gatherer": "sugarscape/turn_prompt.md"},
                    mechanics,
                    turn=0,
                    group_size=10,
                )
