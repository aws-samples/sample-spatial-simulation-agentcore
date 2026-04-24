# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for BaseService configuration and typing."""

import pytest

from world_server.services.base import ServiceConfig


class TestServiceConfig:
    @pytest.mark.parametrize(
        "var",
        [
            "WORLD_STATE_TABLE",
            "AGENT_STATE_TABLE",
            "SIMULATION_HISTORY_TABLE",
        ],
    )
    def test_from_env_missing_table_raises(self, monkeypatch, var):
        monkeypatch.setenv("WORLD_STATE_TABLE", "t")
        monkeypatch.setenv("AGENT_STATE_TABLE", "t")
        monkeypatch.setenv("SIMULATION_HISTORY_TABLE", "t")
        monkeypatch.delenv(var)
        with pytest.raises(EnvironmentError, match=var):
            ServiceConfig.from_env()

    def test_from_env_results_bucket_defaults_to_empty(self, monkeypatch):
        monkeypatch.setenv("WORLD_STATE_TABLE", "w")
        monkeypatch.setenv("AGENT_STATE_TABLE", "a")
        monkeypatch.setenv("SIMULATION_HISTORY_TABLE", "h")
        monkeypatch.delenv("RESULTS_BUCKET", raising=False)
        config = ServiceConfig.from_env()
        assert config.results_bucket == ""

    def test_from_env_custom(self, monkeypatch):
        monkeypatch.setenv("WORLD_STATE_TABLE", "my-world")
        monkeypatch.setenv("AGENT_STATE_TABLE", "my-agents")
        monkeypatch.setenv("SIMULATION_HISTORY_TABLE", "my-history")
        monkeypatch.setenv("RESULTS_BUCKET", "my-bucket")

        config = ServiceConfig.from_env()
        assert config.world_state_table == "my-world"
        assert config.agent_state_table == "my-agents"
        assert config.simulation_history_table == "my-history"
        assert config.results_bucket == "my-bucket"

    def test_config_is_pydantic_model(self):
        config = ServiceConfig(
            world_state_table="w",
            agent_state_table="a",
            simulation_history_table="h",
            results_bucket="b",
        )
        dumped = config.model_dump()
        assert dumped["world_state_table"] == "w"
        assert dumped["results_bucket"] == "b"
