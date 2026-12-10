"""Mutation/read-only classification parity across the three definitions.

The rule used to live in three places kept in sync only by a "keep in sync"
comment (tools/__init__.py, runtime_transport.py, blender_mcp_addon/
lifecycle.py). Since 2026-12-10 the bridge side has ONE source of truth
(runtime_transport.READ_ONLY_OPS + is_mutation_op); tools/__init__.py derives
from it, and the addon keeps a mirror because it runs inside Blender without
the bridge package. These tests fail on any drift between the three.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from blender_mcp_bridge.runtime_transport import (
    ALLOWED_OPS,
    READ_ONLY_OPS,
    is_mutation_op,
)
from blender_mcp_bridge.tools import get_mcp_tools, is_mutation_tool

ROOT = Path(__file__).resolve().parents[1]
LIFECYCLE_PATH = ROOT / "blender_mcp_addon" / "lifecycle.py"

# Bridge-local tools answered locally; they never reach the addon boundary,
# so the transport/addon rule legitimately does not know them.
BRIDGE_LOCAL_NON_MUTATION_TOOLS = frozenset(
    {
        "help",
        "system_status",
        "system_capabilities",
        "check_design",
        "get_design_rules",
        "list_design_topics",
    }
)


def _load_addon_lifecycle():
    """Load blender_mcp_addon/lifecycle.py by path (no bpy needed)."""
    spec = importlib.util.spec_from_file_location("blender_mcp_addon.lifecycle", LIFECYCLE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["blender_mcp_addon.lifecycle"] = module
    spec.loader.exec_module(module)
    return module


def test_addon_read_only_set_equals_transport():
    lifecycle = _load_addon_lifecycle()
    assert lifecycle.READ_ONLY_COMMANDS == READ_ONLY_OPS, (
        "addon READ_ONLY_COMMANDS drifted from runtime_transport.READ_ONLY_OPS: "
        f"addon-only={sorted(lifecycle.READ_ONLY_COMMANDS - READ_ONLY_OPS)}, "
        f"transport-only={sorted(READ_ONLY_OPS - lifecycle.READ_ONLY_COMMANDS)}"
    )


def test_mutation_predicates_agree_on_every_allowlisted_op():
    lifecycle = _load_addon_lifecycle()
    manager = lifecycle.MutationLifecycleManager()
    for op in sorted(ALLOWED_OPS):
        assert is_mutation_op(op) == manager.is_mutation(op), op


def test_bridge_tool_classification_matches_transport():
    tools = get_mcp_tools()
    assert tools, "no tools discovered"
    for tool in tools:
        if tool.name in BRIDGE_LOCAL_NON_MUTATION_TOOLS:
            assert not is_mutation_tool(tool.name), tool.name
            assert tool.name not in ALLOWED_OPS, tool.name
        else:
            assert tool.name in ALLOWED_OPS, (
                f"{tool.name} is wired but not allowlisted in ALLOWED_OPS"
            )
            assert is_mutation_tool(tool.name) == is_mutation_op(tool.name), tool.name


def test_every_bridge_local_tool_is_accounted_for():
    advertised = {t.name for t in get_mcp_tools()}
    assert BRIDGE_LOCAL_NON_MUTATION_TOOLS <= advertised
