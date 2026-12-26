import {Box3, Vector2, Vector3} from 'three';

export const DISTANCE = .002;
const MIN_AREA = 1e-9;
const CELL = 2;
export const SAME_NORMAL = .99999999;
const NORMAL_SCALE = 1000;
// Unit vectors passing the dot-product test differ by at most this
// much in any component. Probe all rounding bins that interval touches.
const NORMAL_REACH = NORMAL_SCALE * Math.sqrt(2 * (1 - SAME_NORMAL));

function area(vertices) {
    const origin = vertices[0].position;
    const sum = new Vector3();
    for (let i = 1; i + 1 < vertices.length; i++) {
        sum.add(vertices[i].position.clone().sub(origin).cross(vertices[i + 1].position.clone().sub(origin)));
    }
    return sum.length() / 2;
}

function plane(vertices) {
    const [a, b, c] = vertices.map(v => v.position);
    const u = b.clone().sub(a), v = c.clone().sub(a), normal = u.clone().cross(v).normalize();
    const sides = [b.distanceTo(c), c.distanceTo(a), a.distanceTo(b)];
    const determinant = u.clone().cross(v).dot(normal);
    return {
        normal, offset: a.dot(normal),
        weights(point) {
            const d = point.clone().sub(a);
            const s = d.clone().cross(v).dot(normal) / determinant, t = u.clone().cross(d).dot(normal) / determinant;
            return [1 - s - t, s, t];
        },
        distance(point, side) {
            const from = vertices[(side + 1) % 3].position, to = vertices[(side + 2) % 3].position;
            return to.clone().sub(from).cross(point.clone().sub(from)).dot(normal) / sides[side];
        },
    };
}

export function viewingWallGroup(mesh) {
    for (let node = mesh; node; node = node.parent) {
        if (['full', 'cut'].includes(node.userData.viewingWalls)) return node;
    }
    return null;
}

export const viewingWallKind = mesh => viewingWallGroup(mesh)?.userData.viewingWalls;

function* triangles(polygon) {
    for (let i = 1; i + 1 < polygon.length; i++) {
        const vertices = [polygon[0], polygon[i], polygon[i + 1]];
        if (area(vertices) > MIN_AREA) yield vertices;
    }
}

function split(polygon, donor) {
    const outside = [];
    for (let side = 0; side < 3; side++) {
        const inside = [], rejected = [];
        const distances = polygon.map(v => donor.plane.distance(v.position, side));
        for (let i = 0; i < polygon.length; i++) {
            const j = (i + 1) % polygon.length;
            const a = polygon[i], b = polygon[j], da = distances[i], db = distances[j];
            if (da >= -1e-9) inside.push(a);
            if (da <= 1e-9) rejected.push(a);
            if (da < -1e-9 && db > 1e-9 || da > 1e-9 && db < -1e-9) {
                const t = da / (da - db);
                const cut = {position: a.position.clone().lerp(b.position, t), normal: a.normal.clone().lerp(b.normal, t).normalize(),
                    uv: a.uv.clone().lerp(b.uv, t)};
                inside.push(cut);
                rejected.push(cut);
            }
        }
        if (inside.length < 3 || area(inside) <= MIN_AREA) return {inside: [], outside: null};
        if (rejected.length >= 3 && area(rejected) > MIN_AREA) outside.push(rejected);
        polygon = inside;
    }
    return {inside: polygon, outside};
}

function* cells(box) {
    const start = box.min.toArray().map(v => Math.floor(v / CELL));
    const end = box.max.toArray().map(v => Math.floor(v / CELL));
    for (let x = start[0]; x <= end[0]; x++) for (let y = start[1]; y <= end[1]; y++) {
        for (let z = start[2]; z <= end[2]; z++) yield `${x},${y},${z}`;
    }
}

function* normalKeys(normal) {
    const first = normal.toArray().map(v => Math.round(v * NORMAL_SCALE - NORMAL_REACH));
    const last = normal.toArray().map(v => Math.round(v * NORMAL_SCALE + NORMAL_REACH));
    for (let x = first[0]; x <= last[0]; x++) for (let y = first[1]; y <= last[1]; y++) {
        for (let z = first[2]; z <= last[2]; z++) yield `${x},${y},${z}`;
    }
}

function planeIndex() {
    const bins = new Map(), order = new Map();
    const oversized = box => box.getSize(new Vector3()).toArray()
        .reduce((cells, length) => cells * (2 + length / CELL), 1) > 512;
    function add(face) {
        order.set(face, order.size);
        const normal = face.surface.normal.toArray().map(v => Math.round(v * NORMAL_SCALE)).join(',');
        if (!bins.has(normal)) bins.set(normal, {grid: new Map(), large: [], all: []});
        const {grid, large, all} = bins.get(normal);
        all.push(face);
        if (oversized(face.box)) large.push(face);
        else for (const key of cells(face.box)) {
            if (!grid.has(key)) grid.set(key, []);
            grid.get(key).push(face);
        }
    }
    function matches(face) {
        const box = face.box.clone().expandByScalar(DISTANCE);
        const cellKeys = oversized(box) ? null : [...cells(box)];
        const candidates = [];
        for (const normal of normalKeys(face.surface.normal)) {
            const bin = bins.get(normal);
            if (!bin) continue;
            const nearby = cellKeys ? new Set([...bin.large, ...cellKeys.flatMap(key => bin.grid.get(key) || [])]) : bin.all;
            for (const donor of nearby) {
                if (box.intersectsBox(donor.box) && donor.surface.normal.dot(face.surface.normal) > SAME_NORMAL
                    && Math.abs(donor.surface.offset - face.surface.offset) <= DISTANCE) candidates.push(donor);
            }
        }
        // Clipping assigns overlap to the first donor in scene order.
        return candidates.sort((a, b) => order.get(a) - order.get(b));
    }
    return {add, matches};
}

const bounds = vertices => new Box3().setFromPoints(vertices.map(v => v.position));

export function shareViewingCharts(charts) {
    const index = planeIndex();
    const wallKind = new Map();
    function* faces(part, chart) {
        const {position} = part.mesh.geometry.attributes;
        for (const face of part.faces) {
            const vertices = [0, 1, 2].map(k => ({position: new Vector3().fromBufferAttribute(position, face * 3 + k)
                .applyMatrix4(part.mesh.matrixWorld), normal: new Vector3(), uv: new Vector2()}));
            const surface = plane(vertices);
            yield {chart, vertices, surface, plane: surface, box: bounds(vertices)};
        }
    }
    for (const chart of charts) {
        if (!wallKind.has(chart.mesh)) wallKind.set(chart.mesh, viewingWallKind(chart.mesh));
        if (wallKind.get(chart.mesh) !== 'full') continue;
        for (const part of [chart, ...(chart.proxies || []).filter(part => part.receiver)]) {
            for (const face of faces(part, chart)) index.add(face);
        }
    }
    return charts.filter(chart => {
        if (wallKind.get(chart.mesh) !== 'cut' || chart.proxies?.length) return true;
        let hosts;
        for (const face of faces(chart, chart)) {
            const byChart = new Map();
            for (const donor of index.matches(face)) {
                if (donor.chart.outdoor !== chart.outdoor || hosts && !hosts.has(donor.chart)) continue;
                if (!byChart.has(donor.chart)) byChart.set(donor.chart, []);
                byChart.get(donor.chart).push(donor);
            }
            hosts = new Set();
            for (const [host, donors] of byChart) {
                let pending = [face.vertices];
                for (const donor of donors) {
                    pending = pending.flatMap(polygon => split(polygon, donor).outside ?? [polygon]);
                    if (!pending.length) break;
                }
                if (!pending.length) hosts.add(host);
            }
            if (!hosts.size) return true;
        }
        const host = hosts?.values().next().value;
        if (!host) return true;
        (host.proxies ||= []).push({mesh: chart.mesh, faces: chart.faces, sharedPlane: true});
        return false;
    });
}

export function resolveReceiverPlanes({positions, normals, uvs, mats, charts, rows, materials}) {
    const index = planeIndex(), receivers = [], copies = [], roles = new Map(), together = new Map();
    let copiedArea = 0, receiverArea = 0;
    // The full wall always owns the plane. Cut walls may lend only where the
    // physical scene had no receiver, and their remaining faces cast no rays.
    for (const row of [...rows.filter(row => !row.cut), ...rows.filter(row => row.cut)]) {
        const {i} = row;
        const vertices = [0, 1, 2].map(k => ({position: new Vector3().fromArray(positions, i * 9 + k * 3),
            normal: new Vector3().fromArray(normals, i * 9 + k * 3), uv: new Vector2().fromArray(uvs, i * 6 + k * 2)}));
        const surface = plane(vertices);
        const face = {...row, vertices, plane: surface, surface, box: bounds(vertices), chart: charts[2 * i]};
        if (area(vertices) <= MIN_AREA) { receivers.push(face); continue; }
        let pending = [vertices];
        for (const donor of index.matches(face)) {
            const remaining = [];
            for (const polygon of pending) {
                const {inside, outside} = split(polygon, donor);
                if (!inside.length) { remaining.push(polygon); continue; }
                remaining.push(...outside);
                const overlap = area(inside);
                copiedArea += overlap;
                const role = `${materials[mats[i]].name} from ${materials[mats[donor.i]].name}`;
                roles.set(role, (roles.get(role) || 0) + overlap);
                if (!(row.wallLevel && row.wallLevel === donor.wallLevel && row.cut !== donor.cut)) {
                    together.set(role, (together.get(role) || 0) + overlap);
                }
                if (face.chart === donor.chart) continue;
                for (const tri of triangles(inside)) {
                    const copy = [face.chart, donor.chart, tri.flatMap(v => v.uv.toArray()), tri.flatMap(v => {
                        const weights = donor.plane.weights(v.position);
                        return donor.vertices.reduce((uv, vertex, k) => uv.addScaledVector(vertex.uv, weights[k]), new Vector2()).toArray();
                    })];
                    const {envShare} = materials[mats[i]];
                    if (envShare !== undefined) copy.push(envShare);
                    copies.push(copy);
                }
            }
            pending = remaining;
            if (!pending.length) break;
        }
        for (const polygon of pending) for (const vertices of triangles(polygon)) {
            receiverArea += area(vertices);
            const remainder = vertices.every((v, k) => v === face.vertices[k]) ? face
                : {...face, vertices, plane: plane(vertices), box: bounds(vertices)};
            receivers.push(remainder);
            index.add(remainder);
        }
    }

    const audit = planeIndex();
    let coincidentArea = 0;
    for (const face of receivers) {
        if (area(face.vertices) <= MIN_AREA) continue;
        let remaining = [face.vertices];
        for (const prior of audit.matches(face)) {
            remaining = remaining.flatMap(polygon => {
                const {inside, outside} = split(polygon, prior);
                if (!inside.length) return [polygon];
                coincidentArea += area(inside);
                return outside;
            });
        }
        audit.add(face);
    }
    return {receivers, copies, figures: {receiverArea, copiedReceiverArea: copiedArea,
        coincidentReceiverArea: coincidentArea, coincidentReceiverShare: receiverArea ? coincidentArea / receiverArea : 0,
        copiedReceiverMaterials: Object.fromEntries(roles),
        coDrawnReceiverMaterials: Object.fromEntries(together)}};
}
