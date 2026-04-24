# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Scenario abstractions and registry for simulation types."""

from geosim_shared.scenarios.base import (
    AgentTypeConfig,
    ScenarioConfig,
    ScenarioMechanics,
    TurnEffects,
    WorldData,
)
from geosim_shared.scenarios.registry import (
    get_scenario,
    list_scenarios,
    register_scenario,
)

# Import scenarios to trigger auto-registration
import geosim_shared.scenarios.predator_prey as _predator_prey  # noqa: F401
import geosim_shared.scenarios.sugarscape as _sugarscape  # noqa: F401

__all__ = [
    "AgentTypeConfig",
    "ScenarioConfig",
    "ScenarioMechanics",
    "TurnEffects",
    "WorldData",
    "get_scenario",
    "list_scenarios",
    "register_scenario",
]
