# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Sugarscape visualization style."""

from typing import Any

import matplotlib.axes
import matplotlib.pyplot as plt
import numpy as np

from geosim_cli.viz.styles.base import BaseStyle, StyleConfig


class SugarscapeStyleConfig(StyleConfig):
    """Configuration for Sugarscape visualization."""

    agent_size_scale: int = 100
    colormap: str = "YlOrBr"


class SugarscapeStyle(BaseStyle):
    """Visualization style for Sugarscape simulations."""

    def __init__(self, config: SugarscapeStyleConfig | None = None):
        self._sugarscape_config = config or SugarscapeStyleConfig()
        super().__init__(config=self._sugarscape_config)

    def render(self, turn_state: dict[str, Any], ax: matplotlib.axes.Axes) -> None:
        world = turn_state["world"]
        agents = turn_state["agents"]

        resources = np.array(world["resources"])
        width = world["width"]
        height = world["height"]

        im = ax.imshow(
            resources,
            cmap=self._sugarscape_config.colormap,
            origin="upper",
            extent=[0, width, height, 0],
            interpolation="nearest",
            vmin=0,
            vmax=resources.max() if resources.max() > 0 else 4,
        )

        cbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        cbar.set_label("Resources (Sugar)", rotation=270, labelpad=15)

        self._draw_agents(ax, agents)

        if self._sugarscape_config.show_grid:
            ax.set_xticks(np.arange(0, width + 1, 5))
            ax.set_yticks(np.arange(0, height + 1, 5))
            ax.grid(which="both", color="gray", linestyle=":", linewidth=0.5, alpha=0.3)

        if self._sugarscape_config.show_title:
            self.add_title(ax, turn_state)

        if self._sugarscape_config.show_stats:
            self.add_stats_text(ax, turn_state)

        self.add_legend(ax)

        ax.set_xlim(0, width)
        ax.set_ylim(height, 0)
        ax.set_aspect("equal")

    def _draw_agents(self, ax: plt.Axes, agents: list[dict[str, Any]]) -> None:
        for agent in agents:
            pos = agent["position"]
            row, col = pos[0], pos[1]
            status = agent.get("status", "active")
            sugar = agent.get("sugar", 0)

            if status == "dead":
                color = "black"
                size = 30
                alpha = 0.5
            else:
                if sugar > 15:
                    color = "green"
                elif sugar > 5:
                    color = "yellow"
                else:
                    color = "red"

                size = min(
                    max(sugar * self._sugarscape_config.agent_size_scale / 10, 30), 150
                )
                alpha = 1.0

            ax.plot(
                col + 0.5,
                row + 0.5,
                marker="o",
                markersize=np.sqrt(size),
                color=color,
                markeredgecolor="black",
                markeredgewidth=0.5,
                alpha=alpha,
            )

            world_size = ax.get_xlim()[1]
            if world_size <= 20:
                ax.text(
                    col + 0.5,
                    row + 0.5,
                    agent["id"].split("_")[1],
                    fontsize=6,
                    ha="center",
                    va="center",
                    color="white" if status == "active" else "gray",
                )

    def add_legend(self, ax: plt.Axes) -> None:
        legend_elements = [
            plt.Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                markerfacecolor="green",
                markersize=10,
                label="Healthy (>15 sugar)",
            ),
            plt.Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                markerfacecolor="yellow",
                markersize=10,
                label="Moderate (5-15 sugar)",
            ),
            plt.Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                markerfacecolor="red",
                markersize=10,
                label="Critical (<5 sugar)",
            ),
            plt.Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                markerfacecolor="black",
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
