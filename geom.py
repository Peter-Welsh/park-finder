"""Shape helpers for the park scripts."""
import math

M_PER_DEG = 111_320


def polygons(geometry):
    """A shape as a list of polygons, each a list of rings."""
    c = geometry["coordinates"]
    return {"Polygon": [c], "MultiPolygon": c}.get(geometry["type"], [])


def metres(shape, k):
    """The same polygons in local metres."""
    return [[[(x * k * M_PER_DEG, y * M_PER_DEG) for x, y in ring] for ring in poly] for poly in shape]


def in_ring(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def contains(shape, x, y):
    return any(in_ring(x, y, p[0]) and not any(in_ring(x, y, hole) for hole in p[1:]) for p in shape)


def to_segment(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy))) if dx or dy else 0
    return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)


def one_way_gap(a, b):
    return min(to_segment(x, y, p, q)
               for poly in a for x, y in poly[0]
               for other in b for ring in other for p, q in zip(ring, ring[1:]))


def gap(a, b):
    """Metres between two outlines (0 when one is inside the other)."""
    x, y = a[0][0][0]
    u, v = b[0][0][0]
    if contains(b, x, y) or contains(a, u, v):
        return 0
    return min(one_way_gap(a, b), one_way_gap(b, a))


def box(shape):
    xs, ys = zip(*(pt for poly in shape for pt in poly[0]))
    return min(xs), min(ys), max(xs), max(ys)


def near(a, b, d):
    """Quick test on bounding boxes before the slow distance calculation."""
    return a[0] - d <= b[2] and b[0] - d <= a[2] and a[1] - d <= b[3] and b[1] - d <= a[3]


def center(shape):
    ring = shape[0][0][:-1]
    return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
