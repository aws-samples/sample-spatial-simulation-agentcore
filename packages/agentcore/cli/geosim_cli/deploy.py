# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Deploy and destroy the Geosim CDK stack."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import click

STACK_NAME = "GeosimStack"

# Navigate from cli/geosim_cli/deploy.py -> cloud/cdk/
_PACKAGE_DIR = Path(__file__).resolve().parent
_CLOUD_DIR = _PACKAGE_DIR.parents[2]
CDK_DIR = _CLOUD_DIR / "cdk"
REPO_ROOT = _CLOUD_DIR.parent


def _run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[bytes]:
    """Run a subprocess, streaming output, and exit on failure."""
    try:
        return subprocess.run(cmd, check=True, **kwargs)
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from exc


def _check_prerequisites() -> None:
    for tool, install_hint in [
        (
            "aws",
            "Install the AWS CLI: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html",
        ),
        ("npm", "Install Node.js: https://nodejs.org/"),
    ]:
        if shutil.which(tool) is None:
            click.echo(
                click.style(f"ERROR: '{tool}' not found. {install_hint}", fg="red")
            )
            sys.exit(1)
    click.echo(click.style("Prerequisites met", fg="green"))


def _get_account_id() -> str:
    result = subprocess.run(
        ["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not result.stdout.strip():
        click.echo(
            click.style(
                "ERROR: Could not get AWS account ID. Check AWS credentials.", fg="red"
            )
        )
        sys.exit(1)
    account_id = result.stdout.strip()
    click.echo(f"AWS Account ID: {account_id}")
    click.echo(click.style("AWS credentials validated", fg="green"))
    return account_id


def _install_cdk_deps() -> None:
    if (CDK_DIR / "node_modules").is_dir():
        click.echo("Dependencies already installed, skipping...")
    else:
        _run(["npm", "install"], cwd=CDK_DIR)
    click.echo(click.style("CDK dependencies ready", fg="green"))


def _bootstrap_cdk(account_id: str, region: str) -> None:
    check = subprocess.run(
        [
            "aws",
            "cloudformation",
            "describe-stacks",
            "--stack-name",
            "CDKToolkit",
            "--region",
            region,
        ],
        capture_output=True,
    )
    if check.returncode == 0:
        click.echo("CDK already bootstrapped, skipping...")
    else:
        click.echo("Bootstrapping CDK for the first time...")
        _run(["npx", "cdk", "bootstrap", f"aws://{account_id}/{region}"], cwd=CDK_DIR)
    click.echo(click.style("CDK environment ready", fg="green"))


def _cdk_deploy(outputs_file: Path) -> None:
    _run(
        [
            "npx",
            "cdk",
            "deploy",
            "--require-approval",
            "never",
            "--outputs-file",
            str(outputs_file),
        ],
        cwd=CDK_DIR,
    )
    click.echo(click.style("CDK stack deployed successfully", fg="green"))


def _upload_scenarios(outputs_file: Path, region: str) -> str:
    import boto3

    with open(outputs_file) as f:
        cdk_outputs = json.load(f)

    bucket = cdk_outputs.get(STACK_NAME, {}).get("ScenariosBucketName", "")
    if not bucket:
        click.echo(
            click.style(
                "ERROR: Could not find ScenariosBucketName in CDK outputs", fg="red"
            )
        )
        sys.exit(1)

    click.echo(f"Scenarios bucket: {bucket}")

    scenario_file = REPO_ROOT / "packages" / "scenarios" / "sugarscape.json"
    s3 = boto3.client("s3", region_name=region)
    s3.upload_file(str(scenario_file), bucket, "scenarios/sugarscape.json")

    click.echo(click.style("Scenarios uploaded successfully", fg="green"))
    return bucket


def _print_deployment_summary(outputs_file: Path) -> None:
    with open(outputs_file) as f:
        cdk_outputs = json.load(f).get(STACK_NAME, {})

    click.echo("")
    click.echo(click.style("=" * 50, fg="green"))
    click.echo(click.style("  Deployment Complete!", fg="green"))
    click.echo(click.style("=" * 50, fg="green"))
    click.echo("")
    click.echo(f"CDK Outputs saved to: {outputs_file}")
    click.echo("")
    click.echo("Key Resources:")
    for label, key in [
        ("Scenarios Bucket", "ScenariosBucketName"),
        ("Results Bucket", "ResultsBucketName"),
        ("Lambda ARN", "WorldServiceLambdaArn"),
        ("Gateway ARN", "GatewayArn"),
    ]:
        val = cdk_outputs.get(key, "")
        if val:
            click.echo(f"  {label:20s} {val}")

    click.echo("")
    click.echo(click.style("Next Steps:", fg="yellow"))
    click.echo("  1. Run test simulation: uv run geosim test")
    click.echo("  2. Analyze results:     uv run geosim analyze")
    click.echo("")
    click.echo("For cleanup, run: uv run geosim destroy")
    click.echo("")


def run_deploy(
    region: str = "us-east-1",
    cdk_outputs_path: str = "",
    skip_bootstrap: bool = False,
) -> None:
    """Deploy the full Geosim CDK stack."""
    outputs_file = (
        Path(cdk_outputs_path) if cdk_outputs_path else REPO_ROOT / "cdk-outputs.json"
    )

    click.echo(click.style("=" * 50, fg="green"))
    click.echo(click.style("  Geospatial ABM Simulation - Deployment", fg="green"))
    click.echo(click.style("=" * 50, fg="green"))
    click.echo("")
    click.echo(f"AWS Region:    {region}")
    click.echo(f"Stack Name:    {STACK_NAME}")
    click.echo(f"Repo Root:     {REPO_ROOT}")
    click.echo("")

    click.echo(click.style("[1/6] Checking prerequisites...", fg="yellow"))
    _check_prerequisites()
    click.echo("")

    click.echo(click.style("[2/6] Getting AWS account information...", fg="yellow"))
    account_id = _get_account_id()
    click.echo("")

    click.echo(click.style("[3/6] Installing CDK dependencies...", fg="yellow"))
    _install_cdk_deps()
    click.echo("")

    if skip_bootstrap:
        click.echo(
            click.style("[4/6] Skipping CDK bootstrap (--skip-bootstrap)", fg="yellow")
        )
    else:
        click.echo(click.style("[4/6] Bootstrapping CDK environment...", fg="yellow"))
        _bootstrap_cdk(account_id, region)
    click.echo("")

    click.echo(click.style("[5/6] Deploying CDK stack...", fg="yellow"))
    _cdk_deploy(outputs_file)
    click.echo("")

    click.echo(
        click.style("[6/6] Uploading scenario configurations to S3...", fg="yellow")
    )
    _upload_scenarios(outputs_file, region)
    click.echo("")

    _print_deployment_summary(outputs_file)


def run_destroy(region: str = "us-east-1") -> None:
    """Tear down the Geosim CDK stack."""
    click.echo(click.style("=" * 50, fg="yellow"))
    click.echo(click.style("  Geospatial ABM Simulation - Destroy", fg="yellow"))
    click.echo(click.style("=" * 50, fg="yellow"))
    click.echo("")

    _check_prerequisites()
    click.echo("")

    click.echo(click.style("Destroying CDK stack...", fg="yellow"))
    _run(
        ["npx", "cdk", "destroy", "--force"],
        cwd=CDK_DIR,
    )
    click.echo("")
    click.echo(click.style("Stack destroyed successfully.", fg="green"))
