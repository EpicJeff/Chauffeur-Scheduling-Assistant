// A turn does useful work for at most 12 ms; unchanged progress means async work.
export function createSumLoop({sum, signal, check = () => {}, onProgress = () => {},
    now = () => performance.now(), yieldTurn = () => new Promise(r => setTimeout(r, 0)),
    moving = () => false, frame = () => new Promise(r => requestAnimationFrame(r)),
    setTimer = setTimeout, clearTimer = clearTimeout} = {}) {
    let wake, running;
    function changed() {wake?.();}
    async function wait() {
        signal?.throwIfAborted();
        await new Promise((resolve, reject) => {
            const done = () => {clearTimer(timer); signal?.removeEventListener('abort', abort); wake = null; resolve();};
            const abort = () => {done(); reject(signal.reason);};
            const timer = setTimer(done, 250); wake = done;
            signal?.addEventListener('abort', abort, {once:true});
        });
    }
    async function work() {
        while (!sum.settled) {
            signal?.throwIfAborted(); check();
            const start = now(); let waiting = false;
            do {
                const before = sum.progress;
                sum.step({still:true, moving:moving()}); check();
                waiting = before === sum.progress && !sum.settled;
                if (waiting || moving()) break;
            } while (!sum.settled && now() - start < 12);
            onProgress(now() - start);
            if (sum.settled) break;
            if (waiting) await wait();
            else await (moving() ? frame() : yieldTurn());
        }
    }
    return {changed, run() {
        if (!running) running = work().finally(() => {running = null;});
        return running;
    }};
}
