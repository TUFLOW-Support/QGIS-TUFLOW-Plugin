"""
Enforce stream embankments - 2d_zsh polygons and points.

For each breakline:
  1.  Find the nearest stream vertex (within tolerance) to identify the
      streamside of the breakline.
  1b. Optionally assign elevations to breakline vertices that have no
      snapped point: linear by chainage between snapped points, or the
      nearest end point's elevation beyond the first/last snapped point.
  2a. Dissolve grid check cells intersecting the breakline.
  2b. Remove the streamside area (one-sided buffer of the extended
      breakline) and parts not attached to the breakline.
  2c. Trim each end perpendicular to the breakline.
  2d. Buffer with flat caps and mitred joins.
  3.  Copy the breakline points to the nearest polygon vertex and to the
      matching position on the opposite side; insert vertices there.
  3b. Optionally densify the polygon to a maximum vertex spacing (new
      vertices get no elevation points).
  4.  Write polygons (shape_options = MAX) and points to 2d_zsh outputs.
"""

# QGIS_VERSION>=33600

import bisect
import math
import os

from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
    Qgis,
    QgsFeature,
    QgsFeatureRequest,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterDistance,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterNumber,
    QgsRectangle,
    QgsSpatialIndex,
)

from tuflow.compatibility_routines import Path, QT_DOUBLE, QT_LONG_LONG, QT_STRING


# In layer units.
SNAP_TOLERANCE = 0.001

# When no stream vertex is within tolerance, search this many times
# further so the message can report the nearest distance.
STREAM_SEARCH_EXPANSION = 10.0

# End cap vertices must lie within this fraction of the cell size of
# the end cut line (perpendicular to the breakline at its endpoint).
END_CAP_FRACTION = 0.5

LOCATION_FIELD_NAME = "location"

# Suffix added to the location value for copies of interpolated vertices.
INTERP_SUFFIX = "_interp"

# Message levels, most to least severe. The selected level includes
# itself and every level before it.
MESSAGE_LEVELS = ["ERROR", "WARNING", "CHECK", "DEBUG"]
DEFAULT_MESSAGE_LEVEL = MESSAGE_LEVELS.index("CHECK")


# ---------------------------------------------------------------------
# MESSAGES
# ---------------------------------------------------------------------

class MessageLog:
    """
    Collects ERROR / WARNING / CHECK / DEBUG messages with a location,
    and echoes them to the Processing log. Messages less severe than
    the selected level are discarded. ERROR is always kept.
    """

    def __init__(self, feedback, max_level_index):
        self.feedback = feedback
        self.max_level_index = max(0, max_level_index)
        self.items = []

    def enabled(self, level):
        return MESSAGE_LEVELS.index(level) <= self.max_level_index

    def add(self, level, text, point, breakline_fid=None, point_fids=None):
        if not self.enabled(level):
            return

        self.items.append({
            "level": level,
            "text": text,
            "point": QgsPointXY(point),
            "breakline": breakline_fid,
            "point_fids": point_fids,
        })

        line = f"{level} - {text}"

        if level == "ERROR":
            self.feedback.reportError(line, fatalError=False)
        elif level == "WARNING":
            self.feedback.pushWarning(line)
        else:
            self.feedback.pushInfo(line)

    def count(self, level):
        return sum(1 for item in self.items if item["level"] == level)

    def has_errors(self):
        return self.count("ERROR") > 0


def message_fields():
    fields = QgsFields()
    fields.append(QgsField("level", QT_STRING, len=10))
    fields.append(QgsField("text", QT_STRING, len=254))
    fields.append(QgsField("label", QT_STRING, len=254))
    fields.append(QgsField("breakline", QT_LONG_LONG))
    fields.append(QgsField("point_fids", QT_STRING, len=254))
    return fields


def fid_text(fids):
    return ", ".join(str(fid) for fid in fids)


def point_name(fid):
    """Interpolated vertices use negative feature ids."""
    if fid < 0:
        return "interpolated vertex"
    return f"point {fid}"


def point_fid_attr(fid):
    return str(fid) if fid >= 0 else None


# ---------------------------------------------------------------------
# BASIC GEOMETRY HELPERS
# ---------------------------------------------------------------------

def squared_distance(a, b):
    dx = b.x() - a.x()
    dy = b.y() - a.y()
    return dx * dx + dy * dy


def same_point(a, b, tolerance):
    return squared_distance(a, b) <= tolerance * tolerance


def remove_consecutive_duplicates(points, tolerance):
    result = []

    for raw_point in points:
        point = QgsPointXY(raw_point)

        if not result or not same_point(result[-1], point, tolerance):
            result.append(point)

    return result


def point_list(geometry):
    if geometry.isMultipart():
        return [QgsPointXY(p) for p in geometry.asMultiPoint()]
    return [QgsPointXY(geometry.asPoint())]


def polygon_parts(geometry):
    if geometry is None or geometry.isEmpty():
        return []

    return [
        part
        for part in geometry.asGeometryCollection()
        if part.type() == Qgis.GeometryType.Polygon
        and not part.isEmpty()
    ]


def point_rect(point, grow):
    return QgsRectangle(
        point.x() - grow, point.y() - grow,
        point.x() + grow, point.y() + grow
    )


def line_center(line_geometry):
    """Point halfway along a line."""
    return QgsPointXY(
        line_geometry.interpolate(line_geometry.length() / 2.0).asPoint()
    )


def inside_point(geometry):
    """A point guaranteed to lie on/in the geometry, for messages."""
    return QgsPointXY(geometry.pointOnSurface().asPoint())


def vertex_count(geometry):
    return geometry.constGet().nCoordinates()


# ---------------------------------------------------------------------
# LINE HELPERS
# ---------------------------------------------------------------------

def project_onto_segment(point, segment_start, segment_end):
    """
    Perpendicular foot of 'point' on one segment, clamped to the
    segment. Only used to generate opposite-side candidates, which
    need a projection onto every segment rather than just the nearest.

    Returns: projected point
    """
    dx = segment_end.x() - segment_start.x()
    dy = segment_end.y() - segment_start.y()

    segment_length_squared = dx * dx + dy * dy

    if segment_length_squared == 0:
        return QgsPointXY(segment_start)

    fraction = (
        (point.x() - segment_start.x()) * dx
        + (point.y() - segment_start.y()) * dy
    ) / segment_length_squared

    fraction = max(0.0, min(1.0, fraction))

    return QgsPointXY(
        segment_start.x() + fraction * dx,
        segment_start.y() + fraction * dy
    )


def locate_on_polyline(line_geometry, point):
    """
    Nearest position on a line geometry.

    Returns: projected point, distance from input point, segment index
    """
    sqr_dist, closest, after_vertex, _ = (
        line_geometry.closestSegmentWithContext(point)
    )

    if after_vertex < 1:
        raise QgsProcessingException(
            "Could not locate the point on the line."
        )

    return QgsPointXY(closest), math.sqrt(sqr_dist), after_vertex - 1


def on_line(point, line_geometry, tolerance):
    return (
        line_geometry.distance(QgsGeometry.fromPointXY(point))
        <= tolerance
    )


def left_normal(a, b):
    dx = b.x() - a.x()
    dy = b.y() - a.y()
    length = math.hypot(dx, dy)

    if length == 0:
        return 0.0, 0.0

    return -dy / length, dx / length


# ---------------------------------------------------------------------
# BREAKLINE AND STREAM HELPERS
# ---------------------------------------------------------------------

def breakline_vertices(geometry, fid):
    """
    Vertices of a breakline as a single list. Multipart lines are
    merged; if they remain disconnected, an error is raised.
    """
    if geometry.isMultipart():
        merged = geometry.mergeLines()
        if merged.isMultipart():
            parts = merged.asMultiPolyline()
        else:
            parts = [merged.asPolyline()]
    else:
        parts = [geometry.asPolyline()]

    if len(parts) != 1:
        raise QgsProcessingException(
            f"Breakline {fid} has {len(parts)} disconnected parts. "
            "Each breakline must be one continuous line."
        )

    line_points = parts.pop()

    vertices = remove_consecutive_duplicates(line_points, SNAP_TOLERANCE)

    if len(vertices) < 2:
        raise QgsProcessingException(
            f"Breakline {fid} has fewer than two distinct vertices."
        )

    return vertices


def stream_vertices(source):
    """
    All vertices of the stream features (points or lines).
    Attributes are ignored.
    """
    result = []
    request = QgsFeatureRequest().setNoAttributes()

    for feature in source.getFeatures(request):
        if not feature.hasGeometry():
            continue

        for vertex in feature.geometry().vertices():
            result.append(QgsPointXY(vertex.x(), vertex.y()))

    return result


def build_point_index(points):
    index = QgsSpatialIndex()

    for i, point in enumerate(points):
        feature = QgsFeature(i)
        feature.setGeometry(QgsGeometry.fromPointXY(point))
        index.addFeature(feature)

    return index


def nearest_stream_vertex(line_geometry, stream_points, stream_index,
                          search_distance):
    """
    Nearest stream vertex to the breakline within search_distance.

    Returns: (stream point, distance) or (None, None)
    """
    search = line_geometry.boundingBox()
    search.grow(search_distance)

    best = None
    best_distance = float("inf")

    for i in stream_index.intersects(search):
        point = stream_points[i]
        d = line_geometry.distance(QgsGeometry.fromPointXY(point))

        if d < best_distance:
            best_distance = d
            best = point

    if best is None or best_distance > search_distance:
        return None, None

    return best, best_distance


def streamside(vertices, line_geometry, stream_point):
    """
    Side of the breakline (in its digitised direction) that the stream
    point lies on. At an interior vertex the averaged normal of the two
    adjacent segments is used so corners are classified correctly.

    Returns: Qgis.BufferSide.Left or Qgis.BufferSide.Right
    """
    projected, d, seg = locate_on_polyline(line_geometry, stream_point)

    if d <= SNAP_TOLERANCE:
        raise QgsProcessingException(
            "stream vertex lies on the breakline; the streamside cannot "
            "be determined."
        )

    a = vertices[seg]
    b = vertices[seg + 1]
    nx, ny = left_normal(a, b)

    last = len(vertices) - 1

    if same_point(projected, a, SNAP_TOLERANCE) and seg > 0:
        px, py = left_normal(vertices[seg - 1], a)
        nx += px
        ny += py
    elif same_point(projected, b, SNAP_TOLERANCE) and seg + 1 < last:
        qx, qy = left_normal(b, vertices[seg + 2])
        nx += qx
        ny += qy

    dot = (
        (stream_point.x() - projected.x()) * nx
        + (stream_point.y() - projected.y()) * ny
    )

    if dot > 0:
        return Qgis.BufferSide.Left
    return Qgis.BufferSide.Right


def streamside_clip(line_geometry, side, distance):
    """
    One-sided buffer on the streamside of the breakline, extended past
    the first and last vertex.
    """
    extended = line_geometry.extendLine(distance, distance)

    clip = extended.singleSidedBuffer(
        distance, 8, side, Qgis.JoinStyle.Round, 2.0
    )

    if clip is None or clip.isEmpty():
        raise QgsProcessingException(
            "could not build the streamside clip polygon."
        )

    if not clip.isGeosValid():
        clip = clip.makeValid()

    return clip


def end_cut_polygon(anchor, toward, extent):
    """
    Rectangle covering the area beyond 'anchor', on the side away from
    'toward'. Its edge through 'anchor' is perpendicular to the end
    segment. Limited to 'extent' so it only trims locally.
    """
    ux = anchor.x() - toward.x()
    uy = anchor.y() - toward.y()
    length = math.hypot(ux, uy)

    if length == 0:
        return None

    ux /= length
    uy /= length
    nx = -uy
    ny = ux

    def pt(n_scale, u_scale):
        return QgsPointXY(
            anchor.x() + nx * n_scale + ux * u_scale,
            anchor.y() + ny * n_scale + uy * u_scale
        )

    ring = [
        pt(extent, 0.0),
        pt(extent, extent),
        pt(-extent, extent),
        pt(-extent, 0.0),
        pt(extent, 0.0),
    ]

    return QgsGeometry.fromPolygonXY([ring])


def miter_buffer(geometry, distance):
    return geometry.buffer(
        distance, 8,
        Qgis.EndCapStyle.Flat,
        Qgis.JoinStyle.Miter,
        2.0
    )


# ---------------------------------------------------------------------
# 2D_ZSH FIELD HELPERS
# ---------------------------------------------------------------------

def zsh_field_offset(fields):
    """
    Index of the first TUFLOW attribute. GeoPackages often have a
    leading 'fid' field that TUFLOW ignores.
    """
    if fields.count() > 0 and fields.at(0).name().lower() == "fid":
        return 1
    return 0


def check_zsh_point_fields(fields):
    """
    2d_zsh point fields are checked by position and type, since names
    may be truncated (e.g. shapefiles). A leading 'fid' field is skipped.

    Returns the index of the first TUFLOW attribute.
    """
    labels = ["z", "dz", "shape_width_or_dmax", "shape_options"]
    offset = zsh_field_offset(fields)

    if fields.count() - offset < 4:
        raise QgsProcessingException(
            "The 2d_zsh point layer needs at least 4 TUFLOW fields "
            "(z, dz, shape_width_or_dmax, shape_options)"
            + (" after the fid field." if offset else ".")
        )

    for i in range(3):
        field = fields.at(offset + i)
        if not field.isNumeric():
            raise QgsProcessingException(
                f"Field {offset + i + 1} ('{field.name()}') should be "
                f"numeric for {labels[i]}."
            )

    field = fields.at(offset + 3)
    if field.type() != QT_STRING:
        raise QgsProcessingException(
            f"Field {offset + 4} ('{field.name()}') should be text "
            "for shape_options."
        )

    return offset


def zsh_polygon_fields():
    fields = QgsFields()
    fields.append(QgsField("z", QT_DOUBLE))
    fields.append(QgsField("dz", QT_DOUBLE))
    fields.append(QgsField("shape_width_or_dmax", QT_DOUBLE))
    fields.append(QgsField("shape_options", QT_STRING, len=50))
    return fields


def zsh_point_fields(source_fields, offset, add_location):
    fields = QgsFields()

    for i in range(offset, source_fields.count()):
        fields.append(source_fields.at(i))

    if add_location and fields.indexOf(LOCATION_FIELD_NAME) < 0:
        fields.append(
            QgsField(LOCATION_FIELD_NAME, QT_STRING, len=32)
        )

    return fields


def find_duplicates(records, tolerance):
    """
    Group points on one breakline that are within tolerance of each
    other.

    records: list of (feature, point)
    Returns: list of (location, [feature ids]) with more than one id
    """
    groups = []

    for feature, point in records:
        placed = False

        for group in groups:
            if same_point(group["point"], point, tolerance):
                group["fids"].append(feature.id())
                placed = True
                break

        if not placed:
            groups.append({"point": point, "fids": [feature.id()]})

    return [
        (group["point"], group["fids"])
        for group in groups
        if len(group["fids"]) > 1
    ]


# ---------------------------------------------------------------------
# BREAKLINE VERTEX INTERPOLATION
# ---------------------------------------------------------------------

def numeric_value(value):
    """Float value of an attribute, or None if empty / not numeric."""
    if value is None:
        return None

    try:
        result = float(value)
    except (TypeError, ValueError):
        return None

    if math.isnan(result):
        return None

    return result


def interpolate_vertex_records(line, fields, z_index, next_id, tolerance):
    """
    Create records for breakline vertices that have no snapped point.

    - Between snapped points: z is interpolated linearly by chainage and
      attributes are copied from the nearer neighbouring point.
    - Beyond the first / last snapped point: the end point's z and
      attributes are used (held constant out to the line end).

    Interpolated features get negative ids (starting at next_id).

    Returns:
        new records (feature, point),
        vertices beyond the snapped points [(vertex, z used)],
        snapped points skipped for a missing z (feature, point),
        next unused id
    """
    line_geometry = line["geometry"]

    def chainage(point):
        return line_geometry.lineLocatePoint(QgsGeometry.fromPointXY(point))

    known = []
    missing_z = []

    for feature, point in line["points"]:
        z = numeric_value(feature.attribute(z_index))

        if z is None:
            missing_z.append((feature, point))
            continue

        known.append((chainage(point), z, feature, point))

    if not known:
        return [], [], missing_z, next_id

    known.sort(key=lambda item: item[0])
    known_chainages = [item[0] for item in known]

    new_records = []
    outside = []

    for vertex in line["vertices"]:
        if any(
            same_point(vertex, point, tolerance)
            for _, point in line["points"]
        ):
            continue

        c = chainage(vertex)

        if c < known_chainages[0] - tolerance:
            # Before the first snapped point: hold its elevation.
            z = known[0][1]
            neighbour = known[0][2]
            outside.append((QgsPointXY(vertex), z))

        elif c > known_chainages[-1] + tolerance:
            # After the last snapped point: hold its elevation.
            z = known[-1][1]
            neighbour = known[-1][2]
            outside.append((QgsPointXY(vertex), z))

        elif len(known) == 1:
            z = known[0][1]
            neighbour = known[0][2]

        else:
            k = bisect.bisect_right(known_chainages, c) - 1
            k = max(0, min(k, len(known) - 2))

            c0, z0, f0, _ = known[k]
            c1, z1, f1, _ = known[k + 1]

            t = (c - c0) / (c1 - c0) if c1 > c0 else 0.0
            t = max(0.0, min(1.0, t))

            z = z0 + t * (z1 - z0)
            neighbour = f0 if t <= 0.5 else f1

        feature = QgsFeature(fields)
        feature.setAttributes(list(neighbour.attributes()))
        feature.setAttribute(z_index, z)
        feature.setId(next_id)
        next_id -= 1

        new_records.append((feature, QgsPointXY(vertex)))

    return new_records, outside, missing_z, next_id


# ---------------------------------------------------------------------
# RING (INDEX BASED) HELPERS
# ---------------------------------------------------------------------

def ring_vertices(polygon_geometry):
    """
    Exterior ring vertices of a single polygon, without the duplicate
    closing vertex. Also returns the number of holes.
    """
    rings = polygon_geometry.asPolygon()

    if not rings:
        raise QgsProcessingException("could not extract the polygon rings.")

    exterior = rings.pop(0)
    vertices = remove_consecutive_duplicates(exterior, SNAP_TOLERANCE)

    if same_point(vertices[0], vertices[-1], SNAP_TOLERANCE):
        vertices = vertices[:-1]

    if len(vertices) < 3:
        raise QgsProcessingException("the polygon exterior ring is invalid.")

    return vertices, len(rings)


def nearest_vertex_index(vertices, point):
    return min(
        range(len(vertices)),
        key=lambda i: squared_distance(vertices[i], point)
    )


def walk(vertices, start_index, end_index, step):
    """
    Vertices from start_index to end_index inclusive, stepping around
    the ring.
    """
    n = len(vertices)
    result = [QgsPointXY(vertices[start_index])]
    i = start_index

    while i != end_index:
        i = (i + step) % n
        result.append(QgsPointXY(vertices[i]))

    return result


def walk_indices(n, start_index, end_index, step):
    """
    Ring indices from start_index to end_index inclusive.
    """
    result = [start_index]
    i = start_index

    while i != end_index:
        i = (i + step) % n
        result.append(i)

    return result


def source_index_span(indices, n):
    """
    Smallest forward span of the ring containing all source vertex
    indices, found by removing the largest empty gap.

    Returns: start index, end index
    """
    values = sorted(set(indices))

    if len(values) < 2:
        raise QgsProcessingException(
            "at least two distinct source vertices are required."
        )

    largest_gap = -1
    largest_gap_position = None

    for k in range(len(values)):
        current = values[k]
        following = values[(k + 1) % len(values)]

        if k == len(values) - 1:
            following += n

        gap = following - current

        if gap > largest_gap:
            largest_gap = gap
            largest_gap_position = k

    start_index = values[(largest_gap_position + 1) % len(values)]
    end_index = values[largest_gap_position]

    return start_index, end_index


def pick_source_side(vertices, start_index, end_index, line_geometry):
    """
    With only two source vertices, both ring directions are possible.
    Use the side whose interior vertices lie closer to the breakline.

    Returns: start index, end index (forward direction is the source)
    """
    n = len(vertices)

    def mean_distance(a, b):
        chain = walk_indices(n, a, b, +1)
        interior = chain[1:-1]

        if not interior:
            mid = QgsPointXY(
                (vertices[a].x() + vertices[b].x()) / 2.0,
                (vertices[a].y() + vertices[b].y()) / 2.0
            )
            return line_geometry.distance(QgsGeometry.fromPointXY(mid))

        return sum(
            line_geometry.distance(QgsGeometry.fromPointXY(vertices[i]))
            for i in interior
        ) / len(interior)

    if mean_distance(end_index, start_index) < mean_distance(
        start_index, end_index
    ):
        return end_index, start_index

    return start_index, end_index


def find_end_match(vertices, anchor_index, step, line_geometry, limit,
                   stop_indices, tolerance, trace=None):
    """
    Walk from the anchor vertex away from the source line across the
    end cap. A vertex is accepted while:
      - it is farther from the breakline than the previous vertex, and
      - it is within 'limit' of the end cut line (the line through the
        breakline endpoint, perpendicular to the end segment).
    The last accepted vertex is the outer corner of the end cap.

    If 'trace' is a list, a record of every vertex examined is added.

    Returns the vertex index, or None.
    """
    n = len(vertices)
    cell_size = limit / END_CAP_FRACTION
    max_reach = 2.0 * cell_size

    def record(index, point, text):
        if trace is not None:
            trace.append({"index": index, "point": point, "text": text})

    def line_distance(point):
        return line_geometry.distance(QgsGeometry.fromPointXY(point))

    anchor = QgsPointXY(vertices[anchor_index])

    # Breakline end nearest the anchor, and the end cut line through it.
    line_points = [QgsPointXY(p) for p in line_geometry.asPolyline()]

    if squared_distance(anchor, line_points[0]) <= squared_distance(
        anchor, line_points[-1]
    ):
        end_point = line_points[0]
        next_point = line_points[1]
    else:
        end_point = line_points[-1]
        next_point = line_points[-2]

    dx = end_point.x() - next_point.x()
    dy = end_point.y() - next_point.y()
    length = math.hypot(dx, dy)

    if length == 0:
        return None

    nx = -dy / length
    ny = dx / length
    reach = 3.0 * cell_size

    cut_line = QgsGeometry.fromPolylineXY([
        QgsPointXY(end_point.x() + nx * reach, end_point.y() + ny * reach),
        QgsPointXY(end_point.x() - nx * reach, end_point.y() - ny * reach),
    ])

    def cut_distance(point):
        return cut_line.distance(QgsGeometry.fromPointXY(point))

    previous = line_distance(anchor)

    record(
        anchor_index, anchor,
        f"anchor v{anchor_index} ({anchor.x():.3f}, {anchor.y():.3f}), "
        f"{previous:.3f} from breakline, "
        f"{cut_distance(anchor):.3f} from end cut line"
    )
    record(
        None, end_point,
        f"breakline end ({end_point.x():.3f}, {end_point.y():.3f})"
    )

    best = None
    i = anchor_index

    for _ in range(n - 1):
        i = (i + step) % n
        v = QgsPointXY(vertices[i])
        d = line_distance(v)
        c = cut_distance(v)
        values = (
            f"v{i} ({v.x():.3f}, {v.y():.3f}): {d:.3f} from breakline, "
            f"{c:.3f} from end cut line"
        )

        if i in stop_indices:
            record(i, v, f"{values} - stop: on source side")
            break

        if c > limit:
            record(i, v, f"{values} - stop: cut distance > {limit:.3f}")
            break

        if d <= previous + tolerance:
            record(
                i, v,
                f"{values} - stop: not farther than previous "
                f"({previous:.3f})"
            )
            break

        if d > max_reach:
            record(
                i, v,
                f"{values} - stop: beyond {max_reach:.3f} from breakline"
            )
            break

        record(i, v, f"{values} - accepted")
        best = i
        previous = d

    if trace is not None:
        if best is None:
            record(None, anchor, "no candidate found")
        else:
            for entry in trace:
                if entry["index"] == best:
                    entry["text"] += " - SELECTED"

    return best


def opposite_nearest_position(
    start_point,
    opposite_core,
    extended_source_geometry,
    polygon_buffered,
    tolerance,
    samples_per_segment=20
):
    """
    Nearest position on the opposite side that:
      - is not on the extended source line
      - can be reached by a straight line that stays inside the polygon

    Returns: (point, visible). If no visible candidate exists, the
    nearest non-source candidate is returned with visible = False.
    """
    candidates = []

    for i in range(len(opposite_core) - 1):
        a = opposite_core[i]
        b = opposite_core[i + 1]

        candidates.append(project_onto_segment(start_point, a, b))
        candidates.append(QgsPointXY(a))
        candidates.append(QgsPointXY(b))

        for k in range(1, samples_per_segment):
            t = k / samples_per_segment
            candidates.append(QgsPointXY(
                a.x() + t * (b.x() - a.x()),
                a.y() + t * (b.y() - a.y())
            ))

    candidates.sort(key=lambda p: squared_distance(start_point, p))

    fallback = None

    for candidate in candidates:
        if same_point(candidate, start_point, tolerance):
            continue

        if on_line(candidate, extended_source_geometry, tolerance):
            continue

        if fallback is None:
            fallback = candidate

        connector = QgsGeometry.fromPolylineXY([start_point, candidate])

        if polygon_buffered.contains(connector):
            return candidate, True

    if fallback is not None:
        return fallback, False

    raise QgsProcessingException("no valid opposite-side position found.")


def insert_vertices(polygon_geometry, new_points, tolerance):
    """
    Insert vertices into the polygon at each point.

    Returns: edited geometry, inserted count, existing count, failed list
    """
    edited = QgsGeometry(polygon_geometry)

    inserted = 0
    existing = 0
    failed = []

    for point in new_points:
        existing_vertex = QgsPointXY(edited.closestVertex(point)[0])

        if same_point(existing_vertex, point, tolerance):
            existing += 1
            continue

        # Returns (sqrDist, closestPoint, afterVertexIndex, leftOf)
        sqr_dist, closest_point, after_vertex, _ = (
            edited.closestSegmentWithContext(point)
        )

        if after_vertex < 0 or sqr_dist > tolerance * tolerance:
            failed.append(point)
            continue

        if edited.insertVertex(
            closest_point.x(),
            closest_point.y(),
            after_vertex
        ):
            inserted += 1
        else:
            failed.append(point)

    return edited, inserted, existing, failed


def process_raise_part(part, records, tolerance, line_geometry, cell_size,
                       debug=None):
    """
    Point routine for one raise polygon part.

    records: list of (source feature, source point)
    debug:   optional list; (end name, text, point) entries are added
             tracing the end cap search.

    Returns:
        edited polygon,
        list of (source feature, output point, location),
        stats dict
    """
    vertices, hole_count = ring_vertices(part)
    n = len(vertices)

    indexed = [
        (feature, point, nearest_vertex_index(vertices, point))
        for feature, point in records
    ]

    indices = [item[2] for item in indexed]

    start_index, end_index = source_index_span(indices, n)

    # With only two source vertices, either ring direction could be
    # the source side; use the one closer to the breakline.
    chosen_by_distance = False

    if len(set(indices)) == 2:
        start_index, end_index = pick_source_side(
            vertices, start_index, end_index, line_geometry
        )
        chosen_by_distance = True

    source_set = set(walk_indices(n, start_index, end_index, +1))
    limit = END_CAP_FRACTION * cell_size

    if debug is not None:
        debug.append((
            "source",
            f"ring has {n} vertices; source side v{start_index} -> "
            f"v{end_index} ({len(source_set)} vertices"
            + (", chosen by distance to breakline" if chosen_by_distance
               else "")
            + f"); end cap limit {limit:.3f}",
            QgsPointXY(vertices[start_index])
        ))
        debug.append((
            "source",
            f"source side ends at v{end_index}",
            QgsPointXY(vertices[end_index])
        ))

    # End matches: outer corner of each end cap.
    end_fallbacks = []
    start_trace = [] if debug is not None else None
    end_trace = [] if debug is not None else None

    start_match_index = find_end_match(
        vertices, start_index, -1, line_geometry, limit, source_set,
        tolerance, start_trace
    )

    if start_match_index is None:
        start_match_index = (start_index - 1) % n
        end_fallbacks.append(QgsPointXY(vertices[start_index]))

    end_match_index = find_end_match(
        vertices, end_index, +1, line_geometry, limit, source_set,
        tolerance, end_trace
    )

    if end_match_index is None:
        end_match_index = (end_index + 1) % n
        end_fallbacks.append(QgsPointXY(vertices[end_index]))

    if debug is not None:
        for entry in start_trace:
            debug.append(("start", entry["text"], entry["point"]))
        for entry in end_trace:
            debug.append(("end", entry["text"], entry["point"]))

    if start_match_index == end_match_index:
        raise QgsProcessingException(
            "both end caps reach the same polygon vertex "
            f"({start_match_index} of {n}), so there is no opposite "
            f"side. Source vertices {start_index} -> {end_index}."
        )

    source_chain = walk(vertices, start_index, end_index, +1)

    # Extended source line: the source chain plus each end cap up to
    # its matched corner.
    extended_source_chain = (
        walk(vertices, start_match_index, start_index, +1)[:-1]
        + source_chain
        + walk(vertices, end_index, end_match_index, +1)[1:]
    )

    source_geometry = QgsGeometry.fromPolylineXY(source_chain)
    extended_source_geometry = QgsGeometry.fromPolylineXY(
        extended_source_chain
    )

    opposite_core = walk(vertices, end_match_index, start_match_index, +1)

    end_matches = {
        start_index: QgsPointXY(vertices[start_match_index]),
        end_index: QgsPointXY(vertices[end_match_index]),
    }

    polygon_buffered = part.buffer(tolerance * 10.0, 4)

    outputs = []
    opposite_points = []
    failed_records = []
    fallback_points = []
    duplicate_count = 0
    end_count = 0

    for feature, point, vertex_index in indexed:
        try:
            # Nearest existing polygon vertex.
            outputs.append(
                (feature, QgsPointXY(vertices[vertex_index]),
                 "nearest_vertex")
            )

            # Opposite side.
            if vertex_index in end_matches:
                opposite_point = end_matches[vertex_index]
                location = "opposite_end"
                end_count += 1
            else:
                source_side_position = QgsPointXY(
                    source_geometry.nearestPoint(
                        QgsGeometry.fromPointXY(point)
                    ).asPoint()
                )

                opposite_point, visible = opposite_nearest_position(
                    source_side_position,
                    opposite_core,
                    extended_source_geometry,
                    polygon_buffered,
                    tolerance
                )

                if visible:
                    location = "opposite_side"
                else:
                    location = "opposite_fallback"
                    fallback_points.append(
                        (feature.id(), opposite_point)
                    )

            # De-duplicate opposite-side points: keep the first one.
            if any(
                same_point(opposite_point, existing, tolerance)
                for existing in opposite_points
            ):
                duplicate_count += 1
                continue

            outputs.append((feature, opposite_point, location))
            opposite_points.append(opposite_point)

        except QgsProcessingException as error:
            failed_records.append((feature.id(), point, str(error)))

    edited, inserted, existing, failed_insertions = insert_vertices(
        part,
        opposite_points,
        tolerance
    )

    stats = {
        "holes": hole_count,
        "start_index": start_index,
        "end_index": end_index,
        "start_match": start_match_index,
        "end_match": end_match_index,
        "end_points": end_count,
        "duplicates": duplicate_count,
        "inserted": inserted,
        "existing": existing,
        "failed_records": failed_records,
        "fallbacks": fallback_points,
        "end_fallbacks": end_fallbacks,
        "failed_insertions": failed_insertions,
    }

    return edited, outputs, stats


# ---------------------------------------------------------------------
# ALGORITHM
# ---------------------------------------------------------------------

class EnforceStreamEmbankments(QgsProcessingAlgorithm):

    BREAKLINES = "BREAKLINES"
    POINTS = "POINTS"
    STREAM = "STREAM"
    STREAM_TOLERANCE = "STREAM_TOLERANCE"
    GRID = "GRID"
    BUFFER = "BUFFER"
    INTERPOLATE = "INTERPOLATE"
    MAX_SPACING = "MAX_SPACING"
    ADD_LOCATION = "ADD_LOCATION"
    MESSAGE_LEVEL = "MESSAGE_LEVEL"
    OUTPUT_POLYGONS = "OUTPUT_POLYGONS"
    OUTPUT_POINTS = "OUTPUT_POINTS"
    OUTPUT_MESSAGES = "OUTPUT_MESSAGES"

    def tr(self, text):
        return QCoreApplication.translate("EnforceStreamEmbankments", text)

    def createInstance(self):
        return EnforceStreamEmbankments()

    def name(self):
        return "TuflowEnforceStreamEmbankments"

    def displayName(self):
        return self.tr("Enforce Stream Embankments")

    def group(self):
        return self.tr("Geometry Modifications")

    def groupId(self):
        return "geometry_modifications"

    def shortHelpString(self):
        help_filename = (
            Path(os.path.realpath(__file__)).parent
            / "help" / "html" / "enforce_stream_embankments.html"
        )
        with help_filename.open() as f:
            return self.tr(f.read().replace("\n", "<p>"))

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.BREAKLINES,
            self.tr("Breaklines"),
            [Qgis.ProcessingSourceType.VectorLine]
        ))

        self.addParameter(QgsProcessingParameterFeatureSource(
            self.POINTS,
            self.tr("Breakline elevation points (2d_zsh points)"),
            [Qgis.ProcessingSourceType.VectorPoint]
        ))

        self.addParameter(QgsProcessingParameterFeatureSource(
            self.STREAM,
            self.tr("Stream locations (points or lines)"),
            [
                Qgis.ProcessingSourceType.VectorPoint,
                Qgis.ProcessingSourceType.VectorLine,
            ]
        ))

        self.addParameter(QgsProcessingParameterDistance(
            self.STREAM_TOLERANCE,
            self.tr("Stream search tolerance"),
            defaultValue=10.0,
            parentParameterName=self.BREAKLINES,
            minValue=0.0
        ))

        self.addParameter(QgsProcessingParameterFeatureSource(
            self.GRID,
            self.tr("Grid check cells"),
            [Qgis.ProcessingSourceType.VectorPolygon]
        ))

        self.addParameter(QgsProcessingParameterNumber(
            self.BUFFER,
            self.tr("Raise polygon width buffer"),
            type=Qgis.ProcessingNumberParameterType.Double,
            defaultValue=0.05,
            minValue=0.0
        ))

        self.addParameter(QgsProcessingParameterBoolean(
            self.INTERPOLATE,
            self.tr("Interpolate elevations at breakline vertices"),
            defaultValue=True
        ))

        self.addParameter(QgsProcessingParameterDistance(
            self.MAX_SPACING,
            self.tr("Maximum polygon vertex spacing (0 = no densifying)"),
            defaultValue=0.0,
            parentParameterName=self.BREAKLINES,
            minValue=0.0
        ))

        self.addParameter(QgsProcessingParameterBoolean(
            self.ADD_LOCATION,
            self.tr("Add 'location' field to output points"),
            defaultValue=True
        ))

        self.addParameter(QgsProcessingParameterEnum(
            self.MESSAGE_LEVEL,
            self.tr("Message level (includes more severe levels)"),
            options=MESSAGE_LEVELS,
            defaultValue=DEFAULT_MESSAGE_LEVEL
        ))

        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_POLYGONS,
            self.tr("2d_zsh polygons"),
            Qgis.ProcessingSourceType.VectorPolygon
        ))

        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_POINTS,
            self.tr("2d_zsh points"),
            Qgis.ProcessingSourceType.VectorPoint
        ))

        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_MESSAGES,
            self.tr("Messages (written only if there are messages)"),
            Qgis.ProcessingSourceType.VectorPoint
        ))

    # -----------------------------------------------------------------

    def write_messages(self, parameters, context, crs, log, results):
        if not log.items:
            return

        fields = message_fields()

        sink, sink_id = self.parameterAsSink(
            parameters, self.OUTPUT_MESSAGES, context,
            fields, Qgis.WkbType.Point, crs
        )

        if sink is None:
            return

        for item in log.items:
            feature = QgsFeature(fields)
            feature.setGeometry(QgsGeometry.fromPointXY(item["point"]))
            feature.setAttributes([
                item["level"],
                item["text"],
                f"{item['level']} - {item['text']}",
                item["breakline"],
                item["point_fids"],
            ])
            sink.addFeature(feature, QgsFeatureSink.Flag.FastInsert)

        results[self.OUTPUT_MESSAGES] = sink_id

    def log_end_debug(self, log, part_label, fid, debug):
        if not debug:
            return

        for end_name, text, point in debug:
            log.add(
                "DEBUG", f"{part_label} {end_name}: {text}",
                point, breakline_fid=fid
            )

    # -----------------------------------------------------------------

    def processAlgorithm(self, parameters, context, feedback):
        breaklines = self.parameterAsSource(
            parameters, self.BREAKLINES, context
        )
        points = self.parameterAsSource(parameters, self.POINTS, context)
        stream = self.parameterAsSource(parameters, self.STREAM, context)
        grid = self.parameterAsSource(parameters, self.GRID, context)
        stream_tolerance = self.parameterAsDouble(
            parameters, self.STREAM_TOLERANCE, context
        )
        buffer_distance = self.parameterAsDouble(
            parameters, self.BUFFER, context
        )
        interpolate = self.parameterAsBoolean(
            parameters, self.INTERPOLATE, context
        )
        max_spacing = self.parameterAsDouble(
            parameters, self.MAX_SPACING, context
        )
        add_location = self.parameterAsBoolean(
            parameters, self.ADD_LOCATION, context
        )
        message_level = self.parameterAsEnum(
            parameters, self.MESSAGE_LEVEL, context
        )

        for source, key in (
            (breaklines, self.BREAKLINES),
            (points, self.POINTS),
            (stream, self.STREAM),
            (grid, self.GRID),
        ):
            if source is None:
                raise QgsProcessingException(
                    self.invalidSourceError(parameters, key)
                )

        crs = breaklines.sourceCrs()

        for source in (points, stream, grid):
            if source.sourceCrs() != crs:
                raise QgsProcessingException(
                    "Breaklines, points, stream and grid check must share "
                    "the same CRS."
                )

        if crs.isGeographic():
            raise QgsProcessingException("Use a projected CRS.")

        zsh_offset = check_zsh_point_fields(points.fields())

        log = MessageLog(feedback, message_level)
        collect_debug = log.enabled("DEBUG")
        results = {}

        # --- Breaklines -------------------------------------------------

        line_data = []
        line_index = QgsSpatialIndex()

        for feature in breaklines.getFeatures():
            if not feature.hasGeometry():
                continue

            try:
                vertices = breakline_vertices(
                    feature.geometry(), feature.id()
                )
            except QgsProcessingException as error:
                log.add(
                    "ERROR", str(error),
                    inside_point(feature.geometry()),
                    breakline_fid=feature.id()
                )
                continue

            geometry = QgsGeometry.fromPolylineXY(vertices)

            index_feature = QgsFeature(len(line_data))
            index_feature.setGeometry(geometry)
            line_index.addFeature(index_feature)

            line_data.append({
                "fid": feature.id(),
                "vertices": vertices,
                "geometry": geometry,
                "center": line_center(geometry),
                "points": [],
                "side": None,
            })

        if not line_data and not log.items:
            raise QgsProcessingException("No breaklines found.")

        feedback.pushInfo(f"{len(line_data)} breaklines.")

        # --- Streamside for each breakline -----------------------------

        stream_points = stream_vertices(stream)

        if not stream_points:
            raise QgsProcessingException("No stream vertices found.")

        stream_index = build_point_index(stream_points)
        expanded_distance = stream_tolerance * STREAM_SEARCH_EXPANSION

        for line in line_data:
            fid = line["fid"]

            stream_point, d = nearest_stream_vertex(
                line["geometry"], stream_points, stream_index,
                expanded_distance
            )

            if stream_point is None:
                log.add(
                    "ERROR",
                    f"Breakline {fid}: no stream vertex within "
                    f"{expanded_distance:.3f} "
                    f"({STREAM_SEARCH_EXPANSION:g}x the "
                    f"{stream_tolerance:.3f} tolerance).",
                    line["center"], breakline_fid=fid
                )
                continue

            if d > stream_tolerance:
                log.add(
                    "ERROR",
                    f"Breakline {fid}: nearest stream vertex is "
                    f"{d:.3f} away, outside the {stream_tolerance:.3f} "
                    "tolerance.",
                    line["center"], breakline_fid=fid
                )
                log.add(
                    "CHECK",
                    f"Nearest stream vertex to breakline {fid} "
                    f"({d:.3f} away).",
                    stream_point, breakline_fid=fid
                )
                continue

            try:
                line["side"] = streamside(
                    line["vertices"], line["geometry"], stream_point
                )
            except QgsProcessingException as error:
                log.add(
                    "ERROR", f"Breakline {fid}: {error}",
                    line["center"], breakline_fid=fid
                )
                continue

            side_name = (
                "left" if line["side"] == Qgis.BufferSide.Left else "right"
            )
            feedback.pushInfo(
                f"Breakline {fid}: stream {d:.3f} away, "
                f"streamside is {side_name}."
            )

        # --- Assign points to breaklines -------------------------------

        for feature in points.getFeatures():
            if not feature.hasGeometry():
                continue

            for point in point_list(feature.geometry()):
                point_geometry = QgsGeometry.fromPointXY(point)
                best = None
                best_distance = float("inf")

                for i in line_index.intersects(
                    point_rect(point, SNAP_TOLERANCE)
                ):
                    d = line_data[i]["geometry"].distance(point_geometry)
                    if d < best_distance:
                        best_distance = d
                        best = i

                if best is None or best_distance > SNAP_TOLERANCE:
                    log.add(
                        "WARNING",
                        f"Point {feature.id()} is not on any breakline "
                        "and is ignored.",
                        point, point_fids=str(feature.id())
                    )
                    continue

                line_data[best]["points"].append((feature, point))

        # --- Duplicate check -------------------------------------------

        for line in line_data:
            for location, fids in find_duplicates(
                line["points"], SNAP_TOLERANCE
            ):
                log.add(
                    "ERROR",
                    f"Breakline {line['fid']}: duplicate points "
                    f"{fid_text(fids)}.",
                    location, breakline_fid=line["fid"],
                    point_fids=fid_text(fids)
                )

        # --- Stop on errors before processing --------------------------

        if log.has_errors():
            feedback.reportError(
                f"{log.count('ERROR')} error(s) found before processing. "
                "No 2d_zsh output was created. See the messages layer.",
                fatalError=False
            )
            self.write_messages(parameters, context, crs, log, results)
            return results

        # --- Elevations at breakline vertices ---------------------------

        if interpolate:
            next_id = -1

            for line in line_data:
                fid = line["fid"]

                new_records, outside, missing_z, next_id = (
                    interpolate_vertex_records(
                        line, points.fields(), zsh_offset, next_id,
                        SNAP_TOLERANCE
                    )
                )

                for feature, point in missing_z:
                    log.add(
                        "WARNING",
                        f"Breakline {fid}: point {feature.id()} has no "
                        "numeric z and is not used for interpolation.",
                        point, breakline_fid=fid,
                        point_fids=str(feature.id())
                    )

                for vertex, z in outside:
                    log.add(
                        "CHECK",
                        f"Breakline {fid}: vertex is outside the snapped "
                        f"points; nearest end point elevation ({z:.3f}) "
                        "used.",
                        vertex, breakline_fid=fid
                    )

                line["points"].extend(new_records)

                if new_records:
                    feedback.pushInfo(
                        f"Breakline {fid}: {len(new_records)} vertex "
                        "elevations assigned "
                        f"({len(outside)} held from an end point)."
                    )

        # --- Output sinks ----------------------------------------------

        polygon_fields = zsh_polygon_fields()

        polygon_sink, polygon_id = self.parameterAsSink(
            parameters, self.OUTPUT_POLYGONS, context,
            polygon_fields, Qgis.WkbType.Polygon, crs
        )

        if polygon_sink is None:
            raise QgsProcessingException(
                self.invalidSinkError(parameters, self.OUTPUT_POLYGONS)
            )

        point_fields = zsh_point_fields(
            points.fields(), zsh_offset, add_location
        )
        location_index = point_fields.indexOf(LOCATION_FIELD_NAME)
        write_location = add_location and location_index >= 0

        point_sink, point_id = self.parameterAsSink(
            parameters, self.OUTPUT_POINTS, context,
            point_fields, Qgis.WkbType.Point, crs
        )

        if point_sink is None:
            raise QgsProcessingException(
                self.invalidSinkError(parameters, self.OUTPUT_POINTS)
            )

        results[self.OUTPUT_POLYGONS] = polygon_id
        results[self.OUTPUT_POINTS] = point_id

        source_field_count = points.fields().count()

        # --- Per breakline ---------------------------------------------

        for line_number, line in enumerate(line_data):
            if feedback.isCanceled():
                break

            fid = line["fid"]
            label = f"Breakline {fid}"
            feedback.setProgressText(f"Processing {label}")

            if len(line["points"]) < 2:
                log.add(
                    "WARNING",
                    f"{label} has fewer than two snapped points and is "
                    "skipped.",
                    line["center"], breakline_fid=fid
                )
                continue

            try:
                result = self.build_raise_polygon(
                    line, grid, buffer_distance, feedback
                )
            except QgsProcessingException as error:
                log.add(
                    "ERROR", f"{label}: {error}",
                    line["center"], breakline_fid=fid
                )
                continue

            if result is None:
                break

            raise_geometry, cell_count, dropped, cell_size = result
            parts = polygon_parts(raise_geometry)

            feedback.pushInfo(
                f"{label}: {cell_count} cells (size {cell_size:.3f}), "
                f"{dropped} detached parts removed, "
                f"{len(parts)} raise polygon part(s)."
            )

            if len(parts) > 1:
                log.add(
                    "WARNING",
                    f"{label} raise polygon has {len(parts)} parts. Each "
                    "part is processed with the points it contains.",
                    line["center"], breakline_fid=fid
                )

            # Assign the breakline points to the part that contains them.
            part_records = [[] for _ in parts]

            for feature, point in line["points"]:
                point_geometry = QgsGeometry.fromPointXY(point)
                best_index = None
                best_distance = float("inf")

                for part_index, part in enumerate(parts):
                    d = part.distance(point_geometry)
                    if d < best_distance:
                        best_distance = d
                        best_index = part_index

                if best_index is None or best_distance > SNAP_TOLERANCE:
                    log.add(
                        "WARNING",
                        f"{label}: {point_name(feature.id())} is outside "
                        "the raise polygon and is ignored.",
                        point, breakline_fid=fid,
                        point_fids=point_fid_attr(feature.id())
                    )
                    continue

                part_records[best_index].append((feature, point))

            for part_index, part in enumerate(parts):
                records = part_records[part_index]
                part_label = f"{label} part {part_index}"

                if len(records) < 2:
                    log.add(
                        "WARNING",
                        f"{part_label}: fewer than two points, polygon "
                        "written without new points.",
                        inside_point(part), breakline_fid=fid
                    )
                    edited = part
                    outputs = []
                else:
                    debug = [] if collect_debug else None

                    try:
                        edited, outputs, stats = process_raise_part(
                            part, records, SNAP_TOLERANCE,
                            line["geometry"], cell_size, debug
                        )
                    except QgsProcessingException as error:
                        self.log_end_debug(log, part_label, fid, debug)
                        log.add(
                            "ERROR",
                            f"{part_label}: {error} Part not written.",
                            inside_point(part), breakline_fid=fid
                        )
                        continue

                    self.log_end_debug(log, part_label, fid, debug)

                    feedback.pushInfo(
                        f"{part_label}: source vertices "
                        f"{stats['start_index']} -> {stats['end_index']}, "
                        f"end matches {stats['start_match']} and "
                        f"{stats['end_match']}, "
                        f"{stats['inserted']} vertices inserted, "
                        f"{stats['existing']} already existed, "
                        f"{stats['duplicates']} duplicates removed."
                    )

                    if stats["holes"]:
                        log.add(
                            "WARNING",
                            f"{part_label} has {stats['holes']} hole(s); "
                            "only the exterior ring is used.",
                            inside_point(part), breakline_fid=fid
                        )

                    for point_fid, point, reason in stats["failed_records"]:
                        log.add(
                            "WARNING",
                            f"{label}: {point_name(point_fid)}: {reason}",
                            point, breakline_fid=fid,
                            point_fids=point_fid_attr(point_fid)
                        )

                    for point_fid, point in stats["fallbacks"]:
                        log.add(
                            "CHECK",
                            f"{label}: {point_name(point_fid)} has no "
                            "visible opposite position; nearest position "
                            "used.",
                            point, breakline_fid=fid,
                            point_fids=point_fid_attr(point_fid)
                        )

                    for point in stats["end_fallbacks"]:
                        log.add(
                            "CHECK",
                            f"{label}: no end cap corner found within "
                            f"{END_CAP_FRACTION:g} x cell size "
                            f"({END_CAP_FRACTION * cell_size:.3f}) of the "
                            "end cut line; adjacent vertex used.",
                            point, breakline_fid=fid
                        )

                    for point in stats["failed_insertions"]:
                        log.add(
                            "WARNING",
                            f"{label}: could not insert polygon vertex.",
                            point, breakline_fid=fid
                        )

                # Densify after all elevation vertices are in place.
                # New vertices get no elevation points.
                if max_spacing > 0:
                    before = vertex_count(edited)
                    edited = edited.densifyByDistance(max_spacing)
                    feedback.pushInfo(
                        f"{part_label}: densified, "
                        f"{vertex_count(edited) - before} vertices added."
                    )

                # Polygon output.
                polygon_feature = QgsFeature(polygon_fields)
                polygon_feature.setGeometry(edited)
                polygon_feature.setAttributes([None, None, None, "MAX"])
                polygon_sink.addFeature(
                    polygon_feature, QgsFeatureSink.Flag.FastInsert
                )

                # Point output: source attributes without the fid field.
                for source_feature, out_point, location in outputs:
                    attributes = list(source_feature.attributes())
                    attributes = attributes[zsh_offset:source_field_count]

                    if write_location:
                        if source_feature.id() < 0:
                            location += INTERP_SUFFIX
                        attributes.append(location)

                    point_feature = QgsFeature(point_fields)
                    point_feature.setGeometry(
                        QgsGeometry.fromPointXY(out_point)
                    )
                    point_feature.setAttributes(attributes)
                    point_sink.addFeature(
                        point_feature, QgsFeatureSink.Flag.FastInsert
                    )

            feedback.setProgress(
                100.0 * (line_number + 1) / len(line_data)
            )

        # --- Messages --------------------------------------------------

        feedback.pushInfo(
            f"Messages ({MESSAGE_LEVELS[log.max_level_index]} and above): "
            f"{log.count('ERROR')} ERROR, "
            f"{log.count('WARNING')} WARNING, {log.count('CHECK')} CHECK, "
            f"{log.count('DEBUG')} DEBUG."
        )

        self.write_messages(parameters, context, crs, log, results)

        return results

    # -----------------------------------------------------------------

    def build_raise_polygon(self, line, grid, buffer_distance, feedback):
        line_geometry = line["geometry"]
        vertices = line["vertices"]

        # 2a. Cells intersecting the breakline, dissolved.
        request = (
            QgsFeatureRequest()
            .setFilterRect(line_geometry.boundingBox())
            .setNoAttributes()
        )

        engine = QgsGeometry.createGeometryEngine(line_geometry.constGet())
        engine.prepareGeometry()

        cells = []
        cell_sizes = []
        max_cell_diagonal = 0.0

        for feature in grid.getFeatures(request):
            if feedback.isCanceled():
                return None

            geometry = feature.geometry()

            if geometry.isEmpty():
                continue

            if engine.intersects(geometry.constGet()):
                cells.append(geometry)
                bbox = geometry.boundingBox()
                cell_sizes.append(min(bbox.width(), bbox.height()))
                max_cell_diagonal = max(
                    max_cell_diagonal,
                    math.hypot(bbox.width(), bbox.height())
                )

        if not cells:
            raise QgsProcessingException(
                "no grid check cells intersect the breakline."
            )

        # Cells should all be the same size; the median guards against
        # any odd cell.
        cell_sizes.sort()
        cell_size = cell_sizes[len(cell_sizes) // 2]

        raise_geometry = QgsGeometry.unaryUnion(cells)

        # 2b (part 1). Remove the streamside area. The clip only needs
        # to reach across the cells touching the breakline, so it stays
        # local where the stream winds.
        clip_distance = 1.5 * max_cell_diagonal + buffer_distance

        clip = streamside_clip(line_geometry, line["side"], clip_distance)
        raise_geometry = raise_geometry.difference(clip)

        # 2c. Trim each end perpendicular to the breakline.
        extent = 3.0 * max_cell_diagonal + buffer_distance

        for anchor, toward in (
            (vertices[0], vertices[1]),
            (vertices[-1], vertices[-2]),
        ):
            cut = end_cut_polygon(anchor, toward, extent)
            if cut is not None:
                raise_geometry = raise_geometry.difference(cut)

        # 2b (part 2). Keep only parts sharing a length of the breakline.
        kept = []
        dropped = 0

        for part in polygon_parts(raise_geometry):
            shared = line_geometry.intersection(
                part.buffer(SNAP_TOLERANCE, 4)
            ).length()

            if shared > 10.0 * SNAP_TOLERANCE:
                kept.append(part)
            else:
                dropped += 1

        if not kept:
            raise QgsProcessingException(
                "no raise polygon remains after clipping."
            )

        raise_geometry = QgsGeometry.unaryUnion(kept)

        # 2d. Buffer with flat caps and mitred joins.
        if buffer_distance > 0:
            raise_geometry = miter_buffer(raise_geometry, buffer_distance)

        return raise_geometry, len(cells), dropped, cell_size
