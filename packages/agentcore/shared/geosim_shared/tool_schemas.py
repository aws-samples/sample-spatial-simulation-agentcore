# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Generate MCP tool schemas from Pydantic request models.

Single source of truth for tool definitions used by both the Lambda handler
and the CDK infrastructure (via exported JSON).
"""

from typing import Any

from pydantic import BaseModel

from geosim_shared.models import (
    AgentViewsRequest,
    ApplyTurnRequest,
    CheckTerminationRequest,
    InitializeWorldRequest,
    SaveResultsRequest,
    SpawnAgentsRequest,
    ValidateMovesRequest,
)


PYDANTIC_TO_SCHEMA_TYPE: dict[str, str] = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "array": "array",
    "object": "object",
}


def _convert_property(prop: dict[str, Any]) -> dict[str, Any]:
    """Convert a single Pydantic JSON Schema property to AgentCore SchemaDefinition format."""
    result: dict[str, Any] = {}

    # Handle anyOf (e.g., Optional fields: anyOf: [{type: X}, {type: null}])
    if "anyOf" in prop:
        non_null = [s for s in prop["anyOf"] if s.get("type") != "null"]
        if non_null:
            result = _convert_property(non_null[0])
        else:
            result["type"] = "string"
        if "description" in prop:
            result["description"] = prop["description"]
        return result

    json_type = prop.get("type", "object")
    result["type"] = PYDANTIC_TO_SCHEMA_TYPE.get(json_type, "object")

    if "description" in prop:
        result["description"] = prop["description"]

    if json_type == "array" and "items" in prop:
        result["items"] = _convert_property(prop["items"])
    elif json_type == "array" and "prefixItems" in prop:
        result["items"] = _convert_property(prop["prefixItems"][0])

    if json_type == "object":
        if "properties" in prop:
            result["properties"] = {
                k: _convert_property(v) for k, v in prop["properties"].items()
            }
        if "required" in prop:
            result["required"] = prop["required"]

    return result


def _pydantic_to_mcp_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic model's JSON schema to AgentCore SchemaDefinition format."""
    json_schema = model.model_json_schema()

    properties: dict[str, Any] = {}
    defs = json_schema.get("$defs", {})

    for name, prop in json_schema.get("properties", {}).items():
        # Resolve $ref references
        if "$ref" in prop:
            ref_name = prop["$ref"].split("/")[-1]
            prop = defs.get(ref_name, prop)

        # Resolve anyOf with $ref
        if "anyOf" in prop:
            resolved_any_of = []
            for option in prop["anyOf"]:
                if "$ref" in option:
                    ref_name = option["$ref"].split("/")[-1]
                    resolved_any_of.append(defs.get(ref_name, option))
                else:
                    resolved_any_of.append(option)
            prop = {**prop, "anyOf": resolved_any_of}

        # Resolve items with $ref (for arrays)
        if "items" in prop and "$ref" in prop["items"]:
            ref_name = prop["items"]["$ref"].split("/")[-1]
            prop = {**prop, "items": defs.get(ref_name, prop["items"])}

        # Resolve additionalProperties with $ref (for dict[str, Model])
        additional = prop.get("additionalProperties")
        if isinstance(additional, dict) and "$ref" in additional:
            ref_name = additional["$ref"].split("/")[-1]
            prop = {
                **prop,
                "additionalProperties": defs.get(ref_name, additional),
            }

        properties[name] = _convert_property(prop)

    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
    }

    if "required" in json_schema:
        schema["required"] = json_schema["required"]

    return schema


# Tool definitions: (tool_name, description, request_model)
# This is the single source of truth for MCP tool routing in the handler
# and schema generation for CDK.
TOOL_DEFINITIONS: list[tuple[str, str, type[BaseModel]]] = [
    (
        "initialize_world",
        "Create a new simulation world from scenario",
        InitializeWorldRequest,
    ),
    (
        "spawn_agents",
        "Create agents in the simulation world",
        SpawnAgentsRequest,
    ),
    (
        "get_agent_views",
        "Get perception data for multiple agents",
        AgentViewsRequest,
    ),
    (
        "validate_moves",
        "Validate proposed moves and detect conflicts",
        ValidateMovesRequest,
    ),
    (
        "apply_turn",
        "Apply a simulation turn with raw decisions (conflicts resolved server-side)",
        ApplyTurnRequest,
    ),
    (
        "check_termination",
        "Check if simulation should end",
        CheckTerminationRequest,
    ),
    (
        "save_results",
        "Save final simulation results to S3",
        SaveResultsRequest,
    ),
]


def get_tool_schemas() -> list[dict[str, Any]]:
    """Generate MCP-compatible tool schemas from Pydantic models.

    Returns a list of ToolDefinition-compatible dicts ready for
    AgentCore ToolSchema.fromInline() or JSON export.
    """
    schemas = []
    for tool_name, description, model in TOOL_DEFINITIONS:
        schemas.append(
            {
                "name": tool_name,
                "description": description,
                "inputSchema": _pydantic_to_mcp_schema(model),
            }
        )
    return schemas
