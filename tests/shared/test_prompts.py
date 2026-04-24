# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for PromptService and scenario prompt templates."""

from pathlib import Path

import pytest

from geosim_shared.prompts import PromptService


PROMPTS_DIR = (
    Path(__file__).resolve().parents[2]
    / "packages"
    / "agentcore"
    / "shared"
    / "geosim_shared"
    / "prompts"
)


@pytest.fixture
def prompt_service():
    return PromptService(PROMPTS_DIR)


class TestPromptService:
    def test_render_population_agent(self, prompt_service):
        result = prompt_service.render(
            "sugarscape/population_agent.md",
            scenario_name="Sugarscape",
            group_size=10,
            vision_range=[1, 6],
            metabolism_range=[1, 4],
        )
        assert "Sugarscape" in result
        assert "10" in result
        assert "vision" in result.lower()

    def test_render_turn_prompt(self, prompt_service):
        result = prompt_service.render(
            "sugarscape/turn_prompt.md",
            turn=5,
            agent_ids=["agent_0", "agent_1"],
            views_json='{"agent_0": {}}',
            agent_count=2,
            decision_criteria="- Test criteria",
        )
        assert "Turn 5" in result
        assert "agent_0" in result
        assert "Test criteria" in result
        assert "2 agents" in result

    def test_render_prey_agent(self, prompt_service):
        result = prompt_service.render(
            "predator_prey/prey_agent.md",
            scenario_name="Predator-Prey",
            group_size=10,
            vision_range=[2, 5],
            metabolism_range=[1, 2],
        )
        assert "Predator-Prey" in result
        assert "prey" in result.lower()
        assert "energy" in result.lower()

    def test_render_predator_agent(self, prompt_service):
        result = prompt_service.render(
            "predator_prey/predator_agent.md",
            scenario_name="Predator-Prey",
            group_size=10,
            vision_range=[3, 7],
            metabolism_range=[2, 3],
        )
        assert "Predator-Prey" in result
        assert "hunt" in result.lower()

    def test_render_predator_prey_turn_prompt(self, prompt_service):
        result = prompt_service.render(
            "predator_prey/turn_prompt.md",
            turn=5,
            agent_ids=["prey_000", "prey_001"],
            views_json='{"prey_000": {}}',
            agent_count=2,
            decision_criteria="- Test criteria",
        )
        assert "Turn 5" in result
        assert "prey_000" in result

    def test_missing_template_raises(self, prompt_service):
        with pytest.raises(Exception):
            prompt_service.render("nonexistent/template.md")
