# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Tests for MCP tool schema generation from Pydantic models."""

import json
from pathlib import Path

from geosim_shared.tool_schemas import (
    TOOL_DEFINITIONS,
    _pydantic_to_mcp_schema,
    get_tool_schemas,
)


class TestGetToolSchemas:
    def test_returns_all_tools(self):
        schemas = get_tool_schemas()
        assert len(schemas) == len(TOOL_DEFINITIONS)

    def test_tool_names_match_definitions(self):
        schemas = get_tool_schemas()
        expected_names = [name for name, _, _ in TOOL_DEFINITIONS]
        actual_names = [s["name"] for s in schemas]
        assert actual_names == expected_names

    def test_all_tools_have_required_fields(self):
        schemas = get_tool_schemas()
        for schema in schemas:
            assert "name" in schema
            assert "description" in schema
            assert "inputSchema" in schema
            assert schema["inputSchema"]["type"] == "object"
            assert "properties" in schema["inputSchema"]

    def test_known_tool_names(self):
        schemas = get_tool_schemas()
        names = {s["name"] for s in schemas}
        assert names == {
            "initialize_world",
            "spawn_agents",
            "get_agent_views",
            "validate_moves",
            "apply_turn",
            "check_termination",
            "save_results",
        }


class TestInitializeWorldSchema:
    def test_has_scenario_name(self):
        schemas = get_tool_schemas()
        init = next(s for s in schemas if s["name"] == "initialize_world")
        props = init["inputSchema"]["properties"]
        assert "scenario_name" in props
        assert props["scenario_name"]["type"] == "string"

    def test_has_config(self):
        schemas = get_tool_schemas()
        init = next(s for s in schemas if s["name"] == "initialize_world")
        props = init["inputSchema"]["properties"]
        assert "config" in props
        assert props["config"]["type"] == "object"

    def test_has_dimensions(self):
        schemas = get_tool_schemas()
        init = next(s for s in schemas if s["name"] == "initialize_world")
        props = init["inputSchema"]["properties"]
        assert props["width"]["type"] == "integer"
        assert props["height"]["type"] == "integer"


class TestSpawnAgentsSchema:
    def test_required_fields(self):
        schemas = get_tool_schemas()
        spawn = next(s for s in schemas if s["name"] == "spawn_agents")
        required = spawn["inputSchema"].get("required", [])
        assert "simulation_id" in required
        assert "count" in required
        assert "attributes" in required

    def test_has_agent_type(self):
        schemas = get_tool_schemas()
        spawn = next(s for s in schemas if s["name"] == "spawn_agents")
        props = spawn["inputSchema"]["properties"]
        assert "agent_type" in props
        assert props["agent_type"]["type"] == "string"


class TestDecisionSchemas:
    def test_validate_moves_has_decisions_array(self):
        schemas = get_tool_schemas()
        vm = next(s for s in schemas if s["name"] == "validate_moves")
        decisions = vm["inputSchema"]["properties"]["decisions"]
        assert decisions["type"] == "array"
        assert decisions["items"]["type"] == "object"
        assert "agent_id" in decisions["items"]["properties"]
        assert "target_position" in decisions["items"]["properties"]

    def test_apply_turn_has_decisions_array(self):
        schemas = get_tool_schemas()
        at = next(s for s in schemas if s["name"] == "apply_turn")
        decisions = at["inputSchema"]["properties"]["decisions"]
        assert decisions["type"] == "array"
        assert decisions["items"]["type"] == "object"

    def test_check_termination_minimal(self):
        schemas = get_tool_schemas()
        ct = next(s for s in schemas if s["name"] == "check_termination")
        props = ct["inputSchema"]["properties"]
        assert "simulation_id" in props
        assert ct["inputSchema"]["required"] == ["simulation_id"]


class TestPydanticToMcpSchema:
    def test_simple_model(self):
        from geosim_shared.models import CheckTerminationRequest

        schema = _pydantic_to_mcp_schema(CheckTerminationRequest)
        assert schema["type"] == "object"
        assert "simulation_id" in schema["properties"]
        assert schema["properties"]["simulation_id"]["type"] == "string"
        assert "simulation_id" in schema["required"]

    def test_nested_model(self):
        from geosim_shared.models import ValidateMovesRequest

        schema = _pydantic_to_mcp_schema(ValidateMovesRequest)
        decisions = schema["properties"]["decisions"]
        assert decisions["type"] == "array"
        assert decisions["items"]["type"] == "object"
        assert "required" in decisions["items"]
        assert "agent_id" in decisions["items"]["required"]


class TestSchemaJsonSerializable:
    def test_schemas_are_json_serializable(self):
        schemas = get_tool_schemas()
        json_str = json.dumps(schemas)
        roundtrip = json.loads(json_str)
        assert roundtrip == schemas

    def test_no_pydantic_artifacts(self):
        """Ensure no $defs, $ref, allOf, anyOf leak into output."""
        schemas = get_tool_schemas()
        json_str = json.dumps(schemas)
        assert "$defs" not in json_str
        assert "$ref" not in json_str
        assert "allOf" not in json_str


class TestExportedSchemaFile:
    def test_exported_file_matches_generated(self):
        exported_path = (
            Path(__file__).resolve().parents[2]
            / "packages"
            / "cdk"
            / "tool-schemas.json"
        )
        if not exported_path.exists():
            return
        with open(exported_path) as f:
            exported = json.load(f)
        generated = get_tool_schemas()
        assert exported == generated
