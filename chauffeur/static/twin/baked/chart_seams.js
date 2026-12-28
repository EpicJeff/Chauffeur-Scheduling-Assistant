import {Box3, Matrix4, Vector3} from 'three';
import {DISTANCE, SAME_NORMAL, shareViewingCharts, viewingWallKind} from './receiver_planes.js';

const MIN_BORDER = .01; // metres
// Joints between walls leave cracks of a millimetre or so. A texel is 76.
const EDGE_DISTANCE = .005;
const PROBE = .001;
// Walls stop up to an inch below a roof. A slot that low, or a sliver of open
// border, does not show the two rooms' surfaces as one.
const FLAT_PROBE = .05;
const MIN_EXPOSED = .1;
const EDGE_CELL = .5;
// A joined chart's rectangle against the rectangles of its charts apart. An
// L-shaped ceiling needs more than a straight wall, and a seam across it costs
// more than the texels.
const MAX_AREA = 1.8;
const CELL = 2;
// Walls drawn one after another are often a fraction of a degree out of line.
// They read as one flat wall. The chart maps them by projection, which at this
// angle changes a length by less than .1%.
const BEND = 2 * Math.PI / 180;
const STRAIGHT = Math.cos(BEND);
const EPS = 1e-7;
// Mesh positions are 32 bit, so a border on a wall's face can round to either
// side of it. Well above that rounding, up to about 2,000 ft
// from the plan's origin, and well below the probe.
const WALL_SLACK = 1e-4;

function spatialIndex(size = CELL) {
    const cells = new Map(), all = [], large = [];
    function* keys(lo, hi) {
        for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) {
            for (let z = lo[2]; z <= hi[2]; z++) yield `${x},${y},${z}`;
        }
    }
    function bins(box) {
        const lo = box.min.toArray().map(n => Math.floor(n / size));
        const hi = box.max.toArray().map(n => Math.floor(n / size));
        return lo.reduce((cells, n, i) => cells * (hi[i] - n + 1), 1) > 512 ? null : keys(lo, hi);
    }
    return {
        add(entry) {
            all.push(entry);
            const range = bins(entry.box);
            if (!range) large.push(entry);
            else for (const key of range) {
                if (!cells.has(key)) cells.set(key, []);
                cells.get(key).push(entry);
            }
        },
        near(box) {
            const range = bins(box);
            if (!range) return all;
            const result = new Set(large);
            for (const key of range) for (const entry of cells.get(key) || []) result.add(entry);
            return result;
        },
    };
}

// Intersect a segment with convex wall spans. Each constraint is affine along
// the segment, so even a small opening between solid intervals is visible.
function clip(range, a, b) {
    if (a < 0 && b < 0) return false;
    if (a < 0) range[0] = Math.max(range[0], a / (a - b));
    if (b < 0) range[1] = Math.min(range[1], a / (a - b));
    return range[0] < range[1];
}

function partitionIndex(root) {
    const index = spatialIndex();
    root.traverse(node => {
        for (const {matrix, footprint, spans} of node.userData.bakePartitions || []) {
            if (!spans.length) continue;
            const world = new Matrix4().fromArray(matrix).premultiply(node.matrixWorld);
            const low = Math.min(...spans.map(span => span[2]));
            const high = Math.max(...spans.map(span => Math.max(span[3], span[4])));
            const box = new Box3().setFromPoints(footprint.flatMap(([x, z]) =>
                [low, high].map(y => new Vector3(x, y, z).applyMatrix4(world))));
            const turn = footprint.reduce((sum, [x, z], i) => {
                const [nx, nz] = footprint[(i + 1) % footprint.length];
                return sum + x * nz - nx * z;
            }, 0);
            index.add({box, into: world.invert(), footprint: turn < 0 ? [...footprint].reverse() : footprint, spans});
        }
    });
    return index;
}

// The share of a segment on a surface that no wall stands in front of. With
// shifts, a stretch counts as covered when a wall hides it at any of them.
function exposedShare(index, normal, from, to, shifts = [new Vector3()]) {
    const probe = Math.abs(normal.y) > .5 ? FLAT_PROBE : PROBE, covered = [];
    for (const shift of shifts) {
        const [start, end] = [from, to].map(p => p.clone().addScaledVector(normal, probe).add(shift));
        const box = new Box3().setFromPoints([start, end]).expandByScalar(WALL_SLACK);
        for (const wall of index.near(box)) {
            if (!box.intersectsBox(wall.box)) continue;
            const a = start.clone().applyMatrix4(wall.into), b = end.clone().applyMatrix4(wall.into);
            const range = [0, 1];
            if (!wall.footprint.every(([x, z], i) => {
                const [nx, nz] = wall.footprint[(i + 1) % wall.footprint.length];
                const side = p => (nx - x) * (p.z - z) - (nz - z) * (p.x - x) + WALL_SLACK * Math.hypot(nx - x, nz - z);
                return clip(range, side(a), side(b));
            })) continue;
            for (const [from, to, bottom, left, right] of wall.spans) {
                const interval = [...range];
                const top = x => left + (right - left) * (x - from) / (to - from);
                if (clip(interval, a.x - from + WALL_SLACK, b.x - from + WALL_SLACK)
                    && clip(interval, to - a.x + WALL_SLACK, to - b.x + WALL_SLACK)
                    && clip(interval, a.y - bottom + WALL_SLACK, b.y - bottom + WALL_SLACK)
                    && clip(interval, top(a.x) - a.y + WALL_SLACK, top(b.x) - b.y + WALL_SLACK)) covered.push(interval);
            }
        }
    }
    let endCovered = 0, open = 0;
    for (const [from, to] of covered.sort((a, b) => a[0] - b[0])) {
        if (from > endCovered + EPS) open += from - endCovered;
        endCovered = Math.max(endCovered, to);
    }
    return open + Math.max(0, 1 - endCovered - EPS);
}

// Strips of a surface inside a wall. Room borders cut them into slivers, which
// may join each other but not the visible surface. The tops of cut walls count
// too: the cut view shows them, as one flat top.
function buried(info, partitions) {
    return info.buried ??= info.chart.faces.every(face => {
        const {geometry: {attributes: {position}}, matrixWorld} = info.chart.mesh;
        const corners = [0, 1, 2].map(k => new Vector3().fromBufferAttribute(position, 3 * face + k).applyMatrix4(matrixWorld));
        const centre = corners[0].clone().add(corners[1]).add(corners[2]).divideScalar(3);
        return [centre, ...corners.map(p => p.clone().lerp(centre, .1))]
            .every(p => !exposedShare(partitions, info.normal, p, p));
    });
}

function chartEdges(chart, density) {
    const {mesh, u, v} = chart, {position, normal: normals} = mesh.geometry.attributes;
    const origin = new Vector3().setFromMatrixPosition(mesh.matrixWorld);
    const axisU = u.clone().applyMatrix4(mesh.matrixWorld).sub(origin);
    const axisV = v.clone().applyMatrix4(mesh.matrixWorld).sub(origin);
    const scaleU = axisU.length(), scaleV = axisV.length();
    if (Math.abs(scaleU - scaleV) > EPS || Math.abs(axisU.dot(axisV)) > EPS) return null;
    const normal = axisU.cross(axisV).normalize();
    const localNormal = u.clone().cross(v), local = new Vector3(), points = new Map(), borders = new Map();
    for (const face of chart.faces) {
        const ids = [];
        for (let k = 0; k < 3; k++) {
            const i = 3 * face + k;
            if (normals && local.fromBufferAttribute(normals, i).normalize().dot(localNormal) < STRAIGHT) return null;
            local.fromBufferAttribute(position, i);
            const key = `${Math.round(local.x * 1e5)},${Math.round(local.y * 1e5)},${Math.round(local.z * 1e5)}`;
            if (!points.has(key)) points.set(key, {id: points.size, point: local.clone().applyMatrix4(mesh.matrixWorld)});
            ids.push(points.get(key));
        }
        for (let k = 0; k < 3; k++) {
            const a = ids[k], b = ids[(k + 1) % 3];
            const key = `${a.id},${b.id}`, reverse = `${b.id},${a.id}`;
            if (borders.has(reverse)) borders.delete(reverse);
            else borders.set(key, [a.point, b.point]);
        }
    }
    const info = {chart, density, metresPerFoot: scaleU, normal, kind: viewingWallKind(mesh),
        members: [], parent: null, bounds: [chart.minU, chart.minV, chart.minU + chart.width, chart.minV + chart.height],
        originalArea: texelArea(chart.width, chart.height, density, chart.seeded)};
    info.members.push(info);
    info.edges = [...borders.values()].flatMap(([a, b]) => {
        const direction = b.clone().sub(a), length = direction.length();
        if (length <= EPS) return [];
        direction.multiplyScalar(1 / length);
        return [{a, b, direction, across: normal.clone().cross(direction), length, info,
            box: new Box3().setFromPoints([a, b]).expandByScalar(EDGE_DISTANCE)}];
    });
    // Keep the real corners: a later union may measure them in another frame.
    info.footprint = [...new Set([...borders.values()].flat())];
    return info;
}

function compatible(a, b) {
    return a.kind === b.kind && a.chart.outdoor === b.chart.outdoor && Math.abs(a.density - b.density) < EPS
        && Math.abs(a.metresPerFoot - b.metresPerFoot) < EPS && a.normal.dot(b.normal) > STRAIGHT;
}

// One edge index per facing: most edges in a cell face another way. A facing's
// bins are wider than the largest bend, so its two rounded ends cover them all.
function facingIndexes() {
    const facings = new Map(), BINS = 10;
    const near = n => [...new Set([Math.round((n - BEND) * BINS), Math.round((n + BEND) * BINS)])];
    return {
        near({normal}) {
            const [xs, ys, zs] = normal.toArray().map(near);
            return xs.flatMap(x => ys.flatMap(y => zs.flatMap(z => facings.get(`${x},${y},${z}`) || [])));
        },
        add({normal, edges}) {
            const key = normal.toArray().map(n => Math.round(n * BINS)).join(',');
            if (!facings.has(key)) facings.set(key, spatialIndex(EDGE_CELL));
            for (const edge of edges) facings.get(key).add(edge);
        },
    };
}

function contacts(infos, partitions, stats) {
    const facings = facingIndexes(), result = [];
    const scratch = new Vector3();
    for (const info of infos) {
        const neighbors = new Map(), indexes = facings.near(info);
        for (const edge of info.edges) for (const index of indexes) for (const other of index.near(edge.box)) {
            if (!edge.box.intersectsBox(other.box) || !compatible(info, other.info)
                || edge.direction.dot(other.direction) > -SAME_NORMAL) continue;
            const project = p => {
                scratch.copy(p).sub(edge.a);
                return Math.abs(scratch.dot(edge.across)) <= EDGE_DISTANCE && Math.abs(scratch.dot(info.normal)) <= DISTANCE ? scratch.dot(edge.direction) : NaN;
            };
            const lo = Math.max(0, project(other.b)), hi = Math.min(edge.length, project(other.a));
            if (!(hi - lo > EPS)) continue;
            let contact = neighbors.get(other.info);
            if (!contact) neighbors.set(other.info, contact = {a: info, b: other.info, length: 0, exposed: 0});
            contact.length += hi - lo;
            const [from, to] = [lo, hi].map(t => edge.a.clone().addScaledVector(edge.direction, t));
            // Either side of a crack may stand clear of a wall that hides the
            // border by up to the crack allowance, so look beside both edges.
            const crack = scratch.copy(other.a).sub(edge.a).dot(edge.across);
            const shifts = [...new Set([0, crack])].flatMap(at => [at, at - EDGE_DISTANCE, at + EDGE_DISTANCE])
                .map(d => edge.across.clone().multiplyScalar(d));
            contact.exposed += exposedShare(partitions, info.normal, from, to, shifts) * (hi - lo);
        }
        for (const contact of neighbors.values()) if (contact.length + EPS >= MIN_BORDER) {
            if (contact.exposed + EPS >= Math.min(MIN_EXPOSED, contact.length)
                || buried(contact.a, partitions) && buried(contact.b, partitions)) result.push(contact);
            else stats.occluded++;
        }
        facings.add(info);
    }
    // Keep the longer visible joins first when a page or area limit forces a split.
    return result.sort((a, b) => b.exposed - a.exposed || a.b.chart.order - b.b.chart.order || a.a.chart.order - b.a.chart.order);
}

const texels = (size, density, seeded) => Math.max(seeded ? 2 : 1, Math.ceil(size * density));
const texelArea = (w, h, density, seeded) => texels(w, density, seeded) * texels(h, density, seeded);

function find(info) {
    while (info.parent) {
        if (info.parent.parent) info.parent = info.parent.parent;
        info = info.parent;
    }
    return info;
}

// A part's triangles in the host's frame: texel plane first, then height.
function placed(part, host) {
    if (part.placedOn === host) return part.placed;
    const {geometry: {attributes: {position}}, matrixWorld} = part.chart.mesh, {u, v, mesh} = host.chart;
    const into = mesh.matrixWorld.clone().invert(), point = new Vector3();
    part.placedOn = host;
    return part.placed = part.chart.faces.map(face => {
        const corners = [0, 1, 2].map(k => {
            point.fromBufferAttribute(position, 3 * face + k).applyMatrix4(matrixWorld);
            const height = point.dot(host.normal);
            point.applyMatrix4(into);
            return [point.dot(u) * host.metresPerFoot, point.dot(v) * host.metresPerFoot, height];
        });
        return {corners, box: boxOf(corners)};
    });
}

const boxOf = points => [0, 1].flatMap(k => [Math.min(...points.map(p => p[k])), Math.max(...points.map(p => p[k]))]);
const boxesMeet = (a, b) => Math.min(a[1], b[1]) - Math.max(a[0], b[0]) > EDGE_DISTANCE
    && Math.min(a[3], b[3]) - Math.max(a[2], b[2]) > EDGE_DISTANCE;

// Whether two triangles share texels, by more than a crack, at different heights.
// Surfaces that meet side by side at different depths may still share the texel
// on their border. Triangles thinner than a crack are not tested.
function collide(a, b) {
    for (const {corners} of [a, b]) for (let i = 0; i < 3; i++) {
        const [p, q] = [corners[i], corners[(i + 1) % 3]], x = q[1] - p[1], y = p[0] - q[0], length = Math.hypot(x, y);
        if (length <= EPS) return false;
        const [low, high] = [a, b].map(t => t.corners.map(c => (c[0] * x + c[1] * y) / length))
            .reduce(([lo, hi], along) => [Math.max(lo, Math.min(...along)), Math.min(hi, Math.max(...along))], [-Infinity, Infinity]);
        if (high - low <= EDGE_DISTANCE) return false;
    }
    // Clip one triangle by the other. Both are flat, so the corners of what is
    // left hold the largest difference in height.
    const [p, q, r] = b.corners, area = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
    if (!area) return false;
    const weights = c => {
        const s = ((c[0] - p[0]) * (r[1] - p[1]) - (c[1] - p[1]) * (r[0] - p[0])) / area;
        const t = ((q[0] - p[0]) * (c[1] - p[1]) - (q[1] - p[1]) * (c[0] - p[0])) / area;
        return [1 - s - t, s, t];
    };
    let polygon = a.corners;
    for (let side = 0; side < 3; side++) polygon = polygon.flatMap((c, i) => {
        const next = polygon[(i + 1) % polygon.length], from = weights(c)[side], to = weights(next)[side];
        const cut = from < 0 !== to < 0 ? [c.map((n, k) => n + (next[k] - n) * from / (from - to))] : [];
        return from < 0 ? cut : [c, ...cut];
    });
    return polygon.some(c => {
        const [w, s, t] = weights(c);
        return Math.abs(c[2] - w * p[2] - s * q[2] - t * r[2]) > DISTANCE;
    });
}

// A chain of joints can lead back over the chart, on a surface behind it. The
// two would then share texels.
function overlaps(a, b) {
    const boxes = part => placed(part, a).reduce((sum, {box}) => sum.map((n, i) => (i % 2 ? Math.max : Math.min)(n, box[i])),
        [Infinity, -Infinity, Infinity, -Infinity]);
    const hosts = a.members.map(part => [part, boxes(part)]);
    return b.members.some(part => {
        const box = boxes(part);
        return hosts.some(([other, around]) => boxesMeet(box, around) && placed(part, a).some(face =>
            boxesMeet(face.box, around) && placed(other, a).some(own => boxesMeet(face.box, own.box) && collide(face, own))));
    });
}

function join(a, b, options, stats) {
    if (a === b) return;
    if (a.members.length < b.members.length || a.members.length === b.members.length && a.chart.order > b.chart.order) [a, b] = [b, a];
    const {u, v, mesh, seeded} = a.chart;
    const bounds = [...a.bounds], into = mesh.matrixWorld.clone().invert(), point = new Vector3();
    for (const part of b.members) {
        if (!compatible(a, part)) return;
        for (const world of part.footprint) {
            point.copy(world).applyMatrix4(into);
            const x = point.dot(u), y = point.dot(v);
            bounds[0] = Math.min(bounds[0], x); bounds[1] = Math.min(bounds[1], y);
            bounds[2] = Math.max(bounds[2], x); bounds[3] = Math.max(bounds[3], y);
        }
    }
    const w = texels(bounds[2] - bounds[0], a.density, seeded), h = texels(bounds[3] - bounds[1], a.density, seeded);
    if (Math.max(w, h) + 2 * options.gutter > options.page) { stats.pageLimit++; return; }
    if (w * h > MAX_AREA * (a.originalArea + b.originalArea)) { stats.areaLimit++; return; }
    if (overlaps(a, b)) { stats.overlap++; return; }
    a.bounds = bounds;
    a.originalArea += b.originalArea;
    a.members.push(...b.members);
    b.parent = a;
    stats.joined++;
}

function merge(charts, context, partitions, cut, stats) {
    const infos = [];
    for (const chart of charts) {
        if (chart.heightfield || (viewingWallKind(chart.mesh) === 'cut') !== cut) continue;
        const info = chartEdges(chart, context.density(chart));
        if (info) infos.push(info);
    }
    for (const {a, b} of contacts(infos, partitions, stats)) join(find(a), find(b), context.options, stats);
    const absorbed = new Set();
    for (const info of infos) {
        if (info.parent || info.members.length === 1) continue;
        const {chart, bounds} = info;
        [chart.minU, chart.minV] = bounds;
        chart.width = bounds[2] - bounds[0];
        chart.height = bounds[3] - bounds[1];
        // Covers follow the surface they lie on. The far side of a double face
        // keeps the exact mapping of its front when the host is another mesh.
        chart.proxies = [...chart.proxies || [], ...info.members.slice(1).flatMap(({chart: part}) => {
            absorbed.add(part);
            return [{mesh: part.mesh, faces: part.faces, sharedPlane: true, receiver: true},
                ...(part.proxies || []).map(cover => cover.samePlane && cover.mesh === part.mesh
                    ? {...cover, sharedPlane: true} : cover)];
        })];
    }
    return charts.filter(chart => !absorbed.has(chart));
}

export function joinBakedCharts(charts, context, stats) {
    const partitions = partitionIndex(context.group);
    const full = merge(charts, context, partitions, false, stats);
    return merge(shareViewingCharts(full), context, partitions, true, stats);
}
