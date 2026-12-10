"""Provider runtime-context tests.
Wing: blender | Topic: capability-honesty | Updated: 2026-09-14 16:50
"""

from __future__ import annotations

from blender_mcp_bridge import local_runtime, runtime_factory
from blender_mcp_bridge.tools import get_mcp_tools, provider


def test_runtime_context_fails_closed_when_addon_is_unreachable(monkeypatch):
    monkeypatch.setattr(
        local_runtime,
        "_addon_probe",
        lambda: {"connected": False, "host": "127.0.0.1", "port": 8888},
    )

    snapshot = provider._runtime_context_snapshot()

    assert snapshot == {
        "backend_available": False,
        "context_available": False,
        "reason": "addon_unreachable",
    }


def test_runtime_context_unwraps_native_snapshot(monkeypatch):
    native = {
        "blender_version": "4.5.3 LTS",
        "blender_version_tuple": [4, 5, 3],
        "platform_system": "Windows",
        "background": False,
        "ui_available": True,
        "view3d_available": True,
        "active_mode": "OBJECT",
        "active_object": {"name": "Cube", "type": "MESH"},
        "mesh_editable": False,
        "sculpt_context_available": False,
        "render_engine": "BLENDER_EEVEE_NEXT",
    }

    class FakeBlender(local_runtime.BlenderConnection):
        def send_command(
            self, command_type, params=None, rid="unknown", timeout_seconds=120.0, op_id=None
        ):
            assert command_type == "get_runtime_context"
            assert params == {}
            assert timeout_seconds == 2.0
            return {"status": "success", "result": native}

    monkeypatch.setattr(
        local_runtime,
        "_addon_probe",
        lambda: {"connected": True, "host": "127.0.0.1", "port": 8888},
    )
    monkeypatch.setattr(local_runtime, "blender", FakeBlender())
    monkeypatch.setattr(runtime_factory, "_default_runtime", None)

    snapshot = provider._runtime_context_snapshot()

    assert snapshot["backend_available"] is True
    assert snapshot["context_available"] is True
    assert snapshot["blender_version"] == "4.5.3 LTS"
    assert snapshot["active_object"] == {"name": "Cube", "type": "MESH"}
    assert snapshot["runtime_support_status"] == "verified_native_baseline"


def test_system_capabilities_exposes_runtime_context(monkeypatch):
    runtime = {
        "backend_available": True,
        "context_available": True,
        "blender_version": "4.5.3 LTS",
        "background": True,
        "ui_available": False,
    }
    monkeypatch.setattr(provider, "_runtime_context_snapshot", lambda: runtime)

    payload = provider.handle_system_capabilities({})

    assert payload["runtime_context"] == runtime
    assert payload["capabilities"]
    assert payload["runtime_support"]["policy"] == "verified_native_baseline_only"
    assert payload["runtime_support"]["verified_native_baselines"] == [
        {
            "blender_version": "4.5.3 LTS",
            "blender_version_tuple": [4, 5, 3],
            "platform_system": "Windows",
        }
    ]
    assert payload["runtime_support"]["other_versions_or_platforms"] == "unverified"
    assert "invalid_context" not in payload["error_kinds"]
    assert "invalid_context" not in payload["backend_note"]


def test_runtime_support_classification_is_exact_not_minimum_version():
    assert (
        provider._runtime_support_status(
            {"blender_version_tuple": [4, 5, 3], "platform_system": "Windows"}
        )
        == "verified_native_baseline"
    )
    assert (
        provider._runtime_support_status(
            {"blender_version_tuple": [4, 5, 4], "platform_system": "Windows"}
        )
        == "unverified_runtime"
    )
    assert (
        provider._runtime_support_status(
            {"blender_version_tuple": [4, 5, 3], "platform_system": "Linux"}
        )
        == "unverified_runtime"
    )


def test_runtime_context_command_is_internal_not_public_mcp_tool():
    assert "get_runtime_context" not in {tool.name for tool in get_mcp_tools()}


def test_help_lists_full_tool_catalog_without_filter():
    payload = provider.handle_help({})
    assert payload["tool_filter"] is None
    assert payload["tool_count"] == 121
    assert payload["filtered_tool_count"] == 121
    assert payload["tools"] == sorted(tool.name for tool in get_mcp_tools())


def test_help_tool_filter_is_case_insensitive_substring():
    lower = provider.handle_help({"tool_filter": "camera"})
    upper = provider.handle_help({"tool_filter": "CAMERA"})
    assert lower["tools"] == upper["tools"]
    assert lower["tool_filter"] == "camera"
    assert lower["tool_count"] == 121
    assert 0 < lower["filtered_tool_count"] < 121
    assert all("camera" in name for name in lower["tools"])
    assert "create_camera" in lower["tools"]


def test_help_tool_filter_no_match_returns_empty_catalog():
    payload = provider.handle_help({"tool_filter": "zzz-no-such-tool"})
    assert payload["tools"] == []
    assert payload["filtered_tool_count"] == 0
    assert payload["tool_count"] == 121


def test_help_tool_filter_empty_string_means_no_filter():
    payload = provider.handle_help({"tool_filter": ""})
    assert payload["filtered_tool_count"] == 121


def test_system_capabilities_tool_filter_narrows_capabilities(monkeypatch):
    runtime = {"backend_available": True, "context_available": False}
    monkeypatch.setattr(provider, "_runtime_context_snapshot", lambda: runtime)

    payload = provider.handle_system_capabilities({"tool_filter": "document"})
    assert payload["tool_filter"] == "document"
    # "document" also matches common.validate.document — the filter is a
    # plain substring over capability names, not a domain prefix match.
    assert sorted(payload["capabilities"]) == [
        "common.document.close",
        "common.document.info",
        "common.document.new",
        "common.document.open",
        "common.document.save",
        "common.document.save_as",
        "common.validate.document",
    ]
    # The live snapshot is not filtered: the filter narrows the static
    # capability map only (same rule as SketchUp's fingerprint).
    assert payload["runtime_context"] == runtime


def test_system_capabilities_tool_filter_ignores_non_string(monkeypatch):
    monkeypatch.setattr(provider, "_runtime_context_snapshot", lambda: {})
    payload = provider.handle_system_capabilities({"tool_filter": 123})
    assert len(payload["capabilities"]) == 39
