// Give loading the same main-thread time as the frame/tasks between slices.
// Share this callable (and its due check) through nested loading operations.
export function loadingPause({signal, onProgress = () => {}, now = () => performance.now(),
    wait = () => new Promise(resolve => setTimeout(resolve, 0))} = {}) {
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
        slice = Math.max(20, Math.min(250, start - yielded));
    };
    pause.due = due;
    pause.progress = onProgress;
    return pause;
}
