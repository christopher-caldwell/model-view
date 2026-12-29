# Inspection experiments

These controls are under evaluation. The local checkout serves them after rebuilding the viewer and reopening the panel.

## Everyday view

Use the stacked layers icon to open **View tools**. The selector at the top of the temporary controls switches tools. **Done** or Escape returns to the model. Orbit remains available. The original assembly, history, selection and unsent note stay intact. Inspection shows the complete model at rest, including temporarily hidden parts. It pauses playback and follows new edits again when closed.

Open the version badge to undo, redo, compare edits or revisit history. In a chat panel, select two points with Shift-click and choose **Measure** for a dimension line. The line follows the shown positions. Text in the measurement card uses rest coordinates.

## Review tools

- **Compare** uses the displayed edit as the destination. Choose another edit as the baseline. Before and After share a camera. Changes shows green additions and red removals for each placed solid with a matching instance ID. Movement counts as removal and addition. Renaming an instance can do the same. Volumes are sums over parts and can count overlapping volumes more than once. This is a tessellated approximation. Open surfaces or oversized differences may be skipped. Check the incomplete count and use Before and After when needed.
- **Section** clips the display at an adjustable world coordinate. Flip retains the opposite side. Cut fills assume closed surfaces. Open or inconsistent meshes can show incorrect fills. This is a visual tool only.
- **Explode** spreads the parts by their centers or along one axis. The order is illustrative and does not describe disassembly.
- **Parts** filters the instance list. Choose a part to isolate it. If it has named sections, choose a section from the dropdown. Show context brings back the surroundings in translucent material. Choose the part again to reset.
- **Motion** scrubs one turn or outward stroke of the selected drive. Drag that part horizontally or use the slider. All drives use the same clock. Choose an opposing part in larger models. **Check pose** measures the displayed instant. **Check travel** samples the pair at 41 positions. It stops at the sample preceding the first detected solid overlap, or at the start if already overlapping. Unlock travel to inspect beyond the stop. Otherwise it shows the closest sampled gap. Open meshes cannot establish solid overlap. Positions between samples and other pairs remain unchecked. Regular playback ignores this temporary limit.
- **Stress** and **Photo overlays** appear only with local evidence for the displayed edit. Stress colors use the tetrahedron behind each surface triangle. The scale runs to the global maximum, which may be internal. The slider exaggerates the computed displacement for display. Loads shows the undeformed part with fixed and loaded surfaces. This is a linear screening calculation with no safety rating.

## Export review

**Check geometry & overhangs** considers six axis-aligned orientations in the source export frame. An alternative means less steep downward area and some flat bed contact. It is a hint only. It does not account for bridges, print strength, packing, or stability and never reorients a part.

For a configured Bambu Studio project, **Test slice** creates a temporary native project and invokes the local CLI. The viewer checks part names, skipped parts, outside flags and nonempty plate toolpaths. Time, material and support use come from that run. The operation can take time and blocks this local panel's other requests while running. The panel retains the last tested unsliced project in memory. **Save tested layout** saves those same bytes. Changing the selection or settings clears that choice. Temporary toolpaths are discarded. No job is sent to a printer.
