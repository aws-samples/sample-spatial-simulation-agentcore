# Copyright (c) 2026 Amazon.com
# This file is licensed under the MIT License.
# See the LICENSE file in the project root for full license information.

"""Export MCP tool schemas to JSON for CDK consumption.

Usage:
    uv run python -m geosim_shared.export_schemas [output_path]

Default output: packages/cdk/tool-schemas.json
"""

import json
import sys
from pathlib import Path

from geosim_shared.tool_schemas import get_tool_schemas

DEFAULT_OUTPUT = Path(__file__).resolve().parents[4] / "cdk" / "tool-schemas.json"


def main() -> None:
    output_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    schemas = get_tool_schemas()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(schemas, indent=2) + "\n")
    print(f"Exported {len(schemas)} tool schemas to {output_path}")


if __name__ == "__main__":
    main()
