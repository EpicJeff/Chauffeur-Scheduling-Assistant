"""MIT authored, neutral PBR finishes. No network or binary source assets.

Coordinates are one periodic tile: x follows the eave/board, y follows world
up (image rows run down, and Three flips image textures). Heights are in feet;
Sobel derivatives use the real tile dimensions, with OpenGL green pointing up.
"""
from pathlib import Path
import colorsys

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


def _shadow(inches, band=.35, fade=1.5, depth=.33):
    """Occlusion below a butt, measured down the image from its edge."""
    return depth * (1 - np.clip((inches-band)/fade, 0, 1))


def _streaks(rng, n):
    """Bounded, long wood fibres along image Y, not isotropic face noise."""
    fibre = rng.standard_normal(n)
    for _ in range(2):
        fibre = (np.roll(fibre, 1) + 2*fibre + np.roll(fibre, -1))/4
    fibre = np.tanh(fibre / max(fibre.std(), 1e-6))
    x, y = np.meshgrid(np.arange(n)/n, np.arange(n)/n)
    return .85*fibre[None, :]*(.85+.15*np.cos(2*np.pi*y)) + .15*np.sin(2*np.pi*(32*x+y))


def _segments(rng, x, course, courses, count, inches, low, high):
    """Staggered periodic boards whose physical widths stay within bounds."""
    widths = rng.uniform(low, high, (courses, count))
    delta = widths-widths.mean(axis=1)[:, None]
    mean = inches/count
    scale = np.minimum((mean-low)/-delta.min(axis=1), (high-mean)/delta.max(axis=1))*.98
    widths = mean + delta*scale[:, None]
    ends = np.cumsum(widths, axis=1)
    ends[:, -1] = inches
    starts = np.concatenate([np.zeros((courses, 1)), ends[:, :-1]], axis=1)
    u = (x*inches+rng.uniform(0, inches, courses)[course]) % inches
    col = (u[..., None] >= ends[course]).sum(axis=2)
    return col, np.minimum(u-starts[course, col], ends[course, col]-u)


def _srgb(linear):
    return np.where(linear <= .0031308, linear*12.92, 1.055*np.maximum(linear, 0)**(1/2.4)-.055)


def _linear(srgb):
    return np.where(srgb <= .04045, srgb/12.92, ((srgb+.055)/1.055)**2.4)


def _fields(mid, n):
    index = list(RECIPES).index(mid)
    rng = np.random.default_rng(4300 + index)
    x, y = np.meshgrid(np.arange(n, dtype=np.float32) / n,
                       np.arange(n, dtype=np.float32) / n)
    fine = _noise(rng, n)
    broad = _noise(rng, n, 12)
    grain = _streaks(rng, n)
    height = .000125 * fine
    # Work in linear light: the mean albedo is also the picked tint's linear
    # multiplier. Relief darkens a bright neutral face instead of tinting it.
    value = .94 + .002 * fine
    _, tile, tintable, rough = RECIPES[mid]
    if mid.startswith('brick_'):
        # Six modular lengths by twelve courses. The requested 32.004-inch
        # tile is 1.6% taller than twelve 2.625-inch modular courses.
        course = np.floor(y * 12 + .35).astype(int) % 12
        v = (y * 12 + .35) % 1
        u = (x * 6 + (course % 2) * .5 + .23) % 1
        col = np.floor(x * 6 + (course % 2) * .5 + .23).astype(int) % 6
        # 3/8-inch joints with gently bevelled arrises and recessed mortar.
        edge = np.minimum(np.minimum(u, 1-u) * 8, np.minimum(v, 1-v) * (32.004/12))
        face = np.clip((edge - .1875) / .0625, 0, 1)
        face = face*face*(3-2*face)
        variation = rng.uniform(-1, 1, (12, 6))[course, col]
        clinker_cells = np.zeros(72, dtype=bool)
        clinker_cells[rng.choice(72, 5, replace=False)] = True  # 6.94%, whole bricks
        clinker = clinker_cells.reshape(12, 6)[course, col]
        height += face * (.375/12 + .0009 * broad) + .00035 * fine
        if mid == 'brick_painted':
            brick_value = .94*(1+.10*variation)*(1-.25*clinker)
            value = brick_value*face + .80*(1-face) + .002*fine
        else:
            brick, mortar = {
                'brick_red': ([.67, .36, .27], [.68, .66, .62]),
                'brick_brown': ([.52, .39, .30], [.60, .57, .53]),
                'brick_buff': ([.73, .58, .37], [.79, .75, .64]),
            }[mid]
            h, s, v0 = colorsys.rgb_to_hsv(*brick)
            hues = rng.uniform(-4/360, 4/360, (12, 6))
            # Hue/value are constant across each face; no gradient flashed ends.
            colours = np.array([[colorsys.hsv_to_rgb((h+dh)%1, s, v0) for dh in row] for row in hues])
            brick_rgb = colours[course, col]*(1+.10*variation[..., None])*(1-.25*clinker[..., None])
            value = _linear(brick_rgb)*face[..., None] + _linear(np.array(mortar))*(1-face[..., None])
            value *= 1 + .018*np.tanh(fine)[..., None]  # fine, quiet speckle
    else:
        courses = {'lap_siding_smooth': 6, 'lap_siding_cedar': 6, 'dutch_lap_vinyl': 8,
                   'shingle_siding': 6, 'architectural_shingle': 8, 'three_tab_shingle': 6,
                   'slate_roof': 4, 'cedar_shake_roof': 6}[mid]
        course = np.floor(y * courses + .35).astype(int) % courses
        v = (y * courses + .35) % 1
        exposure = tile[1]*12/courses
        inches = v*exposure
        shadow = _shadow(inches)
        if mid.startswith('lap_') or mid == 'dutch_lap_vinyl':
            # A full face wedge, six degrees down in tangent-space Y. The
            # discontinuity between courses supplies the raised butt edge.
            height -= np.tan(np.deg2rad(6)) * inches/12
            value *= 1-shadow
            # One staggered 1/16-inch end joint per periodic 8/12-ft board.
            offset = rng.random(courses)[course]
            joint = np.minimum((x+offset)%1, 1-(x+offset)%1)*tile[0]*12
            butt = 1-np.clip((joint-.03125)/(tile[0]*12/n), 0, 1)
            height -= .002*butt
            value *= 1-.40*butt
            if mid == 'dutch_lap_vinyl':
                cove = np.clip((v-.78)/.22, 0, 1)
                height -= .008 * np.sin(cove*np.pi/2)**2
                value *= 1-.025*np.sin(cove*np.pi)**2
            if mid == 'lap_siding_cedar':
                horizontal = grain.T
                height += .0003*horizontal
                value *= 1+.04*horizontal
        else:
            count = {'shingle_siding': 7, 'architectural_shingle': 7, 'three_tab_shingle': 6,
                     'slate_roof': 6, 'cedar_shake_roof': 8}[mid]
            if mid in ('shingle_siding', 'cedar_shake_roof', 'architectural_shingle'):
                low, high = {'shingle_siding': (4,10), 'cedar_shake_roof': (4,12),
                             'architectural_shingle': (6,18)}[mid]
                col, joint = _segments(rng, x, course, courses, count, tile[0]*12, low, high)
            else:
                u = (x*count + (course % 2)*.5 + .21) % 1
                col = np.floor(x*count + (course % 2)*.5 + .21).astype(int) % count
                joint = np.minimum(u, 1-u)*tile[0]*12/count
            variation = rng.uniform(-1, 1, (courses, count))[course, col]
            # 1/4-inch keyways, antialiased at the texture's physical pixel size.
            keyway = 1-np.clip((joint-.125)/(tile[0]*12/n), 0, 1)
            if mid in ('shingle_siding', 'cedar_shake_roof'):
                shake = mid == 'cedar_shake_roof'
                shadow = _shadow(inches, .5, .6, .40) if shake else shadow
                height += (.040 if shake else .018)*v - (.018 if shake else .009)*keyway
                height += (.0018 if shake else .0006)*grain
                value *= (1+(.15 if shake else .08)*variation)*(1-shadow)*(1-.65*keyway)
                value *= 1+(.09 if shake else .04)*grain
            if mid == 'architectural_shingle':
                # A continuous dark lower laminate shows below the top tabs.
                # Three discrete cut heights make dragon teeth, never random
                # rectangular blocks floating independently within a course.
                cut = rng.choice([exposure-.55, exposure-1.25, exposure-1.95], (courses,count))[course,col]
                top = np.clip((cut-inches)/.06+.5, 0, 1)
                top *= 1-keyway*.45
                value = .94*(.60*(1-top)+(1+.10*variation)*top)
                value *= 1-_shadow(inches,.4,.15,.35)
                value *= 1-_shadow(np.maximum(0,inches-cut),.4,.15,.35)*(inches>=cut)
                value *= 1+.06*np.tanh(fine)
                height += .002*v + .125/12*top + .0002*fine
            if mid == 'three_tab_shingle':
                slots = keyway*(v>.22)
                per_course = rng.uniform(-.05,.05,courses)[course]
                value *= (1+per_course)*(1-.50*slots)*(1-_shadow(inches,.4,.3,.35))
                value *= 1+.06*np.tanh(fine)
                height += .010*v - .010*slots + .0002*fine
            if mid == 'slate_roof':
                height += .025*v - .008*keyway + .0004*broad
                value *= (1+.06*variation)*(1-_shadow(inches,.35,.4,.30))*(1-.35*keyway)
    # Roughness follows the same height/face relief and microtexture.
    roughness = np.clip(rough + .025*fine - .6*(height-height.mean()), 0, 1)
    if value.ndim == 2:
        value = np.repeat(value[..., None], 3, axis=2)
    if mid == 'slate_roof':
        value *= np.array([.99, 1, 1.01])
    if tintable:
        # Exposure normalization preserves shadow ratios and low chroma. The
        # small highlight clamp is included in the solve, not applied after it.
        target = .62 if mid == 'slate_roof' else .80
        low, high = .1, 3.
        luminance = value @ np.array([.2126, .7152, .0722])
        for _ in range(22):
            scale = (low+high)/2
            if np.clip(luminance*scale, 0, 1).mean() < target:
                low = scale
            else:
                high = scale
        value = np.clip(value*((low+high)/2), 0, 1)
    value = _srgb(np.clip(value, 0, 1))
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
