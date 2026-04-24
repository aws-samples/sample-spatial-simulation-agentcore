# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

from pathlib import Path

import geosim_shared
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = {"env_prefix": ""}

    agentcore_gateway_url: str = (
        "https://gateway.bedrock-agentcore.us-east-1.amazonaws.com/mcp"
    )
    aws_region: str = "us-east-1"
    tool_prefix: str = "world-service-tools___"
    population_model_id: str = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    population_temperature: float = 0.8
    population_max_retries: int = 2
    max_concurrent_llm_calls: int = 5
    log_level: str = "INFO"


PROMPTS_DIR = Path(geosim_shared.__file__).parent / "prompts"

settings = Settings()
