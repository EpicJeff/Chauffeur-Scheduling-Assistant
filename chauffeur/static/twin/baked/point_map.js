import {pointMapRows} from './model_points.js';

const MAGIC = 0x31545042; // BPT1
const VERSION = 1;
const HEADER = 12;
const CHECK_BYTES = 28;
const LIMIT = 0x7fffffff;
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8', {fatal: true});

export function packPoints(copies, points) {
    const rows = pointMapRows(copies, points);
    const directory = encoder.encode(JSON.stringify(rows.map(({id, count, parts}) => [
        id, count, parts.map(part => [part.corners, (part.parents?.length || 0) / 2,
            part.triangles?.length || 0, part.check.length]),
    ])));
    let size = HEADER + directory.length;
    for (const {parts} of rows) for (const part of parts) {
        size += 4 * (part.points.length + (part.parents?.length || 0) + (part.triangles?.length || 0))
            + CHECK_BYTES * part.check.length;
    }
    const raw = new Uint8Array(size);
    const view = new DataView(raw.buffer);
    view.setUint32(0, MAGIC, true);
    view.setUint32(4, VERSION, true);
    view.setUint32(8, directory.length, true);
    raw.set(directory, HEADER);
    let offset = HEADER + directory.length;
    const write = value => { view.setInt32(offset, value, true); offset += 4; };
    for (const {parts} of rows) {
        let next = 0;
        for (const part of parts) {
            for (let i = 0; i < (part.parents?.length || 0); i++) {
                write(part.corners + Math.floor(i / 2) - part.parents[i]);
            }
            let previous = 0;
            for (const value of part.triangles || []) {
                write(value - previous);
                previous = value;
            }
            // First use usually consumes the next point number, producing a zero.
            for (const value of part.points) {
                write(next - value);
                next = Math.max(next, value + 1);
            }
            for (const [i, ...position] of part.check) {
                write(i);
                for (const value of position) {
                    view.setFloat64(offset, value, true);
                    offset += 8;
                }
            }
        }
    }
    return raw;
}

export async function compressPoints(raw) {
    const stream = new Blob([raw]).stream().pipeThrough(new CompressionStream('deflate'));
    return new Uint8Array(await new Response(stream).arrayBuffer());
}

function requireValid(condition) {
    if (!condition) throw new Error('Invalid points data');
}

const integer = (value, low, high = LIMIT) => Number.isSafeInteger(value) && low <= value && value <= high;
const tuple = (value, size) => Array.isArray(value) && value.length === size;

function unpack(view) {
    requireValid(view.byteLength >= HEADER && view.getUint32(0, true) === MAGIC
        && view.getUint32(4, true) === VERSION);
    const length = view.getUint32(8, true);
    requireValid(length <= view.byteLength - HEADER);
    const directory = JSON.parse(decoder.decode(new Uint8Array(view.buffer, HEADER, length)));
    requireValid(Array.isArray(directory));
    const copies = new Map();
    let offset = HEADER + length;
    const read = () => {
        const value = view.getInt32(offset, true);
        offset += 4;
        return value;
    };
    for (const entry of directory) {
        requireValid(tuple(entry, 3));
        const [id, count, rows] = entry;
        requireValid(typeof id === 'string' && id.length && !copies.has(id) && integer(count, 1, LIMIT + 1)
            && Array.isArray(rows) && rows.length);
        const parts = [];
        let next = 0;
        for (const row of rows) {
            requireValid(tuple(row, 4));
            const [corners, added, indices, checks] = row;
            const vertices = corners + added;
            requireValid(integer(corners, 1) && integer(added, 0) && vertices <= LIMIT
                && integer(indices, 0) && (added ? indices >= 3 && indices % 3 === 0 : indices === 0)
                && integer(checks, 1, Math.min(16, corners))
                && 4 * (2 * added + indices + vertices) + CHECK_BYTES * checks <= view.byteLength - offset);
            const parents = new Uint32Array(2 * added);
            for (let i = 0; i < parents.length; i++) {
                const child = corners + Math.floor(i / 2);
                const difference = read();
                requireValid(integer(difference, 1, child));
                parents[i] = child - difference;
            }
            const triangles = new Uint32Array(indices);
            let previous = 0;
            for (let i = 0; i < indices; i++) {
                previous += read();
                requireValid(integer(previous, 0, vertices - 1));
                triangles[i] = previous;
            }
            const points = new Uint32Array(vertices);
            for (let i = 0; i < vertices; i++) {
                const value = next - read();
                requireValid(integer(value, 0, count - 1));
                points[i] = value;
                next = Math.max(next, value + 1);
            }
            const check = [], checked = new Set();
            for (let i = 0; i < checks; i++) {
                const corner = read();
                const xyz = [0, 8, 16].map(at => view.getFloat64(offset + at, true));
                offset += 24;
                requireValid(integer(corner, 0, corners - 1) && !checked.has(corner) && xyz.every(Number.isFinite));
                checked.add(corner);
                check.push([corner, ...xyz]);
            }
            parts.push({corners, parents, triangles, points, check});
        }
        copies.set(id, {count, parts});
    }
    requireValid(offset === view.byteLength);
    return copies;
}

export async function readPoints(compressed) {
    try {
        const stream = new Blob([compressed]).stream().pipeThrough(new DecompressionStream('deflate'));
        return unpack(new DataView(await new Response(stream).arrayBuffer()));
    } catch {
        throw new Error('The baked model points file is damaged.');
    }
}
