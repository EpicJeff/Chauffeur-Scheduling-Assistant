"""Choose sampling positions for the exported model points."""
import numpy as np


BOUNDARY_INSET = .05


def unit(vectors):
    length = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return np.divide(vectors, length, out=np.zeros_like(vectors), where=length > 0)


def legacy_inset(vertices, triangles):
    toward = (triangles.mean(axis=1) - vertices) * .1
    length = np.linalg.norm(toward, axis=1)
    return toward * np.minimum(1, .005 / np.maximum(length, 1e-12))[:, None]


def flat_neighbours(vertices, triangles, geometric, groups):
    # Weld only exact world-space positions within a model. IDs and shading
    # remain separate. In particular, a small physical gap stays open.
    x, y, z = vertices.T
    order = np.lexsort((z, y, x, groups))
    split = (vertices[order[1:]] != vertices[order[:-1]]).any(axis=1)
    split |= groups[order[1:]] != groups[order[:-1]]
    weld = np.empty(len(vertices), np.int32)
    weld[order] = np.cumsum(np.r_[False, split], dtype=np.int32)
    start = weld[triangles].ravel()
    end = start.reshape(-1, 3)[:, [1, 2, 0]].ravel()
    keys = np.minimum(start, end).astype(np.int64) * len(vertices) + np.maximum(start, end)
    order = np.argsort(keys)
    split = np.flatnonzero(np.diff(keys[order])) + 1
    stops = np.r_[0, split, len(order)]
    counts = np.diff(stops)
    pairs = stops[:-1][counts == 2]
    a, b = order[pairs], order[pairs + 1]
    opposite = (start[a] == end[b]) & (start[a] != end[a])
    same_plane = np.linalg.norm(geometric[a // 3] - geometric[b // 3], axis=1) <= .0002
    neighbours = np.full(len(start), -1, np.int32)
    # Ambiguous edges break the fan unless the four uses below identify two skins.
    neighbours[order[np.repeat(counts > 2, counts)]] = -2
    neighbours[a[~opposite]] = neighbours[b[~opposite]] = -2
    join = opposite & same_plane
    neighbours[a[join]], neighbours[b[join]] = b[join], a[join]

    # Two coincident skins have two uses per winding normal. Pair only when
    # each skin has exactly one half-edge in each direction along the seam.
    four_uses = stops[:-1][counts == 4]
    quads = order[four_uses[:, None] + np.arange(4)]
    normals = geometric[quads // 3]
    difference = normals[:, :, None] - normals[:, None, :]
    same_skin = np.linalg.norm(difference, axis=-1) <= .0002
    back_skin = np.linalg.norm(normals[:, :, None] + normals[:, None, :], axis=-1) <= .0002
    edge_start, edge_end = start[quads], end[quads]
    reverse = (edge_start[:, :, None] == edge_end[:, None, :]) & (edge_start != edge_end)[:, :, None]
    matches = same_skin & reverse
    two_skins = ((same_skin.sum(axis=2) == 2) & (back_skin.sum(axis=2) == 2)
                 & (matches.sum(axis=2) == 1)).all(axis=1)
    quad, half_edge, partner = np.nonzero(matches & two_skins[:, None, None])
    neighbours[quads[quad, half_edge]] = quads[quad, partner]
    return neighbours, weld


def boundary_inset(vertices, normals, selected_planes, faces, triangles, groups, legacy, distance):
    """Find the inward bisector of each open, coplanar vertex fan."""
    result = legacy.copy()
    valid = (triangles >= 0).all(axis=1)
    if not valid.any():
        return result
    triangles, faces = triangles[valid], faces[valid]
    edge = np.roll(faces, -1, axis=1) - faces
    geometric = unit(np.cross(edge[:, 0], -edge[:, 2]))
    # Keep the old sample at a shared crease, on a smoothly shaded curve,
    # or where one exported ID stands for slightly different positions.
    aligned = np.einsum('ij,ikj->ik', geometric, normals[triangles]) >= .9999
    aligned &= (np.linalg.norm(geometric[:, None] - selected_planes[triangles], axis=2) <= .0002)
    exact = (faces == vertices[triangles]).all(axis=2)
    flat = normals.any(axis=1)
    flat[triangles[~(aligned & exact)]] = False
    neighbours, weld = flat_neighbours(vertices, triangles, geometric, groups)
    ids = triangles.ravel()
    # A split shading ID can be flat even if another ID on the same fan
    # belongs to a crease. Traverse across the seam, then move only flat IDs.
    flat_weld = np.zeros(len(vertices), bool)
    flat_weld[weld[flat]] = True
    first = np.flatnonzero((neighbours < 0) & flat_weld[weld[ids]])
    previous = np.arange(len(neighbours), dtype=np.int32).reshape(-1, 3)[:, [2, 0, 1]].ravel()
    geometric = geometric[first // 3]
    frontier = np.arange(len(first))
    corner = first
    last = np.full(len(first), -1, np.int32)
    steps = []
    # Each step walks all currently open fans across one triangle at once.
    # Starting at breaks too identifies every non-closed fan, including one
    # with no open edge. A manifold open fan ends at its other boundary.
    while len(frontier):
        steps.append((frontier, corner))
        incoming = previous[corner]
        across = neighbours[incoming]
        stop = across == -1
        last[frontier[stop]] = incoming[stop]
        advance = across >= 0
        frontier, corner = frontier[advance], across[advance]

    closed = np.zeros(len(vertices), bool)
    closed[ids] = flat[ids]
    path_ok = (neighbours[first] == -1) & (last >= 0)
    broken = np.zeros(len(vertices), bool)
    for fan, corner in steps:
        closed[ids[corner]] = False
        broken[ids[corner[~path_ok[fan]]]] = True
    result[closed] = 0
    edge = edge.reshape(-1, 3)
    direction = unit(np.cross(geometric, unit(edge[first]) + unit(edge[last])))
    width = np.zeros(len(first), np.float32)
    for fan, corner in steps:
        # The bisector can run in a different triangle from the one picked
        # for the original probe. Only use triangles whose wedge contains it.
        ray, normal = direction[fan], geometric[fan]
        left, right = edge[corner], -edge[previous[corner]]
        cross_left = np.einsum('ij,ij->i', np.cross(left, ray), normal)
        cross_right = np.einsum('ij,ij->i', np.cross(ray, right), normal)
        inside = path_ok[fan] & (cross_left >= -1e-6 * np.linalg.norm(left, axis=1))
        inside &= cross_right >= -1e-6 * np.linalg.norm(right, axis=1)
        span = np.einsum('ij,ij->i', np.cross(left, right), normal)
        slope = cross_left + cross_right
        reach = np.divide(span, slope, out=np.zeros_like(span), where=inside & (slope > 0))
        np.maximum.at(width, fan, reach)
    # One quarter of the chord within the incident triangle is a conservative
    # bound on the local width of the whole face in this direction.
    offset = direction * np.minimum(distance, .25 * width)[:, None]
    for fan, corner in steps:
        use = path_ok[fan] & flat[ids[corner]] & ~broken[ids[corner]] & (width[fan] > 0)
        result[ids[corner[use]]] = offset[fan[use]]
    return result
