"""Config env parsing: a bad integer env value fails with a clear message
instead of a bare traceback (2026-12-10, CDT code audit P2).

Runs the import in a subprocess so a deliberately broken Config cannot leak
into other tests via the imported module.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _import_config_with(env_overrides: dict[str, str]) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-c", "from blender_mcp_bridge import config"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_bad_bridge_port_names_the_variable():
    proc = _import_config_with({"MCP_BRIDGE_PORT": "abc"})
    assert proc.returncode != 0
    assert "MCP_BRIDGE_PORT must be an integer, got 'abc'" in proc.stderr


def test_bad_addon_port_names_the_variable():
    proc = _import_config_with({"BLENDER_ADDON_PORT": "12x"})
    assert proc.returncode != 0
    assert "BLENDER_ADDON_PORT must be an integer, got '12x'" in proc.stderr


def test_defaults_still_apply():
    env = {k: v for k, v in os.environ.items() if "PORT" not in k}
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "from blender_mcp_bridge.config import settings; "
            "print(settings.bridge_port, settings.addon_port)",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "8008 8888"
