"""MIT authored, neutral PBR finishes. No network or binary source assets.

Coordinates are one periodic tile: x follows the eave/board, y follows world
up (image rows run down, and Three flips image textures). Heights are in feet;
Sobel derivatives use the real tile dimensions, with OpenGL green pointing up.
"""
from pathlib import Path

import numpy as np
from PIL import Image

# id: display name, tile feet, tintable, roughness
RECIPES = {
    'lap_siding_smooth': ('Smooth painted clapboard', [8, 2.5], True, .50),
    'lap_siding_cedar': ('Cedar-grain fibre-cement lap', [12, 3.5], True, .65),
    'dutch_lap_vinyl': ('Double Dutch lap vinyl', [12, 2.667], True, .43),
    'shingle_siding': ('Painted cedar shingle siding', [4, 2.5], True, .72),
    'brick_red': ('Red running-bond brick', [4, 2.667], False, .87),
    'brick_brown': ('Brown ironspot brick', [4, 2.667], False, .90),
    'brick_buff': ('Buff running-bond brick', [4, 2.667], False, .84),
    'brick_painted': ('Painted running-bond brick', [4, 2.667], True, .67),
    'architectural_shingle': ('Architectural asphalt shingles', [6.67, 3.75], True, .91),
    'three_tab_shingle': ('Three-tab asphalt shingles', [6, 2.5], True, .90),
    'slate_roof': ('Natural slate roofing', [5, 2.833], True, .79),
    'cedar_shake_roof': ('Hand-split cedar shakes', [5, 2.5], True, .91),
}
SIZE = 1024


def _noise(rng, n, radius=1, vertical=False):
    """Filtered periodic noise, including elongated split-wood fibres."""
    a = rng.standard_normal((n, n)).astype(np.float32)
    for _ in range(radius):
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0)) / 3
        if not vertical:
            a = (a + np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 3
    return a / max(float(a.std()), 1e-6)


def _fields(mid, n):
    index = list(RECIPES).index(mid)
    rng = np.random.default_rng(4300 + index)
    x, y = np.meshgrid(np.arange(n, dtype=np.float32) / n,
                       np.arange(n, dtype=np.float32) / n)
    fine = _noise(rng, n)
    broad = _noise(rng, n, 12)
    grain = _noise(rng, n, 18, vertical=True)
    height = .00025 * fine
    value = .815 + .004 * fine + .004 * broad
    rough = RECIPES[mid][3]
    if mid.startswith('brick_'):
        # Six modular lengths by twelve courses. The requested 32.004-inch
        # tile is 1.6% taller than twelve 2.625-inch modular courses.
        course = np.floor(y * 12 + .35).astype(int) % 12
        v = (y * 12 + .35) % 1
        u = (x * 6 + (course % 2) * .5 + .23) % 1
        col = np.floor(x * 6 + (course % 2) * .5 + .23).astype(int) % 6
        # 3/8-inch joints with gently bevelled arrises and recessed mortar.
        edge = np.minimum(np.minimum(u, 1-u) * 8, np.minimum(v, 1-v) * (32.004/12))
        face = np.clip((edge - .1875) / .075, 0, 1)
        variation = rng.uniform(-1, 1, (12, 6))[course, col]
        height += face * (.012 + .0018 * broad) + .0007 * fine
        if mid == 'brick_painted':
            value += .005 * variation - .014 * (1-face)
        else:
            brick, mortar = {
                'brick_red': ([.57, .28, .19], [.68, .66, .62]),
                'brick_brown': ([.39, .275, .20], [.42, .40, .37]),
                'brick_buff': ([.73, .58, .37], [.79, .75, .64]),
            }[mid]
            hue = rng.uniform(-1, 1, (12, 6))[course, col]
            flashed = (rng.random((12, 6))[course, col] < .18) * np.clip((.40-u)*4, 0, 1)
            brick_rgb = np.array(brick) + variation[..., None] * .048
            brick_rgb = brick_rgb + hue[..., None] * np.array([.025, -.007, -.014])
            brick_rgb -= flashed[..., None] * .14
            if mid == 'brick_brown':
                brick_rgb -= (fine > 1.3)[..., None] * .055
            value = brick_rgb * face[..., None] + np.array(mortar) * (1-face[..., None])
            value += (.009 * fine + .008 * broad)[..., None]
    else:
        courses = {'lap_siding_smooth': 6, 'lap_siding_cedar': 6, 'dutch_lap_vinyl': 8,
                   'shingle_siding': 6, 'architectural_shingle': 8, 'three_tab_shingle': 6,
                   'slate_roof': 4, 'cedar_shake_roof': 6}[mid]
        course = np.floor(y * courses + .35).astype(int) % courses
        v = (y * courses + .35) % 1
        # Image rows increase downwards: the exposed bottom edge is at v=1.
        shadow = np.exp(-((1-v)/.035)**2)
        if mid.startswith('lap_') or mid == 'dutch_lap_vinyl':
            height += .010 * v - .008 * shadow
            value -= .072 * shadow
            if mid == 'dutch_lap_vinyl':
                cove = np.clip((v-.65)/.35, 0, 1)
                height -= .014 * np.sin(cove*np.pi/2)**2
                value -= .025 * np.sin(cove*np.pi)**2
            else:
                offset = rng.random(courses)[course]
                joint = np.minimum((x + offset) % 1, 1-(x + offset) % 1)
                butt = np.exp(-(joint/.0017)**2)
                height -= .002 * butt
                value -= .018 * butt
            if mid == 'lap_siding_cedar':
                # Fine horizontal grain for painted fibre-cement clapboards.
                horizontal = grain.T
                height += .0008 * horizontal
                value += .009 * horizontal
        else:
            count = {'shingle_siding': 7, 'architectural_shingle': 8, 'three_tab_shingle': 6,
                     'slate_roof': 6, 'cedar_shake_roof': 8}[mid]
            if mid in ('shingle_siding', 'cedar_shake_roof', 'architectural_shingle'):
                widths = rng.uniform(4, 10, (courses, count))
                if mid == 'shingle_siding':
                    # Seven shingles total exactly 48 inches, each 4..10 in.
                    delta = widths - widths.mean(axis=1)[:, None]
                    scale = np.minimum((48/count-4)/-delta.min(axis=1),
                                       (10-48/count)/delta.max(axis=1)) * .95
                    widths = 48/count + delta*scale[:, None]
                ends = np.cumsum(widths / widths.sum(axis=1)[:, None], axis=1)
                offsets = rng.random(courses)
                u = (x + offsets[course]) % 1
                col = (u[..., None] >= ends[course]).sum(axis=2)
                starts = np.concatenate([np.zeros((courses, 1)), ends[:, :-1]], axis=1)
                left = starts[course, col]
                right = ends[course, col]
                u = (u-left)/(right-left)
            else:
                u = (x*count + (course % 2)*.5 + .21) % 1
                col = np.floor(x*count + (course % 2)*.5 + .21).astype(int) % count
            variation = rng.uniform(-1, 1, (courses, count))[course, col]
            joint = np.minimum(u, 1-u)
            keyway = np.exp(-(joint/.022)**2)
            height += .012*v - .009*shadow - .007*keyway
            value += .025*variation - .055*shadow - .035*keyway
            if mid in ('shingle_siding', 'cedar_shake_roof'):
                strength = 1 if mid == 'shingle_siding' else 2.4
                height += .0009*strength*grain
                value += .010*strength*grain
            if mid == 'architectural_shingle':
                # Raised laminated dragon teeth vary in width and depth.
                tooth_end = rng.uniform(.38, .78, (courses, count))[course, col]
                tooth = np.clip((v-tooth_end)/.025, 0, 1) * np.clip(joint/.03, 0, 1)
                height += .009*tooth + .0006*fine
                value += .027*tooth - .040*np.exp(-((v-tooth_end)/.023)**2) + .012*fine
            if mid == 'three_tab_shingle':
                # Tab slots stop within the exposed course.
                height += .006*keyway*(v < .55) + .0006*fine
                value += .025*keyway*(v < .55) + .012*fine
            if mid == 'slate_roof':
                height += .0015*broad + variation*.002
                value -= .105
                value += .010*broad
    # Roughness follows the same height/face relief and microtexture.
    roughness = np.clip(rough + .025*fine - .6*(height-height.mean()), 0, 1)
    if value.ndim == 2:
        value = np.repeat(value[..., None], 3, axis=2)
    if mid == 'slate_roof':
        value += np.array([-.006, 0, .008])
    # Match the first/last JPEG block's even extension. This tiny symmetric
    # border keeps DCT quantisation from reintroducing a seam in periodic noise.
    for field in (height, value, roughness):
        for i in range(1, 8):
            shared = (field[i].copy() + field[-i]) / 2
            field[i] = field[-i] = shared
            shared = (field[:, i].copy() + field[:, -i]) / 2
            field[:, i] = field[:, -i] = shared
    return height, np.clip(value, 0, 1), roughness


def _normal(height, tile):
    # Sobel on a torus. x and image-y gradients are converted to feet/feet.
    def derivative(a, axis):
        smooth = (np.roll(a, 1, 1-axis) + 2*a + np.roll(a, -1, 1-axis))/4
        return (np.roll(smooth, -1, axis) - np.roll(smooth, 1, axis))/2
    dx = derivative(height, 1) * height.shape[1]/tile[0]
    dy = derivative(height, 0) * height.shape[0]/tile[1]
    normal = np.stack([-dx, dy, np.ones_like(height)], axis=2)
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    return normal*.5 + .5


def generate(material_id, directory):
    """Write exactly the three immutable, deterministic 1K JPEG maps."""
    _, tile, _, _ = RECIPES[material_id]  # Reject unknown recipes before writing.
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    # Include the periodic endpoint in the encoded image. Every field and its
    # derivatives come from the same torus, with no separately painted borders.
    height, albedo, roughness = _fields(material_id, SIZE-1)
    maps = {'diff': albedo, 'nor_gl': _normal(height, tile), 'rough': roughness}
    for suffix, pixels in maps.items():
        pad = ((0, 1), (0, 1)) + (((0, 0),) if pixels.ndim == 3 else ())
        encoded = np.rint(np.pad(pixels, pad, mode='wrap')*255).clip(0, 255).astype('uint8')
        Image.fromarray(encoded).save(directory / f'{material_id}_{suffix}_1k.jpg',
                                      quality=98 if suffix == 'nor_gl' else 90, subsampling=0)
