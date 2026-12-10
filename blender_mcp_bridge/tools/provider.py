# blender_mcp_bridge/tools/provider.py
#
# Fork of seehiong/blender-mcp-bridge (MIT, see ATTRIBUTION.md).
# SlncTrZ provider-shell adaptation by SlncTrZ / Truong Cong Dinh.
#
# Read-only first-class provider tools (help, system_status,
# system_capabilities). Answered locally from the runtime docs/TOOL_GUIDE.md —
# they never touch the Blender addon, so they work while Blender is offline.

from __future__ import annotations

import os
from typing import Any

from mcp import types

from .. import provider_contract as contract
from ..config import settings
from ..local_runtime import _support_status
from ..runtime_factory import get_runtime

_TOOL_FILTER_SCHEMA = {
    "type": "string",
    "description": (
        "Optional case-insensitive substring filter on tool names. "
        "Limits the returned tool catalog (help) or capability map "
        "(system_capabilities) to matching names; omit or pass an empty "
        "string for the full catalog."
    ),
}


def _filter_names(names: list[str], tool_filter: str | None) -> list[str]:
    """Return only the names containing tool_filter (case-insensitive).

    Same pattern as SketchUp's ``_filter_tool_names``: an absent, empty,
    or non-string filter returns the full list unchanged.
    """
    if not isinstance(tool_filter, str) or not tool_filter:
        return list(names)
    needle = tool_filter.lower()
    return [name for name in names if needle in name.lower()]


def get_provider_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="help",
            description=(
                "Read-only operating contract for the blender provider: versions, "
                "authentication, capabilities and the complete usage guide. "
                "Call first; no side effects. Pass tool_filter to list only "
                "tools whose names contain the substring (case-insensitive)."
            ),
            inputSchema={
                "type": "object",
                "properties": {"tool_filter": _TOOL_FILTER_SCHEMA},
            },
        ),
        types.Tool(
            name="system_status",
            description=(
                "Read-only liveness report: provider versions, transport mode, guide "
                "availability and Blender addon reachability (socket probe only). "
                "No side effects."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
        types.Tool(
            name="system_capabilities",
            description=(
                "Read-only machine-readable capability map with supported/unsupported "
                "modes and refusal reasons. Preflight before calling mutating tools. "
                "No side effects. Pass tool_filter to return only capabilities "
                "whose names contain the substring (case-insensitive); "
                "runtime_context is unchanged."
            ),
            inputSchema={
                "type": "object",
                "properties": {"tool_filter": _TOOL_FILTER_SCHEMA},
            },
        ),
    ]


def _authentication_description() -> str:
    return (
        "Network (Streamable HTTP /mcp): Authorization: Bearer <token> (primary) or "
        "X-API-Key: <token> (compatibility); single authorization layer; fail-closed "
        "401/403. Credential source: BLENDER_MCP_TOKEN env / secret manager. Never in "
        "URLs, tool args, logs, or Git-tracked config. Health endpoint GET /healthz "
        "is unauthenticated liveness only."
    )


def _capability_summary() -> list[str]:
    return [
        "Scene diagnostics: scene/object info, distances, viewport screenshots",
        "Collections: hierarchy, move/duplicate/visibility",
        "Modeling: primitives, curves, modifiers, transforms, selection, mesh operators, UV unwrap/projection",
        "Materials, lighting/world, cameras, keyframe animation",
        "Rendering: settings, frames, animation, view generation",
        "Sculpt assists (deterministic): smooth/inflate/grab/symmetrize/dyntopo + mask clear/invert",
        "Interchange: STL/3MF/OBJ plus FBX and glTF export (Unreal Engine 5 lane)",
        "Print preparation: manifold checks, voxel remesh, repairs",
        "Native undo/redo history",
        "No atomic transactions; no brush strokes/mask painting/face-sets/multires yet",
    ]


def _addon_probe() -> dict[str, Any]:
    return get_runtime().port.status()["addon"]


def _runtime_support_status(snapshot: dict[str, Any]) -> str:
    return _support_status(snapshot)


def _runtime_context_snapshot() -> dict[str, Any]:
    return get_runtime().port.runtime_status()


def handle_help(args: dict[str, Any]) -> dict[str, Any]:
    # Lazy import: tools/__init__.py imports this module, so importing
    # get_mcp_tools at module level would be circular.
    from . import get_mcp_tools

    content = contract.read_guide()
    guide_file = contract.guide_path()
    tool_filter = args.get("tool_filter")
    tool_names = sorted(tool.name for tool in get_mcp_tools())
    filtered = _filter_names(tool_names, tool_filter)
    return {
        "provider_name": contract.PROVIDER_ID,
        "provider_version": contract.PROVIDER_VERSION,
        "protocol_version": contract.PROTOCOL_VERSION,
        "contract_version": contract.CONTRACT_VERSION,
        "common_contract_version": contract.COMMON_CONTRACT_VERSION,
        "contract_hash": contract.contract_hash(content),
        "updated_at": (os.path.getmtime(guide_file) if guide_file else None),
        "authentication": _authentication_description(),
        "capabilities": _capability_summary(),
        "tools": filtered,
        "tool_filter": tool_filter,
        "tool_count": len(tool_names),
        "filtered_tool_count": len(filtered),
        "content": content,
    }


def handle_system_status(_args: dict[str, Any]) -> dict[str, Any]:
    guide = contract.read_guide()
    return {
        "status": "ok",
        "provider_name": contract.PROVIDER_ID,
        "provider_version": contract.PROVIDER_VERSION,
        "contract_version": contract.CONTRACT_VERSION,
        "contract_hash": contract.contract_hash(guide),
        "transport": settings.mcp_transport,
        "runtime": get_runtime().port.status(),
        "bridge": {"host": settings.bridge_host, "port": settings.bridge_port},
        "guide_available": len(guide) > 0,
        "addon": _addon_probe(),
    }


def handle_system_capabilities(args: dict[str, Any]) -> dict[str, Any]:
    tool_filter = args.get("tool_filter")
    capabilities = contract.CAPABILITIES
    if isinstance(tool_filter, str) and tool_filter:
        needle = tool_filter.lower()
        capabilities = {key: value for key, value in capabilities.items() if needle in key.lower()}
    return {
        "provider_name": contract.PROVIDER_ID,
        "contract_version": contract.CONTRACT_VERSION,
        "common_contract_version": contract.COMMON_CONTRACT_VERSION,
        "backend_note": (
            "in-Blender addon over the configured local or remote runtime; UI-context capabilities require a "
            "running Blender with the addon started. Current UI/mode/object readiness is "
            "reported through runtime_context; no unverified context-specific error kind is claimed."
        ),
        "runtime_support": contract.RUNTIME_SUPPORT,
        "capabilities": capabilities,
        "tool_filter": tool_filter,
        "runtime_context": _runtime_context_snapshot(),
        "error_kinds": list(contract.ERROR_KINDS),
        "refusal_policy": (
            "Unsupported capabilities fail with kind unsupported_capability "
            "(retryable: false). No fake success, no silent fallback."
        ),
    }


PROVIDER_HANDLERS = {
    "help": handle_help,
    "system_status": handle_system_status,
    "system_capabilities": handle_system_capabilities,
}
