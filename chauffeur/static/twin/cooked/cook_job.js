import {cookViews} from './cook_views.js';
import {loadingPause} from '../loading_budget.js';

const lightNeeded = new Set(['empty','stale','absent','no-bake','not-found','source-changed','receivers-missing',
    'receivers-changed','models-missing','lamps-missing']);

// Longitude is the fallback solar zone when the snapshot has no IANA zone.
export function cookClock(site = {}, now = new Date()) {
    const zone = site.timezone || site.time_zone;
    if (zone) {
        const parts = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {timeZone:zone,
            year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(now).map(p => [p.type,p.value]));
        let date = new Date(`${parts.year}-${parts.month}-${parts.day}T16:00:00Z`);
        const local = new Date(date.toLocaleString('en-US', {timeZone:zone}));
        const utc = new Date(date.toLocaleString('en-US', {timeZone:'UTC'}));
        return new Date(+date + +utc - +local).toISOString();
    }
    const offset = Math.round((site.longitude ?? site.lon ?? 0) / 15);
    const day = new Date(+now + offset * 3600000).toISOString().slice(0,10);
    return new Date(+new Date(day + 'T16:00:00Z') - offset * 3600000).toISOString();
}

export async function runCookedJob({prepare, report, signal, beginCommit, api, release,
    cook, views = cookViews, sleep = ms => new Promise(r => setTimeout(r,ms)), now = Date.now}) {
    let result;
    const phase = (name, done = 0, total = 0) => report({phase:'cooked:' + name, done, total});
    try {
        await phase('house');
        const {view, house, check, prepareLive} = await prepare();
        signal.throwIfAborted();
        const houseDeadline = now() + 180000;
        while (!view.ready || view.houseSettling || view.yardSettling) {
            signal.throwIfAborted(); check?.(false);
            if (now() >= houseDeadline) throw new Error('The published house did not load within 3 minutes.');
            await sleep(50);
        }
        signal.throwIfAborted();
        await prepareLive?.();
        signal.throwIfAborted();
        view.setClock(cookClock(house.site, new Date(now())));
        view.live.setMode('lights');
        await phase('light');
        const deadline = now() + 180000;
        for (;;) {
            signal.throwIfAborted();
            // The finished-light viewer loads a moment after the house. A page that has
            // dropped to Low (lost graphics) or cannot start it never gets one.
            const status = view.bakedViewer?.status() || (view.tier === 'low' ? {step:'unsupported'} : view.lightingStatus());
            if (!view.bakedViewer && status.step === 'unsupported') throw new Error('Finished light is not available in this viewer.');
            const houseBusy = !view.ready || view.houseSettling || view.yardSettling ||
                (view.lightingWaits?.() || []).some(x => x !== 'baked-light');
            check?.(!houseBusy);
            if (!houseBusy && !status.tryingAgain && !status.updating) {
                const reason = status.reason || status.step;
                if (lightNeeded.has(reason)) return {needsLight:true};
                if (/fail|error/i.test(reason || '')) throw new Error('Could not download finished light: ' + reason);
                if (status.state === 'ready' && await view.bakedViewer.settled() && view.bakedViewer.cookSource()) break;
            }
            if (now() >= deadline) throw new Error('The published house or finished light did not settle within 3 minutes.');
            await sleep(50);
        }
        signal.throwIfAborted();
        cook ||= (await import('./cook.js')).cookHouse;
        let count = 0;
        const savedViews = views(view, house.plan, {signal, now}).map(entry => ({name:entry.name,
            async show() {await phase('write', ++count, 3); await entry.show();},
            get camera() {return entry.camera;}, get limits() {return entry.limits;}}));
        // A timer wait on every small step lets the page draw the whole house each
        // time and makes a cook many times slower: yield by time spent instead.
        const breathe = loadingPause();
        result = await cook({viewer:view.bakedViewer, views:savedViews, round:house.round,
            pause: async () => {signal.throwIfAborted(); await breathe();},
            onStep: () => signal.throwIfAborted()});
        signal.throwIfAborted();
        const {cook:manifest, files} = result.files;
        if (!await beginCommit({cookedKey: manifest.key})) return {};
        const retryPauses = [10000, 30000, 60000, 60000, 60000, 60000];
        const put = async (path, body, json = false) => {
            for (let attempt = 0; ; attempt++) {
                signal.throwIfAborted();
                try {
                    const response = await api(path, {method:'PUT', body:json ? JSON.stringify(body) : body,
                        headers:{'Content-Type':json ? 'application/json' : 'application/octet-stream'},
                        signal:AbortSignal.any([signal, AbortSignal.timeout(60000)])});
                    if (response.ok) return;
                    const error = Object.assign(new Error('Could not save cooked house (HTTP ' + response.status + ').'), {status:response.status});
                    throw error;
                } catch (error) {
                    if (signal.aborted || attempt >= retryPauses.length || error.status && error.status < 500) throw error;
                    await sleep(retryPauses[attempt]);
                }
            }
        };
        let done = 0;
        const entries = [...files], total = entries.length;
        await phase('upload', done, total);
        let cursor = 0;
        const worker = async () => {
            while (cursor < entries.length) {
                const [id, data] = entries[cursor++];
                await put(`api/house/cooked/${manifest.key}/files/${id}`, data);
                await phase('upload', ++done, total);
            }
        };
        // All workers drain before buffers/scene are released, including failures.
        const outcomes = await Promise.allSettled([worker(), worker()]);
        for (const outcome of outcomes) if (outcome.status === 'rejected') throw outcome.reason;
        await put('api/house/cooked/' + manifest.key, manifest, true);
        return {cookedKey:manifest.key};
    } finally {result?.files?.files?.clear(); result = null; release();}
}
