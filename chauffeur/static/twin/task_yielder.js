// One channel per operation, reused across slices and closed on every exit.
// MessageChannel tasks do not inherit the nested-timer clamp.
export function taskYielder() {
    let channel = null, resume = null;
    return {
        yield() {
            if (globalThis.scheduler?.yield) return globalThis.scheduler.yield();
            if (typeof globalThis.MessageChannel === 'function') {
                if (!channel) {
                    channel = new globalThis.MessageChannel();
                    channel.port1.onmessage = () => { const done = resume; resume = null; done(); };
                }
                return new Promise(resolve => { resume = resolve; channel.port2.postMessage(0); });
            }
            return new Promise(resolve => setTimeout(resolve, 0));
        },
        dispose() { channel?.port1.close(); channel?.port2.close(); },
    };
}
