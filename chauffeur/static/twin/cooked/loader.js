import {validateCook, validateScene, sha256, readArray} from './format.js';
import {loadingPause, readLoadingBody} from '../loading_budget.js';

export const messages = {
    absent: 'There is no cooked house yet. Publish the house in the editor to make one.',
    damaged: 'The cooked house is damaged or incomplete. Publish it again in the editor.',
    light: 'The finished light for this cooked house is missing. Publish it again in the editor.',
    unsupported: 'This graphics card cannot add up the cooked lamp light. Choose another quality.',
    lost: 'The graphics context was lost. Reload the page or choose another quality.',
};
export function cookedError(code) { return Object.assign(new Error(messages[code]), {code}); }
const arrayKey = a => JSON.stringify(a);

// Copy the saved ranges out of each verified file, then release the download.
// Only three raw downloads can exist at once; no monolithic retained cook buffer.
export async function loadCooked({api, signal, status = () => {}, pause = loadingPause({signal})}) {
    const response = await api('api/house/cooked', {signal});
    if (response.status === 404) throw cookedError('absent');
    try {
        if (!response.ok) throw cookedError('damaged');
        const cook = validateCook(await response.json());
        let bytes = 0;
        const total = cook.files.reduce((n, f) => n + f.bytes, 0);
        const progress = () => status(`Loading the cooked house: ${Math.round(bytes / 1048576)} of ${Math.round(total / 1048576)} MB`);
        async function get(file) {
            const reply = await api(`api/house/cooked/${cook.key}/files/${file.id}`, {signal});
            if (!reply.ok) throw cookedError('damaged');
            const data = new Uint8Array(await readLoadingBody(reply, {signal}));
            if (data.length !== file.bytes || sha256(data) !== file.id) throw cookedError('damaged');
            bytes += data.length; progress(); await pause(); return data;
        }
        let sceneBytes = await get(cook.files.find(f => f.id === cook.scene));
        const scene = validateScene(JSON.parse(new TextDecoder().decode(sceneBytes)), cook);
        sceneBytes = null;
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
        await Promise.all(Array.from({length:3}, async () => {
            while (at < pending.length) {
                const file = pending[at++], data = await get(file), map = new Map([[file.id, data]]);
                for (const [key, accessor] of wanted.get(file.id) ?? []) {
                    arrays.set(key, readArray(accessor, map).slice()); await pause();
                }
                if (imageIds.has(file.id)) images.set(file.id, data);
            }
        }));
        return {cook, scene, files:images, readArray:a => {
            const value = arrays.get(arrayKey(a));
            if (!value) throw cookedError('damaged');
            return value;
        }, bytes, releaseImages() {images.clear();}, release() {arrays.clear(); images.clear();}};
    } catch (error) {
        if (signal?.aborted || error.code) throw error;
        throw cookedError('damaged');
    }
}
