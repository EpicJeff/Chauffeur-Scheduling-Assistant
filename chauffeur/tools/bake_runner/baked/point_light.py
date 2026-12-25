"""Filter Monte Carlo noise on connected flat model faces."""
import numpy as np


def planar_point_edges(triangles, faces, positions, normals, buried):
    valid = (triangles >= 0).all(axis=1)
    ids, faces = triangles[valid], faces[valid]
    normal = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    size = np.linalg.norm(normal, axis=1)
    # A shared vertex at a crease can carry only one sampled normal. Only
    # connect it to faces that agree with that normal.
    flat = (size > 0) & (np.einsum('ij,ikj->ik', normal, normals[ids]) > .9999 * size[:, None]).all(axis=1)
    edges = ids[flat][:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    edges = edges[~buried[edges].any(axis=1) & (edges[:, 0] != edges[:, 1])]
    size = len(positions)
    a, b = edges.T.astype(np.int64)
    keys = np.unique(np.concatenate((a * size + b, b * size + a)))
    start, end = np.divmod(keys, size)
    # A local plane fit in the two strongest coordinate axes preserves a
    # linear gradient even on an asymmetric triangulation or at its boundary.
    drop = np.abs(normals[start]).argmax(axis=1)
    delta = positions[end] - positions[start]
    row = np.arange(len(start))
    return start, end, delta[row, (drop + 1) % 3], delta[row, (drop + 2) % 3], positions


def smooth_point_patches(rgb, luma, start, end, positions):
    # Label the connected components of the graph after removing shadows.
    # Hook higher labels to lower labels, then compress paths in parallel.
    size = int(start.max()) + 1
    parent = np.arange(size, dtype=np.int32)
    directed = start > end
    high, low = start[directed], end[directed]
    while True:
        a, b = parent[high], parent[low]
        separate = a != b
        if not separate.any():
            break
        a, b = a[separate], b[separate]
        np.minimum.at(parent, np.maximum(a, b), np.minimum(a, b))
        while not np.array_equal(parent, parent[parent]):
            parent = parent[parent]

    points = start[np.r_[True, start[1:] != start[:-1]]]
    labels = parent[points]
    order = np.argsort(labels, kind='stable')
    points, labels = points[order], labels[order]
    stops = np.r_[0, np.flatnonzero(np.diff(labels)) + 1, len(points)]
    smoothed = np.zeros(size, bool)
    lengths = np.diff(stops)
    for n in np.unique(lengths[lengths >= 12]):
        starts = stops[:-1][lengths == n]
        # Batch equally sized components to keep the work in NumPy. Limit
        # the number of samples held by the temporary SVD arrays.
        batch = max(1, 65536 // n)
        for first in range(0, len(starts), batch):
            ids = points[starts[first:first + batch, None] + np.arange(n)]
            accepted, predicted = fit_point_patches(positions[ids], rgb[ids], luma[ids])
            rgb[ids[accepted]] = np.maximum(0, predicted[accepted])
            smoothed[ids[accepted]] = True
    return smoothed


def fit_point_patches(coords, measured, light):
    n = coords.shape[1]
    coords = coords.astype(np.float64)
    coords -= coords.mean(axis=1, keepdims=True)
    # Angularly matching faces form a planar patch. Use its own axes so the
    # fit is independent of orientation and triangle diagonals.
    axes, span, _ = np.linalg.svd(coords, full_matrices=False)
    planar = (span[:, 1] >= .001) & (span[:, 2] <= .005 * span[:, 1])
    u, v = np.moveaxis(axes[..., :2] * np.sqrt(n), -1, 0)
    design = np.stack([np.ones_like(u), u, v, u*u, u*v, v*v], axis=-1)
    mean = light.mean(axis=1, keepdims=True)
    predicted = np.broadcast_to(measured.mean(axis=1, keepdims=True), measured.shape).copy()
    residual = light - mean
    squared = (residual**2).sum(axis=1)
    for width in (3, 6):
        # Project onto orthonormal columns to handle skinny patches without
        # solving ill-conditioned normal equations.
        basis, strength, _ = np.linalg.svd(design[..., :width], full_matrices=False)
        model = basis @ (basis.swapaxes(-2, -1) @ measured)
        model_residual = light - model @ np.array([.2126, .7152, .0722])
        error = (model_residual**2).sum(axis=1)
        # Increase the model's order only when the additional structure
        # is stronger than the sample variance.
        supported = (strength[:, -1] > 1e-9 * strength[:, 0]) & (squared - error > 6 * error / (n - width))
        predicted[supported] = model[supported]
        residual[supported] = model_residual[supported]
        squared[supported] = error[supported]
    accepted = planar & (np.sqrt(squared / n) <= .10 * mean[:, 0])
    accepted &= np.max(np.abs(residual), axis=1) <= .27 * mean[:, 0]
    return accepted, predicted


def filter_point_light(rgb, edges):
    start, end, x, y, positions = edges
    if not len(start):
        return
    luma = rgb @ np.array([.2126, .7152, .0722], np.float32)
    lo, hi = np.minimum(luma[start], luma[end]), np.maximum(luma[start], luma[end])
    # Freeze the shadow boundary from the raw pass so repeated smoothing
    # cannot walk across it.
    use = (hi <= 1.5 * lo) & (hi > 0)
    start, end, x, y = start[use], end[use], x[use], y[use]
    if not len(start):
        return
    # On a consistently lit flat patch, pooling the whole patch gathers
    # more samples and avoids tying the result to the triangulation.
    smoothed = smooth_point_patches(rgb, luma, start, end, positions)
    todo = ~smoothed[start]
    start, end, x, y = start[todo], end[todo], x[todo], y[todo]
    if not len(start):
        return
    size = int(start.max()) + 1
    def sums(values):
        return np.bincount(start, weights=values, minlength=size)

    xx, xy, yy = sums(x*x), sums(x*y), sums(y*y)
    ridge = (xx + yy) * 1e-6 + 1e-15
    xx += ridge
    yy += ridge
    sx, sy = sums(x), sums(y)
    determinant = xx * yy - xy**2
    a, b = (yy * sx - xy * sy) / determinant, (xx * sy - xy * sx) / determinant
    weights = 1 - a[start] * x - b[start] * y
    total = 1 + sums(weights)
    # The intercept weights can be slightly negative at an irregular
    # boundary. Discard unstable stencils rather than extrapolate.
    unstable = sums(np.maximum(0, -weights)) > .15 * total
    weights[unstable[start]] = 0
    total[unstable] = 1
    for _ in range(6):
        neighbours = np.column_stack([sums(weights * rgb[end, channel]) for channel in range(3)])
        np.maximum(0, (rgb[:size] + neighbours) / total[:, None], out=rgb[:size])
