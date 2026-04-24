# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Entrypoint factories for SimulationRunner."""

from mcp_proxy_for_aws.client import aws_iam_streamablehttp_client
from strands.tools.mcp import MCPClient

from geosim_shared.logging import configure_logging
from geosim_shared.prompts import PromptService

from geosim_runner.config import PROMPTS_DIR, settings
from geosim_runner.models import SimulationRequest
from geosim_runner.runner import SimulationRunner


def _get_mcp_client() -> MCPClient:
    """Create MCP client with AWS IAM authentication for AgentCore Gateway."""
    return MCPClient(
        lambda: aws_iam_streamablehttp_client(
            endpoint=settings.agentcore_gateway_url,
            aws_region=settings.aws_region,
            aws_service="bedrock-agentcore",
        )
    )


def create_runner() -> SimulationRunner:
    """Create a SimulationRunner with default settings."""
    return SimulationRunner(_get_mcp_client(), PromptService(PROMPTS_DIR), settings)


def create_app():
    """Create the AgentCore Runtime app with streaming entrypoint."""
    from bedrock_agentcore.runtime import BedrockAgentCoreApp

    configure_logging()

    app = BedrockAgentCoreApp()
    runner = create_runner()

    @app.entrypoint
    def invoke(payload):
        request = SimulationRequest(**payload)
        yield from runner.run_streaming(request)

    return app
