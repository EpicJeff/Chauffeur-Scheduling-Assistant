// Dependencies arrive already versioned by the page's import map.
export function installLoadWorker(scope, options = {}) {
    let core, controller = new AbortController();
    scope.onmessage = async ({data}) => {
        if (data.type === 'cancel') {controller.abort(); return;}
        try {
            if (data.type === 'init') {core = import(data.coreURL); return;}
            const {loadFile} = await core;
            controller.signal.throwIfAborted();
            const result = await loadFile(data.args, {...options, signal:controller.signal});
            controller.signal.throwIfAborted();
            const transfers = [...new Set([...(result.arrays ?? []).map(([, a]) => a.buffer),
                ...(result.image ? [result.image.buffer] : [])])];
            scope.postMessage({id:data.id, result}, transfers);
        } catch (error) {
            if (!controller.signal.aborted) scope.postMessage({id:data.id, error:String(error.message)});
        }
    };
}
if (typeof self !== 'undefined' && typeof document === 'undefined') installLoadWorker(self);
