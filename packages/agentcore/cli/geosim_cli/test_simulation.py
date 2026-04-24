# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""
AgentCore Orchestrator Test Script

Runs an end-to-end test simulation to verify the deployed orchestrator works correctly.
Polls DynamoDB simulation_history and CloudWatch logs for live progress during invocation.
"""

import json
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.config import Config
from botocore.exceptions import ClientError
from loguru import logger


def _configure_cli_logging() -> None:
    """Configure loguru for CLI output."""
    logger.remove()
    logger.add(
        sys.stderr,
        level="DEBUG",
        format="<level>{level:<7}</level> | {message}",
        colorize=True,
    )


class SimulationTester:
    """Test harness for AgentCore orchestrator."""

    def __init__(self, cdk_outputs_file: str, region: str = "us-east-1"):
        try:
            with open(cdk_outputs_file) as f:
                outputs = json.load(f)["GeosimStack"]
        except FileNotFoundError:
            raise FileNotFoundError(f"CDK outputs file not found: {cdk_outputs_file}")
        except KeyError:
            raise ValueError("Invalid CDK outputs format - missing GeosimStack key")
        except json.JSONDecodeError:
            raise ValueError(f"Invalid JSON in {cdk_outputs_file}")

        self.orchestrator_arn = outputs.get("OrchestratorRuntimeArn")
        self.endpoint_name = outputs.get("OrchestratorEndpointName")
        self.results_bucket = outputs.get("ResultsBucketName")
        self.world_service_arn = outputs.get("WorldServiceLambdaArn")
        self.history_table_name = outputs.get("SimulationHistoryTableName")

        if not all([self.orchestrator_arn, self.endpoint_name, self.results_bucket]):
            raise ValueError(
                "Missing required CDK outputs "
                "(OrchestratorRuntimeArn, OrchestratorEndpointName, or ResultsBucketName)"
            )

        self.agent_id = self.orchestrator_arn.split("/")[-1]
        self.account_id = self.orchestrator_arn.split(":")[4]
        self.region = region

        self.bedrock_agentcore = boto3.client(
            "bedrock-agentcore",
            region_name=region,
            config=Config(
                retries={"max_attempts": 0},
                read_timeout=900,
            ),
        )
        self.agentcore_control = boto3.client(
            "bedrock-agentcore-control",
            region_name=region,
        )
        self.s3 = boto3.client("s3", region_name=region)
        self.logs = boto3.client("logs", region_name=region)
        self.dynamodb = boto3.resource("dynamodb", region_name=region)
        self.last_simulation_id: str | None = None

    # ------------------------------------------------------------------
    # Runtime readiness
    # ------------------------------------------------------------------

    def wait_for_runtime_ready(self, interval: int = 10, max_wait: int = 300) -> None:
        """Poll runtime status until READY."""
        terminal_failures = ("CREATE_FAILED", "UPDATE_FAILED", "DELETING")
        elapsed = 0
        while elapsed < max_wait:
            response = self.agentcore_control.get_agent_runtime(
                agentRuntimeId=self.agent_id,
            )
            status = response.get("status")
            logger.info(f"Runtime status: {status}")

            if status == "READY":
                return
            if status in terminal_failures:
                reason = response.get("failureReason", "No reason provided")
                raise RuntimeError(f"Runtime {status}: {reason}")

            time.sleep(interval)
            elapsed += interval

        raise TimeoutError(f"Runtime not ready after {max_wait}s")

    # ------------------------------------------------------------------
    # CloudWatch helpers
    # ------------------------------------------------------------------

    def _get_lambda_function_name(self) -> str | None:
        if not self.world_service_arn:
            return None
        return self.world_service_arn.split(":")[-1]

    def _discover_runtime_log_groups(self) -> list[str]:
        prefix = "/aws/bedrock-agentcore/runtimes/"
        try:
            paginator = self.logs.get_paginator("describe_log_groups")
            groups = []
            for page in paginator.paginate(logGroupNamePrefix=prefix):
                for lg in page.get("logGroups", []):
                    name = lg["logGroupName"]
                    if self.agent_id in name:
                        groups.append(name)
            return groups
        except ClientError as e:
            logger.debug(f"Could not discover runtime log groups: {e}")
            return []

    def _fetch_log_events(
        self, log_group: str, start_time_ms: int, max_events: int = 100
    ) -> list[dict]:
        try:
            response = self.logs.filter_log_events(
                logGroupName=log_group,
                startTime=start_time_ms,
                limit=max_events,
                interleaved=True,
            )
            return [
                {"timestamp": e["timestamp"], "message": e["message"]}
                for e in response.get("events", [])
            ]
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            if error_code == "ResourceNotFoundException":
                return []
            logger.debug(f"Could not fetch logs from {log_group}: {e}")
            return []

    def _print_log_section(
        self, title: str, log_group: str, events: list[dict]
    ) -> None:
        logger.info(f"--- {title} ---")
        logger.debug(log_group)

        if not events:
            logger.debug("(no log events found)")
            return

        for event in events:
            ts = datetime.fromtimestamp(
                event["timestamp"] / 1000, tz=timezone.utc
            ).strftime("%H:%M:%S")
            msg = event["message"].rstrip("\n")

            if any(kw in msg for kw in ("ERROR", "Exception", "Traceback")):
                logger.error(f"[{ts}] {msg}")
            else:
                logger.info(f"[{ts}] {msg}")

    # ------------------------------------------------------------------
    # Failure diagnostics
    # ------------------------------------------------------------------

    def fetch_failure_diagnostics(self, start_time_ms: int) -> None:
        logger.error("=" * 60)
        logger.error("  FAILURE DIAGNOSTICS")
        logger.error("=" * 60)

        runtime_groups = self._discover_runtime_log_groups()
        if runtime_groups:
            for group in runtime_groups:
                events = self._fetch_log_events(group, start_time_ms)
                suffix = group.rsplit("-", 1)[-1] if "-" in group else group
                self._print_log_section(
                    f"Orchestrator Runtime ({suffix})", group, events
                )
        else:
            logger.warning(
                f"No orchestrator runtime log groups found for {self.agent_id}"
            )

        fn_name = self._get_lambda_function_name()
        if fn_name:
            lambda_log_group = f"/aws/lambda/{fn_name}"
            events = self._fetch_log_events(lambda_log_group, start_time_ms)
            self._print_log_section("World Service Lambda", lambda_log_group, events)
        else:
            logger.warning(
                "WorldServiceLambdaArn not found in CDK outputs -- skipping Lambda logs"
            )

        cw_prefix = quote("/aws/bedrock-agentcore/runtimes/", safe="")
        cw_url = (
            f"https://{self.region}.console.aws.amazon.com/cloudwatch/home"
            f"?region={self.region}#logsV2:log-groups/log-group/{cw_prefix}"
        )
        logger.info(f"CloudWatch Console: {cw_url}")

        logger.warning("Common issues:")
        logger.warning("  Read timeout -> orchestrator container may be cold-starting")
        logger.warning(
            "  ResourceNotFoundException -> runtime or endpoint not deployed"
        )
        logger.warning("  ConcurrencyException -> another invocation is in progress")

    # ------------------------------------------------------------------
    # DynamoDB progress polling
    # ------------------------------------------------------------------

    def _find_active_simulation(self, start_iso: str) -> str | None:
        if not self.history_table_name:
            return None
        try:
            table = self.dynamodb.Table(self.history_table_name)
            response = table.scan(
                FilterExpression=Attr("recorded_at").gte(start_iso),
                ProjectionExpression="simulation_id",
            )
            items = response.get("Items", [])
            if items:
                return str(items[0]["simulation_id"])
        except ClientError:
            pass
        return None

    def _get_latest_turn(self, simulation_id: str) -> dict | None:
        if not self.history_table_name:
            return None
        try:
            table = self.dynamodb.Table(self.history_table_name)
            response = table.query(
                KeyConditionExpression=Key("simulation_id").eq(simulation_id),
                ScanIndexForward=False,
                Limit=1,
            )
            items = response.get("Items", [])
            if items:
                item = items[0]
                snapshot = item.get("snapshot", {})
                return {
                    "turn": int(item.get("timestep", 0)),
                    "active_agents": int(snapshot.get("active_count", 0)),
                    "deaths": len(snapshot.get("deaths", [])),
                    "resources_gathered": int(snapshot.get("resources_gathered", 0)),
                }
        except ClientError:
            pass
        return None

    def _poll_progress(
        self,
        start_time_ms: int,
        done_event: threading.Event,
        poll_interval: int = 15,
    ) -> None:
        start_iso = datetime.fromtimestamp(
            start_time_ms / 1000, tz=timezone.utc
        ).isoformat()
        sim_id: str | None = None
        last_turn = -1
        last_log_time_ms = start_time_ms
        runtime_groups: list[str] | None = None

        while not done_event.is_set():
            elapsed = int((time.time() * 1000 - start_time_ms) / 1000)

            if sim_id is None:
                sim_id = self._find_active_simulation(start_iso)
                if sim_id:
                    self.last_simulation_id = sim_id
                    logger.info(f"[{elapsed}s] Simulation detected: {sim_id}")

            if sim_id:
                turn_data = self._get_latest_turn(sim_id)
                if turn_data and turn_data["turn"] > last_turn:
                    last_turn = turn_data["turn"]
                    logger.info(
                        f"[{elapsed}s] Turn {turn_data['turn']} | "
                        f"Agents: {turn_data['active_agents']} | "
                        f"Deaths: {turn_data['deaths']} | "
                        f"Gathered: {turn_data['resources_gathered']}"
                    )

            if runtime_groups is None:
                runtime_groups = self._discover_runtime_log_groups()

            if runtime_groups:
                for group in runtime_groups:
                    events = self._fetch_log_events(
                        group, last_log_time_ms, max_events=20
                    )
                    for event in events:
                        msg = event["message"].rstrip("\n")
                        if any(
                            kw in msg
                            for kw in (
                                "initialize_world",
                                "apply_turn",
                                "spawn_agents",
                                "check_termination",
                                "save_results",
                                "ERROR",
                            )
                        ):
                            logger.debug(f"[CW] {msg}")
                    if events:
                        last_log_time_ms = events[-1]["timestamp"] + 1

            done_event.wait(poll_interval)

    # ------------------------------------------------------------------
    # Invocation
    # ------------------------------------------------------------------

    def _run_invoke(
        self,
        payload_bytes: bytes,
        session_id: str,
        result_holder: dict[str, Any],
        done_event: threading.Event,
    ) -> None:
        try:
            response = self.bedrock_agentcore.invoke_agent_runtime(
                agentRuntimeArn=self.orchestrator_arn,
                qualifier=self.endpoint_name,
                runtimeSessionId=session_id,
                payload=payload_bytes,
                contentType="application/json",
                accept="application/json",
            )

            result_text = ""
            streaming_body = response["response"]
            for chunk in streaming_body.iter_lines():
                if chunk:
                    chunk_text = chunk.decode("utf-8")
                    result_text += chunk_text + "\n"
                    logger.debug(f"[stream] {chunk_text}")

            result_holder["status"] = "success"
            result_holder["session_id"] = session_id
            result_holder["result"] = result_text

        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            error_msg = e.response.get("Error", {}).get("Message", str(e))
            logger.error(f"AWS Error ({error_code}): {error_msg}")

            if "ResourceNotFoundException" in error_code:
                logger.error(
                    "Orchestrator not found. Check that the runtime was deployed."
                )
            elif "ValidationException" in error_code:
                logger.error("Invalid request. Check the runtime ARN and endpoint.")
            elif "AccessDeniedException" in error_code:
                logger.error("Permission denied. Check IAM permissions.")

            result_holder["status"] = "error"
            result_holder["error"] = error_msg
            result_holder["error_code"] = error_code

        except Exception as e:
            logger.error(f"Error: {e}")
            result_holder["status"] = "error"
            result_holder["error"] = str(e)

        finally:
            done_event.set()

    def invoke_simulation(
        self, agents: int = 10, max_turns: int = 20, timeout: int = 1800
    ) -> dict[str, Any]:
        session_id = f"test-sim-{int(time.time())}-{str(uuid.uuid4())}"

        logger.info(f"Session ID: {session_id}")
        logger.info(f"Runtime ARN: {self.orchestrator_arn}")
        logger.info(f"Endpoint: {self.endpoint_name}")
        logger.info(f"Test Parameters: {agents} agents, {max_turns} max turns")

        payload_data = {
            "scenario_name": "sugarscape",
            "agent_count": agents,
            "max_turns": max_turns,
            "group_size": 10,
        }
        payload_bytes = json.dumps(payload_data).encode("utf-8")

        start_time_ms = int(time.time() * 1000)

        done_event = threading.Event()
        result_holder: dict[str, Any] = {"start_time_ms": start_time_ms}

        invoke_thread = threading.Thread(
            target=self._run_invoke,
            args=(payload_bytes, session_id, result_holder, done_event),
            daemon=True,
        )
        invoke_thread.start()

        try:
            self._poll_progress(start_time_ms, done_event)
        except KeyboardInterrupt:
            logger.warning("Interrupted by user")
            done_event.set()

        invoke_thread.join(timeout=timeout)
        if invoke_thread.is_alive():
            logger.error(f"Simulation timed out after {timeout} seconds")
            result_holder["status"] = "error"
            result_holder["error"] = f"Simulation timed out after {timeout} seconds"
            done_event.set()

        return result_holder

    # ------------------------------------------------------------------
    # Results verification
    # ------------------------------------------------------------------

    def verify_results(self) -> bool:
        try:
            response = self.s3.list_objects_v2(
                Bucket=self.results_bucket,
                Prefix="simulations/",
                MaxKeys=10,
            )

            if "Contents" in response and len(response["Contents"]) > 0:
                logger.info(
                    f"Found {len(response['Contents'])} objects in results bucket"
                )
                for obj in response["Contents"]:
                    logger.info(f"   - {obj['Key']} ({obj['Size']} bytes)")

                if not self.last_simulation_id:
                    newest = sorted(
                        response["Contents"],
                        key=lambda o: o["LastModified"],
                        reverse=True,
                    )
                    for obj in newest:
                        parts = obj["Key"].split("/")
                        if len(parts) >= 2 and parts[0] == "simulations":
                            self.last_simulation_id = parts[1]
                            break

                return True
            else:
                logger.warning("No results found in S3 bucket")
                logger.warning(f"   Bucket: {self.results_bucket}")
                logger.warning("   Prefix: simulations/")
                return False

        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            error_msg = e.response.get("Error", {}).get("Message", str(e))
            logger.error(f"Error checking S3 ({error_code}): {error_msg}")

            if "NoSuchBucket" in error_code:
                logger.error(f"   Bucket '{self.results_bucket}' does not exist")
            elif "AccessDenied" in error_code:
                logger.error(
                    f"   Permission denied accessing bucket '{self.results_bucket}'"
                )

            return False

        except Exception as e:
            logger.error(f"Error checking S3: {e}")
            return False

    # ------------------------------------------------------------------
    # Analysis
    # ------------------------------------------------------------------

    def analyze_and_visualize(self) -> None:
        """Run analysis for the most recent simulation."""
        if not self.last_simulation_id:
            logger.info("No simulation ID found, skipping analysis")
            return

        from geosim_cli.analyze import run_analysis

        output_dir = Path("output") / self.last_simulation_id
        logger.info(f"Running analysis for {self.last_simulation_id}...")
        try:
            run_analysis(
                simulation_id=self.last_simulation_id,
                output_dir=output_dir,
            )
        except Exception as e:
            logger.warning(f"Analysis failed (non-fatal): {e}")


def run_test(
    cdk_outputs_file: str = "cdk-outputs.json",
    region: str = "us-east-1",
    agents: int = 10,
    max_turns: int = 20,
) -> None:
    """Main entry point for the test command."""
    _configure_cli_logging()

    logger.info("=" * 60)
    logger.info("  AgentCore Orchestrator Test")
    logger.info("=" * 60)

    logger.info("[1/5] Initializing test harness...")
    try:
        tester = SimulationTester(cdk_outputs_file, region=region)
    except FileNotFoundError:
        logger.error(f"{cdk_outputs_file} not found. Run deploy.sh first.")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Failed to initialize: {e}")
        sys.exit(1)

    logger.info("Test harness initialized")

    logger.info("[2/5] Waiting for runtime to be ready...")
    try:
        tester.wait_for_runtime_ready()
    except (RuntimeError, TimeoutError) as e:
        logger.error(str(e))
        sys.exit(1)
    logger.info("Runtime is ready")

    logger.info("[3/5] Invoking orchestrator...")
    result = tester.invoke_simulation(agents=agents, max_turns=max_turns)

    if result["status"] != "success":
        logger.error(f"Simulation failed: {result.get('error')}")
        tester.fetch_failure_diagnostics(result["start_time_ms"])
        sys.exit(1)

    logger.info("Simulation completed")

    logger.info("[4/5] Verifying results...")
    if not tester.verify_results():
        logger.error("Test completed but no results found in S3")
        logger.error("The orchestrator may not have saved results yet.")
        sys.exit(1)

    logger.info("Results verified")

    logger.info("[5/5] Analyzing results and generating visualization...")
    tester.analyze_and_visualize()

    logger.info("Test completed successfully!")
    sys.exit(0)
