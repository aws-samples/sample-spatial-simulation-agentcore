# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Animator for creating videos and GIFs from rendered frames."""

from pathlib import Path
from typing import Literal

import imageio.v3 as iio
from loguru import logger
from tqdm import tqdm


class Animator:
    """Animator for creating videos/GIFs from image sequences."""

    def create_video(
        self,
        frames_dir: str | Path,
        output_file: str | Path,
        fps: int = 5,
        codec: str = "libx264",
        quality: Literal["low", "medium", "high"] = "high",
        pattern: str = "*.png",
    ) -> None:
        frames_path = Path(frames_dir)
        output_path = Path(output_file)

        if not frames_path.exists():
            raise FileNotFoundError(f"Frames directory not found: {frames_dir}")

        frame_files = sorted(frames_path.glob(pattern))

        if not frame_files:
            raise ValueError(f"No frames matching '{pattern}' found in {frames_dir}")

        logger.info(f"Creating video from {len(frame_files)} frames at {fps} FPS...")

        output_path.parent.mkdir(parents=True, exist_ok=True)

        if codec == "libx264":
            crf = {"low": 28, "medium": 23, "high": 18}[quality]
            preset = "medium"
        elif codec == "libx265":
            crf = {"low": 32, "medium": 28, "high": 24}[quality]
            preset = "medium"
        else:
            crf = 23
            preset = "medium"

        writer = iio.imwrite(
            str(output_path),
            extension=".mp4",
            fps=fps,
            codec=codec,
            output_params=["-crf", str(crf), "-preset", preset],
        )

        with writer:
            for frame_file in tqdm(frame_files, desc="Encoding video"):
                frame = iio.imread(frame_file)
                writer.append_data(frame)

        logger.info(f"Video created: {output_path}")

    def create_gif(
        self,
        frames_dir: str | Path,
        output_file: str | Path,
        fps: int = 5,
        optimize: bool = True,
        pattern: str = "*.png",
    ) -> None:
        frames_path = Path(frames_dir)
        output_path = Path(output_file)

        if not frames_path.exists():
            raise FileNotFoundError(f"Frames directory not found: {frames_dir}")

        frame_files = sorted(frames_path.glob(pattern))

        if not frame_files:
            raise ValueError(f"No frames matching '{pattern}' found in {frames_dir}")

        logger.info(f"Creating GIF from {len(frame_files)} frames at {fps} FPS...")

        output_path.parent.mkdir(parents=True, exist_ok=True)

        frames = []
        for frame_file in tqdm(frame_files, desc="Loading frames"):
            frame = iio.imread(frame_file)
            frames.append(frame)

        duration_ms = int(1000 / fps)

        iio.imwrite(
            str(output_path),
            frames,
            extension=".gif",
            duration=duration_ms,
            loop=0,
        )

        logger.info(f"GIF created: {output_path}")

    def create_animation(
        self,
        frames_dir: str | Path,
        output_file: str | Path,
        fps: int = 5,
        format: Literal["mp4", "gif"] | None = None,
        **kwargs,
    ) -> None:
        output_path = Path(output_file)

        if format is None:
            suffix = output_path.suffix.lower()
            if suffix in [".mp4", ".avi", ".mov", ".mkv"]:
                format = "mp4"
            elif suffix in [".gif"]:
                format = "gif"
            else:
                raise ValueError(
                    f"Cannot determine format from extension '{suffix}'. "
                    "Specify format explicitly."
                )

        if format == "mp4":
            self.create_video(frames_dir, output_file, fps=fps, **kwargs)
        elif format == "gif":
            self.create_gif(frames_dir, output_file, fps=fps, **kwargs)
        else:
            raise ValueError(f"Unsupported format: {format}")
