# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""World management operations."""

import random
import time
import uuid
from datetime import datetime
from typing import Any

from loguru import logger

from geosim_shared.dynamo import decimal_to_python, python_to_decimal
from geosim_shared.exceptions import NotFoundError
from geosim_shared.models import (
    AdvanceTimestepRequest,
    GetHistoryRequest,
    GetWorldStateRequest,
    InitializeWorldRequest,
    RecordTimestepRequest,
    TerrainConfig,
)
from geosim_shared.scenarios.registry import get_scenario

from world_server.services.base import BaseService


class WorldService(BaseService):
    """Handles world creation, state queries, and timestep management."""

    def initialize_world(self, request: InitializeWorldRequest) -> dict[str, Any]:
        scenario_name = request.scenario_name
        config_overrides = request.config

        max_resources = None

        if scenario_name:
            logger.info(f"Loading scenario: {scenario_name}")

            scenario_config, mechanics = get_scenario(scenario_name)
            width = config_overrides.get("width", request.width)
            height = config_overrides.get("height", request.height)
            simulation_id = config_overrides.get(
                "simulation_id", request.simulation_id or str(uuid.uuid4())
            )
            world_id = "main"

            world_data = mechanics.generate_world(width, height, config_overrides)
            grid = world_data.grid
            resources = world_data.resources
            max_resources = world_data.max_resources
            terrain_config = (
                request.terrain_config or mechanics.get_terrain_config()
            ).model_dump()
        else:
            simulation_id = request.simulation_id or str(uuid.uuid4())
            world_id = request.world_id
            width = request.width
            height = request.height
            grid = request.grid
            if grid is None:
                grid = [[0 for _ in range(width)] for _ in range(height)]
            resources = request.resources
            if resources is None:
                resources = [[0 for _ in range(width)] for _ in range(height)]
            terrain_config = (request.terrain_config or TerrainConfig()).model_dump()

        ttl = int(time.time()) + (7 * 24 * 60 * 60)

        world_state: dict[str, Any] = {
            "simulation_id": simulation_id,
            "world_id": world_id,
            "width": width,
            "height": height,
            "grid": grid,
            "resources": resources,
            "terrain_config": terrain_config,
            "timestep": 0,
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat(),
            "status": "active",
            "ttl": ttl,
        }
        if scenario_name:
            world_state["scenario_name"] = scenario_name
        if max_resources is not None:
            world_state["max_resources"] = max_resources

        world_state_ddb = python_to_decimal(world_state)
        self.world_state_table.put_item(Item=world_state_ddb)

        logger.info(
            f"Initialized world: simulation={simulation_id}, "
            f"world={world_id}, size={width}x{height}"
        )

        return {
            "simulation_id": simulation_id,
            "world_id": world_id,
            "width": width,
            "height": height,
            "timestep": 0,
        }

    def get_world_state(self, request: GetWorldStateRequest) -> dict[str, Any]:
        response = self.world_state_table.get_item(
            Key={
                "simulation_id": request.simulation_id,
                "world_id": request.world_id,
            }
        )

        if "Item" not in response:
            raise NotFoundError("World not found")

        world_state = decimal_to_python(response["Item"])

        if not request.include_resources:
            world_state.pop("resources", None)

        return world_state

    def advance_timestep(self, request: AdvanceTimestepRequest) -> dict[str, Any]:
        response = self.world_state_table.get_item(
            Key={
                "simulation_id": request.simulation_id,
                "world_id": "main",
            }
        )

        if "Item" not in response:
            raise NotFoundError("World not found")

        world = decimal_to_python(response["Item"])
        current_timestep = world["timestep"]
        new_timestep = current_timestep + 1

        resources = world.get("resources", [])
        max_resources = world.get("max_resources", resources)

        if resources and max_resources:
            for r in range(len(resources)):
                for c in range(len(resources[r])):
                    current = resources[r][c]
                    max_val = (
                        max_resources[r][c]
                        if isinstance(max_resources[r], list)
                        else max_resources
                    )
                    if isinstance(max_val, (int, float)) and current < max_val:
                        if random.random() < request.resource_regrowth_probability:
                            resources[r][c] = min(
                                current + request.resource_regrowth_rate, max_val
                            )

        self.world_state_table.update_item(
            Key={
                "simulation_id": request.simulation_id,
                "world_id": "main",
            },
            UpdateExpression="SET #ts = :ts, #res = :res, #updated = :updated",
            ExpressionAttributeNames={
                "#ts": "timestep",
                "#res": "resources",
                "#updated": "updated_at",
            },
            ExpressionAttributeValues={
                ":ts": new_timestep,
                ":res": python_to_decimal(resources),
                ":updated": datetime.utcnow().isoformat(),
            },
        )

        logger.info(
            f"Advanced timestep: simulation={request.simulation_id}, "
            f"timestep={new_timestep}"
        )

        return {
            "timestep": new_timestep,
            "previous_timestep": current_timestep,
        }

    def record_timestep(self, request: RecordTimestepRequest) -> dict[str, Any]:
        ttl = int(time.time()) + (30 * 24 * 60 * 60)

        snapshot = request.snapshot
        if hasattr(snapshot, "model_dump"):
            snapshot = snapshot.model_dump()

        history_item = {
            "simulation_id": request.simulation_id,
            "timestep": request.timestep,
            "snapshot": snapshot,
            "recorded_at": datetime.utcnow().isoformat(),
            "ttl": ttl,
        }

        self.simulation_history_table.put_item(Item=python_to_decimal(history_item))

        logger.info(
            f"Recorded timestep: simulation={request.simulation_id}, "
            f"timestep={request.timestep}"
        )

        return {"recorded": True, "timestep": request.timestep}

    def get_history(self, request: GetHistoryRequest) -> dict[str, Any]:
        from boto3.dynamodb.conditions import Key

        if request.end_timestep is not None:
            response = self.simulation_history_table.query(
                KeyConditionExpression=Key("simulation_id").eq(request.simulation_id)
                & Key("timestep").between(request.start_timestep, request.end_timestep)
            )
        else:
            response = self.simulation_history_table.query(
                KeyConditionExpression=Key("simulation_id").eq(request.simulation_id)
                & Key("timestep").gte(request.start_timestep)
            )

        history = [decimal_to_python(item) for item in response.get("Items", [])]
        return {"history": history}
