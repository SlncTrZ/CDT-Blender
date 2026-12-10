"""Path-policy coverage: every filesystem-path key in the tool schemas is
contained by at least one layer (bridge and/or addon).

Verified 2026-12-10 (CDT code audit P2):
- Bridge layer (blender_mcp_bridge/server.py resolve_path, called for EVERY
  tool call): local mode resolves + contains `filepath`/`image_path`;
  remote mode delegates to RuntimePathPolicy.resolve_arguments, which covers
  `filepath`/`image_path`/`output_path`/`output_dir`.
- Addon layer (blender_mcp_addon): handlers that receive `_allow_roots`
  enforce it fail-closed via require_allowed/_path_is_allowed/_refusal.
  `font_path` (create_unicode_text) and `png_path` (create_shaped_text_plane)
  are addon-only — the bridge never sees those keys.
- `property_path` (set_keyframe) is a Blender data path (e.g. "location.x"),
  not a filesystem path, and is deliberately excluded.
- KNOWN LIMITATION (recorded, not fixed — native code, no Blender to test
  against): `image_path` (assign_texture_map, set_world_background) is
  bridge-only. Neither tool is in _PATH_GUARDED_TOOLS, so the addon never
  receives _allow_roots for them, and both handlers call
  bpy.data.images.load(image_path) directly. The bridge is the enforcement
  point there; addon defense-in-depth is future work. If that is fixed,
  delete test_image_path_is_bridge_only_known_limitation and extend the
  addon-enforced table below.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from blender_mcp_bridge import server as server_module
from blender_mcp_bridge.path_policy import RuntimePathPolicy
from blender_mcp_bridge.tools import get_mcp_tools

ROOT = Path(__file__).resolve().parents[1]

# Every filesystem-path key that may appear in a tool schema. A new path-like
# key in a future tool fails test_path_like_schema_keys_are_exactly_the_known_set
# until its coverage is decided and recorded here.
EXPECTED_FILESYSTEM_PATH_KEYS = frozenset(
    {
        "filepath",
        "image_path",
        "output_path",
        "output_dir",
        "font_path",
        "png_path",
    }
)

# Keys the bridge-side RuntimePathPolicy processes (remote mode).
BRIDGE_POLICY_KEYS = frozenset({"filepath", "image_path", "output_path", "output_dir"})

# key -> addon handler file that enforces it fail-closed. `font_path` and
# `png_path` are addon-only; the others are enforced on both layers.
ADDON_ENFORCED = {
    "filepath": "blender_mcp_addon/tools/document.py",
    "output_path": "blender_mcp_addon/tools/rendering.py",
    "output_dir": "blender_mcp_addon/tools/rendering.py",
    "font_path": "blender_mcp_addon/tools/infographic_unicode.py",
    "png_path": "blender_mcp_addon/tools/infographic_shaped_plane.py",
}
_ENFORCEMENT_MARKERS = ("require_allowed", "_path_is_allowed", "_refusal")


def _all_properties(tool):
    """Yield every property name in a tool schema, nested included."""

    def walk(props):
        for name, schema in (props or {}).items():
            yield name
            if isinstance(schema, dict):
                yield from walk(schema.get("properties"))
                items = schema.get("items")
                if isinstance(items, dict):
                    yield from walk(items.get("properties"))

    yield from walk(tool.inputSchema.get("properties"))


def test_path_like_schema_keys_are_exactly_the_known_set():
    found = set()
    for tool in get_mcp_tools():
        for prop in _all_properties(tool):
            if "path" in prop or prop.endswith("_dir"):
                found.add(prop)
    # property_path is a Blender data path, not a filesystem path.
    found.discard("property_path")
    assert found == EXPECTED_FILESYSTEM_PATH_KEYS, (
        f"path-like schema keys changed: extra={sorted(found - EXPECTED_FILESYSTEM_PATH_KEYS)}, "
        f"missing={sorted(EXPECTED_FILESYSTEM_PATH_KEYS - found)} — "
        "decide coverage for the new key and update this test"
    )


def test_bridge_policy_processes_the_four_bridge_keys():
    policy = RuntimePathPolicy("Linux", "/tmp/roots", ["/tmp/roots"])
    for key in sorted(BRIDGE_POLICY_KEYS):
        with pytest.raises(ValueError, match="outside the runtime allow-roots"):
            policy.resolve_arguments({key: "/etc/passwd"})
        assert policy.resolve_arguments({key: "/tmp/roots/x"})[key] == "/tmp/roots/x"


def test_bridge_resolve_path_contains_image_and_filepath(monkeypatch):
    monkeypatch.setattr(server_module.settings, "runtime_mode", "local")
    monkeypatch.setattr(server_module.settings, "allow_roots", ["/tmp/roots"])
    monkeypatch.setattr(server_module, "ASSETS_DIR", "/tmp/roots")
    with pytest.raises(server_module.PathContainmentError):
        server_module.resolve_path({"image_path": "/etc/passwd"})
    with pytest.raises(server_module.PathContainmentError):
        server_module.resolve_path({"filepath": "/etc/passwd"})
    assert (
        server_module.resolve_path({"filepath": "/tmp/roots/scene.blend"})["filepath"]
        == "/tmp/roots/scene.blend"
    )
    # Local mode leaves render/output keys to the addon (see rendering.py).
    assert server_module.resolve_path({"output_path": "/etc/x"}) == {"output_path": "/etc/x"}


def test_addon_only_keys_are_enforced_addon_side():
    for key, rel in ADDON_ENFORCED.items():
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert key in text, f"{key} not found in {rel}"
        assert any(m in text for m in _ENFORCEMENT_MARKERS), (
            f"{rel} has no path-enforcement call for {key}"
        )


def test_image_path_is_bridge_only_known_limitation():
    # Neither image_path tool receives _allow_roots, so the addon cannot
    # enforce for them; the bridge (resolve_path, every call) is the only
    # layer. If addon enforcement is added, delete this test and extend
    # ADDON_ENFORCED with "image_path".
    assert "assign_texture_map" not in server_module._PATH_GUARDED_TOOLS
    assert "set_world_background" not in server_module._PATH_GUARDED_TOOLS
    for rel in (
        "blender_mcp_addon/tools/materials.py",
        "blender_mcp_addon/tools/lighting.py",
    ):
        assert "require_allowed" not in (ROOT / rel).read_text(encoding="utf-8"), rel
