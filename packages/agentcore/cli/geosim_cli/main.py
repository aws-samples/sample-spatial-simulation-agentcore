# Copyright 2025 © Amazon.com and Affiliates: This deliverable is considered Developed Content as defined in the AWS Service Terms.
# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Click CLI entry point for geosim tools."""

import click

from geosim_cli.viz.cli import viz


@click.group()
@click.version_option(version="0.1.0")
def cli():
    """geosim: CLI tools for geospatial simulation management."""


@cli.command()
@click.argument("simulation_id", default="")
@click.option(
    "--output-dir",
    type=str,
    default="",
    help="Output directory (default: output/<sim_id>)",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["gif", "mp4"]),
    default="gif",
    help="Animation format",
)
@click.option("--fps", type=int, default=3, help="Frames per second")
@click.option(
    "--cdk-outputs",
    type=str,
    default="cdk-outputs.json",
    help="Path to CDK outputs file",
)
@click.option("--region", type=str, default="us-east-1", help="AWS region")
def analyze(
    simulation_id: str,
    output_dir: str,
    fmt: str,
    fps: int,
    cdk_outputs: str,
    region: str,
):
    """Fetch results, compute stats, and generate plots for a simulation."""
    from pathlib import Path

    from geosim_cli.analyze import run_analysis

    out = Path(output_dir) if output_dir else None
    if not out:
        label = simulation_id if simulation_id else "latest"
        out = Path("output") / label

    run_analysis(
        simulation_id=simulation_id,
        output_dir=out,
        fmt=fmt,
        fps=fps,
        cdk_outputs_path=cdk_outputs,
        region=region,
    )


@cli.command("test")
@click.option(
    "--cdk-outputs",
    type=str,
    default="cdk-outputs.json",
    help="Path to CDK outputs file",
)
@click.option("--region", type=str, default="us-east-1", help="AWS region")
@click.option("--agents", type=int, default=10, help="Number of agents")
@click.option("--max-turns", type=int, default=20, help="Maximum turns")
def test_simulation(cdk_outputs: str, region: str, agents: int, max_turns: int):
    """Run an end-to-end test simulation against deployed AgentCore."""
    from geosim_cli.test_simulation import run_test

    run_test(
        cdk_outputs_file=cdk_outputs,
        region=region,
        agents=agents,
        max_turns=max_turns,
    )


@cli.command()
@click.option("--scenario", "-s", default="sugarscape", help="Scenario name")
@click.option("--run-id", "-r", default=None, help="Custom run identifier")
@click.option("--max-timesteps", "-t", type=int, default=None, help="Maximum timesteps")
@click.option("--region", default="us-east-1", help="AWS region")
@click.option(
    "--agents",
    type=int,
    default=None,
    help="Total agents (distributed by scenario ratio)",
)
@click.option("--verbose", "-v", is_flag=True, help="Verbose output")
@click.option(
    "--cdk-outputs",
    type=str,
    default="cdk-outputs.json",
    help="Path to CDK outputs file",
)
def run(
    scenario: str,
    run_id: str | None,
    max_timesteps: int | None,
    region: str,
    agents: int | None,
    verbose: bool,
    cdk_outputs: str,
):
    """Launch a simulation via deployed AgentCore."""
    from geosim_cli.run import run_simulation

    run_simulation(
        scenario=scenario,
        run_id=run_id,
        max_timesteps=max_timesteps,
        region=region,
        agents=agents,
        verbose=verbose,
        cdk_outputs=cdk_outputs,
    )


@cli.command()
@click.option("--region", default="us-east-1", help="AWS region")
@click.option("--cdk-outputs", type=str, default="", help="Path for CDK outputs file")
@click.option("--skip-bootstrap", is_flag=True, help="Skip CDK bootstrap check")
def deploy(region: str, cdk_outputs: str, skip_bootstrap: bool):
    """Deploy the simulation infrastructure to AWS."""
    from geosim_cli.deploy import run_deploy

    run_deploy(
        region=region, cdk_outputs_path=cdk_outputs, skip_bootstrap=skip_bootstrap
    )


@cli.command()
@click.option("--region", default="us-east-1", help="AWS region")
def destroy(region: str):
    """Tear down the deployed simulation infrastructure."""
    from geosim_cli.deploy import run_destroy

    run_destroy(region=region)


cli.add_command(viz)
