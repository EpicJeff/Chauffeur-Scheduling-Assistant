// Shared verification and cutting: run in the worker, injectable in Node.
import {sha256, readArray, validateScene} from './format.js';
export const arrayKey = a => JSON.stringify(a);
export async function boundedBody(stream, length, signal) {
    const reader = stream.getReader(), bytes = new Uint8Array(length);
    let at = 0;
    const abort = () => {void reader.cancel().catch(() => {});};
    signal?.addEventListener('abort', abort, {once:true});
    try {
        signal?.throwIfAborted();
        while (true) {
            const {done, value} = await reader.read();
            signal?.throwIfAborted();
            if (done) break;
            if (at + value.length > length) throw new Error('Cooked file exceeds its declared length.');
            bytes.set(value, at); at += value.length;
        }
        if (at !== length) throw new Error('Cooked file ends short.');
        return bytes;
    } catch (error) {await reader.cancel().catch(() => {}); throw error;}
    finally {signal?.removeEventListener('abort', abort); reader.releaseLock();}
}
export async function unpackFile(file, bytes, signal) {
    signal?.throwIfAborted();
    if (bytes.length !== file.bytes || sha256(bytes) !== file.id) throw new Error('Cooked file hash or size mismatch.');
    if (!file.gzip) {
        if (bytes.length !== file.unpacked) throw new Error('Cooked file length mismatch.');
        return bytes;
    }
    return boundedBody(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')), file.unpacked, signal);
}
export async function loadFile({file, address, ranges = [], image = false, cook}, {fetch:request = globalThis.fetch, signal} = {}) {
    const response = await request(address, {signal, credentials:'same-origin'});
    if (!response.ok) throw new Error('Cooked file fetch failed.');
    let stored = response.body ? await boundedBody(response.body, file.bytes, signal)
        : new Uint8Array(await response.arrayBuffer());
    const bytes = await unpackFile(file, stored, signal); stored = null;
    if (cook) return {scene:validateScene(JSON.parse(new TextDecoder().decode(bytes)), cook)};
    const files = new Map([[file.id, bytes]]), arrays = ranges.map(a => [arrayKey(a), readArray(a, files).slice()]);
    return {arrays, image:image ? bytes : null};
}
export function plainFileLoader({fetch, signal} = {}) {
    const controller = new AbortController();
    const abort = () => controller.abort(signal.reason);
    signal?.addEventListener('abort', abort, {once:true});
    if (signal?.aborted) abort();
    return {load:args => loadFile(args, {fetch, signal:controller.signal}), dispose() {
        signal?.removeEventListener('abort', abort); controller.abort();
    }};
}
