# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Custom exception hierarchy for the world server."""


class WorldServerError(Exception):
    """Base exception for world server errors."""

    def __init__(self, message: str, status_code: int = 500):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class NotFoundError(WorldServerError):
    """Resource not found (404)."""

    def __init__(self, message: str = "Resource not found"):
        super().__init__(message, status_code=404)


class ValidationError(WorldServerError):
    """Validation error (400)."""

    def __init__(self, message: str = "Validation error"):
        super().__init__(message, status_code=400)
