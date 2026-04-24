# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""CLI subcommands for visualization."""

import sys
from pathlib import Path

import click

from geosim_cli.viz.animator import Animator
from geosim_cli.viz.renderer import Renderer
from geosim_cli.viz.styles import STYLE_REGISTRY


@click.group()
def viz():
    """Visualization commands for simulation turn states."""


@viz.command()
@click.argument("input_file", type=click.Path(exists=True, path_type=Path))
@click.option(
    "-o",
    "--output",
    required=True,
    type=click.Path(path_type=Path),
    help="Output image file",
)
@click.option(
    "-s",
    "--style",
    default="sugarscape",
    type=click.Choice(list(STYLE_REGISTRY.keys()), case_sensitive=False),
    help="Visualization style",
)
@click.option("-w", "--width", default=800, type=int, help="Image width in pixels")
@click.option("--img-height", default=800, type=int, help="Image height in pixels")
@click.option("--dpi", default=100, type=int, help="DPI for output image")
def render(input_file, output, style, width, img_height, dpi):
    """Render a single turn state to an image."""
    try:
        viz_style = STYLE_REGISTRY[style]()

        renderer = Renderer(style=viz_style)
        renderer.render_turn(input_file, output, width, img_height, dpi)

        click.echo(f"Rendered: {output}")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


@viz.command("render-batch")
@click.argument("input_dir", type=click.Path(exists=True, path_type=Path))
@click.option(
    "-o",
    "--output-dir",
    required=True,
    type=click.Path(path_type=Path),
    help="Output directory for frames",
)
@click.option(
    "-s",
    "--style",
    default="sugarscape",
    type=click.Choice(list(STYLE_REGISTRY.keys()), case_sensitive=False),
    help="Visualization style",
)
@click.option("-w", "--width", default=800, type=int, help="Image width in pixels")
@click.option("--img-height", default=800, type=int, help="Image height in pixels")
@click.option("--dpi", default=100, type=int, help="DPI for output images")
@click.option(
    "-p", "--parallel", default=1, type=int, help="Number of parallel workers"
)
@click.option(
    "--pattern", default="turn_*.json", type=str, help="File pattern to match"
)
def render_batch(
    input_dir, output_dir, style, width, img_height, dpi, parallel, pattern
):
    """Render multiple turn states to images."""
    try:
        viz_style = STYLE_REGISTRY[style]()

        renderer = Renderer(style=viz_style)
        output_files = renderer.render_batch(
            input_dir,
            output_dir,
            width=width,
            height=img_height,
            dpi=dpi,
            parallel=parallel,
            pattern=pattern,
        )

        click.echo(f"Rendered {len(output_files)} frames to: {output_dir}")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


@viz.command()
@click.argument("frames_dir", type=click.Path(exists=True, path_type=Path))
@click.option(
    "-o",
    "--output",
    required=True,
    type=click.Path(path_type=Path),
    help="Output video/GIF file",
)
@click.option("-f", "--fps", default=5, type=int, help="Frames per second")
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["mp4", "gif"], case_sensitive=False),
    help="Output format (auto-detected from extension if not specified)",
)
@click.option(
    "--codec",
    default="libx264",
    type=click.Choice(["libx264", "libx265"], case_sensitive=False),
    help="Video codec (for mp4)",
)
@click.option(
    "--quality",
    default="high",
    type=click.Choice(["low", "medium", "high"], case_sensitive=False),
    help="Video quality",
)
@click.option("--pattern", default="*.png", type=str, help="Frame file pattern")
def animate(frames_dir, output, fps, fmt, codec, quality, pattern):
    """Create video or GIF from rendered frames."""
    try:
        animator = Animator()

        if fmt:
            if fmt == "mp4":
                animator.create_video(
                    frames_dir,
                    output,
                    fps=fps,
                    codec=codec,
                    quality=quality,
                    pattern=pattern,
                )
            elif fmt == "gif":
                animator.create_gif(
                    frames_dir,
                    output,
                    fps=fps,
                    pattern=pattern,
                )
        else:
            animator.create_animation(
                frames_dir,
                output,
                fps=fps,
                codec=codec,
                quality=quality,
                pattern=pattern,
            )

        click.echo(f"Animation created: {output}")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)
