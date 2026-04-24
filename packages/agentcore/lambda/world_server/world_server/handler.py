# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""
World Server Lambda Handler

Thin routing layer that dispatches MCP tool calls to the appropriate service methods.
"""

import json
from typing import Any

from loguru import logger

from geosim_shared.exceptions import WorldServerError
from geosim_shared.logging import configure_logging
from geosim_shared.models import (
    AgentViewsRequest,
    ApplyTurnRequest,
    CheckTerminationRequest,
    ErrorResponse,
    InitializeWorldRequest,
    SaveResultsRequest,
    SpawnAgentsRequest,
    ToolResponse,
    ValidateMovesRequest,
)

from world_server.services.agent_service import AgentService
from world_server.services.simulation_service import SimulationService
from world_server.services.world_service import WorldService

configure_logging()

# Service singletons (per Lambda cold start)
_world_service = WorldService()
_agent_service = AgentService()
_simulation_service = SimulationService(_world_service, _agent_service)

# MCP tool routing: tool_name -> (service, method_name, request_model)
MCP_TOOL_ROUTES: dict[str, tuple[Any, str, type]] = {
    "initialize_world": (_world_service, "initialize_world", InitializeWorldRequest),
    "spawn_agents": (_agent_service, "spawn_agents_batch", SpawnAgentsRequest),
    "get_agent_views": (_agent_service, "get_agent_views_batch", AgentViewsRequest),
    "validate_moves": (_simulation_service, "validate_moves", ValidateMovesRequest),
    "apply_turn": (_simulation_service, "apply_turn", ApplyTurnRequest),
    "check_termination": (
        _simulation_service,
        "check_termination",
        CheckTerminationRequest,
    ),
    "save_results": (_simulation_service, "save_results", SaveResultsRequest),
}


def _dispatch(
    service: Any, method_name: str, request_model: type, args: dict[str, Any]
) -> Any:
    """Validate args with Pydantic model and call the service method."""
    request = request_model(**args)
    return getattr(service, method_name)(request)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Main Lambda handler for world server operations."""
    logger.info(f"Received event: {json.dumps(event)}")

    try:
        # Extract tool name from Gateway context
        tool_name = None
        if context and hasattr(context, "client_context") and context.client_context:
            tool_name = context.client_context.custom.get(
                "bedrockAgentCoreToolName", ""
            )
            if "___" in tool_name:
                tool_name = tool_name.split("___")[-1]
            logger.info(f"Extracted tool name from context: {tool_name}")

        if not tool_name:
            tool_name = event.get("tool_name")

        # MCP tool invocation
        if tool_name:
            return _handle_mcp_tool(tool_name, event)

        return {
            "statusCode": 400,
            "body": json.dumps({"error": "No tool_name found in request"}),
        }

    except WorldServerError as e:
        logger.error(f"Service error: {e.message}", exc_info=True)
        return {
            "statusCode": e.status_code,
            "body": json.dumps({"error": e.message}),
        }
    except Exception as e:
        logger.error(f"Error processing request: {str(e)}", exc_info=True)
        return {
            "statusCode": 500,
            "body": json.dumps({"error": str(e)}),
        }


def _handle_mcp_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Handle MCP tool invocation from AgentCore Gateway."""
    logger.info(f"MCP tool invocation: {tool_name} with args: {json.dumps(args)}")

    try:
        if tool_name not in MCP_TOOL_ROUTES:
            return ErrorResponse(
                error=f"Unknown tool: {tool_name}",
                error_type="UnknownTool",
            ).model_dump()

        service, method, model = MCP_TOOL_ROUTES[tool_name]
        result = _dispatch(service, method, model, args)
        return ToolResponse(data=result).model_dump()

    except WorldServerError as e:
        logger.error(
            f"Service error in MCP tool {tool_name}: {e.message}", exc_info=True
        )
        return ErrorResponse(
            error=e.message,
            error_type=type(e).__name__,
        ).model_dump()
    except Exception as e:
        logger.error(f"Error in MCP tool {tool_name}: {str(e)}", exc_info=True)
        return ErrorResponse(
            error=str(e),
            error_type=type(e).__name__,
        ).model_dump()
