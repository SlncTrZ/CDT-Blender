# blender_mcp_bridge/tools/_tdqs.py
"""TDQS (Glama Tool Quality) metadata layer — 2026-12-10.

Why this module exists
-----------------------
The bridge tool schemas in this package describe *what* each tool does, but
until this module they said nothing machine-readable about *side effects*,
*when to use this tool instead of its neighbours*, or the parameters the
module schemas leave undescribed. The TDQS baseline (2026-12-10) measured
P1 Behavior 0.0, P3 Disambiguation 0.0 and P2 parameter coverage 78.5%
(136/633 undescribed) for exactly that reason — even though the
classification data already existed (``is_mutation_tool()``: 101 mutation /
20 read-only, parity-tested in ``tests/test_mutation_classification_parity.py``).

What this module does
---------------------
It is a data + application layer, applied centrally by ``get_mcp_tools()``
in ``blender_mcp_bridge/tools/__init__.py`` (the same post-processing
pattern as the existing ``_inject_op_id``). For every advertised tool it:

* appends a ``Side-effects:`` line — what the tool changes, or ``None`` for
  read-only tools — and a ``Disambiguation:`` line — when to use this tool
  instead of its nearest neighbours — to the tool description;
* attaches ``ToolAnnotations(readOnlyHint=True)`` to the 20 read-only tools
  (derived from ``is_mutation_tool()``; mutation tools carry no
  ``readOnlyHint``, per the frozen TDQS rubric §1.3 P1);
* fills the 136 parameter descriptions the module schemas leave empty
  (``PARAM_DESCRIPTIONS``).

The one sub-20-char tool description (``create_camera``, 13 chars) is fixed
at the source instead — ``blender_mcp_bridge/tools/camera.py`` — so the
generated ``docs/tools.md`` stays in sync with the advertised contract.

The module schemas in the sibling files are intentionally untouched (except
``camera.py``'s ``create_camera`` description, see above): the advertised
MCP contract (what ``get_mcp_tools()`` returns, what the gateway and Studio
consume) is the single source of truth, and
``tests/test_tool_schemas.py`` asserts the applied contract, not the raw
literals. ``docs/tools.md`` is generated from the module getters, so it
shows base descriptions; it is regenerated alongside this module for the
``create_camera`` change.

Do NOT edit the per-tool strings here to change behaviour — they are
documentation. If a tool's real side effects change, update its line here
and in the module schema description together.
"""

from __future__ import annotations

from collections.abc import Callable

from mcp import types

# Single-word tool names that do not match the <domain>_<action>[_<target>]
# naming rule (P5). They are documented exceptions, not renames: help is the
# SlncTrZ provider-contract entry point, undo/redo are Blender's native
# history verbs. Each carries a Disambiguation line stating the exception,
# and docs/TOOL_GUIDE.md documents them in the naming note.
NAMING_EXCEPTIONS: frozenset[str] = frozenset({"help", "undo", "redo"})

# ---------------------------------------------------------------------------
# Side-effects lines (one per advertised tool).
# Read-only tools: "None. ..." — mutation tools: what changes, whether an
# undo step is pushed, and whether anything is written to disk.
# ---------------------------------------------------------------------------
SIDE_EFFECTS: dict[str, str] = {
    # Provider contract — answered locally, never reach Blender.
    "help": "None. Read-only query; returns the provider guide and version info. "
    "No Blender state, file, or undo history is changed.",
    "system_status": "None. Read-only liveness probe (socket check only). "
    "No Blender state, file, or undo history is changed.",
    "system_capabilities": "None. Read-only capability report. "
    "No Blender state, file, or undo history is changed.",
    # Lifecycle recovery — read-only receipt queries.
    "reconcile_operation": "None. Read-only receipt query; reconciling a receipt does not "
    "re-run the original mutation or change scene state.",
    "operation_status": "None. Read-only receipt lookup. "
    "No Blender state, file, or undo history is changed.",
    # Document.
    "document_new": "Replaces the current document in memory with a new empty .blend; "
    "unsaved changes are discarded only when discard_unsaved is set. Writes no file.",
    "document_open": "Replaces the current document in memory with the opened .blend file; "
    "unsaved changes are discarded only when discard_unsaved is set. "
    "Reads a file inside the allow-roots; writes nothing.",
    "document_info": "None. Read-only metadata query. "
    "No Blender state, file, or undo history is changed.",
    "document_save": "Writes the current .blend to its existing path on disk, overwriting it. "
    "Does not change scene contents.",
    "document_save_as": "Writes the current .blend to a new path on disk inside the "
    "allow-roots and retargets the document to that path.",
    "document_close": "Resets the in-memory document to an empty unsaved file; the Blender "
    "process and addon keep running. Writes no file; unsaved changes are lost.",
    # Object query / organization (read-only).
    "object_list": "None. Read-only listing. No Blender state, file, or undo history is changed.",
    "object_get": "None. Read-only lookup. No Blender state, file, or undo history is changed.",
    "object_count": "None. Read-only count. No Blender state, file, or undo history is changed.",
    "organization_list": "None. Read-only listing. "
    "No Blender state, file, or undo history is changed.",
    # Common transform.
    "object_move": "Moves one object in the active scene (world-space delta); "
    "pushes an undo step. Writes no file.",
    "object_rotate": "Rotates one object in the active scene (world-space Euler delta); "
    "pushes an undo step. Writes no file.",
    "object_scale": "Changes one object's local scale channels; pushes an undo step. "
    "Writes no file.",
    # Scene & diagnostics (read-only).
    "get_scene_info": "None. Read-only scene query. "
    "No Blender state, file, or undo history is changed.",
    "get_object_info": "None. Read-only object query. "
    "No Blender state, file, or undo history is changed.",
    "get_distance": "None. Read-only measurement. "
    "No Blender state, file, or undo history is changed.",
    "get_viewport_screenshot": "None. Read-only viewport capture; returns an image. "
    "No scene state, file, or undo history is changed.",
    # Collections.
    "create_collection": "Creates a new collection in the scene; pushes an undo step. "
    "Writes no file.",
    "set_active_collection": "Changes which collection receives new objects; pushes an undo step. "
    "Creates or deletes nothing.",
    "move_to_collection": "Re-parents objects into another collection (links/unlinks collection "
    "membership); pushes an undo step. Objects themselves are not duplicated or deleted.",
    "get_collections": "None. Read-only hierarchy query. "
    "No Blender state, file, or undo history is changed.",
    "remove_collection": "Deletes a collection and, when requested, its contents; pushes an "
    "undo step. Deleted objects cannot be recovered except via undo.",
    "duplicate_collection": "Duplicates a collection hierarchy and all nested objects; "
    "pushes an undo step. Writes no file.",
    "set_collection_visibility": "Changes viewport/render visibility flags of a collection; "
    "pushes an undo step. Hides objects, does not delete them.",
    # Modeling — creation.
    "create_cube": "Creates (or updates, when 'name' matches an existing object) a cube "
    "mesh object in the active scene; pushes an undo step. Writes no file.",
    "create_cylinder": "Creates (or updates, when 'name' matches an existing object) a "
    "cylinder mesh object in the active scene; pushes an undo step. Writes no file.",
    "create_icosphere": "Creates (or updates, when 'name' matches an existing object) an "
    "icosphere mesh object in the active scene; pushes an undo step. Writes no file.",
    "create_sphere": "Creates (or updates, when 'name' matches an existing object) a UV "
    "sphere mesh object in the active scene; pushes an undo step. Writes no file.",
    "create_cone": "Creates (or updates, when 'name' matches an existing object) a cone "
    "mesh object in the active scene; pushes an undo step. Writes no file.",
    "create_torus": "Creates (or updates, when 'name' matches an existing object) a torus "
    "mesh object in the active scene; pushes an undo step. Writes no file.",
    "create_plane": "Creates (or updates, when 'name' matches an existing object) a plane "
    "mesh object in the active scene; pushes an undo step. Writes no file.",
    "create_text": "Creates (or updates) a 3D FONT text object in the active scene; "
    "pushes an undo step. Writes no file.",
    "create_empty": "Creates an Empty object in the active scene; pushes an undo step. "
    "Writes no file.",
    "create_primitive": "Creates (or updates) one primitive mesh object in the active scene; "
    "pushes an undo step. Writes no file.",
    "create_watertight_plate": "Creates one watertight extruded-plate mesh in the active scene; "
    "pushes an undo step. Writes no file.",
    "create_polygon": "Creates one flat polygon mesh (optionally extruded) in the active "
    "scene; pushes an undo step. Writes no file.",
    "create_curve": "Creates an editable CURVE object in the active scene; pushes an undo "
    "step. Writes no file.",
    "extract_sketch": "No scene objects are created, moved, or deleted; returns sketched "
    "curve/grease-pencil geometry as JSON. Classified as a mutation tool by the bridge "
    "because its addon handler is not in the read-only set.",
    # Modeling — modifiers / transforms / selection / mesh ops.
    "apply_modifier": "Adds (does NOT bake) a modifier on an object; the modifier stays live "
    "until apply_all_modifiers. Pushes an undo step. Writes no file.",
    "remove_modifier": "Removes a modifier from an object; the base mesh is unchanged, the "
    "modifier's effect disappears. Pushes an undo step.",
    "copy_modifier": "Copies a modifier from a source object onto target objects; pushes an "
    "undo step. The source modifier is unchanged.",
    "boolean_operation": "Adds a Boolean modifier (or applies the cut) between objects; the "
    "cutter object is auto-hidden and, for SLICE, the cut piece is kept as a new object. "
    "Pushes an undo step. Writes no file.",
    "duplicate_object": "Duplicates one object (optionally renamed, moved, modifier-stripped) "
    "in the active scene; pushes an undo step. Writes no file.",
    "duplicate_selection": "Duplicates the current selection with optional transforms; pushes "
    "an undo step. Writes no file.",
    "transform_object": "Changes an existing object's position, rotation, and/or scale; "
    "pushes an undo step. Writes no file.",
    "set_object_dimensions": "Rescales an object to exact world-space bounding-box dimensions; "
    "pushes an undo step. Writes no file.",
    "apply_all_modifiers": "Permanently bakes all modifiers into mesh data; the modifier stack "
    "is consumed and cannot be re-edited afterwards except via undo. Pushes an undo step.",
    "batch_transform": "Changes position/rotation/scale of several objects in one call; "
    "pushes an undo step. Writes no file.",
    "apply_transforms": "Bakes location/rotation/scale into mesh vertex data; the object's "
    "transform channels reset. Pushes an undo step.",
    "select_objects": "Changes the current selection set in the scene; pushes no geometry "
    "change but mutates selection state (undoable). Creates or deletes nothing.",
    "select_by_pattern": "Changes the current selection set by name pattern; mutates selection "
    "state only. Creates or deletes nothing.",
    "select_by_collection": "Changes the current selection set to a collection's objects; "
    "mutates selection state only. Creates or deletes nothing.",
    "invert_mesh_selection": "Inverts the mesh-component selection inside an object; mutates "
    "selection state only. Mesh geometry is unchanged.",
    "circular_array": "Creates objects arranged in a circular/radial pattern; pushes an undo "
    "step. Writes no file.",
    "join_objects": "Merges several objects into one; the source objects cease to exist as "
    "separate objects. Pushes an undo step.",
    "create_and_array": "Creates a primitive with a live linear Array modifier; pushes an "
    "undo step. Writes no file.",
    "random_distribute": "Creates randomly placed copies of an object within a ring or volume; "
    "pushes an undo step. Writes no file.",
    "extrude_mesh": "Extrudes mesh geometry (vertices/edges/faces) of an object; pushes an "
    "undo step. Writes no file.",
    "inset_faces": "Insets faces of a mesh object; pushes an undo step. Writes no file.",
    "shear_mesh": "Shears mesh geometry along an axis; pushes an undo step. Writes no file.",
    "delete_object": "Deletes object(s) by name or pattern; deleted objects are recoverable "
    "only via undo. Pushes an undo step.",
    "set_object_visibility": "Changes viewport/render visibility flags of an object; pushes an "
    "undo step. Hides objects, does not delete them.",
    "convert_to_mesh": "Converts a non-mesh object (Text/Curve) into a Mesh object, replacing "
    "the original object type; pushes an undo step.",
    "separate_loose_parts": "Splits one mesh's disconnected shells into separate objects; "
    "pushes an undo step. The original object is replaced by the new objects.",
    "unwrap_mesh": "Rewrites the UV map of a mesh object (selects all faces and unwraps); "
    "pushes an undo step. Mesh geometry is unchanged.",
    "smart_project": "Rewrites the UV map of a mesh object via Smart UV Project; pushes an "
    "undo step. Mesh geometry is unchanged.",
    # Materials.
    "create_material": "Creates a material data-block (and assigns it when "
    "pattern/collection/object_names are given); pushes an undo step. Writes no file.",
    "assign_material": "Changes material-slot assignments on objects; pushes an undo step. "
    "The material itself is unchanged.",
    "set_material_properties": "Modifies properties of an existing material data-block; every "
    "object using it sees the change. Pushes an undo step. Writes no file.",
    "add_shader_node": "Adds a node to a material's shader node tree; pushes an undo step. "
    "Writes no file.",
    "connect_shader_nodes": "Adds a link between two sockets in a material's node tree; "
    "pushes an undo step. Writes no file.",
    "assign_builtin_texture": "Adds a procedural texture node to a material; pushes an undo "
    "step. Writes no file.",
    "assign_texture_map": "Loads an image file from disk and links it into a material slot "
    "(adding Normal Map nodes when needed); pushes an undo step. The image file itself "
    "is not modified.",
    # Lighting & world.
    "create_light": "Creates a light object in the active scene; pushes an undo step. "
    "Writes no file.",
    "configure_light": "Modifies an existing light's properties; pushes an undo step. "
    "Writes no file.",
    "set_world_background": "Changes the scene world's background (color, sky, or HDRI image); "
    "pushes an undo step. Loads an HDRI file from disk when given; the file itself is "
    "not modified.",
    # Camera.
    "create_camera": "Creates a camera object in the active scene; pushes an undo step. "
    "Writes no file.",
    "set_active_camera": "Changes which camera renders the scene; pushes an undo step. "
    "Creates or deletes nothing.",
    "camera_look_at": "Rotates a camera to point at a target location; pushes an undo step. "
    "The target is not moved.",
    # Animation.
    "set_keyframe": "Inserts a keyframe for an object property at a frame; pushes an undo "
    "step. Writes no file.",
    "get_keyframes": "None. Read-only keyframe query. "
    "No Blender state, file, or undo history is changed.",
    "set_timeline_range": "Changes the scene timeline start/end/current frame; pushes an undo "
    "step. Writes no file.",
    "play_animation": "Starts or stops animation playback in the Blender session; changes "
    "playback state only, not scene data. Writes no file.",
    "configure_render_settings": "Changes scene render settings (engine, samples, resolution); "
    "pushes an undo step. Renders nothing by itself.",
    "render_frame": "Renders the current frame and writes the image file to output_path; "
    "does not modify scene data. Pushes no undo step.",
    "render_animation": "Renders a frame sequence and writes image files to output_dir; does "
    "not modify scene data.",
    "generate_views": "Renders orthographic preview images to disk; creates temporary "
    "cameras/lights and removes them afterwards. Scene cameras and lights are unchanged.",
    # History.
    "undo": "Moves the Blender undo stack one step back, reverting the last mutation. "
    "Writes no file.",
    "redo": "Moves the Blender undo stack one step forward, re-applying the last undone "
    "mutation. Writes no file.",
    # Motion infographics (L2).
    "import_svg_curves": "Imports an SVG file from disk as CURVE objects in the scene; pushes "
    "an undo step. The SVG file itself is not modified.",
    "create_grease_strokes": "Creates Grease Pencil v3 strokes in the scene; pushes an undo "
    "step. Writes no file.",
    "create_filled_grease_tween": "Creates animated filled Grease Pencil v3 polygons with "
    "keyframes; pushes an undo step. Writes no file.",
    "create_particle_preset": "Creates a Geometry Nodes LINE/RING instancing setup with "
    "keyframes; pushes an undo step. Writes no file.",
    "create_animated_particle_grid": "Creates an animated Geometry Nodes wave grid of up to 512 "
    "particles; pushes an undo step. Writes no file.",
    "create_unicode_text": "Creates a native TextCurve object (optionally with a local font "
    "file); pushes an undo step. The font file itself is not modified.",
    "create_shaped_text_plane": "Imports a PNG file from disk as a textured plane and packs the "
    "image into the .blend; pushes an undo step. The PNG file itself is not modified.",
    # Interchange / print preparation.
    "export_fbx": "Writes an FBX file to disk; does not modify scene data.",
    "export_gltf": "Writes a glTF (.glb/.gltf) file to disk; does not modify scene data.",
    "set_scene_units": "Changes scene unit system and scale; pushes an undo step. Writes no file.",
    "check_mesh_for_printing": "None. Read-only topology analysis. "
    "No Blender state, file, or undo history is changed.",
    "repair_mesh": "Merges double vertices, fills holes, and recalculates normals on a mesh "
    "(non-destructive cleanup); pushes an undo step. Writes no file.",
    "apply_voxel_remesh": "Replaces mesh geometry with a voxel-remeshed watertight volume; "
    "original UV maps are deleted and detail may be lost. Pushes an undo step.",
    "export_model": "Writes an STL or 3MF file to disk; does not modify scene data.",
    "import_model": "Imports a model file from disk into the scene and selects it; pushes an "
    "undo step. The source file itself is not modified.",
    # Sculpting.
    "enter_sculpt_mode": "Switches a mesh object into Sculpt Mode (mode change only); pushes "
    "an undo step.",
    "exit_sculpt_mode": "Returns the active object from Sculpt Mode to Object Mode; pushes an "
    "undo step.",
    "set_dyntopo": "Enables or disables Dynamic Topology for the active sculpt object; "
    "pushes an undo step. Mesh geometry is unchanged by the toggle itself.",
    "apply_sculpt_smooth": "Applies Laplacian smoothing to a whole mesh, changing vertex "
    "positions; pushes an undo step. Writes no file.",
    "sculpt_inflate": "Displaces mesh vertices along their normals (inflate/deflate); pushes "
    "an undo step. Writes no file.",
    "sculpt_grab": "Moves vertices near a 3D location by an offset vector with cosine "
    "falloff; pushes an undo step. Writes no file.",
    "symmetrize_mesh": "Overwrites one half of a mesh with the mirrored other half; pushes an "
    "undo step. Enters and exits Sculpt Mode automatically.",
    "clear_sculpt_mask": "Zeroes the sculpt mask attribute of a mesh; pushes an undo step. "
    "Mesh geometry is unchanged.",
    "invert_sculpt_mask": "Inverts the sculpt mask attribute of a mesh (1.0 - value); pushes "
    "an undo step. Mesh geometry is unchanged.",
    # Design rules — answered locally from data/design-rules.json.
    "check_design": "None. Read-only lookup in the local design-rules JSON file. "
    "No Blender state, file, or undo history is changed.",
    "get_design_rules": "None. Read-only lookup in the local design-rules JSON file. "
    "No Blender state, file, or undo history is changed.",
    "list_design_topics": "None. Read-only listing of local design-rule topics. "
    "No Blender state, file, or undo history is changed.",
}

# ---------------------------------------------------------------------------
# Disambiguation lines (one per advertised tool): when to use this tool
# instead of its nearest neighbours.
# ---------------------------------------------------------------------------
DISAMBIGUATION: dict[str, str] = {
    "help": "Use help first to read the provider contract and guide (single-word name "
    "is a documented exception to the domain_action naming rule; see the Tool Guide "
    "naming note). For live state use system_status; for the machine-readable "
    "capability map use system_capabilities. Pass tool_filter to narrow the "
    "returned tool catalog by name substring.",
    "system_status": "Use system_status for liveness and addon reachability. For the "
    "capability map use system_capabilities; for the full guide use help.",
    "system_capabilities": "Use system_capabilities as a machine-readable preflight before "
    "mutating tools. For a human-readable guide use help; for liveness use "
    "system_status. Pass tool_filter to return only capabilities whose names "
    "contain the substring.",
    "reconcile_operation": "Use reconcile_operation after a mutation timed out or disconnected, "
    "to resolve or acknowledge its receipt. For a plain receipt lookup use "
    "operation_status; to run a new mutation call the mutation tool itself.",
    "operation_status": "Use operation_status to read the cached receipt of an operation ID. To "
    "resolve an uncertain outcome after a timeout use reconcile_operation with "
    "action='resolve' and verified evidence.",
    "document_new": "Use document_new to start from an empty document in memory. To open an "
    "existing file use document_open; to inspect the current file use document_info.",
    "document_open": "Use document_open to load an existing .blend from disk. To start empty "
    "use document_new; to save the current file use document_save or document_save_as.",
    "document_info": "Use document_info to read the current document's identity and save state. "
    "To change the document use document_new, document_open, document_save, or "
    "document_save_as.",
    "document_save": "Use document_save only when the document already has a path. For a first "
    "save or a new path use document_save_as; to inspect save state use document_info.",
    "document_save_as": "Use document_save_as to write the document to a new path. To overwrite "
    "the existing path use document_save; to inspect save state use document_info.",
    "document_close": "Use document_close to reset to an empty unsaved file without quitting "
    "Blender. There is no tool to quit the Blender process — close Blender itself; "
    "to start a new document use document_new.",
    "object_list": "Use object_list to enumerate scene objects (optionally filtered by type "
    "or collection). To fetch one object by name use object_get; to count without "
    "listing use object_count.",
    "object_get": "Use object_get for one object by exact name. To list many use object_list; "
    "to count use object_count; for scene-level metadata use get_scene_info.",
    "object_count": "Use object_count when only counts are needed. To list objects use "
    "object_list; to fetch one object use object_get.",
    "organization_list": "Use organization_list for the collection hierarchy of the active "
    "scene. For the raw collection tree use get_collections; to list scene objects "
    "use object_list.",
    "object_move": "Use object_move for a relative WORLD-space XYZ move. For absolute "
    "position/rotation/scale edits use transform_object; to move several objects at "
    "once use batch_transform.",
    "object_rotate": "Use object_rotate for a relative WORLD-space Euler rotation about the "
    "object origin. For absolute rotation use transform_object; to rotate several "
    "objects at once use batch_transform.",
    "object_scale": "Use object_scale to multiply LOCAL-axis scale channels. For absolute scale "
    "use transform_object; to scale several objects at once use batch_transform.",
    "get_scene_info": "Use get_scene_info for scene-level metadata. For one object's details "
    "use get_object_info or object_get; to list objects use object_list.",
    "get_object_info": "Use get_object_info for detailed info on one object. For a lighter "
    "lookup use object_get; for scene metadata use get_scene_info.",
    "get_distance": "Use get_distance to measure between two objects. For object details use "
    "get_object_info; for printability checks use check_mesh_for_printing.",
    "get_viewport_screenshot": "Use get_viewport_screenshot to capture what the 3D viewport shows. "
    "For rendered images use render_frame; for orthographic previews use "
    "generate_views.",
    "create_collection": "Use create_collection to add a new collection. To move objects into it "
    "use move_to_collection; to list collections use get_collections.",
    "set_active_collection": "Use set_active_collection to choose where new objects land. To "
    "create the collection first use create_collection; to move existing objects use "
    "move_to_collection.",
    "move_to_collection": "Use move_to_collection to re-parent existing objects. To choose the "
    "default collection for new objects use set_active_collection; to list "
    "collections use get_collections.",
    "get_collections": "Use get_collections for the raw collection hierarchy. For the "
    "active-scene organization view use organization_list; to list objects use "
    "object_list.",
    "remove_collection": "Use remove_collection to delete a collection (and optionally its "
    "contents). To hide a collection instead use set_collection_visibility; to delete "
    "one object use delete_object.",
    "duplicate_collection": "Use duplicate_collection to copy a whole collection hierarchy. To "
    "duplicate one object use duplicate_object; to duplicate the selection use "
    "duplicate_selection.",
    "set_collection_visibility": "Use set_collection_visibility to hide/show a collection in "
    "viewport/render. To hide one object use set_object_visibility; to delete a "
    "collection use remove_collection.",
    "create_cube": "Use create_cube for a cube mesh. For another primitive use its dedicated "
    "create_* tool (create_sphere, create_cylinder, ...); for a parametric catch-all "
    "use create_primitive.",
    "create_cylinder": "Use create_cylinder for a cylinder mesh. For another primitive use its "
    "dedicated create_* tool; for a parametric catch-all use create_primitive.",
    "create_icosphere": "Use create_icosphere for an icosphere mesh. For a UV sphere use "
    "create_sphere; for a parametric catch-all use create_primitive.",
    "create_sphere": "Use create_sphere for a UV sphere mesh. For an icosphere use "
    "create_icosphere; for a parametric catch-all use create_primitive.",
    "create_cone": "Use create_cone for a cone mesh. For another primitive use its dedicated "
    "create_* tool; for a parametric catch-all use create_primitive.",
    "create_torus": "Use create_torus for a torus mesh. For another primitive use its dedicated "
    "create_* tool; for a parametric catch-all use create_primitive.",
    "create_plane": "Use create_plane for a flat plane mesh. For a custom flat outline use "
    "create_polygon; for a parametric catch-all use create_primitive.",
    "create_text": "Use create_text for editable 3D FONT text (legends, labels). For "
    "styled/multiline Latin/Vietnamese text use create_unicode_text; for "
    "shaped-script text as an image use create_shaped_text_plane; to convert text to "
    "mesh use convert_to_mesh.",
    "create_empty": "Use create_empty for an Empty (instancing root, rigging anchor). For "
    "visible geometry use a create_* mesh tool; for grouping objects use "
    "create_collection.",
    "create_primitive": "Use create_primitive as the parametric catch-all when the shape is "
    "chosen at runtime. When the shape is known, prefer the dedicated create_cube / "
    "create_sphere / ... tool.",
    "create_watertight_plate": "Use create_watertight_plate for printable flat parts with "
    "holes/engraving instead of create_polygon + boolean_operation, whose cutouts "
    "often go non-manifold. For a plain flat outline without holes use create_polygon.",
    "create_polygon": "Use create_polygon for a flat mesh from exact vertex coordinates. For a "
    "watertight printable plate with holes use create_watertight_plate; for curves use "
    "create_curve.",
    "create_curve": "Use create_curve for editable 2D/3D splines and true-arc profiles. For a "
    "flat filled mesh use create_polygon; to read sketched curves back use "
    "extract_sketch; run convert_to_mesh before booleans or export.",
    "extract_sketch": "Use extract_sketch to dump sketched CURVE/grease-pencil geometry as JSON "
    "for offline fitting. To create curves use create_curve; to read object data use "
    "object_get.",
    "apply_modifier": "Use apply_modifier to ADD a live modifier — it does not bake it. To bake "
    "all modifiers use apply_all_modifiers; to remove one use remove_modifier; to "
    "copy one use copy_modifier.",
    "remove_modifier": "Use remove_modifier to drop a modifier from an object. To bake it "
    "instead use apply_all_modifiers; to add one use apply_modifier.",
    "copy_modifier": "Use copy_modifier to copy a modifier onto other objects. To add a fresh "
    "modifier use apply_modifier; to bake use apply_all_modifiers.",
    "boolean_operation": "Use boolean_operation to cut/join with another object or a whole "
    "collection. For printable flat plates with holes prefer create_watertight_plate; "
    "run apply_transforms first when scales are non-unit.",
    "duplicate_object": "Use duplicate_object to copy one object with optional rename/move/"
    "modifier-strip in the same call. To copy the whole selection use "
    "duplicate_selection; to copy a collection use duplicate_collection.",
    "duplicate_selection": "Use duplicate_selection to copy everything currently selected. To "
    "copy one named object use duplicate_object; to copy a collection use "
    "duplicate_collection.",
    "transform_object": "Use transform_object for absolute position/rotation/scale edits (bulk "
    "via pattern). For relative single-object moves use object_move / object_rotate / "
    "object_scale; for different transforms per object use batch_transform.",
    "set_object_dimensions": "Use set_object_dimensions to set exact world-space bounding-box "
    "size in meters, rotation-safe. For relative scaling use object_scale; for "
    "absolute transforms use transform_object.",
    "apply_all_modifiers": "Use apply_all_modifiers to permanently bake every modifier into mesh "
    "data. To add a modifier use apply_modifier; to remove one without baking use "
    "remove_modifier.",
    "batch_transform": "Use batch_transform when each object needs different "
    "position/rotation/scale. For one object use object_move / object_rotate / "
    "object_scale or transform_object; for the same transform on many use "
    "transform_object with a pattern.",
    "apply_transforms": "Use apply_transforms to bake location/rotation/scale into vertex data "
    "(needed before booleans/joins with non-unit scale). To change transforms without "
    "baking use transform_object.",
    "select_objects": "Use select_objects only when a later step genuinely needs a selection. "
    "Most tools accept names/patterns directly — prefer passing 'pattern' to "
    "create_material / assign_material / batch_transform instead of select-then-assign.",
    "select_by_pattern": "Use select_by_pattern to select by name pattern when a selection is "
    "genuinely needed. Prefer passing 'pattern' directly to create_material / "
    "assign_material / batch_transform; to select one object use select_objects.",
    "select_by_collection": "Use select_by_collection to select a collection's objects. To move "
    "them use move_to_collection; to select by name use select_objects.",
    "invert_mesh_selection": "Use invert_mesh_selection to invert mesh-component selection inside "
    "an object. For object-level selection use select_objects; for mesh edits use "
    "extrude_mesh / inset_faces / shear_mesh.",
    "circular_array": "Use circular_array for radial/ring arrangements. For a linear array use "
    "create_and_array; for random placement use random_distribute.",
    "join_objects": "Use join_objects to merge objects into one. To split a mesh apart use "
    "separate_loose_parts; to duplicate use duplicate_object.",
    "create_and_array": "Use create_and_array to create a primitive with a linear Array "
    "modifier. For a circular arrangement use circular_array; for random copies use "
    "random_distribute.",
    "random_distribute": "Use random_distribute for random copies within a ring or volume. For a "
    "regular circular pattern use circular_array; for a linear array use "
    "create_and_array.",
    "extrude_mesh": "Use extrude_mesh to extrude mesh vertices/edges/faces. For insetting "
    "faces use inset_faces; for shearing use shear_mesh; for smoothing use "
    "apply_sculpt_smooth.",
    "inset_faces": "Use inset_faces to inset faces (e.g. walls from floors). For extrusion use "
    "extrude_mesh; for shearing use shear_mesh.",
    "shear_mesh": "Use shear_mesh to shear mesh geometry (e.g. sloped roofs). For extrusion "
    "use extrude_mesh; for insetting use inset_faces.",
    "delete_object": "Use delete_object to delete objects by name or pattern. To hide instead "
    "use set_object_visibility; to split a mesh use separate_loose_parts.",
    "set_object_visibility": "Use set_object_visibility to hide/show an object in "
    "viewport/render. To hide a whole collection use set_collection_visibility; to "
    "delete use delete_object.",
    "convert_to_mesh": "Use convert_to_mesh to turn Text/Curve objects into meshes before "
    "joining or booleans. To create mesh directly use a create_* tool; to read a "
    "curve back use extract_sketch.",
    "separate_loose_parts": "Use separate_loose_parts to split a mesh's disconnected shells into "
    "objects (e.g. after a boolean cut). To merge objects use join_objects; to delete "
    "one piece use delete_object.",
    "unwrap_mesh": "Use unwrap_mesh for a full UV unwrap of a mesh. For angle-based island "
    "projection use smart_project; to assign a texture afterwards use "
    "assign_texture_map.",
    "smart_project": "Use smart_project for angle-based Smart UV projection. For a standard "
    "unwrap use unwrap_mesh; to assign a texture afterwards use assign_texture_map.",
    "create_material": "Use create_material to create (and optionally assign in one call) a "
    "material. To assign an existing material use assign_material; to edit its "
    "properties use set_material_properties.",
    "assign_material": "Use assign_material to assign an existing material to objects. To "
    "create a new material use create_material; to edit properties use "
    "set_material_properties.",
    "set_material_properties": "Use set_material_properties to edit an existing material's "
    "properties. To create one use create_material; to add nodes use add_shader_node.",
    "add_shader_node": "Use add_shader_node to add a node to a material's node tree. To link "
    "nodes use connect_shader_nodes; to add a procedural texture use "
    "assign_builtin_texture.",
    "connect_shader_nodes": "Use connect_shader_nodes to link two shader-node sockets. To add a "
    "node use add_shader_node; to assign an image texture use assign_texture_map.",
    "assign_builtin_texture": "Use assign_builtin_texture for a Blender built-in procedural "
    "texture. For an image file texture use assign_texture_map; for node work use "
    "add_shader_node.",
    "assign_texture_map": "Use assign_texture_map to load an image file into a material slot. "
    "For a procedural texture use assign_builtin_texture; to edit material properties "
    "use set_material_properties.",
    "create_light": "Use create_light to add a POINT/SUN/SPOT/AREA light. To edit an existing "
    "light use configure_light; for the world background use set_world_background.",
    "configure_light": "Use configure_light to edit an existing light. To create one use "
    "create_light; for the world background use set_world_background.",
    "set_world_background": "Use set_world_background for the scene world (solid color, sky, or "
    "HDRI). For object lights use create_light / configure_light.",
    "create_camera": "Use create_camera to add a camera object. To make it the render camera "
    "use set_active_camera; to aim it use camera_look_at.",
    "set_active_camera": "Use set_active_camera to choose the render camera. To create one use "
    "create_camera; to aim one use camera_look_at.",
    "camera_look_at": "Use camera_look_at to aim a camera at a target. To create one use "
    "create_camera; to make it active use set_active_camera.",
    "set_keyframe": "Use set_keyframe to insert a keyframe for a property. To read keyframes "
    "use get_keyframes; to set the timeline range use set_timeline_range.",
    "get_keyframes": "Use get_keyframes to read an object's keyframes. To insert one use "
    "set_keyframe; to play the animation use play_animation.",
    "set_timeline_range": "Use set_timeline_range to set the timeline start/end/current frame. "
    "To insert a keyframe use set_keyframe; to render the range use render_animation.",
    "play_animation": "Use play_animation to start/stop playback. To render frames use "
    "render_frame / render_animation; to insert keyframes use set_keyframe.",
    "configure_render_settings": "Use configure_render_settings to set engine/samples/resolution. "
    "To render one frame use render_frame; to render the sequence use "
    "render_animation.",
    "render_frame": "Use render_frame to render the current frame to an image file. To render "
    "the sequence use render_animation; for quick orthographic previews use "
    "generate_views.",
    "render_animation": "Use render_animation to render a frame sequence to files. To render one "
    "frame use render_frame; for quick previews use generate_views.",
    "generate_views": "Use generate_views for quick orthographic top/front/side/iso previews "
    "with auto-framed temporary cameras. For a final render use render_frame; to "
    "render with your own camera use set_active_camera + render_frame.",
    "undo": "Use undo to revert the last mutation (single-word name is a documented "
    "exception to the domain_action naming rule; see the Tool Guide naming note). To "
    "re-apply an undone step use redo.",
    "redo": "Use redo only to re-apply the last undone step (single-word name is a "
    "documented exception to the domain_action naming rule; see the Tool Guide naming "
    "note). To revert a mutation use undo.",
    "import_svg_curves": "Use import_svg_curves to import a vetted offline SVG as CURVE objects. "
    "For hand-built curves use create_curve; for model files use import_model.",
    "create_grease_strokes": "Use create_grease_strokes for bounded Grease Pencil v3 strokes. For "
    "an animated filled tween use create_filled_grease_tween; for 3D text use "
    "create_unicode_text.",
    "create_filled_grease_tween": "Use create_filled_grease_tween to animate closed filled Grease "
    "Pencil polygons across held frames (start/end strokes must have identical point "
    "counts). For static strokes use create_grease_strokes.",
    "create_particle_preset": "Use create_particle_preset for a curated LINE/RING Geometry Nodes "
    "instancing preset. For a wave grid use create_animated_particle_grid.",
    "create_animated_particle_grid": "Use create_animated_particle_grid for an animated wave grid "
    "of up to 512 particles. For a LINE/RING preset use create_particle_preset.",
    "create_unicode_text": "Use create_unicode_text for native multiline Latin/Vietnamese "
    "TextCurve. For Arabic/Indic shaping use the offline preprocessor + "
    "create_shaped_text_plane; for plain 3D labels use create_text.",
    "create_shaped_text_plane": "Use create_shaped_text_plane for externally shaped "
    "(HarfBuzz/RAQM) text as an image-backed plane — glyphs are NOT editable. For "
    "editable native text use create_unicode_text or create_text.",
    "export_fbx": "Use export_fbx for DCC interchange to Unreal Engine 5 (FBX, "
    "Blender-native axes; convert on UE5 import). For glTF use export_gltf; for print "
    "formats use export_model.",
    "export_gltf": "Use export_gltf for glTF 2.0 (.glb/.gltf) interchange. For FBX/UE5 use "
    "export_fbx; for print formats use export_model.",
    "set_scene_units": "Use set_scene_units to set scene measurement units/scale (crucial "
    "before print export — slicers expect millimetres). To export use export_model; "
    "to inspect the scene use get_scene_info.",
    "check_mesh_for_printing": "Use check_mesh_for_printing to analyse a mesh for print readiness "
    "(holes, non-manifold, volume). To fix issues use repair_mesh; for design "
    "constraints before modelling use check_design.",
    "repair_mesh": "Use repair_mesh for automated non-destructive mesh cleanup (merge "
    "doubles, fill holes, recalc normals). To analyse first use "
    "check_mesh_for_printing; for a lossy watertight fuse use apply_voxel_remesh.",
    "apply_voxel_remesh": "Use apply_voxel_remesh to fuse overlapping parts into one watertight "
    "volume — lossy, deletes UV maps. For non-destructive cleanup use repair_mesh.",
    "export_model": "Use export_model for print formats (STL/3MF). For DCC interchange use "
    "export_fbx / export_gltf; to import a model use import_model.",
    "import_model": "Use import_model to import STL/OBJ/FBX files. For SVG curves use "
    "import_svg_curves; to export use export_model.",
    "enter_sculpt_mode": "Use enter_sculpt_mode before set_dyntopo or symmetrize_mesh. To leave "
    "Sculpt Mode use exit_sculpt_mode; apply_sculpt_smooth works in Object Mode "
    "without it.",
    "exit_sculpt_mode": "Use exit_sculpt_mode to return to Object Mode after sculpting. To enter "
    "use enter_sculpt_mode.",
    "set_dyntopo": "Use set_dyntopo to toggle Dynamic Topology in Sculpt Mode (requires "
    "enter_sculpt_mode first). For whole-mesh smoothing without Dyntopo use "
    "apply_sculpt_smooth.",
    "apply_sculpt_smooth": "Use apply_sculpt_smooth for whole-mesh Laplacian smoothing (works in "
    "Object Mode, no viewport needed). For targeted sculpting enter Sculpt Mode with "
    "enter_sculpt_mode.",
    "sculpt_inflate": "Use sculpt_inflate to inflate/deflate along normals. For a grab-style "
    "move use sculpt_grab; for smoothing use apply_sculpt_smooth.",
    "sculpt_grab": "Use sculpt_grab to pull/push vertices near a point with cosine falloff. "
    "For uniform inflate/deflate use sculpt_inflate; for smoothing use "
    "apply_sculpt_smooth.",
    "symmetrize_mesh": "Use symmetrize_mesh to mirror one half onto the other (source side "
    "overwrites). Enter Sculpt Mode first with enter_sculpt_mode; for smoothing use "
    "apply_sculpt_smooth.",
    "clear_sculpt_mask": "Use clear_sculpt_mask to zero the sculpt mask. To invert it use "
    "invert_sculpt_mask; mask edits are deterministic attribute writes.",
    "invert_sculpt_mask": "Use invert_sculpt_mask to invert the sculpt mask (1.0 - value). To "
    "clear it use clear_sculpt_mask.",
    "check_design": "Use check_design BEFORE generating geometry, describing the part in "
    "prose. To filter rules by keyword use get_design_rules; to see what the "
    "knowledge base covers use list_design_topics.",
    "get_design_rules": "Use get_design_rules to filter design rules by keyword/topic/unit. To "
    "ask in prose about a part use check_design; to see coverage use "
    "list_design_topics.",
    "list_design_topics": "Use list_design_topics to judge whether the knowledge base can answer "
    "a question before asking. To ask about a part use check_design; to filter rules "
    "use get_design_rules.",
}

# ---------------------------------------------------------------------------
# Parameter descriptions for the 136 parameters the module schemas leave
# undescribed (36 tools). Keyed by tool name, then parameter name. Only
# parameters with an empty description are patched — see
# apply_tdqs_metadata(); an entry whose schema already carries a description
# is skipped, so this table can never silently overwrite authored text.
# Wording avoids "(default: <literal>)" phrasing: tests/test_tool_schemas.py
# requires any prose default to also exist as a JSON-Schema `default` key.
# ---------------------------------------------------------------------------
PARAM_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "object_list": {
        "offset": "Zero-based index of the first object to return in deterministic name order.",
        "limit": "Maximum number of objects to return.",
    },
    "organization_list": {
        "offset": "Zero-based index of the first collection to return in deterministic order.",
        "limit": "Maximum number of collections to return.",
    },
    "object_move": {
        "name": "Exact Blender name of the object to move.",
    },
    "object_rotate": {
        "name": "Exact Blender name of the object to rotate.",
    },
    "object_scale": {
        "name": "Exact Blender name of the object to scale.",
    },
    "get_distance": {
        "object_a": "Exact Blender name of the first object.",
        "object_b": "Exact Blender name of the second object.",
        "mode": "How the distance is measured: CENTER (object origins), VERTICAL "
        "(Z difference only), or HORIZONTAL (XY-plane distance only).",
    },
    "get_viewport_screenshot": {
        "max_size": "Maximum width/height in pixels of the returned screenshot image.",
    },
    "create_primitive": {
        "type": "Primitive shape to create: cube, cylinder, sphere, icosphere, torus, "
        "plane, or cone.",
        "location": "XYZ world position of the new primitive in meters [X, Y, Z].",
        "scale": "XYZ scale factors applied to the new primitive [X, Y, Z].",
        "name": "Name for the new object; an existing object with this name is updated "
        "instead of creating a duplicate.",
        "collection": "Collection to place the new object in.",
    },
    "set_object_dimensions": {
        "object_name": "Exact Blender name of the object to resize.",
        "x": "Target world-space bounding-box size along X in meters.",
        "y": "Target world-space bounding-box size along Y in meters.",
        "z": "Target world-space bounding-box size along Z in meters.",
    },
    "batch_transform": {
        "transforms": "List of per-object transforms; each entry needs object_name and may "
        "set location, rotation (Euler degrees), and scale.",
    },
    "create_material": {
        "name": "Name of the material to create.",
        "preset": "Built-in look to start from: glass, metal, plastic, concrete, wood, "
        "rubber, or emission variants.",
        "roughness": "Surface roughness from 0 (mirror-smooth) to 1 (fully diffuse).",
        "metallic": "Metallic factor from 0 (dielectric) to 1 (metal).",
        "transmission": "Transmission factor from 0 (opaque) to 1 (fully transmissive, "
        "glass-like).",
        "ior": "Index of refraction used for transmission (glass is about 1.45).",
        "emission_color": "Emission colour as a hex string like #FF8800.",
        "emission_strength": "Emission strength multiplier; 0 means no emission.",
        "alpha": "Opacity from 0 (fully transparent) to 1 (fully opaque).",
        "object_names": "Objects to assign the new material to, by exact Blender name.",
        "slot_index": "Material slot index to assign into on each target object.",
    },
    "assign_material": {
        "material_name": "Exact name of the existing material to assign.",
        "object_names": "Objects to assign the material to, by exact Blender name.",
        "slot_index": "Material slot index to assign into on each target object.",
    },
    "set_material_properties": {
        "material_name": "Exact name of the material to modify.",
        "base_color": "New base colour as a hex string like #FF0000.",
        "metallic": "New metallic factor from 0 (dielectric) to 1 (metal).",
        "roughness": "New roughness from 0 (mirror-smooth) to 1 (fully diffuse).",
        "emission_color": "New emission colour as a hex string like #FF8800.",
        "emission_strength": "New emission strength multiplier; 0 means no emission.",
        "alpha": "New opacity from 0 (fully transparent) to 1 (fully opaque).",
        "transmission": "New transmission factor from 0 (opaque) to 1 (fully transmissive).",
    },
    "add_shader_node": {
        "material_name": "Exact name of the material whose node tree gains the node.",
        "node_type": "Blender shader node type to add (e.g. ShaderNodeBsdfPrincipled).",
        "location": "Node-editor position [X, Y] where the new node is placed.",
    },
    "connect_shader_nodes": {
        "material_name": "Exact name of the material whose node tree is linked.",
        "from_node": "Name of the source node in the material's node tree.",
        "from_socket": "Name of the output socket on the source node.",
        "to_node": "Name of the destination node in the material's node tree.",
        "to_socket": "Name of the input socket on the destination node.",
    },
    "assign_builtin_texture": {
        "material_name": "Exact name of the material receiving the procedural texture.",
        "texture_type": "Built-in procedural texture type to apply (e.g. Noise, Voronoi, Wave).",
    },
    "assign_texture_map": {
        "material_name": "Exact name of the material receiving the image texture.",
    },
    "create_light": {
        "name": "Name for the new light object.",
        "location": "XYZ world position of the new light in meters [X, Y, Z].",
        "energy": "Light energy/intensity in watts (area/point/spot) or strength (sun).",
    },
    "configure_light": {
        "light_name": "Exact Blender name of the light to modify.",
        "energy": "New light energy/intensity.",
    },
    "create_camera": {
        "name": "Name for the new camera object.",
        "location": "XYZ world position of the new camera in meters [X, Y, Z].",
    },
    "set_active_camera": {
        "camera_name": "Exact Blender name of the camera to make the scene's active render camera.",
    },
    "camera_look_at": {
        "camera_name": "Exact Blender name of the camera to aim.",
        "target_location": "XYZ world point the camera should point at [X, Y, Z].",
    },
    "set_keyframe": {
        "object_name": "Exact Blender name of the object to keyframe.",
        "property_path": "Property path to keyframe (e.g. location, rotation_euler, scale, "
        "or a data path).",
        "frame": "Timeline frame number the keyframe is inserted at.",
        "value": "Value to store in the keyframe, as a list of numbers matching the property.",
    },
    "get_keyframes": {
        "object_name": "Exact Blender name of the object whose keyframes are listed.",
    },
    "set_timeline_range": {
        "start_frame": "First frame of the timeline range.",
        "end_frame": "Last frame of the timeline range.",
        "current_frame": "Frame to set as the current frame.",
    },
    "play_animation": {
        "play": "True to start playback, false to stop it.",
    },
    "configure_render_settings": {
        "engine": "Render engine: CYCLES or BLENDER_EEVEE_NEXT.",
        "samples": "Samples per pixel for the render.",
        "resolution_x": "Render output width in pixels.",
        "resolution_y": "Render output height in pixels.",
    },
    "render_frame": {
        "output_path": "File path the rendered frame image is written to.",
    },
    "render_animation": {
        "start_frame": "First frame of the sequence to render.",
        "end_frame": "Last frame of the sequence to render.",
        "output_dir": "Directory the rendered frame images are written to.",
    },
    "import_svg_curves": {
        "filepath": "Path to the vetted offline SVG file to import (inside an allow-root).",
        "prefix": "Name prefix applied to the imported CURVE objects.",
        "target_width": "Width in meters the imported artwork is scaled to.",
        "location": "XYZ world position for the imported curves [X, Y, Z].",
    },
    "create_grease_strokes": {
        "name": "Name for the new Grease Pencil object.",
        "strokes": "List of strokes; each stroke is a list of 2D/3D points ([X, Y] or "
        "[X, Y, Z]), 2 to 256 strokes.",
        "color": "Stroke colour as a hex string like #000000.",
        "radius": "Stroke radius in meters.",
        "start_frame": "First frame the strokes are held from.",
        "end_frame": "Last frame the strokes are held to.",
        "steps": "Number of interpolation steps between held frames for progressive reveal.",
    },
    "create_filled_grease_tween": {
        "name": "Name for the new Grease Pencil object.",
        "start_strokes": "Start-frame strokes; each stroke is a list of points, with the same "
        "point count as end_strokes.",
        "end_strokes": "End-frame strokes; each stroke is a list of points, with the same "
        "point count as start_strokes.",
        "start_frame": "First frame of the tween.",
        "end_frame": "Last frame of the tween.",
        "steps": "Number of interpolation steps between start and end frames.",
        "fill_color": "Fill colour of the polygons as a hex string.",
        "outline_color": "Outline colour of the polygons as a hex string.",
        "radius": "Stroke radius in meters.",
        "easing": "Interpolation easing: LINEAR or SMOOTHSTEP.",
    },
    "create_particle_preset": {
        "name": "Name for the new particle preset object.",
        "mode": "Preset layout: LINE (particles along a line) or RING (particles around a circle).",
        "count": "Number of particle instances.",
        "radius": "Particle instance radius in meters.",
        "color": "Particle colour as a hex string.",
        "start": "Start point of the LINE layout, or ring centre, as [X, Y, Z].",
        "end": "End point of the LINE layout as [X, Y, Z].",
        "ring_radius": "Radius of the RING layout in meters.",
        "frame_start": "First frame of the ring rotation keyframes.",
        "frame_end": "Last frame of the ring rotation keyframes.",
    },
    "create_animated_particle_grid": {
        "name": "Name for the new particle grid object.",
        "rows": "Number of particle rows in the grid.",
        "columns": "Number of particle columns in the grid.",
        "spacing": "Distance between neighbouring particles in meters.",
        "amplitude": "Wave displacement amplitude in meters.",
        "particle_radius": "Radius of each particle instance in meters.",
        "color": "Particle colour as a hex string.",
        "start_frame": "First frame of the wave animation.",
        "end_frame": "Last frame of the wave animation.",
    },
    "create_unicode_text": {
        "name": "Name for the new text object.",
        "text": "Text content; multiline Latin/Vietnamese, NFC-normalised.",
        "size": "Text size in meters.",
        "tracking": "Letter-spacing multiplier (1 is normal spacing).",
        "line_spacing": "Line-spacing multiplier (1.2 is single-spaced text).",
        "align": "Text alignment: LEFT, CENTER, RIGHT, or JUSTIFY.",
        "color": "Text colour as a hex string.",
        "location": "XYZ world position of the text object [X, Y, Z].",
        "font_path": "Path to a local font file inside an allow-root; omit for the default font.",
    },
    "create_shaped_text_plane": {
        "name": "Name for the new textured plane object.",
        "png_path": "Path to the pre-shaped transparent PNG to import (inside an allow-root).",
        "width": "Width of the plane in meters; height follows the PNG aspect ratio.",
        "location": "XYZ world position of the plane [X, Y, Z].",
    },
    "export_fbx": {
        "apply_scale": "FBX scale handling: FBX_SCALE_NONE, FBX_SCALE_UNITS, "
        "FBX_SCALE_CUSTOM, or FBX_SCALE_ALL.",
    },
    "export_gltf": {
        "export_materials": "How materials are exported: EXPORT (full), PLACEHOLDER, or NONE.",
    },
}


def apply_tdqs_metadata(
    tools: list[types.Tool],
    is_mutation_tool: Callable[[str], bool],
) -> list[types.Tool]:
    """Apply the TDQS metadata layer to an advertised tool list.

    Appends ``Side-effects:`` + ``Disambiguation:`` lines to every tool
    description, attaches ``ToolAnnotations(readOnlyHint=True)`` to read-only
    tools (mutation tools carry no ``readOnlyHint``), and fills undescribed
    parameters from :data:`PARAM_DESCRIPTIONS`. Returns new ``Tool``
    instances; the input list is left untouched. The classifier is injected
    (not imported) so this module stays importable without
    ``tools/__init__.py``.
    """
    out: list[types.Tool] = []
    for tool in tools:
        desc = tool.description or ""
        lines = [desc.rstrip()]
        side_effects = SIDE_EFFECTS.get(tool.name)
        if side_effects is not None:
            lines.append(f"Side-effects: {side_effects}")
        disambiguation = DISAMBIGUATION.get(tool.name)
        if disambiguation is not None:
            lines.append(f"Disambiguation: {disambiguation}")
        new_schema: dict = dict(tool.inputSchema or {})
        props: dict = dict(new_schema.get("properties") or {})
        for pname, pdesc in PARAM_DESCRIPTIONS.get(tool.name, {}).items():
            old = props.get(pname)
            if not isinstance(old, dict):
                continue
            if (old.get("description") or "").strip():
                continue  # never overwrite an authored description
            props[pname] = {**old, "description": pdesc}
        new_schema["properties"] = props
        update: dict = {"description": "\n".join(lines), "inputSchema": new_schema}
        if not is_mutation_tool(tool.name):
            update["annotations"] = types.ToolAnnotations(readOnlyHint=True)
        out.append(tool.model_copy(update=update))
    return out
