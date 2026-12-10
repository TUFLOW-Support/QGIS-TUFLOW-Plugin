### Description

This tool enforces embankments along streams without blocking part of the channel or adding extra area, as can happen with 2d\_zsh breaklines.

It creates 2d\_zsh polygons (shape\_options = MAX) and points that TUFLOW applies as a TIN. The polygons raise the grid cell edges on the landward side of each breakline, so the channel is not blocked where the grid cells are coarse compared with the channel flow width.

Inputs: breaklines (any number), a 2d\_zsh point layer with elevation points snapped to the breaklines, stream points or lines identifying the streamside of each breakline, and the grid check cell polygons.

Breakline vertices without a snapped point can be given elevations interpolated between the snapped points (beyond the first/last snapped point, that point's elevation is held) and are then treated like snapped points. The polygons can be densified to a maximum vertex spacing afterwards; the new vertices get no elevation points, so their elevations are interpolated between known points.

Messages are written to a messages point layer when any occur. Use the 'label' field to label the points. The message level sets the least severe level written (ERROR is always written); DEBUG adds a trace of the search for the matching polygon end. Errors found before processing stop the run without creating 2d\_zsh output.

### Parameters

1. **Breaklines:** The breakline layer(s) for the embankments to be raised.
2. **Breakline elevation points (2d\_zsh points):** A 2d\_zsh point layer with elevation points snapped to the breaklines.
3. **Stream locations (points or lines):** Points or lines used to identify the streamside of each breakline.
4. **Stream search tolerance:** The maximum distance between a breakline and the nearest stream vertex.
5. **Grid check cells:** The grid check cell polygons.
6. **Raise polygon width buffer:** The distance the raise polygons are buffered by.
7. **Interpolate elevations at breakline vertices:** If checked, breakline vertices without a snapped point are given interpolated elevations.
8. **Maximum polygon vertex spacing (0 = no densifying):** The maximum spacing between vertices of the output polygons. Set to 0 to not densify.
9. **Add 'location' field to output points:** If checked, a 'location' field is added to the output points describing where each point was placed.
10. **Message level (includes more severe levels):** The least severe level of message written to the messages layer (ERROR, WARNING, CHECK or DEBUG).
11. **2d\_zsh polygons:** The output polygon layer (shape\_options = MAX).
12. **2d\_zsh points:** The output point layer.
13. **Messages (written only if there are messages):** The output messages point layer. Not created if there are no messages.
