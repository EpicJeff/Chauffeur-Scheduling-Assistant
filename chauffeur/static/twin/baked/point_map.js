import {pointMapRows} from './model_points.js';

import {MAGIC, VERSION, HEADER, CHECK_BYTES, MAX_RAW_BYTES} from './point_reader.js';

const encoder = new TextEncoder();

export function packPoints(copies, points) {
    const rows = pointMapRows(copies, points);
    const directory = encoder.encode(JSON.stringify(rows.map(({id, count, parts}) => [
        id, count, parts.map(part => [part.corners, part.sourceTriangles, (part.parents?.length || 0) / 2,
            part.triangles?.length || 0, part.check.length]),
    ])));
    let size = HEADER + directory.length;
    for (const {parts} of rows) for (const part of parts) {
        size += 4 * (part.points.length + (part.parents?.length || 0) + (part.triangles?.length || 0))
            + CHECK_BYTES * part.check.length;
    }
    if (size > MAX_RAW_BYTES) throw new Error('The baked model points file exceeds 512 MB unpacked.');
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
