const BRIDGE_STORAGE = 'chf.bake-runner.bridge';
const GONE = 'Could not reach the local bake bridge. Check the bake PC.';
const jobPath = id => '/jobs/' + encodeURIComponent(id);
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

export function localBakeBridge(storage, fetch) {
    let config;
    try { config = JSON.parse(storage.getItem(BRIDGE_STORAGE)); } catch { return null; }
    if (!Number.isInteger(config?.port) || config.port < 1 || config.port > 65535 ||
        typeof config.secret !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(config.secret)) return null;
    return async (path, {method = 'GET', json, body, signal} = {}) => {
        const headers = {'X-Bridge-Secret': config.secret};
        if (json) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(json); }
        // A large local file may take longer than a health check. Cancellation
        // and the receiving lease also cover an interrupted transfer.
        const timeout = AbortSignal.timeout(method === 'PUT' ? 180000 : 15000);
        let response;
        try {
            response = await fetch(`http://127.0.0.1:${config.port}${path}`, {
                method, headers, body, signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
                credentials: 'omit', cache: 'no-store', redirect: 'error',
            });
        } catch {
            signal?.throwIfAborted();
            throw Object.assign(new Error(GONE), {connectionLost: true});
        }
        if (!response.ok) {
            const detail = await response.json().catch(() => null);
            throw Object.assign(new Error(detail?.error || `The local bake bridge returned HTTP ${response.status}.`),
                {status: response.status});
        }
        if (method === 'GET') {
            try { return await response.json(); }
            catch (error) {
                signal?.throwIfAborted();
                if (error instanceof TypeError || timeout.aborted || error instanceof SyntaxError)
                    throw Object.assign(new Error(GONE), {connectionLost: true});
                throw error;
            }
        }
    };
}

export async function bakedHouseSource(view, plan, site) {
    const {viewSourceKey} = await import('./source_key.js');
    return viewSourceKey(view, plan, site);
}

export async function exportBakedHouse(mounted, house, api, signal) {
    const [{bakedAtlas, captureBakedReceivers, saveBakedAtlas, storedLayoutKey, BAKED_ROOM}, {modelCopies, placePoints}, {exportScene}, {bakeLights}] =
        await Promise.all([import('./layout.js'), import('./model_points.js'), import('./scene_export.js'),
            import('../bake/runtime.js')]);
    const {view} = mounted, {plan} = house, root = mounted.root();
    const pause = async () => { await wait(0); signal.throwIfAborted(); };
    signal.throwIfAborted();
    view.holdDrawing();
    const receivers = await captureBakedReceivers(root, {signal});
    const source = await bakedHouseSource(view, plan, house.site);
    const atlas = bakedAtlas(root, plan), layout = storedLayoutKey(atlas, receivers, source);
    let layoutWarning = '';
    for (let attempt = 0; attempt < 2; attempt++) {
        try {
            await saveBakedAtlas(atlas, receivers, api, {signal, source});
            break;
        } catch (error) {
            signal.throwIfAborted();
            if (error.status === 401) throw error;
            if (attempt) layoutWarning = 'The light layout could not be stored, so viewers cannot show this bake yet.';
            else await pause();
        }
    }
    receivers.clear();
    const copies = await modelCopies(root, plan, {pause});
    const points = placePoints(copies, BAKED_ROOM);
    const {scene, buffers, pointFile} = await exportScene({root, atlas, layout, copies, points, plan, site: house.site,
        lamps: bakeLights(house.live, root, plan), renderer: view.renderer3, pause});
    const files = {
        'scene.json': new TextEncoder().encode(JSON.stringify(scene)),
        'pos.f32': buffers.pos, 'nor.f32': buffers.nor, 'uv.f32': buffers.uv,
        'mat.u16': buffers.mat, 'chart.i32': buffers.chart, 'point.i32': buffers.point,
        ...(pointFile && {'points.bin': pointFile}),
    };
    const problems = scene.problems.length;
    const warning = problems ? `Scene export reported ${problems} ${problems === 1 ? 'problem' : 'problems'}.` : '';
    return {files, message: [layoutWarning, warning, mounted.message()].filter(Boolean).join(' ')};
}

export async function runBakedJob({bridge, job, resumed, report, signal, beginCommit, prepare, release,
    saveMessage, sleep = wait, now = Date.now}) {
    const path = jobPath(job.id);
    const call = (suffix = '', init) => bridge(path + suffix, {signal, ...init});
    const phase = (name, state = {}) => report({
        phase: 'baked:' + name, done: state.done ?? 0, total: state.total ?? 0,
    });
    async function recover(request) {
        // A large file may take longer than this by itself, so the time counts
        // from the first loss.
        let started, waited = 0;
        for (;;) {
            signal.throwIfAborted();
            try { return await request(); }
            catch (error) {
                started ??= now();
                const remaining = 60000 - Math.max(waited, now() - started);
                if (!error.connectionLost || remaining <= 0) throw error;
                const delay = Math.min(2000, remaining);
                await sleep(delay); waited += delay;
            }
        }
    }
    async function advance(suffix, before) {
        let uncertain = false;
        await recover(async () => {
            if (uncertain && (await call()).state !== before) return;
            try { await call(suffix, {method: 'POST'}); }
            catch (error) {
                if (uncertain && error.status === 409 && (await call()).state !== before) return;
                uncertain = true;
                throw error;
            }
        });
    }
    let state = resumed;
    if (!state) {
        let receiving = false;
        const heartbeat = setInterval(() => {
            const poll = receiving ? call() : bridge('/', {signal});
            poll.catch(() => {}); // Requests that advance the job handle failures.
        }, 2000);
        try {
            await phase('house');
            signal.throwIfAborted();
            const {files, message} = await prepare(() => phase('export'));
            signal.throwIfAborted();
            saveMessage(message);
            const declaration = Object.fromEntries(Object.entries(files).map(([name, bytes]) => [name, bytes.byteLength]));
            let opening = false;
            await recover(async () => {
                if (opening) {
                    const existing = await call().catch(error => {
                        if (error.status !== 404) throw error;
                    });
                    if (existing?.state === 'receiving' && existing.total === Object.keys(declaration).length) return;
                    if (existing) throw new Error('The local bake bridge could not open the scene export.');
                }
                try { await call('', {method: 'POST', json: {files: declaration}}); }
                catch (error) {
                    if (opening && error.status === 409) error.connectionLost = true;
                    opening = error.connectionLost;
                    throw error;
                }
            });
            receiving = true;
            let sent = 0;
            for (const name of Object.keys(files)) {
                let uncertain = false;
                await recover(async () => {
                    if (uncertain) {
                        const status = await call();
                        if (status.state !== 'receiving') throw new Error('The local bake bridge stopped receiving the scene.');
                        if (status.done > sent) return;
                    }
                    try { await call('/' + name, {method: 'PUT', body: files[name]}); }
                    catch (error) {
                        // The old PUT can still be closing while this one arrives.
                        if (uncertain && error.status === 409) error.connectionLost = true;
                        uncertain = error.connectionLost;
                        throw error;
                    }
                });
                delete files[name];
                sent++;
            }
        } finally { clearInterval(heartbeat); release(); }
        signal.throwIfAborted();
        await advance('/bake', 'receiving');
        state = await recover(() => call());
    }
    for (;;) {
        signal.throwIfAborted();
        switch (state.state) {
            case 'baking':
                await phase('light', state);
                break;
            case 'baked':
                await phase('light', state);
                if (!await beginCommit()) return;
                await advance('/upload', 'baked');
                await phase('upload');
                break;
            case 'uploading':
                await phase('upload', state);
                break;
            case 'done':
                return state.bakedKey;
            case 'failed':
                throw new Error(state.error || 'Finished light could not be baked.');
            default:
                throw new Error('The local bake bridge did not start baking.');
        }
        await sleep(2000);
        signal.throwIfAborted();
        state = await recover(() => call());
    }
}
