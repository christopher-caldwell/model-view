# Assembly and source layout

Start with an imported set or a generated design. The viewer only offers the two views after an assembly has been defined. Import alone leaves files in their inspection layout. File spacing does not imply a mechanical relationship.

**Assembly** shows the placed parts. **Source layout** shows the original scene, including the spacing used to display separate files. Neither view is a slicer bed preview. Switching keeps the same viewing direction, relative pan and zoom, hidden parts and note text. It stops playback. Numbered markers follow their original part-local points.

In Smaller Talk, Shift-click two distinct components in Assembly and choose **Check fit**. **Check at rest** resets playback first. The check uses both whole meshes, even if a smaller feature is selected. Amber markers show a closest pair of points when available. Red highlights intersecting volume through the surfaces. A zero surface gap can also indicate contact. The tool reports unknown volume if the mesh cannot establish a solid. Intersections above 30,000 triangles show a number without the overlay. All results are mesh estimates. A static check cannot establish retention, tolerance, strength or full-motion clearance.

## Agent interface

Use the same prefix as [other model commands](integration.md). Run `layout N` for part IDs, local axis-aligned bounds, source pose, current pose and current world bounds in millimeters. For large inputs this avoids passing the mesh through the conversation. A local point is relative to the mesh coordinates, which may already include the rotation baked into an imported file.

Write the requested changes to a JSON file. Each key is one exact instance ID. The following example fits the [roller fixture](../examples/roller.py) when the bracket, roller and axle are imported together in that order.

```json
{
  "1-bracket": {"originMm": [0, 0, 0]},
  "2-roller": {
    "rotationDeg": [0, 90, 0],
    "anchorMm": [0, 0, 0],
    "target": "1-bracket",
    "targetMm": [0, 0, 24]
  },
  "3-axle": {"rotationDeg": [0, 90, 0], "originMm": [0, 0, 24]}
}
```

Rotations are absolute right-handed angles in degrees applied about fixed X, then Y, then Z. Translation follows rotation. An anchor matches a local point to a target part’s local point after placement. An optional `offsetMm` is in world axes. The current orientation remains when omitted. A point match alone cannot determine orientation. References within the same request resolve in dependency order. Cycles and unknown IDs fail before any edit. Omitted instances retain their poses.

1. Run `compose --base N --file poses.json --preview`. Verify origins, bounds, orientation and which IDs would change. Preview writes nothing.
2. Run `compose --base N --file poses.json --note "Seat roller and align axle"` and check `layout M` at the returned edit. A stale base fails.
3. When requested, use `analyze clearance M 1-bracket 3-axle`. Measurement, clearance, change comparisons and photo overlays use the assembly. Loads in the structural solver remain part-local.
4. Use ordinary undo, redo or restore to revisit previous placements. An explicit `compose --base M --reset` removes the assembly in a new edit. Viewing a layout never saves or publishes it.

Resolved placements are snapshots. They do not create persistent CAD joints or constraints. Changes to an anchor do not drag other parts along. Geometry saves keep poses when instance IDs and shape IDs are stable. Recheck fit after changes. When identities change, supply a complete top-level `assembly` object in the scene, keyed by the new IDs, each with `originMm` and `rotationDeg`. The original mesh, pose map and edit ID are distinct. Use the edit and model IDs together, never a mesh hash alone.

A selection carries `localMm`, the active `layout`, and the point in that view under the legacy field `assemblyMm`. On composed models use `sourceMm` and `assembledMm` for explicit coordinates. Camera axes refer to the view in which the annotation was made. Original recovery, part exports and preflight use the source geometry regardless of the active view.
