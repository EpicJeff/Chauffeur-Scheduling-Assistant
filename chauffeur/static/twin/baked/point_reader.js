export const MAGIC = 0x31545042; // BPT1
export const VERSION = 2;
export const HEADER = 12;
export const CHECK_BYTES = 28;
export const MAX_RAW_BYTES = 512 * 1024 ** 2;
export const DAMAGED_POINTS = 'The baked model points file is damaged.';

const LIMIT = 0x7fffffff;
const decoder = new TextDecoder('utf-8', {fatal: true});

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
            requireValid(tuple(row, 5));
            const [corners, sourceTriangles, added, indices, checks] = row;
            const vertices = corners + added;
            requireValid(integer(corners, 1) && integer(added, 0) && vertices <= LIMIT
                && integer(sourceTriangles, Math.ceil(corners / 3))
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
            parts.push({corners, sourceTriangles, parents, triangles, points, check});
        }
        copies.set(id, {count, parts});
    }
    requireValid(offset === view.byteLength);
    return copies;
}

async function inflate(compressed, expectedRaw) {
    requireValid(integer(expectedRaw, HEADER, MAX_RAW_BYTES));
    const raw = new Uint8Array(expectedRaw);
    const stream = new Blob([compressed]).stream().pipeThrough(new DecompressionStream('deflate'));
    const reader = stream.getReader();
    let offset = 0;
    try {
        for (;;) {
            const {done, value} = await reader.read();
            if (done) break;
            if (value.length > raw.length - offset) {
                await reader.cancel();
                requireValid(false);
            }
            raw.set(value, offset);
            offset += value.length;
        }
    } finally {
        reader.releaseLock();
    }
    requireValid(offset === expectedRaw);
    return new DataView(raw.buffer);
}

export async function readPoints(compressed, expectedRaw) {
    try {
        return unpack(await inflate(compressed, expectedRaw));
    } catch {
        throw new Error(DAMAGED_POINTS);
    }
}
