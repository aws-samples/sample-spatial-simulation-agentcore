# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""
Simulation Analysis & Visualization Pipeline

Queries DynamoDB (per-turn history) and S3 (final results) to produce:
  - summary.json with Gini coefficient, survival curves, agent stats
  - metrics_timeseries.png (Gini + population over time)
  - survival_analysis.png (survival curves by attribute)
  - simulation.gif (animated resource heatmap + agent overlay)

All data stays in memory -- no intermediate files.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import boto3
import imageio.v3 as iio
import matplotlib.pyplot as plt
import numpy as np
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from loguru import logger

from geosim_shared.dynamo import decimal_to_python
from geosim_shared.metrics import compute_gini
from geosim_shared.models import AnalysisMetrics, AnalysisSummary


# ---------------------------------------------------------------------------
# AWS helpers
# ---------------------------------------------------------------------------


def load_cdk_outputs(path: str = "cdk-outputs.json") -> dict:
    """Load CDK outputs and return the GeosimStack values."""
    with open(path) as f:
        return json.load(f)["GeosimStack"]


def fetch_results_from_s3(s3_client, bucket: str, simulation_id: str) -> dict:
    """Download results.json for a simulation from S3."""
    key = f"simulations/{simulation_id}/results.json"
    resp = s3_client.get_object(Bucket=bucket, Key=key)
    return json.loads(resp["Body"].read().decode("utf-8"))


def find_simulation_by_run_id(s3_client, bucket: str, run_id: str) -> str | None:
    """Search S3 for a simulation whose ID contains the given run_id."""
    resp = s3_client.list_objects_v2(
        Bucket=bucket, Prefix="simulations/", Delimiter="/"
    )
    for prefix in resp.get("CommonPrefixes", []):
        sim_id = prefix["Prefix"].strip("/").split("/")[-1]
        if run_id in sim_id:
            return sim_id
    return None


def find_latest_simulation_id(s3_client, bucket: str) -> str | None:
    """Find the most recent simulation ID from S3 results."""
    resp = s3_client.list_objects_v2(
        Bucket=bucket, Prefix="simulations/", Delimiter="/"
    )
    prefixes = [p["Prefix"] for p in resp.get("CommonPrefixes", [])]
    if not prefixes:
        return None
    latest = sorted(prefixes)[-1]
    return latest.strip("/").split("/")[-1]


def fetch_history_from_dynamo(
    table_name: str, simulation_id: str, region: str = "us-east-1"
) -> list[dict]:
    """Query all timestep snapshots from the simulation_history table."""
    dynamodb = boto3.resource("dynamodb", region_name=region)
    table = dynamodb.Table(table_name)

    items: list[dict] = []
    kwargs: dict = {
        "KeyConditionExpression": Key("simulation_id").eq(simulation_id),
    }
    while True:
        resp = table.query(**kwargs)
        items.extend(resp.get("Items", []))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key

    items.sort(key=lambda x: int(x.get("timestep", 0)))
    return decimal_to_python(items)


# ---------------------------------------------------------------------------
# Scenario detection helpers
# ---------------------------------------------------------------------------


def _detect_wealth_attribute(turn_states: list[dict]) -> str:
    """Detect the wealth attribute from agent data (sugar vs energy)."""
    for ts in turn_states:
        for agent in ts.get("agents", {}).values():
            attrs = agent.get("attributes", {})
            if "energy" in attrs and "sugar" not in attrs:
                return "energy"
            if "sugar" in attrs:
                return "sugar"
    return "sugar"


def _detect_scenario_type(turn_states: list[dict]) -> str:
    """Detect the scenario type from agent data."""
    for ts in turn_states:
        for agent in ts.get("agents", {}).values():
            if agent.get("type") in ("prey", "predator"):
                return "predator_prey"
    return "sugarscape"


# ---------------------------------------------------------------------------
# Metric computations
# ---------------------------------------------------------------------------


def compute_survival_curve(
    death_turns: list[int], total_agents: int, max_turn: int
) -> dict[int, float]:
    """Compute Kaplan-Meier survival probabilities per turn."""
    if total_agents == 0:
        return {}
    alive = total_agents
    curve: dict[int, float] = {}
    for turn in range(max_turn + 1):
        deaths = sum(1 for t in death_turns if t == turn)
        alive -= deaths
        curve[turn] = alive / total_agents
    return curve


def analyze_survival_by_attribute(agents: list[dict], attribute: str) -> dict:
    """Return median lifespan grouped by an attribute value."""
    lifespans_by_value: dict[int, list[int]] = defaultdict(list)
    for agent in agents:
        attrs = agent.get("attributes", {})
        val = attrs.get(attribute)
        if val is None:
            continue
        death_turn = agent.get("death_turn")
        if death_turn is not None:
            lifespans_by_value[int(val)].append(int(death_turn))
    medians = {}
    for value, lifespans in sorted(lifespans_by_value.items()):
        s = sorted(lifespans)
        medians[value] = s[len(s) // 2]
    return medians


# ---------------------------------------------------------------------------
# Build per-turn state from history snapshots + final results
# ---------------------------------------------------------------------------


def build_turn_states(history: list[dict], results: dict) -> list[dict]:
    """Combine static world info with per-turn snapshot data."""
    world = results.get("world", {})
    width = world.get("width", 50)
    height = world.get("height", 50)

    states = []
    for record in history:
        snap = record.get("snapshot", {})
        states.append(
            {
                "timestep": int(record.get("timestep", 0)),
                "width": width,
                "height": height,
                "agents": snap.get("agents", {}),
                "resources": snap.get("resources", []),
                "deaths": snap.get("deaths", []),
                "resources_gathered": snap.get("resources_gathered", 0),
                "active_count": snap.get("active_count", 0),
            }
        )
    return states


def compute_all_metrics(
    turn_states: list[dict], results: dict, simulation_id: str
) -> AnalysisMetrics:
    """Compute all metrics from turn states and final results."""
    gini_values = []
    population = []
    turn_numbers = []

    wealth_attr = _detect_wealth_attribute(turn_states)

    for ts in turn_states:
        turn_numbers.append(ts["timestep"])
        agents = ts.get("agents", {})
        active = {aid: a for aid, a in agents.items() if a.get("status") == "active"}
        population.append(len(active))
        wealth_values = [
            a.get("attributes", {}).get(wealth_attr, 0) for a in active.values()
        ]
        gini_values.append(compute_gini(wealth_values))

    all_agents = results.get("agents", [])
    total_agents = len(all_agents)
    max_turn = max(turn_numbers) if turn_numbers else 0

    agent_death_turns: dict[str, int] = {}
    for ts in turn_states:
        for agent_id in ts.get("deaths", []):
            if agent_id not in agent_death_turns:
                agent_death_turns[agent_id] = ts["timestep"]

    death_turns = list(agent_death_turns.values())

    for agent in all_agents:
        aid = agent.get("agent_id")
        if aid in agent_death_turns:
            agent["death_turn"] = agent_death_turns[aid]

    survival_curve = compute_survival_curve(death_turns, total_agents, max_turn)
    survival_by_vision = analyze_survival_by_attribute(all_agents, "vision")
    survival_by_metabolism = analyze_survival_by_attribute(all_agents, "metabolism")

    initial_pop = population[0] if population else 0
    final_pop = population[-1] if population else 0

    summary = AnalysisSummary(
        simulation_id=simulation_id,
        total_turns=max_turn,
        initial_agents=initial_pop,
        final_agents=final_pop,
        total_deaths=len(death_turns),
        survival_rate=final_pop / initial_pop if initial_pop > 0 else 0.0,
        mean_gini=float(np.mean(gini_values)) if gini_values else 0.0,
        final_gini=gini_values[-1] if gini_values else 0.0,
    )

    return AnalysisMetrics(
        simulation_id=simulation_id,
        turn_numbers=turn_numbers,
        gini_values=gini_values,
        population=population,
        survival_curve={str(k): v for k, v in survival_curve.items()},
        survival_by_vision={str(k): v for k, v in survival_by_vision.items()},
        survival_by_metabolism={str(k): v for k, v in survival_by_metabolism.items()},
        summary=summary,
    )


# ---------------------------------------------------------------------------
# Chart rendering
# ---------------------------------------------------------------------------


def render_metrics_timeseries(metrics: AnalysisMetrics, output_path: Path) -> None:
    """Render Gini + population time-series plot."""
    fig, axes = plt.subplots(2, 1, figsize=(10, 8))
    turns = metrics.turn_numbers

    axes[0].plot(turns, metrics.gini_values, linewidth=2, color="#2E86AB")
    axes[0].set_ylabel("Gini Coefficient")
    axes[0].set_title("Wealth Inequality Over Time", fontweight="bold")
    axes[0].grid(True, alpha=0.3)
    axes[0].axhline(y=0.3, color="orange", linestyle="--", alpha=0.5, label="Moderate")
    axes[0].axhline(y=0.5, color="red", linestyle="--", alpha=0.5, label="High")
    axes[0].legend()

    axes[1].plot(turns, metrics.population, linewidth=2, color="#A23B72")
    axes[1].set_xlabel("Turn")
    axes[1].set_ylabel("Active Agents")
    axes[1].set_title("Population Over Time", fontweight="bold")
    axes[1].grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    logger.info(f"Saved: {output_path}")


def render_survival_analysis(metrics: AnalysisMetrics, output_path: Path) -> None:
    """Render survival analysis charts."""
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))

    curve = metrics.survival_curve
    if curve:
        turns = sorted(int(k) for k in curve)
        probs = [curve[str(t)] for t in turns]
        axes[0].plot(turns, probs, linewidth=2, color="#2E86AB")
        axes[0].set_xlabel("Turn")
        axes[0].set_ylabel("Survival Probability")
        axes[0].set_title("Kaplan-Meier Survival Curve", fontweight="bold")
        axes[0].set_ylim([0, 1.05])
        axes[0].grid(True, alpha=0.3)

        median_idx = next((i for i, p in enumerate(probs) if p <= 0.5), len(turns) - 1)
        axes[0].axvline(
            x=turns[median_idx],
            color="red",
            linestyle="--",
            alpha=0.5,
            label=f"Median: {turns[median_idx]}",
        )
        axes[0].legend()

    sv = metrics.survival_by_vision
    if sv:
        keys = sorted(int(k) for k in sv)
        vals = [sv[str(k)] for k in keys]
        axes[1].bar(keys, vals, color="#06A77D", alpha=0.7)
        axes[1].set_xlabel("Vision")
        axes[1].set_ylabel("Median Lifespan (turns)")
        axes[1].set_title("Survival by Vision", fontweight="bold")
        axes[1].grid(True, alpha=0.3, axis="y")

    sm = metrics.survival_by_metabolism
    if sm:
        keys = sorted(int(k) for k in sm)
        vals = [sm[str(k)] for k in keys]
        axes[2].bar(keys, vals, color="#A23B72", alpha=0.7)
        axes[2].set_xlabel("Metabolism")
        axes[2].set_ylabel("Median Lifespan (turns)")
        axes[2].set_title("Survival by Metabolism", fontweight="bold")
        axes[2].grid(True, alpha=0.3, axis="y")

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    logger.info(f"Saved: {output_path}")


# ---------------------------------------------------------------------------
# GIF rendering
# ---------------------------------------------------------------------------


def _render_sugarscape_frame(
    turn_state: dict, ax: plt.Axes, fig: plt.Figure, max_resource: int
) -> None:
    """Render a sugarscape turn onto the given axes."""
    resources = turn_state.get("resources", [])
    width = turn_state.get("width", 50)
    height = turn_state.get("height", 50)

    grid = np.array(resources, dtype=float) if resources else np.zeros((height, width))

    im = ax.imshow(
        grid,
        cmap="YlOrBr",
        vmin=0,
        vmax=max_resource,
        interpolation="nearest",
        aspect="equal",
    )
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Sugar Level", rotation=270, labelpad=15)

    agents = turn_state.get("agents", {})
    for agent in agents.values():
        if agent.get("status") != "active":
            continue
        pos = agent.get("position", [0, 0])
        sugar = agent.get("attributes", {}).get("sugar", 0)
        if sugar > 6:
            color = "green"
        elif sugar > 2:
            color = "gold"
        else:
            color = "red"
        ax.plot(
            pos[1],
            pos[0],
            "o",
            color=color,
            markersize=6,
            markeredgecolor="black",
            markeredgewidth=0.5,
        )

    legend_elements = [
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="green",
            markeredgecolor="black",
            markeredgewidth=0.5,
            markersize=8,
            label="Healthy (>6 sugar)",
        ),
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="gold",
            markeredgecolor="black",
            markeredgewidth=0.5,
            markersize=8,
            label="Moderate (3-6 sugar)",
        ),
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="red",
            markeredgecolor="black",
            markeredgewidth=0.5,
            markersize=8,
            label="Critical (0-2 sugar)",
        ),
    ]
    ax.legend(handles=legend_elements, loc="upper right", framealpha=0.8, fontsize=7)


def _render_predator_prey_frame(
    turn_state: dict, ax: plt.Axes, fig: plt.Figure, max_resource: int
) -> None:
    """Render a predator-prey turn onto the given axes."""
    resources = turn_state.get("resources", [])
    width = turn_state.get("width", 50)
    height = turn_state.get("height", 50)

    grid = np.array(resources, dtype=float) if resources else np.zeros((height, width))

    im = ax.imshow(
        grid,
        cmap="YlGn",
        vmin=0,
        vmax=max_resource,
        interpolation="nearest",
        aspect="equal",
    )
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Grass Level", rotation=270, labelpad=15)

    agents = turn_state.get("agents", {})
    prey_count = 0
    pred_count = 0
    for agent in agents.values():
        pos = agent.get("position", [0, 0])
        status = agent.get("status", "active")
        agent_type = agent.get("type", "prey")
        energy = agent.get("attributes", {}).get("energy", 0)

        if status != "active":
            ax.plot(
                pos[1],
                pos[0],
                "x",
                color="gray",
                markersize=5,
                markeredgewidth=1.0,
                alpha=0.4,
            )
            continue

        if agent_type == "predator":
            pred_count += 1
            color = "red"
            marker = "^"
            size = 8
        else:
            prey_count += 1
            if energy > 10:
                color = "dodgerblue"
            elif energy > 4:
                color = "gold"
            else:
                color = "orangered"
            marker = "o"
            size = 6

        ax.plot(
            pos[1],
            pos[0],
            marker,
            color=color,
            markersize=size,
            markeredgecolor="black",
            markeredgewidth=0.5,
        )

    legend_elements = [
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="dodgerblue",
            markeredgecolor="black",
            markeredgewidth=0.5,
            markersize=8,
            label=f"Prey - healthy ({prey_count})",
        ),
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="gold",
            markeredgecolor="black",
            markeredgewidth=0.5,
            markersize=8,
            label="Prey - moderate",
        ),
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="orangered",
            markeredgecolor="black",
            markeredgewidth=0.5,
            markersize=8,
            label="Prey - critical",
        ),
        plt.Line2D(
            [0],
            [0],
            marker="^",
            color="w",
            markerfacecolor="red",
            markeredgecolor="black",
            markeredgewidth=0.5,
            markersize=8,
            label=f"Predator ({pred_count})",
        ),
        plt.Line2D([0], [0], marker="x", color="gray", markersize=8, label="Dead"),
    ]
    ax.legend(handles=legend_elements, loc="upper right", framealpha=0.8, fontsize=6)


def render_frame(
    turn_state: dict, max_resource: int = 4, scenario_type: str = "sugarscape"
) -> np.ndarray:
    """Render a single turn as an RGBA numpy array."""
    fig, ax = plt.subplots(figsize=(6, 6))

    if scenario_type == "predator_prey":
        _render_predator_prey_frame(turn_state, ax, fig, max_resource)
    else:
        _render_sugarscape_frame(turn_state, ax, fig, max_resource)

    timestep = turn_state.get("timestep", 0)
    agents = turn_state.get("agents", {})
    active = sum(1 for a in agents.values() if a.get("status") == "active")
    ax.set_title(f"Turn {timestep}  |  Agents: {active}", fontweight="bold")
    ax.set_xticks([])
    ax.set_yticks([])

    fig.canvas.draw()
    buf = fig.canvas.buffer_rgba()
    frame = np.asarray(buf).copy()
    plt.close(fig)
    return frame


def render_gif(turn_states: list[dict], output_path: Path, fps: int = 3) -> None:
    """Assemble an animated GIF from turn states (all in memory)."""
    if not turn_states:
        logger.warning("No turn states to render")
        return

    scenario_type = _detect_scenario_type(turn_states)

    max_resource = 4
    for ts in turn_states:
        res = ts.get("resources", [])
        if res:
            local_max = max(max(row) for row in res if row)
            max_resource = max(max_resource, local_max)

    frames = []
    for ts in turn_states:
        frame = render_frame(ts, max_resource=max_resource, scenario_type=scenario_type)
        frames.append(frame)

    duration = 1000 // fps
    iio.imwrite(
        output_path,
        frames,
        extension=".gif",
        duration=duration,
        loop=0,
    )
    logger.info(f"Saved: {output_path} ({len(frames)} frames)")


# ---------------------------------------------------------------------------
# Console summary
# ---------------------------------------------------------------------------


def print_summary(metrics: AnalysisMetrics) -> None:
    """Print analysis summary to console."""
    s = metrics.summary
    logger.info("")
    logger.info("=" * 60)
    logger.info("  SIMULATION ANALYSIS SUMMARY")
    logger.info("=" * 60)
    logger.info(f"  Simulation:    {s.simulation_id}")
    logger.info(f"  Total turns:   {s.total_turns}")
    logger.info(f"  Population:    {s.initial_agents} -> {s.final_agents}")
    logger.info(f"  Deaths:        {s.total_deaths}")
    logger.info(f"  Survival rate: {s.survival_rate:.1%}")
    logger.info(f"  Mean Gini:     {s.mean_gini:.3f}")
    logger.info(f"  Final Gini:    {s.final_gini:.3f}")
    logger.info("=" * 60)
    logger.info("")


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


def run_analysis(
    simulation_id: str | None,
    output_dir: Path,
    fmt: str = "gif",
    fps: int = 3,
    cdk_outputs_path: str = "cdk-outputs.json",
    region: str = "us-east-1",
) -> AnalysisMetrics:
    """Run the full analysis pipeline. Returns the metrics dict."""
    outputs = load_cdk_outputs(cdk_outputs_path)
    bucket = outputs["ResultsBucketName"]
    history_table = outputs["SimulationHistoryTableName"]

    s3 = boto3.client("s3", region_name=region)

    if simulation_id and simulation_id.startswith("sim-"):
        parts = simulation_id.split("-")
        run_id = parts[1] if len(parts) > 1 else simulation_id
        logger.info(
            f"Session ID detected, searching for simulation with run_id={run_id}..."
        )
        found = find_simulation_by_run_id(s3, bucket, run_id)
        if found:
            simulation_id = found
            logger.info(f"Resolved to simulation: {simulation_id}")
        else:
            logger.error(
                f"No simulation found matching run_id={run_id}. "
                "Use the simulation_id (e.g. 'sugarscape-abc123'), not the session_id."
            )
            sys.exit(1)

    if not simulation_id:
        simulation_id = find_latest_simulation_id(s3, bucket)
        if not simulation_id:
            logger.error("No simulations found in S3 bucket")
            sys.exit(1)
        logger.info(f"Using latest simulation: {simulation_id}")

    logger.info(f"Fetching results from S3 ({bucket})...")
    try:
        results = fetch_results_from_s3(s3, bucket, simulation_id)
    except ClientError as e:
        logger.error(f"Failed to fetch results: {e}")
        sys.exit(1)

    logger.info(f"Fetching history from DynamoDB ({history_table})...")
    history = fetch_history_from_dynamo(history_table, simulation_id, region)
    logger.info(f"Found {len(history)} timestep snapshots")

    if not history:
        logger.error("No history data found -- cannot generate visualization.")
        logger.error(
            "The simulation may have been run before per-turn recording was enabled."
        )
        sys.exit(1)

    logger.info("Building turn states...")
    turn_states = build_turn_states(history, results)

    logger.info("Computing metrics...")
    metrics = compute_all_metrics(turn_states, results, simulation_id)

    output_dir.mkdir(parents=True, exist_ok=True)

    summary_path = output_dir / "summary.json"
    with open(summary_path, "w") as f:
        json.dump(metrics.model_dump(), f, indent=2, default=str)
    logger.info(f"Saved: {summary_path}")

    logger.info("Rendering charts...")
    render_metrics_timeseries(metrics, output_dir / "metrics_timeseries.png")
    render_survival_analysis(metrics, output_dir / "survival_analysis.png")

    logger.info("Rendering animation...")
    anim_path = output_dir / f"simulation.{fmt}"
    render_gif(turn_states, anim_path, fps=fps)

    print_summary(metrics)
    return metrics
