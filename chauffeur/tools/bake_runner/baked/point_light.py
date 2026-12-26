"""Filter Monte Carlo noise on connected flat model faces."""
import numpy as np

LUMA = np.array([.2126, .7152, .0722], np.float32)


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


def smooth_point_patches(rgb, luma, sigma, start, end, positions):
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
            accepted, predicted = fit_point_patches(positions[ids], rgb[ids], luma[ids], sigma[ids])
            rgb[ids[accepted]] = np.maximum(0, predicted[accepted])
            smoothed[ids[accepted]] = True
    return smoothed


def fit_point_patches(coords, measured, light, sigma):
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
    nonuniform = np.zeros(len(coords), bool)
    residual = light - mean
    squared = (residual**2).sum(axis=1)
    for width in (3, 6):
        # Project onto orthonormal columns to handle skinny patches without
        # solving ill-conditioned normal equations.
        basis, strength, _ = np.linalg.svd(design[..., :width], full_matrices=False)
        model = basis @ (basis.swapaxes(-2, -1) @ measured)
        model_residual = light - model @ LUMA
        error = (model_residual**2).sum(axis=1)
        # Increase the model's order only when the additional structure
        # is stronger than the sample variance.
        supported = (strength[:, -1] > 1e-9 * strength[:, 0]) & (squared - error > 10 * error / (n - width))
        predicted[supported] = model[supported]
        residual[supported] = model_residual[supported]
        squared[supported] = error[supported]
        nonuniform |= supported
    # A plausible patch must explain the measured variations at the noise
    # level, both across the face and at individual points.
    relative = np.abs(residual) / np.maximum(sigma, 1e-6 * light)
    accepted = planar & (np.mean(relative**2, axis=1) <= np.where(nonuniform, 1.15, 1.7))
    accepted &= np.max(relative, axis=1) <= np.where(nonuniform, 2.8, 3.5)
    return accepted, predicted


def point_noise(luma, edges, half_difference):
    start, end, *_ = edges
    # The signed half difference estimates the standard error of the mean.
    # Pool relative variance over the mesh so one unusually small difference
    # doesn't set the budget, and bright points don't set it for dim ones.
    scale = np.maximum(luma, np.finfo(np.float32).tiny)
    difference = half_difference / scale[:, None]
    variance = np.column_stack((difference, difference @ LUMA))**2
    count = 1 + np.bincount(start, minlength=len(luma))
    for _ in range(4):
        variance = (variance + np.column_stack([
            np.bincount(start, weights=variance[end, channel], minlength=len(luma))
            for channel in range(4)])) / count[:, None]
    return np.sqrt(variance) * luma[:, None]


def noisy_points(luma, edges, noise, scale, power):
    # Edges are sorted by start ID and exclude buried and nonplanar points.
    start, end, *_ = edges
    if not len(start):
        return start
    points = start[np.r_[True, start[1:] != start[:-1]]]
    count = 1 + np.bincount(start, minlength=len(luma))[points]
    # Size the sampling decision at the patch's light level. A zero from
    # both passes carries no noise estimate of its own.
    neighbour_light = np.bincount(start, weights=luma[end], minlength=len(luma))
    level = (luma[points] + neighbour_light[points]) / count
    variance = noise[:, 3]**2
    neighbour_variance = np.bincount(start, weights=variance[end], minlength=len(luma))
    pooled_sigma = np.sqrt((variance[points] + neighbour_variance[points]) / count)
    sigma = np.maximum(noise[points, 3], pooled_sigma)
    codes = np.minimum(254, np.floor(255 * (np.minimum(level, scale) / scale)**(1 / power)))
    step = scale * (((codes + 1) / 255)**power - (codes / 255)**power)
    return points[(sigma > .04 * level) & (sigma > step)]


def filter_point_light(rgb, edges, half_difference, *, noise=None):
    """Move the measured mean only within its sampling uncertainty."""
    start = edges[0]
    if not len(start) or not half_difference.any():
        return
    size = int(start.max()) + 1
    rgb = rgb[:size]
    luma = rgb @ LUMA
    raw = rgb.copy()
    if noise is None:
        noise = point_noise(luma, edges, half_difference[:size])

    smooth_point_light(rgb, raw, edges, luma, noise[:, 3])
    np.clip(rgb, raw - 2 * noise[:, :3], raw + 2 * noise[:, :3], out=rgb)


def smooth_point_light(rgb, raw, edges, luma, sigma):
    start, end, x, y, positions = edges
    # Freeze the shadow boundary from the raw pass so smoothing cannot walk
    # across it. A jump also has to exceed uncertainty on both sides.
    delta = np.abs(luma[start] - luma[end])
    joint = np.hypot(sigma[start], sigma[end])
    use = (delta <= 3.5 * joint) & (luma[start] > 0) & (luma[end] > 0)
    shadow = np.bincount(start, weights=(delta > 2 * joint) & (luma[end] > 0),
                         minlength=len(rgb)) > 0
    start, end, x, y, delta, joint = (field[use] for field in (start, end, x, y, delta, joint))
    if not len(start):
        return
    smoothed = smooth_point_patches(rgb, luma, sigma, start, end, positions)
    if smoothed.any():
        # A real pocket of light or shade may be too small to reject the
        # whole patch. Leave more of a residual when its neighbours show
        # the same departure from the fitted surface.
        region = slice(len(smoothed))
        fitted = rgb[region] @ LUMA
        residual = luma[region] - fitted
        error = np.divide(residual, sigma[region], out=np.zeros_like(residual), where=sigma[region] > 0)
        peer_count = np.bincount(start, minlength=len(smoothed))
        peer_error = np.bincount(start, weights=error[end], minlength=len(smoothed))
        coherent = (error + peer_error) * np.sign(error) / (1 + peer_count)
        keep = np.clip((coherent - 1.15) / .55, 0, 1)
        rgb[region] += keep[:, None] * (raw[region] - rgb[region])
    todo = ~smoothed[start] & ~shadow[start]
    start, end, x, y, delta, joint = (field[todo] for field in (start, end, x, y, delta, joint))
    if not len(start):
        return
    size = int(start.max()) + 1
    def sums(values):
        return np.bincount(start, weights=values, minlength=size)

    # In rejected patches make a conservative local estimate, weighting
    # neighbours by the support for their having the same light.
    contrast = np.divide(delta, joint, out=np.zeros_like(joint), where=joint > 0)
    support = np.exp(-.5 * contrast**2)
    xx, xy, yy = sums(support*x*x), sums(support*x*y), sums(support*y*y)
    ridge = (xx + yy) * 1e-6 + 1e-15
    xx += ridge
    yy += ridge
    sx, sy = sums(support*x), sums(support*y)
    determinant = xx * yy - xy**2
    a, b = (yy * sx - xy * sy) / determinant, (xx * sy - xy * sx) / determinant
    weights = support * (1 - a[start] * x - b[start] * y)
    total = 1 + sums(weights)
    # The intercept weights can be slightly negative at an irregular
    # boundary. Discard unstable stencils rather than extrapolate.
    unstable = sums(np.maximum(0, -weights)) > .15 * total
    skip = unstable | (np.bincount(start, minlength=size) < 3)
    weights[skip[start]] = 0
    total[skip] = 1
    neighbours = np.column_stack([sums(weights * (rgb[end, channel] - rgb[start, channel]))
                                  for channel in range(3)])
    np.maximum(0, rgb[:size] + .5 * neighbours / total[:, None], out=rgb[:size])
