# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Shared loguru configuration for all geosim services."""

import os
import sys

from loguru import logger


def configure_logging() -> None:
    """Configure loguru for the current environment."""
    logger.remove()
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logger.add(
        sys.stderr,
        level=level,
        format="{time:HH:mm:ss} | {level:<7} | {name}:{function}:{line} | {message}",
    )
