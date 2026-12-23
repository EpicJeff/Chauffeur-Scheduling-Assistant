"""Pinhole camera fit and propagation of image-mark errors into building geometry."""
from dataclasses import dataclass
from itertools import combinations
import math

import numpy as np


_PIXEL_ERROR = 2.
_INTERVAL = 2.  # Approximate 95% interval for a single coordinate.
_VERTICAL_WEIGHT = .4
_CAMERA_STEPS = np.array([.0001, .001, .001, .001, .00001, .00001, .00001])


@dataclass
class Camera:
    params: np.ndarray
    size: tuple
    covariance: np.ndarray
    used: list
    rejected: list
    residual: float
    opening_errors: dict


def _axes(params):
    yaw, pitch, roll = np.moveaxis(params[..., 4:], -1, 0)
    zeros = np.zeros_like(yaw)
    forward = np.stack([np.sin(yaw) * np.cos(pitch), np.cos(yaw) * np.cos(pitch), np.sin(pitch)], axis=-1)
    right = np.stack([np.cos(yaw), -np.sin(yaw), zeros], axis=-1)
    up = np.cross(right, forward)
    cos, sin = np.cos(roll)[..., None], np.sin(roll)[..., None]
    return forward, right * cos + up * sin, up * cos - right * sin


def _projection(params, points, size):
    fw, right, up = _axes(params)
    offset = points - params[..., None, 1:4]
    depth = np.sum(offset * fw[..., None, :], axis=-1)
    focal = params[..., 0, None] * size[0] / np.maximum(depth, .1)
    x = size[0] / 2 + focal * np.sum(offset * right[..., None, :], axis=-1)
    y = size[1] / 2 - focal * np.sum(offset * up[..., None, :], axis=-1)
    return np.stack([x, y], axis=-1), depth


def project(params, points, size):
    return project_with_depth(params, points, size)[0]


def project_with_depth(params, points, size):
    """Return image pixels and signed distance along the camera's forward axis."""
    return _projection(np.asarray(params), np.asarray(points), size)


def _jacobian(function, value, steps):
    sides = np.diag(steps)
    return ((function(value + sides) - function(value - sides)) / (2 * steps[:, None])).T


def _residual(params, world, pixels, size, ground, robust):
    error = (project(params, world, size) - pixels) * [1, _VERTICAL_WEIGHT]
    if robust:
        # Smooth Cauchy loss, applied only after a least-squares fit.
        squared = np.sum(error ** 2, axis=-1, keepdims=True) / 6 ** 2
        error *= np.sqrt(np.log1p(squared) / np.maximum(squared, 1e-30) + (squared == 0))
    priors = np.stack([10 * np.log(np.maximum(params[..., 0], .05) / 1.1),
                       (params[..., 3] - ground - 6) / 2.5, params[..., 6] / .025], axis=-1)
    return np.concatenate((error.reshape((*params.shape[:-1], -1)), priors), axis=-1)


def _fit(world, pixels, size, ground, start, *, robust=False):
    def residual(params):
        return _residual(params, world, pixels, size, ground, robust)

    params = np.asarray(start, dtype=float)
    error = residual(params)
    score = error @ error
    damping = .01
    for _ in range(65):
        jac = _jacobian(residual, params, _CAMERA_STEPS)
        normal = jac.T @ jac
        step = np.linalg.solve(normal + damping * np.diag(np.diag(normal) + 1e-9), -jac.T @ error)
        trial = params + step
        if .1 < trial[0] < 5 and abs(trial[5]) < 1.4:
            change = residual(trial)
            cost = change @ change
            if cost < score:
                improvement = score - cost
                params, error, score = trial, change, cost
                damping = max(1e-9, damping / 3)
                if improvement < 1e-7:
                    break
                continue
        damping *= 4
        if damping > 1e9:
            break
    return params, score


def _starts(world, pixels, normals, size, ground):
    centres = world.mean(axis=1)
    centre = centres.mean(axis=0)
    span = np.linalg.norm(world[:, 1, :2] - world[:, 0, :2], axis=1)
    apparent = np.linalg.norm(pixels[:, 1] - pixels[:, 0], axis=1)
    distance = np.clip(np.median(span * size[0] / np.maximum(apparent, 1)), 6, 600)
    direction = -normals.mean(axis=0)
    if np.linalg.norm(direction) < .1:
        direction = -normals[0]
    bearing = math.atan2(*direction)
    for focal, angle, scale in ((1.1, 0, 1), (.85, -.52, .75), (1.35, .52, .8)):
        yaw = bearing + angle
        xy = centre[:2] - distance * scale * np.array([math.sin(yaw), math.cos(yaw)])
        offset = centre[2] - (ground + 6)
        yield [focal, *xy, ground + 6, yaw, math.atan2(offset, distance), 0]


def solve_camera(openings, pixels, size, *, ground):
    """Fit small opening sets, maximize agreement, then robustly refit the inliers."""
    if len(openings) < 2:
        raise ValueError('Fewer than two usable opening marks.')
    world = np.array([ref['corners'] for ref in openings], dtype=float)
    pixels = np.asarray(pixels, dtype=float)
    normals = np.asarray([ref['normal'] for ref in openings])
    all_indices = np.arange(len(world))
    best = None

    def agreement(params):
        projected, depths = _projection(params, world, size)
        raw = projected - pixels
        errors = np.sqrt(np.mean(np.sum(raw ** 2, axis=-1), axis=1))
        weighted = np.sqrt(np.mean(np.sum((raw * [1, _VERTICAL_WEIGHT]) ** 2, axis=-1), axis=1))
        outside = np.sum((params[1:3] - world[:, 0, :2]) * normals, axis=1) > .1
        good = ((depths.min(axis=1) > .2) & outside & (weighted <= 10) & (errors <= 24)
                & (np.abs(raw[..., 0]).max(axis=1) <= 16))
        return good, errors, weighted

    def sample(indices, starts):
        nonlocal best
        x, y = world[indices], pixels[indices]
        for start in starts:
            params, _ = _fit(x.reshape(-1, 3), y.reshape(-1, 2), size, ground, start)
            good, _, weighted = agreement(params)
            count = int(good.sum())
            if count >= 2:
                rank = (count, -float(np.mean(weighted[good] ** 2)))
                if best is None or rank > best[0]:
                    best = rank, params, good
                if count == len(world) and rank[1] > -4:
                    break

    minimum = max(2, math.ceil(len(world) / 2))
    sample(all_indices, _starts(world, pixels, normals, size, ground))
    if len(world) > 2 and (best is None or best[0][0] < len(world)):
        pairs = list(combinations(all_indices, 2))
        tried = set()
        confident = False

        def sample_pair(pair, *, extra_starts=False):
            if pair in tried and not extra_starts:
                return
            indices = np.array(pair)
            starts = list(_starts(world[indices], pixels[indices], normals[indices], size, ground))
            # A poor hypothesis gets one start. Revisit alternate starts only
            # if the search still has no usable consensus, without repeating a fit.
            sample(indices, starts[1:] if extra_starts else starts[:1])
            tried.add(pair)

        if len(world) <= 9:
            for index in all_indices:
                subset = all_indices[all_indices != index]
                if len(subset) == 2:
                    sample_pair(tuple(subset))
                elif len(subset) > 2:
                    sample(subset, list(_starts(world[subset], pixels[subset], normals[subset], size, ground))[:1])
        order = np.random.default_rng(0).permutation(len(pairs))[:32]
        for trials, i in enumerate(order, 1):
            if best and best[0][0] == len(world):
                confident = True
                break
            sample_pair(pairs[i])
            if best and best[0][0] >= minimum:
                # Uniform pairs drawn without replacement. The independent
                # draw formula is an upper bound on missing an all-inlier pair.
                inlier_fraction = math.comb(best[0][0], 2) / len(pairs)
                if (1 - inlier_fraction) ** trials < .001:
                    confident = True
                    break
        if not confident:
            centres = pixels.mean(axis=1)
            spread = sorted(pairs, key=lambda pair: -math.dist(*centres[list(pair)]))
            diverse = [next(pair for pair in spread if i in pair) for i in all_indices]
            for pair in dict.fromkeys([*list(dict.fromkeys(diverse))[:16], *spread[:20]]):
                sample_pair(pair)
            if best is None or best[0][0] < minimum:
                for pair in sorted(tried):
                    sample_pair(pair, extra_starts=True)
                    if best and best[0][0] == len(world):
                        break

    if best is None or best[0][0] < minimum:
        raise ValueError('Fewer than two or less than half of the marked openings agree.')
    _, params, good = best
    for _ in range(4):
        x, y = world[good].reshape(-1, 3), pixels[good].reshape(-1, 2)
        params, _ = _fit(x, y, size, ground, params)
        params, _ = _fit(x, y, size, ground, params, robust=True)
        inliers, errors, weighted = agreement(params)
        if np.array_equal(good, inliers):
            break
        if inliers.sum() < minimum:
            raise ValueError('Too few openings agree after camera refit.')
        good = inliers
    else:
        raise ValueError('Opening agreement did not stabilize after camera refit.')
    residual = float(np.sqrt(np.mean(errors[good] ** 2)))
    if residual > 18 or np.sqrt(np.mean(weighted[good] ** 2)) > 8:
        raise ValueError('Camera reprojection error is too large.')
    jac = _jacobian(lambda p: _residual(p, x, y, size, ground, True), params, _CAMERA_STEPS)
    # Vertical drawing dimensions have lower weight. Preserve the full pose
    # covariance, including the correlated focal-length and distance uncertainty.
    _, singular, axes = np.linalg.svd(jac, full_matrices=False)
    if singular[-1] <= singular[0] * 1e-7:
        raise ValueError('The marked openings do not constrain the camera.')
    covariance = (axes.T * (max(_PIXEL_ERROR, residual) / singular) ** 2) @ axes
    ids = [ref['id'] for ref in openings]
    return Camera(params, tuple(size), covariance, [i for i, keep in zip(ids, good) if keep],
                  [i for i, keep in zip(ids, good) if not keep], residual, dict(zip(ids, map(float, errors))))


def _rays(params, points, size):
    fw, right, up = _axes(params)
    x, y = (np.asarray(points) - np.asarray(size) / 2).T / (params[0] * size[0])
    return fw + x[..., None] * right - y[..., None] * up


def _plane(params, pixels, size):
    rays = _rays(params, pixels, size)
    # Constrain the back-projected plane to vertical. Its horizontal normal
    # comes from both shaft endpoints; slight roll and mark errors are allowed.
    normal = np.cross(*rays)[:2]
    norm = np.linalg.norm(normal)
    if norm < 1e-8:
        raise ValueError('Shaft does not determine a vertical plane.')
    return normal / norm


def _sensitivity(measure, values, steps):
    gradient = []
    for change, step in zip(np.diag(steps), steps):
        gradient.append((measure(values + change) - measure(values - change)) / (2 * step))
    return np.asarray(gradient)


def _uncertainty(measure, *inputs):
    total = 0.
    pose = 0.
    for index, (values, steps, covariance) in enumerate(inputs):
        args = [entry[0] for entry in inputs]
        def vary(value):
            args[index] = value
            return measure(*args)
        gradient = _sensitivity(vary, values, steps)
        if covariance is None:
            total += _PIXEL_ERROR ** 2 * np.sum(gradient ** 2, axis=0)
        else:
            variance = np.einsum('i...,ij,j...->...', gradient, covariance, gradient)
            pose += np.maximum(0, variance)
    return _INTERVAL * np.sqrt(pose + total), _INTERVAL * np.sqrt(pose)


def _pose(camera):
    return camera.params, _CAMERA_STEPS, camera.covariance


def _marks(pixels):
    points = np.asarray(pixels, dtype=float).ravel()
    return points, np.full_like(points, .1), None


def weighted_estimate(marks):
    """Combine independent (value, interval) pairs by inverse variance."""
    marks = list(marks)
    weights = [1 / max(.001, error) ** 2 for _, error in marks]
    total = sum(weights)
    return sum(weight * value for weight, (value, _) in zip(weights, marks)) / total, total ** -.5


def vertical_hits(camera, points, axis, coordinate, *, plane_error=0):
    """Intersect pixels with a wall plane, retaining shared pose error in the mean."""
    def hits(params, pixels, offset):
        rays = _rays(params, pixels.reshape(-1, 2), camera.size)
        if np.any(np.abs(rays[:, axis]) < .01):
            raise ValueError('Viewing rays are nearly parallel to the reference plane.')
        distance = (coordinate + offset[0] - params[axis + 1]) / rays[:, axis]
        if np.any(distance <= 0):
            raise ValueError('The marked point lies behind the camera.')
        return params[1:4] + rays * distance[:, None]

    def quantities(*args):
        world = hits(*args)
        return np.r_[world.ravel(), world[:, 2].mean(), world[-1, 2] - world[0, 2]]

    offset = np.zeros(1)
    values = (camera.params, np.ravel(points), offset)
    world = hits(*values)
    error, _ = _uncertainty(quantities, _pose(camera), _marks(points),
                            (offset, np.array([.01]), np.array([[(plane_error / _INTERVAL) ** 2]])))
    return world, error[:-2].reshape(-1, 3), float(error[-2]), float(error[-1])


def row_hit(camera, shaft, start, end):
    start, end = np.asarray(start), np.asarray(end)
    length = math.dist(start, end)
    direction = (end - start) / length

    def measure(params, pixels):
        normal = _plane(params, pixels.reshape(2, 2), camera.size)
        denominator = normal @ direction
        if abs(denominator) < .02:
            raise ValueError('Shaft plane is nearly parallel to the row.')
        return float(normal @ (params[1:3] - start) / denominator)

    position = measure(camera.params, np.ravel(shaft))
    xy = start + position * direction
    if (xy - camera.params[1:3]) @ _axes(camera.params)[0][:2] <= 0:
        raise ValueError('Post lies behind the camera.')
    error, camera_error = _uncertainty(measure, _pose(camera), _marks(shaft))
    return {'position': position, 'error': float(error), 'camera_error': float(camera_error), 'xy': xy}


def floor_offset(camera, base, floor, origin, normal):
    """Signed distance of a marked base from a vertical reference line."""
    def measure(params, pixel):
        ray = _rays(params, pixel, camera.size)
        if abs(ray[2]) < .003 or (distance := (floor - params[3]) / ray[2]) <= 0:
            raise ValueError('Base ray does not resolve a point on the porch floor.')
        return float((params[1:3] + ray[:2] * distance - origin) @ normal)

    value = measure(camera.params, base)
    error, _ = _uncertainty(measure, _pose(camera), _marks(base))
    return value, float(error)


def shaft_offset(first, shaft_a, second, shaft_b, origin, normal):
    """Signed distance to the intersection of two vertical shaft planes."""
    def measure(p, a, q, b):
        matrix = np.array([_plane(p, a.reshape(2, 2), first.size),
                           _plane(q, b.reshape(2, 2), second.size)])
        if abs(np.linalg.det(matrix)) < .08:
            raise ValueError('The two shaft views are too nearly parallel.')
        xy = np.linalg.solve(matrix, [matrix[0] @ p[1:3], matrix[1] @ q[1:3]])
        if any((xy - params[1:3]) @ _axes(params)[0][:2] <= 0 for params in (p, q)):
            raise ValueError('Triangulated post is behind a camera.')
        return float((xy - origin) @ normal)

    values = (first.params, np.ravel(shaft_a), second.params, np.ravel(shaft_b))
    value = measure(*values)
    error, _ = _uncertainty(measure, _pose(first), _marks(shaft_a), _pose(second), _marks(shaft_b))
    return value, float(error)


def in_frame(camera, points):
    pixels, depth = _projection(camera.params, np.asarray(points), camera.size)
    return bool(np.all(depth > 0) and np.all(pixels >= 0) and np.all(pixels < camera.size))
