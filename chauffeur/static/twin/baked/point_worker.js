import {versioned} from '../versioned.js';
import {DAMAGED_POINTS, readPoints} from './point_reader.js';

export async function decodePointMessage({compressed, raw}, send) {
    try {
        const copies = await readPoints(compressed, raw);
        const transfer = [];
        for (const {parts} of copies.values()) for (const {parents, triangles, points} of parts) {
            for (const array of [parents, triangles, points]) {
                if (array.length) transfer.push(array.buffer);
            }
        }
        send({copies}, transfer);
    } catch {
        send({error: DAMAGED_POINTS});
    }
}

if (typeof WorkerGlobalScope !== 'undefined' && globalThis instanceof WorkerGlobalScope) {
    globalThis.onmessage = async ({data}) => {
        try {
            await decodePointMessage(data, (result, transfer) => globalThis.postMessage(result, transfer));
        } finally {
            globalThis.close();
        }
    };
}

export function loadPoints(compressed, {raw, signal, workerFactory = (url, options) => new Worker(url, options)} = {}) {
    return new Promise((resolve, reject) => {
        let worker, finished = false;
        const damaged = () => end(new Error(DAMAGED_POINTS));
        const abort = () => end(signal.reason ?? new DOMException('Aborted', 'AbortError'));

        function end(error, copies) {
            if (finished) return;
            finished = true;
            signal?.removeEventListener('abort', abort);
            worker?.terminate();
            if (error) reject(error);
            else resolve(copies);
        }

        if (signal?.aborted) {
            abort();
            return;
        }
        try {
            worker = workerFactory(versioned('./point_worker.js', import.meta.url), {type: 'module', name: 'baked-points'});
            worker.onmessage = ({data}) => {
                if (data?.copies instanceof Map) end(null, data.copies);
                else damaged();
            };
            worker.onerror = damaged;
            worker.onmessageerror = damaged;
            signal?.addEventListener('abort', abort, {once: true});
            if (signal?.aborted) abort();
            else worker.postMessage({compressed, raw});
        } catch {
            damaged();
        }
    });
}
