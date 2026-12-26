import {Box3, Matrix4, Vector3} from 'three';
import {DISTANCE, SAME_NORMAL, shareViewingCharts, viewingWallKind} from './receiver_planes.js';

const MIN_BORDER = .01; // metres
const EDGE_DISTANCE = .0001;
const PROBE = .001;
const CELL = 2;
const EPS = 1e-7;

function spatialIndex() {
    const cells = new Map(), all = [], large = [];
    function* keys(lo, hi) {
        for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) {
            for (let z = lo[2]; z <= hi[2]; z++) yield `${x},${y},${z}`;
        }
    }
    function bins(box) {
        const lo = box.min.toArray().map(n => Math.floor(n / CELL));
        const hi = box.max.toArray().map(n => Math.floor(n / CELL));
        return lo.reduce((size, n, i) => size * (hi[i] - n + 1), 1) > 64 ? null : keys(lo, hi);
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
            index.add({box, into: world.invert(), footprint, spans});
        }
    });
    return index;
}

function exposedLength(index, edge, lo, hi) {
    const point = t => edge.a.clone().addScaledVector(edge.direction, t).addScaledVector(edge.info.normal, PROBE);
    const start = point(lo), end = point(hi), box = new Box3().setFromPoints([start, end]).expandByScalar(EPS);
    const covered = [];
    for (const wall of index.near(box)) {
        if (!box.intersectsBox(wall.box)) continue;
        const a = start.clone().applyMatrix4(wall.into), b = end.clone().applyMatrix4(wall.into);
        const range = [0, 1];
        if (!wall.footprint.every(([x, z], i) => {
            const [nx, nz] = wall.footprint[(i + 1) % wall.footprint.length];
            const side = p => (nx - x) * (p.z - z) - (nz - z) * (p.x - x) + EPS;
            return clip(range, side(a), side(b));
        })) continue;
        for (const [from, to, bottom, left, right] of wall.spans) {
            const interval = [...range];
            const top = x => left + (right - left) * (x - from) / (to - from);
            if (clip(interval, a.x - from + EPS, b.x - from + EPS) && clip(interval, to - a.x + EPS, to - b.x + EPS)
                && clip(interval, a.y - bottom + EPS, b.y - bottom + EPS)
                && clip(interval, top(a.x) - a.y + EPS, top(b.x) - b.y + EPS)) covered.push(interval);
        }
    }
    let endCovered = 0, open = 0;
    for (const [from, to] of covered.sort((a, b) => a[0] - b[0])) {
        if (from > endCovered + EPS) open += from - endCovered;
        endCovered = Math.max(endCovered, to);
    }
    return (open + Math.max(0, 1 - endCovered - EPS)) * (hi - lo);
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
    const first = new Vector3().fromBufferAttribute(position, 3 * chart.faces[0]).applyMatrix4(mesh.matrixWorld);
    for (const face of chart.faces) {
        const ids = [];
        for (let k = 0; k < 3; k++) {
            const i = 3 * face + k;
            if (normals && local.fromBufferAttribute(normals, i).normalize().dot(localNormal) < SAME_NORMAL) return null;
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
    const info = {chart, density, metresPerFoot: scaleU, normal, offset: first.dot(normal), kind: viewingWallKind(mesh),
        members: [], parent: null, bounds: [chart.minU, chart.minV, chart.minU + chart.width, chart.minV + chart.height],
        originalArea: texelArea(chart.width, chart.height, density, chart.seeded)};
    info.members.push(info);
    info.edges = [...borders.values()].flatMap(([a, b]) => {
        const direction = b.clone().sub(a), length = direction.length();
        if (length <= EPS) return [];
        direction.multiplyScalar(1 / length);
        return [{a, b, direction, across: normal.clone().cross(direction), length, info,
            box: new Box3().setFromPoints([a, b]).expandByScalar(DISTANCE)}];
    });
    // Retain the actual plane at every extreme when a later union changes frame.
    info.footprint = [...new Set([...borders.values()].flat())];
    return info;
}

function compatible(a, b) {
    return a.kind === b.kind && a.chart.outdoor === b.chart.outdoor && Math.abs(a.density - b.density) < EPS
        && Math.abs(a.metresPerFoot - b.metresPerFoot) < EPS && a.normal.dot(b.normal) > SAME_NORMAL
        && Math.abs(a.offset - b.offset) <= DISTANCE;
}

function contacts(infos, partitions, stats) {
    const index = spatialIndex(), result = [];
    const scratch = new Vector3();
    for (const info of infos) {
        const neighbors = new Map();
        for (const edge of info.edges) for (const other of index.near(edge.box)) {
            if (!edge.box.intersectsBox(other.box) || !compatible(info, other.info)
                || edge.direction.dot(other.direction) > -SAME_NORMAL) continue;
            const project = p => {
                scratch.copy(p).sub(edge.a);
                return Math.abs(scratch.dot(edge.across)) <= EDGE_DISTANCE ? scratch.dot(edge.direction) : NaN;
            };
            const lo = Math.max(0, project(other.b)), hi = Math.min(edge.length, project(other.a));
            if (!(hi - lo > EPS)) continue;
            let contact = neighbors.get(other.info);
            if (!contact) neighbors.set(other.info, contact = {a: info, b: other.info, length: 0, exposed: 0});
            contact.length += hi - lo;
            contact.exposed += exposedLength(partitions, edge, lo, hi);
        }
        for (const contact of neighbors.values()) if (contact.length + EPS >= MIN_BORDER) {
            if (contact.exposed) result.push(contact);
            else stats.occluded++;
        }
        for (const edge of info.edges) index.add(edge);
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

function join(a, b, options, stats) {
    if (a === b) return;
    if (a.members.length < b.members.length || a.members.length === b.members.length && a.chart.order > b.chart.order) [a, b] = [b, a];
    const {u, v, mesh, seeded} = a.chart;
    const bounds = [...a.bounds], into = mesh.matrixWorld.clone().invert(), point = new Vector3();
    for (const part of b.members) {
        if (!compatible(a, part)) return;
        for (const world of part.footprint) {
            if (Math.abs(world.dot(a.normal) - a.offset) > DISTANCE + EPS) return;
            point.copy(world).applyMatrix4(into);
            const x = point.dot(u), y = point.dot(v);
            bounds[0] = Math.min(bounds[0], x); bounds[1] = Math.min(bounds[1], y);
            bounds[2] = Math.max(bounds[2], x); bounds[3] = Math.max(bounds[3], y);
        }
    }
    const w = texels(bounds[2] - bounds[0], a.density, seeded), h = texels(bounds[3] - bounds[1], a.density, seeded);
    if (Math.max(w, h) + 2 * options.gutter > options.page) { stats.pageLimit++; return; }
    if (w * h > 1.15 * (a.originalArea + b.originalArea)) { stats.areaLimit++; return; }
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
