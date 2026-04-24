# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Scenario registry for managing simulation types."""

from geosim_shared.exceptions import ValidationError
from geosim_shared.scenarios.base import ScenarioConfig, ScenarioMechanics

_REGISTRY: dict[str, tuple[ScenarioConfig, type[ScenarioMechanics]]] = {}


def register_scenario(
    config: ScenarioConfig, mechanics_cls: type[ScenarioMechanics]
) -> None:
    """Register a scenario type."""
    _REGISTRY[config.name] = (config, mechanics_cls)


def get_scenario(name: str) -> tuple[ScenarioConfig, ScenarioMechanics]:
    """Get a scenario config and instantiated mechanics by name."""
    if name not in _REGISTRY:
        raise ValidationError(f"Unknown scenario: {name}")
    config, cls = _REGISTRY[name]
    return config, cls()


def list_scenarios() -> list[ScenarioConfig]:
    """List all registered scenarios."""
    return [config for config, _ in _REGISTRY.values()]
