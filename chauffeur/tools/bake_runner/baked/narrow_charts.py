"""Measure exposed strips of charts smaller than a coarse texel."""
import math
import numpy as np

DEPTHS = np.linspace(.05, .95, 9)


def choose_strip(openness):
    values = {i: openness(float(DEPTHS[i])) for i in (4, 0, 8)}
    best = max(values.values())
    if best <= 0 or min(values.values()) >= .25 * best:
        return 0., 1.
    for i in range(9):
        if i not in values:
            values[i] = openness(float(DEPTHS[i]))
    peak = max(range(9), key=values.get)
    best = values[peak]
    if best <= 0:
        return 0., 1.
    lo = hi = peak
    while lo > 0 and values[lo-1] >= .25 * best:
        lo -= 1
    while hi < 8 and values[hi+1] >= .25 * best:
        hi += 1
    return (0. if lo == 0 else float((DEPTHS[lo-1]+DEPTHS[lo])/2),
            1. if hi == 8 else float((DEPTHS[hi]+DEPTHS[hi+1])/2))


def clip_strip(positions, normals, uv, materials, axis, lower, upper):
    """Clip in UV space, interpolating every corner attribute, then restore span."""
    low, high = uv[..., axis].min(), uv[..., axis].max()
    left, right = low + (high-low)*lower, low + (high-low)*upper
    triangles, mats = [], []
    for pos, nor, coords, material in zip(positions, normals, uv, materials):
        polygon = list(np.concatenate((pos, nor, coords), axis=1))
        for border, sign in ((left, 1), (right, -1)):
            result = []
            for a, b in zip(polygon, polygon[1:]+polygon[:1]):
                da, db = sign*(a[6+axis]-border), sign*(b[6+axis]-border)
                if da >= 0:
                    result.append(a)
                if (da >= 0) != (db >= 0):
                    result.append(a + (b-a)*(da/(da-db)))
            polygon = result
        for i in range(1, len(polygon)-1):
            tri = np.array([polygon[0], polygon[i], polygon[i+1]])
            a, b = tri[1,6:]-tri[0,6:], tri[2,6:]-tri[0,6:]
            if abs(a[0]*b[1]-a[1]*b[0]) > 1e-14:
                triangles.append(tri)
                mats.append(material)
    values = np.asarray(triangles)
    if not len(values):
        return positions, normals, uv, materials
    values[..., 6+axis] = low + (values[..., 6+axis]-left)*(high-low)/(right-left)
    return values[..., :3], values[..., 3:6], values[..., 6:], np.asarray(mats)


def trim_narrow_charts(data, groups, tree):
    """Bake only the connected exposed strip, leaving source faces as blockers.

    Cycles samples the whole texel: a covered part of a narrow face darkens
    the part you see. Stretch a trimmed copy across the original UV span.
    """
    from mathutils import Vector

    cached = getattr(data, 'narrow_replacements', None)
    if cached is not None:
        for chart, faces in cached.items():
            for group in groups:
                group.pop(chart, None)
            groups[1][chart] = faces
        return 0, len(cached)
    additions = []
    replacements = {}
    next_face = len(data.pos)
    looked = moved = 0
    # Equal-area disk samples map to a cosine-weighted hemisphere. No RNG.
    rays = []
    for i in range(8):
        radius = math.sqrt((i + .5) / 8)
        angle = i * math.pi * (3 - math.sqrt(5))
        rays.append((radius * math.cos(angle), radius * math.sin(angle), math.sqrt(1-radius**2)))
    frame_cache = {}
    # Index once, not one scan of all triangles for every chart.
    faces_by_chart = {}
    for group in groups:
        for chart, faces in group.items():
            faces_by_chart.setdefault(chart, []).append(faces)
    for chart, parts in faces_by_chart.items():
        faces = np.concatenate(parts)
        uv = data.uv[faces].astype(np.float64) * data.page
        low, high = uv.min(axis=(0, 1)), uv.max(axis=(0, 1))
        span = high - low
        axes = np.flatnonzero((span > 1e-7) & (span < 1 - 1e-6))
        if not len(axes):
            continue
        looked += 1
        if tree is None:
            continue
        positions = data.pos[faces].astype(np.float64)
        normals = data.nor[faces].astype(np.float64)
        materials = data.mat[faces]
        trimmed = False
        for axis in axes:
            a = uv[:, 0]
            matrices = np.stack((uv[:, 1]-a, uv[:, 2]-a), axis=-1)
            determinant = matrices[:,0,0]*matrices[:,1,1]-matrices[:,0,1]*matrices[:,1,0]
            valid = np.abs(determinant) > 1e-12
            if not valid.any():
                continue
            a, matrices = a[valid], matrices[valid]
            pos, nor, mat = positions[valid], normals[valid], materials[valid]
            inverse = matrices[:, ::-1, ::-1].copy()
            inverse[:,0,1] = -matrices[:,0,1]
            inverse[:,1,0] = -matrices[:,1,0]
            inverse /= determinant[valid, None, None]
            e, f = pos[:, 1]-pos[:, 0], pos[:, 2]-pos[:, 0]
            geometric = np.stack((e[:,1]*f[:,2]-e[:,2]*f[:,1],
                                  e[:,2]*f[:,0]-e[:,0]*f[:,2],
                                  e[:,0]*f[:,1]-e[:,1]*f[:,0]), axis=-1)
            geometric /= np.maximum(np.linalg.norm(geometric, axis=1, keepdims=True), 1e-20)
            # Transform all candidate stations together. Per-depth NumPy setup
            # costs more than the BVH queries on tens of thousands of hairlines.
            points = np.tile(low + span * .5, (9, 3, 1))
            points[:, :, axis] = (low[axis] + span[axis] * DEPTHS)[:, None]
            if 1-axis not in axes:
                points[:, :, 1-axis] = low[1-axis] + span[1-axis] * np.array([.15, .5, .85])
            points = points.reshape(-1, 2)
            bary = np.einsum('fij,fsj->fsi', inverse, points[None] - a[:, None])
            bary = np.concatenate((1-bary.sum(axis=-1, keepdims=True), bary), axis=-1)
            inside = (bary >= -1e-6).all(axis=-1)
            present = inside.any(axis=0)
            face = inside.argmax(axis=0)
            weights = bary[face, np.arange(27)]
            sample_pos = np.einsum('si,sij->sj', weights, pos[face])
            # Flat charts share a normal and ray frame at every station.
            # Avoid interpolating and normalizing 27 copies of that vector.
            if ((nor == nor[0,0]).all() and (mat == mat[0]).all()
                    and (nor[0,0].any() or (geometric == geometric[0]).all())):
                normal = nor[0,0].copy() if nor[0,0].any() else geometric[0].copy()
                normal /= np.linalg.norm(normal)
                if data.info['materials'][mat[0]]['side'] == 1:
                    normal *= -1
                sample_pos += normal * .0001
                unique = normal[None]
                frame_ids = np.zeros(27, dtype=np.int32)
            else:
                sample_nor = np.einsum('si,sij->sj', weights, nor[face])
                lengths = np.linalg.norm(sample_nor, axis=1)
                sample_nor[lengths < 1e-6] = geometric[face[lengths < 1e-6]]
                sample_nor /= np.linalg.norm(sample_nor, axis=1, keepdims=True)
                sides = np.array([data.info['materials'][mat[f]]['side'] for f in face])
                sample_nor[sides == 1] *= -1
                sample_pos += sample_nor * .0001
                unique, frame_ids = np.unique(sample_nor, axis=0, return_inverse=True)
            frames = []
            for normal in unique:
                key = tuple(normal)
                if key not in frame_cache:
                    n = Vector(normal)
                    tangent = n.orthogonal().normalized()
                    side = n.cross(tangent)
                    frame_cache[key] = [tangent*x + side*y + n*z for x, y, z in rays]
                frames.append(frame_cache[key])
            if len(frame_cache) > 256:
                frame_cache.clear()
            origins = [Vector(pos) for pos in sample_pos]
            cast = tree.ray_cast

            def score(depth):
                index = int(round((depth-.05)/.1125))
                total = count = 0
                for station in range(index*3, index*3+3):
                    if present[station]:
                        for ray in frames[frame_ids[station]]:
                            # Black backs on one-sided Cycles materials remain
                            # opaque, just as two-sided materials do.
                            total += cast(origins[station], ray, .05)[0] is None
                        count += 8
                return total / count if count else 0.

            lower, upper = choose_strip(score)
            if lower > 0 or upper < 1:
                positions, normals, uv, materials = clip_strip(
                    positions, normals, uv, materials, axis, lower, upper)
                trimmed = True
        if trimmed:
            size = len(positions)
            new_faces = np.arange(next_face, next_face+size)
            next_face += size
            additions.append((positions, normals, uv/data.page, materials,
                              np.full(size, data.chart[faces[0]], dtype=data.chart.dtype),
                              np.full(size, chart, dtype=data.chart_ids.dtype)))
            replacements[chart] = new_faces
            moved += 1
    if additions:
        for field, index in (('pos', 0), ('nor', 1), ('uv', 2), ('mat', 3), ('chart', 4), ('chart_ids', 5)):
            original = getattr(data, field)
            setattr(data, field, np.concatenate([original] + [row[index] for row in additions]).astype(original.dtype))
        added = next_face - len(data.areas)
        triangles = data.pos[-added:]
        area = np.linalg.norm(np.cross(triangles[:,1]-triangles[:,0], triangles[:,2]-triangles[:,0]), axis=1)
        data.areas = np.concatenate((data.areas, area))
        data.point = np.concatenate((data.point, np.full((added,3), -1, data.point.dtype)))
        for chart, faces in replacements.items():
            for group in groups:
                group.pop(chart, None)
            groups[1][chart] = faces
    data.narrow_original_count = getattr(data, 'narrow_original_count', len(data.pos) if not additions else len(data.pos)-added)
    data.narrow_replacements = replacements
    return looked, moved
