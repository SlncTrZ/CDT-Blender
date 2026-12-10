# blender_mcp_bridge/tools/__init__.py

from mcp import types

from ..runtime_transport import READ_ONLY_OPS, is_mutation_op
from ._tdqs import apply_tdqs_metadata
from .animation import get_animation_tools
from .camera import get_camera_tools
from .collections import get_collection_tools
from .design_rules import get_design_rule_tools
from .document import get_document_tools
from .history import get_history_tools
from .infographic import get_infographic_tools
from .interchange import get_interchange_tools
from .lifecycle import get_lifecycle_tools
from .lighting import get_lighting_tools
from .materials import get_material_tools
from .modeling import get_modeling_tools
from .object_query import get_object_query_tools
from .organization import get_organization_tools
from .printing import get_printing_tools
from .provider import get_provider_tools
from .rendering import get_rendering_tools
from .scene import get_scene_tools
from .sculpting import get_sculpting_tools
from .transform import get_common_transform_tools

# Mutation vs read-only classification — single source of truth.
#
# The rule lives in blender_mcp_bridge/runtime_transport.py (READ_ONLY_OPS +
# is_mutation_op) and is mirrored addon-side in blender_mcp_addon/lifecycle.py
# (READ_ONLY_COMMANDS + is_mutation), because the addon runs inside Blender
# without the bridge package. The mirror is enforced equal by
# tests/test_mutation_classification_parity.py — never edit one side without
# the test failing on the other.
#
# This module only adds the bridge-local tools that never reach the addon
# boundary (answered locally), so op_id is exposed on exactly the tools whose
# addon handlers can mutate Blender state.
_BRIDGE_LOCAL_NON_MUTATION_TOOLS = frozenset(
    {
        # Provider contract — answered locally by the bridge, never reaches Blender.
        "help",
        "system_status",
        "system_capabilities",
        # Design-rule lookups — answered locally by the bridge, never reaches Blender.
        "check_design",
        "get_design_rules",
        "list_design_topics",
    }
)

_NON_MUTATION_TOOLS = _BRIDGE_LOCAL_NON_MUTATION_TOOLS | READ_ONLY_OPS

_OP_ID_SCHEMA = {
    "type": "string",
    "description": (
        "Optional stable operation ID (idempotency key) for this mutation. "
        "Reusing the same op_id with the same payload returns the cached outcome "
        "instead of re-running the side effect; reusing it with a different payload "
        "is rejected as a conflict. Omit to auto-generate one."
    ),
    "maxLength": 128,
}


def is_mutation_tool(name: str) -> bool:
    """True when a tool's addon handler mutates Blender state (needs an op_id)."""
    if not name:
        return False
    if name in _NON_MUTATION_TOOLS:
        return False
    # The get_* prefix rule and the read-only set both live in
    # runtime_transport.is_mutation_op; this delegates to it.
    return is_mutation_op(name)


def _inject_op_id(tools: list[types.Tool]) -> list[types.Tool]:
    """Add the op_id idempotency key to every mutation tool's inputSchema."""
    for tool in tools:
        if not is_mutation_tool(tool.name):
            continue
        properties = tool.inputSchema.setdefault("properties", {})
        properties.setdefault("op_id", _OP_ID_SCHEMA)
    return tools


def get_mcp_tools() -> list[types.Tool]:
    """Returns all Blender tools from all modules"""
    tools = []
    # SlncTrZ provider contract FIRST (help, system_status, system_capabilities)
    tools.extend(get_provider_tools())
    tools.extend(get_lifecycle_tools())
    tools.extend(get_document_tools())
    tools.extend(get_object_query_tools())
    tools.extend(get_organization_tools())
    tools.extend(get_common_transform_tools())
    tools.extend(get_scene_tools())
    tools.extend(get_collection_tools())
    tools.extend(get_modeling_tools())
    tools.extend(get_material_tools())
    tools.extend(get_lighting_tools())
    tools.extend(get_camera_tools())
    tools.extend(get_animation_tools())
    tools.extend(get_rendering_tools())
    tools.extend(get_history_tools())
    tools.extend(get_infographic_tools())
    tools.extend(get_interchange_tools())
    tools.extend(get_printing_tools())
    tools.extend(get_sculpting_tools())
    tools.extend(get_design_rule_tools())
    # TDQS metadata layer (tools/_tdqs.py): appends Side-effects: +
    # Disambiguation: lines, attaches readOnlyHint to read-only tools, and
    # fills undescribed parameters — applied last so it sees the final list
    # (including the injected op_id). See _tdqs.py for the data and rationale.
    return apply_tdqs_metadata(_inject_op_id(tools), is_mutation_tool)
