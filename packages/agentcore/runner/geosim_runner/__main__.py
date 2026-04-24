# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Entrypoint for ``python -m geosim_runner``."""

import argparse

from loguru import logger

from geosim_runner import configure_logging, create_app
from geosim_runner.app import create_runner
from geosim_runner.config import settings
from geosim_runner.models import SimulationRequest

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Simulation Runner")
    parser.add_argument(
        "--local",
        action="store_true",
        help="Run locally instead of AgentCore Runtime",
    )
    parser.add_argument(
        "--scenario",
        type=str,
        default="sugarscape",
        help="Scenario name (default: sugarscape)",
    )
    parser.add_argument(
        "--agents",
        type=int,
        default=10,
        help="Number of agents (default: 10)",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=20,
        help="Maximum turns (default: 20)",
    )
    parser.add_argument(
        "--group-size",
        type=int,
        default=10,
        help="Agents per LLM call (default: 10)",
    )
    parser.add_argument(
        "--gateway-url",
        type=str,
        default=None,
        help="Override Gateway URL",
    )
    args = parser.parse_args()

    configure_logging()

    if args.gateway_url:
        settings.agentcore_gateway_url = args.gateway_url

    if args.local:
        logger.info("Starting Simulation Runner (local mode)...")
        logger.info(f"Gateway URL: {settings.agentcore_gateway_url}")
        runner = create_runner()
        request = SimulationRequest(
            scenario_name=args.scenario,
            agent_count=args.agents,
            max_turns=args.max_turns,
            group_size=args.group_size,
        )
        result = runner.run(request)
        logger.info(f"Result:\n{result.model_dump_json(indent=2)}")
    else:
        logger.info("Starting Simulation Runner...")
        logger.info(f"Gateway URL: {settings.agentcore_gateway_url}")
        app = create_app()
        app.run()
