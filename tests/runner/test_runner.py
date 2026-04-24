# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for SimulationRunner streaming protocol."""

import json
from unittest.mock import MagicMock, patch

import pytest

from geosim_runner.models import SimulationRequest
from geosim_runner.runner import SimulationRunner


@pytest.fixture
def mock_runner():
    """Create a SimulationRunner with mocked MCP client and settings."""
    mcp_client = MagicMock()
    prompt_service = MagicMock()
    prompt_service.render.return_value = "test prompt"

    settings = MagicMock()
    settings.population_model_id = "test-model"
    settings.population_temperature = 0.8
    settings.population_max_retries = 0
    settings.max_concurrent_llm_calls = 5
    settings.tool_prefix = "test___"

    runner = SimulationRunner(mcp_client, prompt_service, settings)
    return runner


def _mock_mcp_response(data: dict) -> dict:
    """Create a mock MCP tool response."""
    return {"content": [{"text": json.dumps({"data": data})}]}


class TestRunStreaming:
    def test_yields_turn_events_and_result(self, mock_runner):
        """run_streaming should yield turn events then a result event."""
        call_count = {"n": 0}

        def fake_call_tool_sync(tool_use_id, name, arguments):
            call_count["n"] += 1
            if "initialize_world" in name:
                return _mock_mcp_response(
                    {"simulation_id": "sim-test", "world_id": "main"}
                )
            if "spawn_agents" in name:
                return _mock_mcp_response({"agent_ids": ["a0", "a1"]})
            if "get_agent_views" in name:
                return _mock_mcp_response(
                    {
                        "views": {
                            "a0": {"position": [0, 0]},
                            "a1": {"position": [1, 1]},
                        }
                    }
                )
            if "apply_turn" in name:
                return _mock_mcp_response(
                    {
                        "turn_applied": 1,
                        "deaths": ["a0", "a1"],
                        "resources_gathered": 5,
                        "active_agents": 0,
                        "spawns": 0,
                        "gini_coefficient": 0.35,
                        "avg_wealth": 8.5,
                        "min_wealth": 2,
                        "max_wealth": 15,
                        "total_map_resources": 1200,
                        "death_reasons": {"starvation": 2},
                    }
                )
            if "check_termination" in name:
                return _mock_mcp_response(
                    {"should_terminate": True, "reason": "all_agents_dead"}
                )
            if "save_results" in name:
                return _mock_mcp_response({"saved": True})
            return _mock_mcp_response({})

        mock_runner._mcp.call_tool_sync.side_effect = fake_call_tool_sync
        mock_runner._mcp.__enter__ = MagicMock(return_value=mock_runner._mcp)
        mock_runner._mcp.__exit__ = MagicMock(return_value=False)

        mock_population_agent = MagicMock()
        mock_result = MagicMock()
        mock_result.structured_output.decisions = [
            MagicMock(agent_id="a0", target_position=[0, 1]),
            MagicMock(agent_id="a1", target_position=[1, 0]),
        ]
        mock_population_agent.return_value = mock_result

        request = SimulationRequest(
            scenario_name="sugarscape", agent_count=2, max_turns=5, group_size=10
        )

        with patch("geosim_runner.runner.Agent", return_value=mock_population_agent):
            with patch("geosim_runner.runner.BedrockModel"):
                events = list(mock_runner.run_streaming(request))

        status_events = [e for e in events if e["type"] == "status"]
        turn_events = [e for e in events if e["type"] == "turn"]
        result_events = [e for e in events if e["type"] == "result"]

        assert len(status_events) >= 4
        phases = [e["phase"] for e in status_events]
        assert "initializing_world" in phases
        assert "world_initialized" in phases
        assert "spawning_agents" in phases
        assert "simulation_starting" in phases

        # Status events come before turn events
        first_status_idx = next(
            i for i, e in enumerate(events) if e["type"] == "status"
        )
        first_turn_idx = next(i for i, e in enumerate(events) if e["type"] == "turn")
        assert first_status_idx < first_turn_idx

        # All events have timestamps
        for e in events:
            assert "timestamp" in e

        assert len(turn_events) >= 1
        assert len(result_events) == 1

        turn = turn_events[0]
        assert "turn" in turn
        assert "active_agents" in turn
        assert "deaths" in turn
        assert "resources_gathered" in turn
        assert "elapsed_seconds" in turn
        assert turn["gini_coefficient"] == 0.35
        assert turn["avg_wealth"] == 8.5
        assert turn["min_wealth"] == 2
        assert turn["max_wealth"] == 15
        assert turn["total_map_resources"] == 1200
        assert turn["death_reasons"] == {"starvation": 2}
        assert turn["spawns"] == 0

        result = result_events[0]["data"]
        assert result["simulation_id"] == "sim-test"
        assert result["termination_reason"] == "all_agents_dead"
        assert "turn_summaries" in result

    def test_turn_event_fields_are_serializable(self, mock_runner):
        """Turn events should be JSON-serializable."""

        def fake_call(tool_use_id, name, arguments):
            if "initialize_world" in name:
                return _mock_mcp_response(
                    {"simulation_id": "sim-test", "world_id": "main"}
                )
            if "spawn_agents" in name:
                # Return empty agent list so loop exits immediately
                return _mock_mcp_response({"agent_ids": []})
            if "save_results" in name:
                return _mock_mcp_response({"saved": True})
            return _mock_mcp_response({})

        mock_runner._mcp.call_tool_sync.side_effect = fake_call
        mock_runner._mcp.__enter__ = MagicMock(return_value=mock_runner._mcp)
        mock_runner._mcp.__exit__ = MagicMock(return_value=False)

        request = SimulationRequest(
            scenario_name="sugarscape", agent_count=1, max_turns=1, group_size=10
        )

        events = list(mock_runner.run_streaming(request))

        for event in events:
            serialized = json.dumps(event)
            assert isinstance(serialized, str)

        # With no agents spawned, we should get at least the result event
        result_events = [e for e in events if e["type"] == "result"]
        assert len(result_events) == 1

    def test_forwards_simulation_id_to_initialize_world(self, mock_runner):
        """simulation_id from request should be passed to initialize_world MCP call."""

        def fake_call(tool_use_id, name, arguments):
            if "initialize_world" in name:
                return _mock_mcp_response(
                    {"simulation_id": "my-custom-id", "world_id": "main"}
                )
            if "spawn_agents" in name:
                return _mock_mcp_response({"agent_ids": []})
            if "save_results" in name:
                return _mock_mcp_response({"saved": True})
            return _mock_mcp_response({})

        mock_runner._mcp.call_tool_sync.side_effect = fake_call
        mock_runner._mcp.__enter__ = MagicMock(return_value=mock_runner._mcp)
        mock_runner._mcp.__exit__ = MagicMock(return_value=False)

        request = SimulationRequest(
            scenario_name="sugarscape",
            simulation_id="my-custom-id",
            agent_count=1,
            max_turns=1,
            group_size=10,
        )

        list(mock_runner.run_streaming(request))

        # Find the initialize_world call and verify simulation_id was passed
        init_calls = [
            call
            for call in mock_runner._mcp.call_tool_sync.call_args_list
            if "initialize_world"
            in call.kwargs.get("name", call.args[1] if len(call.args) > 1 else "")
        ]
        assert len(init_calls) == 1
        args = init_calls[0].kwargs.get(
            "arguments", init_calls[0].args[2] if len(init_calls[0].args) > 2 else {}
        )
        assert args["simulation_id"] == "my-custom-id"
