// Give loading the same main-thread time as the frame/tasks between slices.
// Share this callable (and its due check) through nested loading operations.
export function loadingPause({signal, onProgress = () => {}, now = () => performance.now(),
    maxSlice = 250, wait = () => new Promise(resolve => setTimeout(resolve, 0))} = {}) {
    let start = now(), slice = 20;
    const due = () => now() - start >= slice;
    const pause = async () => {
        signal?.throwIfAborted();
        if (!due()) return;
        onProgress();
        const yielded = now();
        await wait();
        signal?.throwIfAborted();
        start = now();
        slice = Math.max(20, Math.min(maxSlice, start - yielded));
    };
    pause.due = due;
    pause.progress = onProgress;
    return pause;
}

// Count bytes received, rather than elapsed download time, as load progress.
export async function readLoadingBody(response, {signal, progress = () => {}} = {}) {
    if (!response.body?.getReader) return response.arrayBuffer();
    const reader = response.body.getReader(), chunks = [];
    let length = 0;
    const abort = () => { void reader.cancel(signal.reason).catch(() => {}); };
    signal?.addEventListener('abort', abort, {once:true});
    try {
        signal?.throwIfAborted();
        while (true) {
            const {done, value} = await reader.read();
            signal?.throwIfAborted();
            if (done) break;
            if (value.byteLength) { chunks.push(value); length += value.byteLength; progress(); }
        }
        const bytes = new Uint8Array(length);
        let offset = 0;
        for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
        return bytes.buffer;
    } finally {
        signal?.removeEventListener('abort', abort);
        reader.releaseLock();
    }
}
