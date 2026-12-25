import {TILE} from './format.js';

const SIGNATURE = [137, 80, 78, 71, 13, 10, 26, 10];
const CRC_TABLE = Uint32Array.from({length: 256}, (_, byte) => {
    for (let bit = 0; bit < 8; bit++) byte = (byte >>> 1) ^ (byte & 1 ? 0xedb88320 : 0);
    return byte;
});

function imageChunks(bytes, width, height) {
    if (bytes.length < SIGNATURE.length) throw new Error('Truncated baked PNG signature.');
    if (!SIGNATURE.every((byte, i) => byte === bytes[i])) throw new Error('Invalid baked PNG signature.');
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const chunks = [];
    let dataEnded = false;
    for (let at = SIGNATURE.length; at < bytes.length;) {
        if (at + 12 > bytes.length) throw new Error('Truncated baked PNG chunk.');
        const length = view.getUint32(at);
        const name = String.fromCharCode(...bytes.subarray(at + 4, at + 8));
        const start = at + 8;
        const end = start + length;
        if (end + 4 > bytes.length) throw new Error(`Truncated baked PNG ${name} chunk.`);
        let crc = 0xffffffff;
        for (let i = at + 4; i < end; i++) crc = (crc >>> 8) ^ CRC_TABLE[(crc ^ bytes[i]) & 255];
        if (((crc ^ 0xffffffff) >>> 0) !== view.getUint32(end)) throw new Error(`Baked PNG ${name} CRC mismatch.`);

        if (at === SIGNATURE.length) {
            if (name !== 'IHDR' || length !== 13) throw new Error('Invalid baked PNG header.');
            if (view.getUint32(start) !== width || view.getUint32(start + 4) !== height) {
                throw new Error(`Baked PNG size must be ${width} by ${height} for this layer.`);
            }
            if (bytes[start + 8] !== 8 || bytes[start + 9] !== 2
                || bytes[start + 10] || bytes[start + 11] || bytes[start + 12]) {
                throw new Error('Baked PNG must be non-interlaced 8-bit RGB.');
            }
        } else if (name === 'IDAT') {
            if (dataEnded) throw new Error('Baked PNG image data chunks must be consecutive.');
            chunks.push(bytes.subarray(start, end));
        } else if (name === 'IEND') {
            if (length || end + 4 !== bytes.length) throw new Error('Invalid baked PNG end chunk.');
            if (!chunks.length) throw new Error('Truncated baked PNG image data.');
            return chunks;
        } else {
            if (name !== 'PLTE' && name[0] === name[0].toUpperCase()) {
                throw new Error(`Unsupported baked PNG chunk ${name}.`);
            }
            dataEnded ||= chunks.length > 0;
        }
        at = end + 4;
    }
    throw new Error('Truncated baked PNG, missing end chunk.');
}

function paeth(left, above, corner) {
    const fromLeft = Math.abs(above - corner);
    const fromAbove = Math.abs(left - corner);
    const fromCorner = Math.abs(left + above - 2 * corner);
    if (fromLeft <= fromAbove && fromLeft <= fromCorner) return left;
    return fromAbove <= fromCorner ? above : corner;
}

function unfilter(row, previous, filter) {
    switch (filter) {
        case 0:
            break;
        case 1:
            for (let i = 3; i < row.length; i++) row[i] += row[i - 3];
            break;
        case 2:
            for (let i = 0; i < row.length; i++) row[i] += previous[i];
            break;
        case 3:
            for (let i = 0; i < 3; i++) row[i] += previous[i] >>> 1;
            for (let i = 3; i < row.length; i++) row[i] += (row[i - 3] + previous[i]) >>> 1;
            break;
        case 4:
            for (let i = 0; i < 3; i++) row[i] += previous[i];
            for (let i = 3; i < row.length; i++) row[i] += paeth(row[i - 3], previous[i], previous[i - 3]);
            break;
        default:
            throw new Error(`Unknown baked PNG row filter ${filter}.`);
    }
}

export async function decodeTiles(bytes, {columns, tiles}) {
    if (!tiles.length && !bytes.byteLength) return new Uint8Array(0);
    if (!Number.isSafeInteger(columns) || columns < 1 || columns > 32 || !tiles.length) {
        throw new Error('Invalid baked PNG tile dimensions.');
    }
    const width = columns * TILE;
    const height = Math.ceil(tiles.length / columns) * TILE;
    const png = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
    const chunks = imageChunks(png, width, height);
    let index = 0;
    const source = new ReadableStream({
        pull(controller) {
            if (index < chunks.length) controller.enqueue(chunks[index++]);
            else controller.close();
        },
    });
    const reader = source.pipeThrough(new DecompressionStream('deflate')).getReader();
    const stride = width * 3;
    const tileStride = TILE * 3;
    const output = new Uint8Array(tiles.length * TILE * tileStride);
    let row = new Uint8Array(stride);
    let previous = new Uint8Array(stride);
    let y = 0, filled = 0, filter = -1;
    try {
        for (;;) {
            let next;
            try {
                next = await reader.read();
            } catch (cause) {
                throw new Error('Damaged or truncated baked PNG compressed data.', {cause});
            }
            if (next.done) break;
            const bytes = next.value;
            for (let at = 0; at < bytes.length;) {
                if (y >= height) throw new Error('Baked PNG image data exceeds its declared size.');
                if (filter < 0) filter = bytes[at++];
                const count = Math.min(stride - filled, bytes.length - at);
                row.set(bytes.subarray(at, at + count), filled);
                filled += count;
                at += count;
                if (filled < stride) continue;
                unfilter(row, previous, filter);
                const first = Math.floor(y / TILE) * columns;
                for (let col = 0; col < columns && first + col < tiles.length; col++) {
                    const start = col * tileStride;
                    const destination = ((first + col) * TILE + y % TILE) * tileStride;
                    output.set(row.subarray(start, start + tileStride), destination);
                }
                const scratch = previous;
                previous = row;
                row = scratch;
                y++;
                filled = 0;
                filter = -1;
            }
        }
        if (y !== height) throw new Error('Truncated baked PNG scanlines.');
        return output;
    } finally {
        await reader.cancel().catch(() => {});
        reader.releaseLock();
    }
}
