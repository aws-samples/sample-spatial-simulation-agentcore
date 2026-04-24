# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Base service with dependency-injectable AWS clients."""

import os
from typing import Any, Protocol, runtime_checkable

import boto3

from pydantic import BaseModel


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if value is None:
        raise EnvironmentError(f"Required environment variable {name} is not set")
    return value


class ServiceConfig(BaseModel):
    """Validated configuration for Lambda service layer."""

    world_state_table: str
    agent_state_table: str
    simulation_history_table: str
    results_bucket: str

    @classmethod
    def from_env(cls) -> "ServiceConfig":
        return cls(
            world_state_table=_require_env("WORLD_STATE_TABLE"),
            agent_state_table=_require_env("AGENT_STATE_TABLE"),
            simulation_history_table=_require_env("SIMULATION_HISTORY_TABLE"),
            results_bucket=os.environ.get("RESULTS_BUCKET", ""),
        )


@runtime_checkable
class DynamoDBResource(Protocol):
    def Table(self, name: str) -> Any:
        ...


@runtime_checkable
class S3Client(Protocol):
    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        ...

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        ...


class BaseService:
    """Base service providing DI-friendly AWS clients."""

    def __init__(
        self,
        dynamodb: DynamoDBResource | None = None,
        s3_client: S3Client | None = None,
        config: ServiceConfig | None = None,
    ):
        self._dynamodb = dynamodb or boto3.resource("dynamodb")
        self._s3 = s3_client or boto3.client("s3")
        self._config = config or ServiceConfig.from_env()

    @property
    def world_state_table(self) -> Any:
        return self._dynamodb.Table(self._config.world_state_table)

    @property
    def agent_state_table(self) -> Any:
        return self._dynamodb.Table(self._config.agent_state_table)

    @property
    def simulation_history_table(self) -> Any:
        return self._dynamodb.Table(self._config.simulation_history_table)

    @property
    def results_bucket(self) -> str:
        return self._config.results_bucket
