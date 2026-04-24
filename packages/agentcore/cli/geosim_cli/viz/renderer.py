# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Renderer for turning simulation states into images."""

import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from loguru import logger
from tqdm import tqdm

from geosim_cli.viz.styles.base import BaseStyle
from geosim_cli.viz.styles.sugarscape import SugarscapeStyle


class Renderer:
    """Renderer for simulation turn states."""

    def __init__(self, style: BaseStyle | None = None):
        self.style = style or SugarscapeStyle()

    def render_turn(
        self,
        turn_file: str | Path,
        output_file: str | Path,
        width: int = 800,
        height: int = 800,
        dpi: int = 100,
    ) -> None:
        with open(turn_file) as f:
            turn_state = json.load(f)

        fig, ax = self.style.setup_figure(width, height, dpi)
        self.style.render(turn_state, ax)

        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self.style.save_figure(fig, str(output_path), dpi)

        logger.info(f"Rendered turn {turn_state['turn']} to {output_file}")

    def render_turn_from_dict(
        self,
        turn_state: dict[str, Any],
        output_file: str | Path,
        width: int = 800,
        height: int = 800,
        dpi: int = 100,
    ) -> None:
        fig, ax = self.style.setup_figure(width, height, dpi)
        self.style.render(turn_state, ax)

        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self.style.save_figure(fig, str(output_path), dpi)

        logger.info(f"Rendered turn {turn_state['turn']} to {output_file}")

    def render_batch(
        self,
        input_dir: str | Path,
        output_dir: str | Path,
        width: int = 800,
        height: int = 800,
        dpi: int = 100,
        parallel: int = 1,
        pattern: str = "turn_*.json",
    ) -> list[Path]:
        input_path = Path(input_dir)
        output_path = Path(output_dir)

        if not input_path.exists():
            raise FileNotFoundError(f"Input directory not found: {input_dir}")

        turn_files = sorted(input_path.glob(pattern))

        if not turn_files:
            logger.warning(f"No files matching '{pattern}' found in {input_dir}")
            return []

        output_path.mkdir(parents=True, exist_ok=True)

        logger.info(f"Rendering {len(turn_files)} turn states...")

        if parallel <= 1:
            output_files = []
            for turn_file in tqdm(turn_files, desc="Rendering"):
                output_file = output_path / f"{turn_file.stem}.png"
                try:
                    self.render_turn(turn_file, output_file, width, height, dpi)
                    output_files.append(output_file)
                except Exception as e:
                    logger.error(f"Failed to render {turn_file}: {e}")

            return output_files
        else:
            return self._render_batch_parallel(
                turn_files, output_path, width, height, dpi, parallel
            )

    def _render_batch_parallel(
        self,
        turn_files: list[Path],
        output_dir: Path,
        width: int,
        height: int,
        dpi: int,
        num_workers: int,
    ) -> list[Path]:
        output_files = []

        with ProcessPoolExecutor(max_workers=num_workers) as executor:
            futures = {}
            for turn_file in turn_files:
                output_file = output_dir / f"{turn_file.stem}.png"
                future = executor.submit(
                    _render_turn_worker,
                    str(turn_file),
                    str(output_file),
                    self.style.__class__.__name__,
                    self.style.config.model_dump(),
                    width,
                    height,
                    dpi,
                )
                futures[future] = (turn_file, output_file)

            for future in tqdm(
                as_completed(futures), total=len(futures), desc="Rendering (parallel)"
            ):
                turn_file, output_file = futures[future]
                try:
                    future.result()
                    output_files.append(output_file)
                except Exception as e:
                    logger.error(f"Failed to render {turn_file}: {e}")

        return output_files


def _render_turn_worker(
    turn_file: str,
    output_file: str,
    style_class_name: str,
    style_config: dict,
    width: int,
    height: int,
    dpi: int,
) -> None:
    """Worker function for parallel rendering (must be at module level for pickling)."""
    from geosim_cli.viz.styles.sugarscape import SugarscapeStyle, SugarscapeStyleConfig

    if style_class_name == "SugarscapeStyle":
        style = SugarscapeStyle(config=SugarscapeStyleConfig(**style_config))
    else:
        style = SugarscapeStyle()

    renderer = Renderer(style)
    renderer.render_turn(turn_file, output_file, width, height, dpi)
