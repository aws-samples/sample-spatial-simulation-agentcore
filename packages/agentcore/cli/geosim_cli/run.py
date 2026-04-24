# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""
Simulation Launcher

Launches a geospatial simulation using Bedrock AgentCore.
"""

import json
import queue
import sys
import threading
import time
import uuid
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError
from loguru import logger

from geosim_shared.dynamo import decimal_to_python
from geosim_shared.scenarios.registry import get_scenario


class SimulationLauncher:
    """Launches and monitors AgentCore-orchestrated simulations."""

    def __init__(
        self,
        region: str = "us-east-1",
        cdk_outputs_path: str = "cdk-outputs.json",
    ):
        self.region = region

        try:
            with open(cdk_outputs_path) as f:
                outputs = json.load(f).get("GeosimStack", {})
        except FileNotFoundError:
            raise FileNotFoundError(
                f"CDK outputs file not found: {cdk_outputs_path}. "
                "Run 'geosim deploy' first or pass --cdk-outputs."
            )

        self.orchestrator_arn = outputs.get("OrchestratorRuntimeArn", "")
        self.endpoint_name = outputs.get("OrchestratorEndpointName", "")
        self.results_bucket = outputs.get("ResultsBucketName", "")
        history_table_name = outputs.get("SimulationHistoryTableName", "")

        if not self.orchestrator_arn or not self.endpoint_name:
            raise ValueError(
                "Missing OrchestratorRuntimeArn or OrchestratorEndpointName in CDK outputs"
            )

        self.bedrock_agentcore = boto3.client(
            "bedrock-agentcore",
            region_name=region,
            config=Config(retries={"max_attempts": 0}, read_timeout=900),
        )
        self.s3 = boto3.client("s3", region_name=region)

        dynamodb = boto3.resource("dynamodb", region_name=region)
        self.history_table = dynamodb.Table(history_table_name)
        self._mechanics = None

    def _poll_progress(
        self, simulation_id: str, after_timestep: int
    ) -> list[dict[str, Any]]:
        """Query DynamoDB for new turn snapshots since after_timestep."""
        try:
            resp = self.history_table.query(
                KeyConditionExpression=(
                    Key("simulation_id").eq(simulation_id)
                    & Key("timestep").gt(after_timestep)
                ),
            )
            items = resp.get("Items", [])
            items.sort(key=lambda x: int(x.get("timestep", 0)))
            return decimal_to_python(items)
        except Exception:
            return []

    def _format_turn_from_snapshot(
        self,
        timestep: int,
        snapshot: dict[str, Any],
        start_time: float,
    ) -> None:
        """Log a turn's progress from a DynamoDB snapshot via scenario mechanics."""
        elapsed = int(time.time() - start_time)
        if self._mechanics is not None:
            msg = self._mechanics.format_turn_display(timestep, snapshot, elapsed)
        else:
            active_count = snapshot.get("active_count", 0)
            deaths = len(snapshot.get("deaths", []))
            msg = (
                f"[{elapsed}s] Turn {timestep} | "
                f"Agents: {active_count} | "
                f"Deaths: {deaths}"
            )
        logger.info(msg)

    def _stream_sse(
        self,
        payload_bytes: bytes,
        session_id: str,
        result_queue: queue.Queue[dict[str, Any]],
    ) -> None:
        """Read SSE stream in background thread. Captures final result."""
        try:
            response = self.bedrock_agentcore.invoke_agent_runtime(
                agentRuntimeArn=self.orchestrator_arn,
                qualifier=self.endpoint_name,
                runtimeSessionId=session_id,
                payload=payload_bytes,
                contentType="application/json",
                accept="application/json",
            )

            streaming_body = response["response"]
            for chunk in streaming_body.iter_lines():
                if not chunk:
                    continue
                line = chunk.decode("utf-8").strip()
                if not line:
                    continue
                if line.startswith("data: "):
                    line = line[6:]

                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue

                event_type = event.get("type")
                if event_type == "result":
                    result = event.get("data", event)
                    result["status"] = "completed"
                    result_queue.put(result)

        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            error_msg = e.response.get("Error", {}).get("Message", str(e))
            logger.error(f"SSE Error ({error_code}): {error_msg}")
            result_queue.put({"status": "error", "error": error_msg})

        except Exception as e:
            logger.error(f"SSE Error: {e}")
            result_queue.put({"status": "error", "error": str(e)})

    def launch_simulation(
        self,
        scenario_name: str = "sugarscape",
        run_id: str | None = None,
        max_timesteps: int | None = None,
        num_agents: int | None = None,
    ) -> dict[str, Any]:
        run_id = run_id or str(uuid.uuid4())[:8]
        simulation_id = f"{scenario_name}-{run_id}"
        session_id = f"sim-{run_id}-{int(time.time())}-{uuid.uuid4()}"

        _config, self._mechanics = get_scenario(scenario_name)
        agent_counts = _config.get_agent_counts(num_agents)
        total_agents = sum(agent_counts.values())

        logger.info("=" * 60)
        logger.info("  Simulation Launch")
        logger.info("=" * 60)
        logger.info(f"Session ID: {session_id}")
        logger.info(f"Simulation ID: {simulation_id}")
        logger.info(f"Runtime ARN: {self.orchestrator_arn}")
        logger.info(f"Endpoint: {self.endpoint_name}")
        logger.info(
            f"Parameters: scenario={scenario_name}, agents={total_agents} "
            f"({', '.join(f'{k}={v}' for k, v in agent_counts.items())}), "
            f"max_turns={max_timesteps or 'default (20)'}"
        )

        payload: dict[str, Any] = {
            "scenario_name": scenario_name,
            "simulation_id": simulation_id,
            "group_size": 10,
        }
        if num_agents is not None:
            payload["agent_count"] = num_agents
        if max_timesteps:
            payload["max_turns"] = max_timesteps

        payload_bytes = json.dumps(payload).encode("utf-8")
        start_time = time.time()

        logger.info("Invoking orchestrator runtime...")

        result_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        sse_thread = threading.Thread(
            target=self._stream_sse,
            args=(payload_bytes, session_id, result_queue),
            daemon=True,
        )
        sse_thread.start()

        logger.info("Polling DynamoDB for real-time progress...")
        last_turn = 0
        while sse_thread.is_alive():
            new_turns = self._poll_progress(simulation_id, last_turn)
            for item in new_turns:
                timestep = int(item.get("timestep", 0))
                snapshot = item.get("snapshot", {})
                self._format_turn_from_snapshot(timestep, snapshot, start_time)
                last_turn = timestep
            sse_thread.join(timeout=5)

        result: dict[str, Any] = {}
        if not result_queue.empty():
            result = result_queue.get_nowait()

        result["session_id"] = session_id
        result["simulation_id"] = simulation_id
        return result

    def get_simulation_results(
        self,
        simulation_id: str,
        results_bucket: str,
    ) -> dict[str, Any]:
        key = f"simulations/{simulation_id}/results.json"
        try:
            response = self.s3.get_object(Bucket=results_bucket, Key=key)
            return json.loads(response["Body"].read().decode("utf-8"))
        except self.s3.exceptions.NoSuchKey:
            return {"error": f"Results not found for simulation {simulation_id}"}
        except Exception as e:
            return {"error": str(e)}

    def list_simulations(self, results_bucket: str) -> list:
        try:
            paginator = self.s3.get_paginator("list_objects_v2")
            simulations = []
            for page in paginator.paginate(
                Bucket=results_bucket, Prefix="simulations/", Delimiter="/"
            ):
                for prefix in page.get("CommonPrefixes", []):
                    sim_id = prefix["Prefix"].split("/")[1]
                    simulations.append(sim_id)
            return simulations
        except Exception as e:
            logger.error(f"Error listing simulations: {e}")
            return []


def _configure_cli_logging() -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        level="INFO",
        format="<level>{level:<7}</level> | {message}",
        colorize=True,
    )


def run_simulation(
    scenario: str = "sugarscape",
    run_id: str | None = None,
    max_timesteps: int | None = None,
    region: str = "us-east-1",
    agents: int | None = None,
    verbose: bool = False,
    cdk_outputs: str = "cdk-outputs.json",
) -> None:
    """Run a simulation via AgentCore."""
    _configure_cli_logging()

    launcher = SimulationLauncher(region=region, cdk_outputs_path=cdk_outputs)
    results = launcher.launch_simulation(
        scenario_name=scenario,
        run_id=run_id,
        max_timesteps=max_timesteps,
        num_agents=agents,
    )

    logger.info("\n" + "=" * 60)
    logger.info("SIMULATION RESULTS")
    logger.info("=" * 60)
    logger.info(json.dumps(results, indent=2, default=str))

    sim_id = results.get("simulation_id", "")
    if sim_id:
        logger.info(f"\nTo analyze: uv run geosim analyze {sim_id}")
