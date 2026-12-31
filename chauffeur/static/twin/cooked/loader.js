import {validateCook} from './format.js';
import {arrayKey} from './load_core.js';
import {versioned} from '../versioned.js';

export const messages = {
    absent: 'There is no cooked house yet. Publish the house in the editor to make one.',
    damaged: 'The cooked house is damaged or incomplete. Publish it again in the editor.',
    light: 'The finished light for this cooked house is missing. Publish it again in the editor.',
    unsupported: 'This graphics card cannot add up the cooked lamp light. Choose another quality.',
    lost: 'The graphics context was lost. Reload the page or choose another quality.',
};
export function cookedError(code) { return Object.assign(new Error(messages[code]), {code}); }
export const FILE_CONCURRENCY = 3;
export function fileAddress(path, {base = globalThis.window?.chfBase ?? '../', pageURL = globalThis.location?.href,
    auth = globalThis.window?.chfAuthUrl} = {}) {
    const address = new URL(base + path, pageURL);
    return auth && address.origin === new URL(pageURL).origin && /^https?:$/.test(address.protocol) ? auth(address.href) : address.href;
}
export function workerFileLoader({signal, WorkerClass = globalThis.Worker} = {}) {
    const worker = new WorkerClass(versioned('./load_worker.js', import.meta.url), {type:'module', name:'cooked-files'});
    let next = 0, failure;
    const pending = new Map();
    function dispose(error = new Error('Cooked worker stopped.')) {
        if (failure) return; failure = error; worker.terminate();
        signal?.removeEventListener('abort', abort);
        for (const {reject} of pending.values()) reject(error);
        pending.clear();
    }
    const abort = () => dispose(signal.reason);
    worker.onmessage = ({data}) => {
        const job = pending.get(data.id); if (!job) return;
        pending.delete(data.id);
        if (data.error) {job.reject(new Error(data.error)); dispose();} else job.resolve(data.result);
    };
    worker.onerror = worker.onmessageerror = () => dispose();
    try {worker.postMessage({type:'init', coreURL:versioned('./load_core.js', import.meta.url)});}
    catch (error) {dispose(error); throw error;}
    signal?.addEventListener('abort', abort, {once:true});
    if (signal?.aborted) abort();
    return {load(args) {
        if (failure) return Promise.reject(failure);
        const id = next++;
        return new Promise((resolve, reject) => {
            pending.set(id, {resolve,reject});
            try {worker.postMessage({type:'load', id, args});} catch (error) {dispose(error);}
        });
    }, dispose};
}
// Tests inject plainFileLoader with their request double. Production always uses a worker.
export async function loadCooked({api, signal, status = () => {},
    createFileLoader = workerFileLoader, address = fileAddress}) {
    let transport;
    try {
        const response = await api('api/house/cooked', {signal});
        if (response.status === 404) throw cookedError('absent');
        if (!response.ok) throw cookedError('damaged');
        const cook = validateCook(await response.json());
        transport = createFileLoader({signal});
        let bytes = 0;
        const total = cook.files.reduce((n, f) => n + f.bytes, 0);
        async function get(file, extra = {}) {
            signal?.throwIfAborted();
            const result = await transport.load({file, address:address(`api/house/cooked/${cook.key}/files/${file.id}`), ...extra});
            signal?.throwIfAborted();
            bytes += file.bytes;
            status(`Loading the cooked house: ${Math.round(bytes / 1048576)} of ${Math.round(total / 1048576)} MB`);
            return result;
        }
        const {scene} = await get(cook.files.find(f => f.id === cook.scene), {cook});
        const wanted = new Map(), arrays = new Map(), images = new Map();
        function scan(value) {
            if (!value || typeof value !== 'object') return;
            if (value.file && value.type && Number.isInteger(value.length)) {
                if (!wanted.has(value.file)) wanted.set(value.file, new Map());
                wanted.get(value.file).set(arrayKey(value), value);
            } else Object.values(value).forEach(scan);
        }
        scan(scene);
        const imageIds = new Set(scene.textures.filter(t => t.source.mime).map(t => t.source.file));
        const pending = cook.files.filter(f => f.id !== cook.scene);
        let at = 0;
        await Promise.all(Array.from({length:FILE_CONCURRENCY}, async () => {
            while (at < pending.length) {
                const file = pending[at++], result = await get(file, {ranges:[...(wanted.get(file.id)?.values() ?? [])], image:imageIds.has(file.id)});
                for (const [key, value] of result.arrays) arrays.set(key, value);
                if (result.image) images.set(file.id, result.image);
            }
        }));
        return {cook, scene, files:images, readArray:a => {
            const value = arrays.get(arrayKey(a)); if (!value) throw cookedError('damaged'); return value;
        }, bytes, releaseImages() {images.clear();}, release() {arrays.clear(); images.clear();}};
    } catch (error) {
        if (signal?.aborted || error.code) throw error;
        throw cookedError('damaged');
    } finally {transport?.dispose();}
}
