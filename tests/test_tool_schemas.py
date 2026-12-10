# tests/test_tool_schemas.py
"""Schema hygiene checks over every bridge tool.

These guard machine-readability of the tool catalog, which Studio's
schema-driven forms consume directly (studio/src/lib/demoTools.js is generated
from it). A default documented only in prose is invisible to the UI: the field
renders with no hint of what will happen if left blank, which is how
repair_mesh's merge_distance ended up looking like a required-but-empty box.
"""

import ast
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blender_mcp_bridge.tools import get_mcp_tools, is_mutation_tool  # noqa: E402
from blender_mcp_bridge.tools._tdqs import (  # noqa: E402
    DISAMBIGUATION,
    NAMING_EXCEPTIONS,
    SIDE_EFFECTS,
)

TOOLS = get_mcp_tools()

# A prose default worth flagging states a CONCRETE literal the schema could
# have carried instead: "(default: 0.0001)", "(default: 'STL')", "default: true".
#
# Deliberately NOT matched: defaults that are computed at call time and have no
# static value to express — "Defaults to object location", "Defaults to whatever
# the scene already uses", "Defaults to all visible meshes". Those are real
# documentation, not a missing `default` key, and forcing a literal onto them
# would be worse than the prose.
#
# Case matters here, so the pattern is NOT compiled with re.IGNORECASE: an
# ENUM_STYLE constant must actually be upper-case, otherwise `[A-Z_]{2,}` would
# match any ordinary word and "Defaults to object location" would be flagged.
# Only the "default(s)" keyword itself is allowed to vary in case.
PROSE_DEFAULT = re.compile(
    r"\b[Dd]efaults?\s*(?::|\sto\s)\s*"
    r"""(['"]?)"""  # optional opening quote
    r"(?:-?\d+(?:\.\d+)?"  # a number ...
    r"|[Tt]rue|[Ff]alse"  # ... or a boolean ...
    r"|[A-Z][A-Z_]+"  # ... or an ENUM_STYLE constant ...
    r"|[\w-]+\.[a-z0-9]{2,4})"  # ... or a filename-ish literal
    r"\1"
    r"(?![\w-])"  # must end the token, not a prefix
)


def _properties(tool):
    """Yield (tool_name, prop_name, prop_schema) for every property, nested included."""

    def walk(props, prefix=""):
        for name, schema in (props or {}).items():
            path = f"{prefix}{name}"
            yield tool.name, path, schema
            if schema.get("type") == "object" and schema.get("properties"):
                yield from walk(schema["properties"], f"{path}.")
            items = schema.get("items")
            if isinstance(items, dict) and items.get("properties"):
                yield from walk(items["properties"], f"{path}[].")

    yield from walk(tool.inputSchema.get("properties"))


ALL_PROPS = [p for t in TOOLS for p in _properties(t)]


@pytest.mark.parametrize(
    "description,expected",
    [
        # Concrete literals -> should be a real `default` key.
        ("Threshold distance for merging overlapping vertices (default: 0.0001).", True),
        ("Recalculate face normals to point outwards (default: true).", True),
        ("The unit system to use (default: 'METRIC').", True),
        ("File format to export (default: 'STL').", True),
        ("Resolution grid size (default: 0.1).", True),
        ("Reduces polygon count (default: 0.0).", True),
        ("Export only selected objects (default: true).", True),
        ("Output image size in pixels. Default: 800", True),
        # Computed at call time -> prose is correct, nothing to hoist.
        ("Optional: XYZ center of distribution. Defaults to object location.", False),
        ("Render engine. Defaults to whatever the scene already uses.", False),
        ("Optional: only frame these objects. Defaults to all visible meshes.", False),
        ("Filepath to export to. Defaults to '[object_name].stl' inside assets dir.", False),
        ("True to enable Dyntopo, False to disable", False),
        ("The name of the mesh object to repair.", False),
    ],
)
def test_prose_default_detector(description, expected):
    """The detector must flag hoistable literals without flagging computed ones.

    Guards the test itself: an over-broad pattern would push authors to invent
    literal defaults for values that are genuinely dynamic.
    """
    assert bool(PROSE_DEFAULT.search(description)) is expected, description


def test_tools_are_discovered():
    """Guard against the parametrised tests below silently passing on nothing."""
    assert len(TOOLS) > 50, f"only {len(TOOLS)} tools found — did the import break?"
    assert len(ALL_PROPS) > 200


@pytest.mark.parametrize(
    "tool_name,prop_name,schema", ALL_PROPS, ids=[f"{t}.{p}" for t, p, _ in ALL_PROPS]
)
def test_defaults_are_machine_readable(tool_name, prop_name, schema):
    """A default stated in the description must also exist as a `default` key.

    Prose is for humans; Studio reads `default`. Stating one only in the
    description means the form cannot show it as a ghost placeholder, and the
    user cannot tell an unset field from a required one.
    """
    description = schema.get("description", "") or ""
    if not PROSE_DEFAULT.search(description):
        return
    assert "default" in schema, (
        f"{tool_name}.{prop_name} documents a default in prose "
        f"({description.strip()!r}) but has no JSON-Schema `default` key. "
        f"Add one so Studio can render it as a placeholder."
    )


@pytest.mark.parametrize(
    "tool_name,prop_name,schema", ALL_PROPS, ids=[f"{t}.{p}" for t, p, _ in ALL_PROPS]
)
def test_declared_default_matches_its_type(tool_name, prop_name, schema):
    """A `default` must be the type the property declares.

    A string "0.001" on a number field would be coerced inconsistently — the
    same class of bug as a numeric-string dimension reaching Blender and
    silently no-opping.
    """
    if "default" not in schema:
        return
    declared, value = schema.get("type"), schema["default"]
    expected = {
        "number": (int, float),
        "integer": int,
        "string": str,
        "boolean": bool,
        "array": list,
        "object": dict,
    }.get(declared)
    if expected is None or not isinstance(expected, tuple | type):
        return
    # bool is a subclass of int in Python; a boolean default on a number field
    # is a mistake, so reject it explicitly rather than letting isinstance pass.
    if declared in ("number", "integer") and isinstance(value, bool):
        pytest.fail(f"{tool_name}.{prop_name} declares type {declared} but defaults to a bool")
    assert isinstance(value, expected), (
        f"{tool_name}.{prop_name} declares type {declared!r} "
        f"but its default is {value!r} ({type(value).__name__})"
    )


@pytest.mark.parametrize(
    "tool_name,prop_name,schema", ALL_PROPS, ids=[f"{t}.{p}" for t, p, _ in ALL_PROPS]
)
def test_enum_default_is_a_member(tool_name, prop_name, schema):
    """A default outside its own enum can never be selected in the UI."""
    if "default" not in schema or "enum" not in schema:
        return
    assert schema["default"] in schema["enum"], (
        f"{tool_name}.{prop_name} defaults to {schema['default']!r}, "
        f"which is not in its enum {schema['enum']}"
    )


@pytest.mark.parametrize("tool", TOOLS, ids=[t.name for t in TOOLS])
def test_required_props_have_no_default(tool):
    """A required property with a default is contradictory.

    Studio renders a default as a ghost placeholder for an optional field; on a
    required one the user would see a hint that the value is optional while
    validation blocks confirm.
    """
    props = tool.inputSchema.get("properties", {})
    for name in tool.inputSchema.get("required", []):
        schema = props.get(name)
        if schema is None:
            pytest.fail(f"{tool.name} lists {name!r} as required but declares no such property")
        assert "default" not in schema, (
            f"{tool.name}.{name} is required but also declares a default "
            f"({schema['default']!r}) — it can only be one of the two."
        )


# --- H07: op_id identity on mutation tools ---

# Lifecycle recovery tools legitimately carry op_id as a *required* argument
# even though they are not mutations themselves.
LIFECYCLE_IDENTITY_TOOLS = frozenset({"reconcile_operation", "operation_status"})

_MUTATION_TOOLS = [t for t in TOOLS if is_mutation_tool(t.name)]
_NON_MUTATION_TOOLS = [
    t for t in TOOLS if not is_mutation_tool(t.name) and t.name not in LIFECYCLE_IDENTITY_TOOLS
]


@pytest.mark.parametrize("tool", _MUTATION_TOOLS, ids=[t.name for t in _MUTATION_TOOLS])
def test_mutation_tools_expose_op_id(tool):
    """Every state-changing tool must advertise its idempotency key."""
    props = tool.inputSchema.get("properties", {})
    assert "op_id" in props, f"{tool.name} is a mutation tool but has no op_id property"


@pytest.mark.parametrize("tool", _MUTATION_TOOLS, ids=[t.name for t in _MUTATION_TOOLS])
def test_mutation_op_id_schema_is_bounded_string(tool):
    """op_id must be a bounded string so clients can validate before sending."""
    op_id = tool.inputSchema["properties"]["op_id"]
    assert op_id.get("type") == "string"
    assert op_id.get("maxLength") == 128
    assert "default" not in op_id  # optional: the addon auto-generates one
    assert "op_id" not in (tool.inputSchema.get("required") or [])


@pytest.mark.parametrize("tool", _NON_MUTATION_TOOLS, ids=[t.name for t in _NON_MUTATION_TOOLS])
def test_non_mutation_tools_have_no_op_id(tool):
    """Read-only/local tools have nothing to reconcile, so no op_id key."""
    props = tool.inputSchema.get("properties", {})
    assert "op_id" not in props, f"{tool.name} is read-only but declares an op_id mutation key"


def test_mutation_and_non_mutation_partition_is_non_empty():
    """Guard the partition itself so the parametrised tests cannot pass on nothing."""
    assert len(_MUTATION_TOOLS) > 50
    assert len(_NON_MUTATION_TOOLS) > 5


# --- P0: canonical tool count (2026-12-10, CDT code audit) ---
#
# The ONE canonical number is 121 advertised tools, measured at runtime by
# get_mcp_tools(). The three static counts in the audit reconcile as:
#   123 `types.Tool(` literals = 122 direct + 1 helper (infographic._tool)
#   122 literal `name="..."` occurrences (the 7 infographic tools pass their
#       name positionally to the helper, so grep misses them)
#   8 of the 122 literal names are QUARANTINED discipline builders
#       (scripts/gen_tools_doc.py QUARANTINED) — never advertised
#   121 advertised = 122 - 8 quarantined + 7 infographic
# If any of these asserts fails, a tool was added/removed/quarantined without
# updating the docs and the contract version — fix the docs, not the test.
EXPECTED_TOOL_COUNT = 121


def _quarantined_names() -> frozenset:
    """Read QUARANTINED from scripts/gen_tools_doc.py without importing it
    (the module runs its drift check at import time)."""
    tree = ast.parse(
        (Path(__file__).resolve().parents[1] / "scripts" / "gen_tools_doc.py").read_text(
            encoding="utf-8"
        )
    )
    for stmt in tree.body:
        if (
            isinstance(stmt, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "QUARANTINED" for t in stmt.targets)
            and isinstance(stmt.value, (ast.Set, ast.List, ast.Tuple))
        ):
            return frozenset(ast.literal_eval(stmt.value))
    raise AssertionError("QUARANTINED not found in scripts/gen_tools_doc.py")


def test_tool_count_is_canonical_121():
    names = [t.name for t in TOOLS]
    assert len(TOOLS) == EXPECTED_TOOL_COUNT, (
        f"advertised tool count is {len(TOOLS)}, expected {EXPECTED_TOOL_COUNT}; "
        "update the docs/contract version alongside the tool change"
    )
    assert len(set(names)) == len(names), "duplicate tool names advertised"


def test_quarantined_tools_are_not_advertised():
    advertised = {t.name for t in TOOLS}
    leaked = advertised & _quarantined_names()
    assert not leaked, f"quarantined discipline tools leaked into the contract: {sorted(leaked)}"


# --- TDQS (Glama Tool Quality) — 2026-12-10 ---
#
# The advertised contract (get_mcp_tools()) must carry, on every tool:
#   * a "Side-effects:" line and a "Disambiguation:" line (P1/P3), and
#   * ToolAnnotations(readOnlyHint=True) on read-only tools and NO readOnlyHint
#     on mutation tools (P1, strict rubric reading), and
#   * a non-empty description on every top-level parameter (P2), and
#   * a substantive base description (>= 20 chars) on every tool (P2).
# The metadata lives in blender_mcp_bridge/tools/_tdqs.py and is applied by
# get_mcp_tools(); these tests assert the applied contract, so a tool added
# without TDQS entries fails here until its lines are added to _tdqs.py.
# Baseline (2026-12-10): P1 0.0, P3 0.0, P2 3.9 (136/633 params undescribed
# in 38 tools; create_camera 13 chars). After the fix: P1 5.0, P3 5.0, P2 5.0.


def _top_level_properties(tool):
    return tool.inputSchema.get("properties", {}) or {}


def _base_description(tool):
    """First line of the description — the module's own text, before the
    appended Side-effects:/Disambiguation: lines."""
    return (tool.description or "").splitlines()[0].strip() if tool.description else ""


@pytest.mark.parametrize("tool", TOOLS, ids=[t.name for t in TOOLS])
def test_tool_has_side_effects_and_disambiguation(tool):
    """Every advertised tool states its side effects and its neighbours (P1/P3)."""
    description = tool.description or ""
    assert "Side-effects:" in description, (
        f"{tool.name} has no Side-effects: line — add one to tools/_tdqs.py SIDE_EFFECTS"
    )
    assert "Disambiguation:" in description, (
        f"{tool.name} has no Disambiguation: line — add one to tools/_tdqs.py DISAMBIGUATION"
    )


@pytest.mark.parametrize("tool", TOOLS, ids=[t.name for t in TOOLS])
def test_tool_read_only_annotation_matches_classification(tool):
    """readOnlyHint=True on read-only tools, absent on mutation tools (P1)."""
    annotations = tool.annotations
    hint = getattr(annotations, "readOnlyHint", None) if annotations is not None else None
    if is_mutation_tool(tool.name):
        assert hint is None, (
            f"{tool.name} is a mutation tool but carries readOnlyHint={hint!r} — "
            "mutation tools must not set readOnlyHint (frozen TDQS rubric P1)"
        )
    else:
        assert hint is True, (
            f"{tool.name} is read-only but readOnlyHint is {hint!r} — expected True"
        )


def test_tdqs_tables_cover_all_advertised_tools():
    """The TDQS data tables must cover exactly the advertised tool set, so a
    new tool cannot slip through without Side-effects/Disambiguation lines."""
    advertised = {t.name for t in TOOLS}
    assert set(SIDE_EFFECTS) == advertised, (
        f"SIDE_EFFECTS coverage drift: missing={sorted(advertised - set(SIDE_EFFECTS))} "
        f"extra={sorted(set(SIDE_EFFECTS) - advertised)}"
    )
    assert set(DISAMBIGUATION) == advertised, (
        f"DISAMBIGUATION coverage drift: missing={sorted(advertised - set(DISAMBIGUATION))} "
        f"extra={sorted(set(DISAMBIGUATION) - advertised)}"
    )


EXPECTED_TOTAL_PARAMS = 635


def test_all_top_level_params_described():
    """Every top-level parameter carries a non-empty description (P2).

    The pin (635) is the counted total after the 2026-12-10 follow-through
    (tool_filter on help + system_capabilities); update it alongside
    any tool/parameter change, like EXPECTED_TOOL_COUNT above.
    """
    total = sum(len(_top_level_properties(t)) for t in TOOLS)
    undescribed = [
        f"{t.name}.{name}"
        for t in TOOLS
        for name, schema in _top_level_properties(t).items()
        if not (schema.get("description") or "").strip()
    ]
    assert total == EXPECTED_TOTAL_PARAMS, (
        f"top-level parameter total is {total}, expected {EXPECTED_TOTAL_PARAMS}; "
        "update the pin alongside the tool change"
    )
    assert not undescribed, (
        f"{len(undescribed)} parameters have no description: {undescribed[:20]} — "
        "add them to tools/_tdqs.py PARAM_DESCRIPTIONS"
    )


def test_discovery_tools_accept_tool_filter():
    """help + system_capabilities offer the P4 discovery filter (tool_filter).

    Added 2026-12-10 (TDQS follow-through): the filter is an optional,
    described string parameter on both discovery tools. It is authored in
    tools/provider.py, not in _tdqs.py PARAM_DESCRIPTIONS (that table only
    fills undescribed parameters).
    """
    by_name = {tool.name: tool for tool in TOOLS}
    for name in ("help", "system_capabilities"):
        props = _top_level_properties(by_name[name])
        assert "tool_filter" in props, f"{name} has no tool_filter parameter"
        schema = props["tool_filter"]
        assert schema.get("type") == "string", f"{name}.tool_filter is not a string"
        assert (schema.get("description") or "").strip(), f"{name}.tool_filter has no description"


@pytest.mark.parametrize("tool", TOOLS, ids=[t.name for t in TOOLS])
def test_tool_base_description_is_substantive(tool):
    """Every tool's own description is substantive (>= 20 chars), not just its
    name (P2). Measured on the first line so the appended TDQS lines cannot
    mask a stub description."""
    base = _base_description(tool)
    assert len(base) >= 20, (
        f"{tool.name} base description is {len(base)} chars ({base!r}) — lengthen it "
        "in its module file (create_camera was the 13-char case fixed 2026-12-10)"
    )


def test_naming_exceptions_are_documented():
    """help/undo/redo are single-word names — documented P5 exceptions with
    disambiguation, not renames. The Tool Guide must carry the naming note
    and each exception's Disambiguation line must state it."""
    guide = (Path(__file__).resolve().parents[1] / "docs" / "TOOL_GUIDE.md").read_text(
        encoding="utf-8"
    )
    assert "Naming exceptions" in guide, (
        "docs/TOOL_GUIDE.md has no 'Naming exceptions' note for help/undo/redo"
    )
    for name in sorted(NAMING_EXCEPTIONS):
        assert f"`{name}`" in guide, (
            f"naming exception `{name}` is not documented in docs/TOOL_GUIDE.md"
        )
        assert "documented exception" in DISAMBIGUATION[name], (
            f"{name}'s Disambiguation line does not state the naming exception"
        )
