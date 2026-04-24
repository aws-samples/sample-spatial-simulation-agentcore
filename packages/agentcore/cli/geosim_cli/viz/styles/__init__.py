# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Visualization styles for different simulation types."""

from geosim_cli.viz.styles.base import BaseStyle, StyleConfig
from geosim_cli.viz.styles.predator_prey import (
    PredatorPreyStyle,
    PredatorPreyStyleConfig,
)
from geosim_cli.viz.styles.sugarscape import SugarscapeStyle, SugarscapeStyleConfig

STYLE_REGISTRY: dict[str, type[BaseStyle]] = {
    "sugarscape": SugarscapeStyle,
    "predator_prey": PredatorPreyStyle,
}

__all__ = [
    "BaseStyle",
    "PredatorPreyStyle",
    "PredatorPreyStyleConfig",
    "STYLE_REGISTRY",
    "StyleConfig",
    "SugarscapeStyle",
    "SugarscapeStyleConfig",
]
