# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Predator-prey visualization style."""

from typing import Any

import matplotlib.axes
import matplotlib.pyplot as plt
import numpy as np

from geosim_cli.viz.styles.base import BaseStyle, StyleConfig


class PredatorPreyStyleConfig(StyleConfig):
    """Configuration for Predator-Prey visualization."""

    agent_size_scale: int = 100
    colormap: str = "YlGn"


class PredatorPreyStyle(BaseStyle):
    """Visualization style for Predator-Prey simulations."""

    def __init__(self, config: PredatorPreyStyleConfig | None = None):
        self._pp_config = config or PredatorPreyStyleConfig()
        super().__init__(config=self._pp_config)

    def render(self, turn_state: dict[str, Any], ax: matplotlib.axes.Axes) -> None:
        world = turn_state["world"]
        agents = turn_state["agents"]

        resources = np.array(world["resources"])
        width = world["width"]
        height = world["height"]

        im = ax.imshow(
            resources,
            cmap=self._pp_config.colormap,
            origin="upper",
            extent=[0, width, height, 0],
            interpolation="nearest",
            vmin=0,
            vmax=resources.max() if resources.max() > 0 else 3,
        )

        cbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        cbar.set_label("Resources (Grass)", rotation=270, labelpad=15)

        self._draw_agents(ax, agents)

        if self._pp_config.show_grid:
            ax.set_xticks(np.arange(0, width + 1, 5))
            ax.set_yticks(np.arange(0, height + 1, 5))
            ax.grid(which="both", color="gray", linestyle=":", linewidth=0.5, alpha=0.3)

        if self._pp_config.show_title:
            self.add_title(ax, turn_state)

        if self._pp_config.show_stats:
            self._add_predator_prey_stats(ax, turn_state)

        self._add_legend(ax)

        ax.set_xlim(0, width)
        ax.set_ylim(height, 0)
        ax.set_aspect("equal")

    def _draw_agents(self, ax: plt.Axes, agents: list[dict[str, Any]]) -> None:
        for agent in agents:
            pos = agent["position"]
            row, col = pos[0], pos[1]
            status = agent.get("status", "active")
            agent_type = agent.get("type", "prey")
            energy = agent.get("energy", agent.get("attributes", {}).get("energy", 0))

            if status == "dead":
                color = "gray"
                marker = "x"
                size = 30
                alpha = 0.4
            elif agent_type == "predator":
                color = "red"
                marker = "^"
                size = min(max(energy * self._pp_config.agent_size_scale / 10, 40), 180)
                alpha = 1.0
            else:
                color = "dodgerblue"
                marker = "o"
                size = min(max(energy * self._pp_config.agent_size_scale / 10, 30), 150)
                alpha = 1.0

            ax.plot(
                col + 0.5,
                row + 0.5,
                marker=marker,
                markersize=np.sqrt(size),
                color=color,
                markeredgecolor="black",
                markeredgewidth=0.5,
                alpha=alpha,
            )

    def _add_predator_prey_stats(
        self, ax: plt.Axes, turn_state: dict[str, Any]
    ) -> None:
        agents = turn_state.get("agents", [])
        active = [a for a in agents if a.get("status") != "dead"]
        prey_count = sum(1 for a in active if a.get("type") == "prey")
        predator_count = sum(1 for a in active if a.get("type") == "predator")

        stats = turn_state.get("stats", {})
        total_grass = stats.get("total_resources", "N/A")

        stats_text = (
            f"Prey: {prey_count}\n"
            f"Predators: {predator_count}\n"
            f"Grass: {total_grass}"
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

    def _add_legend(self, ax: plt.Axes) -> None:
        legend_elements = [
            plt.Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                markerfacecolor="dodgerblue",
                markersize=10,
                label="Prey",
            ),
            plt.Line2D(
                [0],
                [0],
                marker="^",
                color="w",
                markerfacecolor="red",
                markersize=10,
                label="Predator",
            ),
            plt.Line2D(
                [0],
                [0],
                marker="x",
                color="gray",
                markersize=10,
                label="Dead",
            ),
        ]
        ax.legend(
            handles=legend_elements,
            loc="upper right",
            framealpha=0.8,
            fontsize=8,
        )
