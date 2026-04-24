# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Base style interface for visualization."""

from abc import ABC, abstractmethod
from typing import Any

import matplotlib.axes
import matplotlib.pyplot as plt
from pydantic import BaseModel


class StyleConfig(BaseModel):
    """Base configuration for visualization styles."""

    show_grid: bool = False
    show_stats: bool = True
    show_title: bool = True


class BaseStyle(ABC):
    """Base class for visualization styles."""

    def __init__(self, config: StyleConfig | None = None):
        self.config = config or StyleConfig()

    @abstractmethod
    def render(self, turn_state: dict[str, Any], ax: matplotlib.axes.Axes) -> None:
        """Render a turn state onto matplotlib axes."""
        raise NotImplementedError("Subclasses must implement render method")

    def setup_figure(
        self, width: int = 800, height: int = 800, dpi: int = 100
    ) -> tuple[plt.Figure, plt.Axes]:
        fig_width = width / dpi
        fig_height = height / dpi

        fig, ax = plt.subplots(figsize=(fig_width, fig_height), dpi=dpi)
        ax.set_aspect("equal")
        ax.axis("off")

        return fig, ax

    def add_title(self, ax: plt.Axes, turn_state: dict[str, Any]) -> None:
        turn = turn_state["turn"]
        stats = turn_state.get("stats", {})
        active_agents = stats.get("active_agents", "?")

        title = f"Turn {turn} | Agents: {active_agents}"
        ax.set_title(title, fontsize=14, pad=10)

    def add_stats_text(self, ax: plt.Axes, turn_state: dict[str, Any]) -> None:
        stats = turn_state.get("stats", {})

        stats_text = (
            f"Active Agents: {stats.get('active_agents', 'N/A')}\n"
            f"Total Resources: {stats.get('total_resources', 'N/A')}\n"
            f"Deaths: {stats.get('deaths_this_turn', 0)}"
        )

        ax.text(
            0.02,
            0.98,
            stats_text,
            transform=ax.transAxes,
            verticalalignment="top",
            bbox=dict(boxstyle="round", facecolor="white", alpha=0.8),
            fontsize=10,
            family="monospace",
        )

    def save_figure(self, fig: plt.Figure, output_file: str, dpi: int = 100) -> None:
        fig.savefig(output_file, dpi=dpi, bbox_inches="tight", pad_inches=0.1)
        plt.close(fig)
