# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Prompt template service using Jinja2."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape


class PromptService:
    """Loads and renders Jinja2 markdown prompt templates."""

    def __init__(self, prompts_dir: str | Path):
        self._env = Environment(
            loader=FileSystemLoader(str(prompts_dir)),
            autoescape=select_autoescape([]),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def render(self, template_name: str, **kwargs: object) -> str:
        """Render a prompt template with the given variables.

        Args:
            template_name: Filename of the template (e.g., 'orchestrator_system.md')
            **kwargs: Template variables to inject
        """
        template = self._env.get_template(template_name)
        return template.render(**kwargs)
