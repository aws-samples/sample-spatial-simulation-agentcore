# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Agent management operations."""

import random
import time
import uuid
from datetime import datetime
from typing import Any

from boto3.dynamodb.conditions import Key
from loguru import logger

from geosim_shared.dynamo import decimal_to_python, python_to_decimal
from geosim_shared.exceptions import NotFoundError, ValidationError
from geosim_shared.scenarios.base import OBSTACLE_TERRAIN
from geosim_shared.models import (
    AddAgentRequest,
    AgentViewRequest,
    AgentViewsRequest,
    GetAgentsRequest,
    MoveAgentRequest,
    RemoveAgentRequest,
    SpawnAgentsRequest,
    UpdateAgentRequest,
)

from world_server.services.base import BaseService


class AgentService(BaseService):
    """Handles agent CRUD, movement, and perception."""

    def add_agent(self, request: AddAgentRequest) -> dict[str, Any]:
        agent_id = request.agent_id or str(uuid.uuid4())
        ttl = int(time.time()) + (7 * 24 * 60 * 60)

        agent_state = {
            "simulation_id": request.simulation_id,
            "agent_id": agent_id,
            "position": request.position,
            "type": request.type,
            "attributes": request.attributes,
            "status": "active",
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat(),
            "ttl": ttl,
        }

        agent_state_ddb = python_to_decimal(agent_state)
        self.agent_state_table.put_item(Item=agent_state_ddb)

        logger.info(
            f"Added agent: simulation={request.simulation_id}, "
            f"agent={agent_id}, type={request.type}"
        )

        return {
            "agent_id": agent_id,
            "position": request.position,
            "type": request.type,
        }

    def update_agent(self, request: UpdateAgentRequest) -> dict[str, Any]:
        if not request.updates:
            raise ValidationError("No updates provided")

        update_expr_parts = ["#updated_at = :updated_at"]
        expr_names = {"#updated_at": "updated_at"}
        expr_values: dict[str, Any] = {":updated_at": datetime.utcnow().isoformat()}

        for key, value in request.updates.items():
            safe_key = key.replace("-", "_")
            update_expr_parts.append(f"#{safe_key} = :{safe_key}")
            expr_names[f"#{safe_key}"] = key
            expr_values[f":{safe_key}"] = python_to_decimal(value)

        update_expr = "SET " + ", ".join(update_expr_parts)

        self.agent_state_table.update_item(
            Key={
                "simulation_id": request.simulation_id,
                "agent_id": request.agent_id,
            },
            UpdateExpression=update_expr,
            ExpressionAttributeNames=expr_names,
            ExpressionAttributeValues=expr_values,
        )

        logger.info(
            f"Updated agent: simulation={request.simulation_id}, "
            f"agent={request.agent_id}"
        )

        return {"agent_id": request.agent_id, "updated": True}

    def move_agent(self, request: MoveAgentRequest) -> dict[str, Any]:
        if request.validate_move:
            agent_response = self.agent_state_table.get_item(
                Key={
                    "simulation_id": request.simulation_id,
                    "agent_id": request.agent_id,
                }
            )

            if "Item" not in agent_response:
                raise NotFoundError(f"Agent {request.agent_id} not found")

            agent = decimal_to_python(agent_response["Item"])
            current_pos = agent["position"]

            row_diff = abs(request.target_position[0] - current_pos[0])
            col_diff = abs(request.target_position[1] - current_pos[1])
            max_distance = max(row_diff, col_diff)

            vision = agent.get("attributes", {}).get("vision", 1)
            if max_distance > vision:
                raise ValidationError(
                    f"Invalid move: target too far (distance={max_distance}, vision={vision})"
                )

            world_response = self.world_state_table.get_item(
                Key={
                    "simulation_id": request.simulation_id,
                    "world_id": "main",
                }
            )

            if "Item" in world_response:
                world = decimal_to_python(world_response["Item"])
                if (
                    request.target_position[0] < 0
                    or request.target_position[0] >= world["height"]
                ):
                    raise ValidationError("Invalid move: out of bounds")
                if (
                    request.target_position[1] < 0
                    or request.target_position[1] >= world["width"]
                ):
                    raise ValidationError("Invalid move: out of bounds")

                terrain_value = world["grid"][request.target_position[0]][
                    request.target_position[1]
                ]
                if terrain_value == OBSTACLE_TERRAIN:
                    raise ValidationError("Invalid move: terrain not walkable")

        self.agent_state_table.update_item(
            Key={
                "simulation_id": request.simulation_id,
                "agent_id": request.agent_id,
            },
            UpdateExpression="SET #pos = :pos, #updated = :updated",
            ExpressionAttributeNames={
                "#pos": "position",
                "#updated": "updated_at",
            },
            ExpressionAttributeValues={
                ":pos": request.target_position,
                ":updated": datetime.utcnow().isoformat(),
            },
        )

        logger.info(
            f"Moved agent: simulation={request.simulation_id}, "
            f"agent={request.agent_id}, to={request.target_position}"
        )

        return {
            "agent_id": request.agent_id,
            "position": request.target_position,
            "moved": True,
        }

    def remove_agent(self, request: RemoveAgentRequest) -> dict[str, Any]:
        self.agent_state_table.update_item(
            Key={
                "simulation_id": request.simulation_id,
                "agent_id": request.agent_id,
            },
            UpdateExpression="SET #status = :status, #reason = :reason, #updated = :updated",
            ExpressionAttributeNames={
                "#status": "status",
                "#reason": "removal_reason",
                "#updated": "updated_at",
            },
            ExpressionAttributeValues={
                ":status": "inactive",
                ":reason": request.reason,
                ":updated": datetime.utcnow().isoformat(),
            },
        )

        logger.info(
            f"Removed agent: simulation={request.simulation_id}, "
            f"agent={request.agent_id}, reason={request.reason}"
        )

        return {"agent_id": request.agent_id, "removed": True}

    def get_agents(self, request: GetAgentsRequest) -> dict[str, Any]:
        response = self.agent_state_table.query(
            KeyConditionExpression=Key("simulation_id").eq(request.simulation_id)
        )

        agents = []
        for item in response.get("Items", []):
            agent = decimal_to_python(item)
            if request.active_only and agent.get("status") != "active":
                continue
            agents.append(agent)

        return {"agents": agents}

    def get_agent_view(self, request: AgentViewRequest) -> dict[str, Any]:
        agent_response = self.agent_state_table.get_item(
            Key={
                "simulation_id": request.simulation_id,
                "agent_id": request.agent_id,
            }
        )

        if "Item" not in agent_response:
            raise NotFoundError(f"Agent {request.agent_id} not found")

        agent = decimal_to_python(agent_response["Item"])
        agent_row, agent_col = agent["position"]

        world_response = self.world_state_table.get_item(
            Key={
                "simulation_id": request.simulation_id,
                "world_id": "main",
            }
        )

        if "Item" not in world_response:
            raise NotFoundError("World not found")

        world = decimal_to_python(world_response["Item"])
        grid = world["grid"]
        resources = world.get("resources", [])
        height = world["height"]
        width = world["width"]

        min_row = max(0, agent_row - request.view_radius)
        max_row = min(height, agent_row + request.view_radius + 1)
        min_col = max(0, agent_col - request.view_radius)
        max_col = min(width, agent_col + request.view_radius + 1)

        visible_grid = []
        for r in range(min_row, max_row):
            row_data = []
            for c in range(min_col, max_col):
                row_data.append(grid[r][c])
            visible_grid.append(row_data)

        visible_resources = []
        for r in range(min_row, max_row):
            row_data = []
            for c in range(min_col, max_col):
                if resources and r < len(resources) and c < len(resources[r]):
                    row_data.append(resources[r][c])
                else:
                    row_data.append(0)
            visible_resources.append(row_data)

        agents_in_view: list[dict[str, Any]] = []
        all_agents_response = self.agent_state_table.query(
            KeyConditionExpression=Key("simulation_id").eq(request.simulation_id)
        )

        for other_agent in all_agents_response.get("Items", []):
            other_agent = decimal_to_python(other_agent)
            if other_agent["agent_id"] == request.agent_id:
                continue
            if other_agent.get("status") != "active":
                continue

            other_row, other_col = other_agent["position"]
            if min_row <= other_row < max_row and min_col <= other_col < max_col:
                agents_in_view.append(
                    {
                        "agent_id": other_agent["agent_id"],
                        "position": other_agent["position"],
                        "relative_position": [
                            other_row - min_row,
                            other_col - min_col,
                        ],
                        "type": other_agent.get("type", "unknown"),
                    }
                )

        return {
            "agent_id": request.agent_id,
            "position": [agent_row, agent_col],
            "view_radius": request.view_radius,
            "view_bounds": {
                "min_row": min_row,
                "max_row": max_row,
                "min_col": min_col,
                "max_col": max_col,
            },
            "visible_grid": visible_grid,
            "visible_resources": visible_resources,
            "agents_in_view": agents_in_view,
            "center_position": [agent_row - min_row, agent_col - min_col],
        }

    def spawn_agents_batch(self, request: SpawnAgentsRequest) -> dict[str, Any]:
        world_response = self.world_state_table.get_item(
            Key={"simulation_id": request.simulation_id, "world_id": "main"}
        )

        if "Item" not in world_response:
            raise NotFoundError("World not found")

        world = decimal_to_python(world_response["Item"])
        width = world["width"]
        height = world["height"]

        agent_ids = []

        for i in range(request.count):
            agent_id = f"{request.agent_type}_{i:03d}"
            position = [random.randint(0, height - 1), random.randint(0, width - 1)]

            agent_attrs: dict[str, Any] = {}
            for attr_name, attr_range in request.attributes.items():
                agent_attrs[attr_name] = random.randint(
                    attr_range.min_val, attr_range.max_val
                )

            add_request = AddAgentRequest(
                simulation_id=request.simulation_id,
                agent_id=agent_id,
                position=position,
                type=request.agent_type,
                attributes=agent_attrs,
            )
            self.add_agent(add_request)
            agent_ids.append(agent_id)

        return {"agent_ids": agent_ids}

    def get_agent_views_batch(self, request: AgentViewsRequest) -> dict[str, Any]:
        views = {}

        for agent_id in request.agent_ids:
            try:
                view_request = AgentViewRequest(
                    simulation_id=request.simulation_id,
                    agent_id=agent_id,
                )
                view_data = self.get_agent_view(view_request)
                views[agent_id] = view_data
            except NotFoundError:
                logger.warning(f"Agent {agent_id} not found, skipping view")

        return {"views": views}
