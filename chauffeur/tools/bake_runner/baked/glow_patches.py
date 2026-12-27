"""Fit glow patches to direct lamp light and find nearby opaque bulb blockers."""
import math

from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy as np

from point_samples import unit

LUMA = np.array([.2126, .7152, .0722])
CONTOURS = np.array([2., 4., 8.])
GLOW_THRESHOLD = 2.7
MAX_PATCHES = 32
MAX_BULBS = 64
RAYS = 6000
RAY_STEP = 1e-4
WALL_REACH = .6


def z_up(values):
    values = np.asarray(values)
    return np.stack((values[..., 0], -values[..., 2], values[..., 1]), axis=-1)


def rounded_y_up(vector):
    x, y, z = vector
    return [round(float(value), 4) for value in (x, z, -y)]


def solid_tree(triangles):
    # The queries do not depend on welded vertex indices.
    vertices = triangles.reshape(-1, 3).tolist()
    indices = np.arange(len(vertices), dtype=np.int32).reshape(-1, 3).tolist()
    return BVHTree.FromPolygons(vertices, indices, all_triangles=True)


class GlowGeometry:
    def __init__(self, data, *, burial_tree=None, burial_mask=None):
        self.owners = data.info.get('owners', ())
        solid = data.areas > 1e-12
        # Appended receiver strips measure light but never intercept rays.
        solid[getattr(data, "narrow_original_count", len(data.pos)):] = False
        if 'fillBlockers' in data.groups:
            solid[data.groups['fillBlockers']] = False
        stop = data.groups['covers'].stop
        solid[stop - data.info.get('receiverOnly', 0):stop] = False
        owner_index = np.full(len(solid), -1, dtype=np.int32)
        for index, owner in enumerate(self.owners):
            faces = slice(owner['first'], owner['first'] + owner['count'])
            owner_index[faces] = index
            if not owner['casts']:
                solid[faces] = False
        self.faces = np.flatnonzero(solid)
        self.face_owners = owner_index[self.faces]
        self.tree = None
        if burial_tree is not None and np.array_equal(solid, burial_mask):
            self.tree = burial_tree
        elif len(self.faces):
            self.tree = solid_tree(data.pos[self.faces])
        self.colors = np.asarray([material['rgb'] for material in data.info['materials']])

    def excluded(self, source):
        fixture = source['fixture']
        fixture = f'fixture:{fixture}' if fixture is not None else None
        origin = source['origin']
        excluded = np.zeros(len(self.owners) + 1, dtype=bool)
        for index, owner in enumerate(self.owners):
            box = owner.get('box')
            excluded[index] = ((fixture is not None and owner['id'] == fixture)
                               or bool(box and all(box[i] <= origin[i] <= box[i + 3] for i in range(3))))
        return excluded


def sphere(count, first=0, stop=None):
    index = np.arange(first, count if stop is None else stop) + .5
    z = 1 - 2 * index / count
    angle = math.pi * (1 + 5 ** .5) * index
    radius = np.sqrt(1 - z * z)
    return np.stack([radius * np.cos(angle), radius * np.sin(angle), z], axis=1)


SPHERE = sphere(RAYS)


def sample_rays(source):
    if source['piece']:
        cosine = SPHERE @ unit(z_up(np.asarray(source['normal'], dtype=float)))
        keep = cosine > .02
        return SPHERE[keep], 4 * math.pi / RAYS, cosine[keep]
    if source['axis'] and any(source['axis']):
        axis = unit(z_up(np.asarray(source['axis'], dtype=float)))
        outer, inner = source['outer'], source['inner']
        count = int(RAYS * 2 / (1 - outer))
        # Preserve the Fibonacci samples and skip latitudes outside the cone.
        angle = math.acos(outer)
        tilt = math.acos(np.clip(axis[2], -1, 1))
        high = math.cos(max(0, tilt - angle))
        low = math.cos(min(math.pi, tilt + angle))
        directions = sphere(count, max(0, int((1 - high) * count / 2) - 1),
                            min(count, math.ceil((1 - low) * count / 2) + 1))
        cosine = directions @ axis
        keep = cosine > outer
        t = np.clip((cosine[keep] - outer) / max(inner - outer, 1e-6), 0, 1)
        return directions[keep], 4 * math.pi / count, t * t * (3 - 2 * t)
    return SPHERE, 4 * math.pi / RAYS, np.ones(RAYS)


def ray_hits(geometry, start, directions, excluded, reach):
    """Collect BVH hits, stepping past excluded owners along the same ray."""
    positions = np.empty((len(directions), 3))
    normals = np.empty_like(positions)
    faces = np.full(len(directions), -1, dtype=np.int32)
    distances = np.empty(len(directions))
    cast = geometry.tree.ray_cast
    owner = geometry.face_owners
    for index, direction in enumerate(directions):
        origin, ray = start, Vector(direction)
        travelled = 0.
        for _ in range(64):
            if travelled >= reach:
                break
            point, normal, face, distance = cast(origin, ray, min(reach - travelled, 1e6))
            if point is None:
                break
            travelled += distance
            if not excluded[owner[face]]:
                positions[index], normals[index] = point, normal
                faces[index], distances[index] = face, travelled
                break
            origin = point + ray * RAY_STEP
            travelled += RAY_STEP
    return positions, normals, faces, distances


def fit(light, area):
    """Find the peak and height whose brightness contours enclose the measured areas."""
    peak = light.max()
    contours = CONTOURS[CONTOURS < peak * .8]
    if len(contours) >= 2:
        areas = np.array([area[light > level].sum() for level in contours]) / math.pi
        matrix = np.stack([contours ** (-2 / 3), -np.ones(len(contours))], axis=1)
        (scale, height_squared), *_ = np.linalg.lstsq(matrix, areas, rcond=None)
        if height_squared > 1e-6 and scale > 0:
            return (scale / height_squared) ** 1.5, math.sqrt(height_squared)
    level = contours[0] if len(contours) else peak * .5
    enclosed = area[light > level].sum() / math.pi
    return peak, math.sqrt(enclosed / max((peak / level) ** (2 / 3) - 1, 1e-3))


def connected(positions, seed, mask, spacing):
    """Find the hits joined to the seed by gaps their ray spacing can span."""
    indices = np.flatnonzero(mask)
    points, limits = positions[indices], spacing[indices]
    frontier = [int(np.searchsorted(indices, seed))]
    visited = np.zeros(len(indices), dtype=bool)
    visited[frontier] = True
    remaining = np.flatnonzero(~visited)
    while frontier and remaining.size:
        current = frontier.pop()
        delta = points[remaining] - points[current]
        near = np.sum(delta * delta, axis=1) < np.maximum(limits[remaining], limits[current]) ** 2
        neighbours = remaining[near]
        visited[neighbours] = True
        frontier.extend(neighbours.tolist())
        remaining = remaining[~near]
    return indices[visited]


def surface_patches(positions, normals, colors, light, area):
    left = light > CONTOURS[0]
    spacing = np.maximum(.15, 2.5 * np.sqrt(area))
    while left.any():
        seed = np.flatnonzero(left)[light[left].argmax()]
        normal = normals[seed]
        same_plane = left & (normals @ normal > .7) & (np.abs((positions - positions[seed]) @ normal) < .12)
        indices = connected(positions, seed, same_plane, spacing)
        left[indices] = False
        points = positions[indices]
        weights = area[indices] * np.minimum(light[indices], 8)
        center = np.average(points, axis=0, weights=weights)

        # Split long washes along their principal axis.
        if len(points) > 4:
            eigenvalues, axes = np.linalg.eigh(np.cov((points - center).T, aweights=weights))
            ratio = math.sqrt(max(eigenvalues[2], 1e-9) / max(eigenvalues[1], 1e-9))
            parts = max(1, min(4, round(ratio)))
            along = (points - center) @ axes[:, 2]
        else:
            parts, along = 1, np.zeros(len(points))
        edges = np.linspace(along.min() - 1e-6, along.max(), parts + 1)
        for low, high in zip(edges, edges[1:]):
            group = indices[(along > low) & (along <= high)]
            if len(group) < 3:
                continue
            peak, height = fit(light[group], area[group])
            color = np.average(colors[group], axis=0, weights=area[group])
            hits = positions[group]
            center = np.average(hits, axis=0, weights=area[group] * np.minimum(light[group], 8))
            center = hits[np.linalg.norm(hits - center, axis=1).argmin()]
            # Rank by area above the glow threshold and cap the brightness term.
            radius_squared = height**2 * max((peak / GLOW_THRESHOLD) ** (2 / 3) - 1, 0)
            score = math.pi * radius_squared * min(max(light[group].max() / GLOW_THRESHOLD - 1, 0), 1.2)
            yield score, dict(position=rounded_y_up(center), normal=rounded_y_up(normal),
                              h=max(.0001, round(height, 4)),
                              e=np.round(peak * color / (color @ LUMA), 4).tolist())


def source_patches(data, geometry, source, start, excluded, reach):
    directions, weight, shape = sample_rays(source)
    positions, normals, faces, distance = ray_hits(geometry, start, directions, excluded, reach)
    hit = (faces >= 0) & (shape > 0)
    positions, normals, directions = positions[hit], normals[hit], directions[hit]
    cosine = -np.sum(normals * directions, axis=1)
    normals[cosine < 0] *= -1
    cosine = np.abs(cosine)
    lit = cosine >= .02
    cosine, distance = cosine[lit], distance[hit][lit]
    colors = geometry.colors[data.mat[geometry.faces[faces[hit][lit]]]]
    fade = np.maximum(1 - (distance / reach) ** 4, 0) ** 2
    intensity = source['cd'] * shape[hit][lit] * cosine * fade / (math.pi * np.maximum(distance**2, .01))
    light = intensity * (colors @ LUMA)
    area = weight * distance**2 / cosine
    bright = (light > CONTOURS[0]) & (area > 0)
    return surface_patches(positions[lit][bright], normals[lit][bright], colors[bright], light[bright], area[bright])


def bulb_walls(geometry, start, excluded):
    nearby = geometry.tree.find_nearest_range(start, WALL_REACH)
    # The polygon index also makes equal-distance hits deterministic.
    eligible = sorted((hit for hit in nearby if hit[3] > 1e-6 and not excluded[geometry.face_owners[hit[2]]]),
                      key=lambda hit: (hit[3], hit[2]))
    if not eligible:
        return []
    point, normal, _, distance = eligible[0]
    first = point - start
    walls = [rounded_y_up(first)]
    for candidate, candidate_normal, _, separation in eligible[1:]:
        # Adjacent triangles on the same plane are part of the first wall.
        if abs(candidate_normal.dot(normal)) > .999 and abs((candidate - point).dot(normal)) < RAY_STEP:
            continue
        other = candidate - start
        if first.dot(other) < distance * separation * math.sqrt(.5):
            walls.append(rounded_y_up(other))
            break
    return walls


def lamp_glow(data, lamp, geometry, *, sources, omitted=None):
    """Return the manifest glow for one lamp, using the scene's shared BVH."""
    reach = lamp['samples'][0].get('range') if sources else None
    reach = reach if reach is not None and reach > 0 else math.inf
    patches, bulbs = [], {}
    for source in sources:
        start = Vector(z_up(source['origin']))
        excluded = geometry.excluded(source)
        if geometry.tree is not None:
            patches.extend(source_patches(data, geometry, source, start, excluded, reach))
        # The export writes three zeros where a lamp has no direction.
        if not any(source['axis'] or ()) and not any(source['normal'] or ()):
            position = tuple(source['origin'])
            if position not in bulbs:
                walls = bulb_walls(geometry, start, excluded) if geometry.tree is not None else []
                bulbs[position] = dict(position=rounded_y_up(start), walls=walls)

    cutoff = .02 * sum(score for score, _ in patches)
    ranked = sorted((row for row in patches if row[0] > cutoff), key=lambda row: -row[0])
    if omitted is not None:
        omitted['patches'] += max(0, len(ranked) - MAX_PATCHES)
        omitted['bulbs'] += max(0, len(bulbs) - MAX_BULBS)
    return dict(patches=[patch for _, patch in ranked[:MAX_PATCHES]], bulbs=list(bulbs.values())[:MAX_BULBS])
