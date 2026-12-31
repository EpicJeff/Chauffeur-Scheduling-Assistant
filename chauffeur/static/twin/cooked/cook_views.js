// Shared by the unattended job and picture comparison tools.
export function cookViews(view, plan, {frame = () => new Promise(requestAnimationFrame),
    signal, now = Date.now} = {}) {
    const rooms = (plan.buildings || []).flatMap(b => (b.rooms || []).map(r => ({b, r,
        floor: b.levels?.find(f => f.id === r.level)}))).filter(x => x.floor);
    const chosen = rooms.find(x => /kitchen/i.test([x.r.kind, x.r.name, x.r.id].filter(Boolean).join(' ')))
        || rooms.filter(x => (x.floor.elevation ?? 0) >= 0).sort((a,b) => (a.floor.elevation ?? 0) - (b.floor.elevation ?? 0))[0];
    if (!chosen) throw new Error('The house has no room above ground to cook.');
    const {b, r, floor} = chosen;
    const targets = [{level:'house'}, {level:'floor', building:b.id, floor:floor.id},
        {level:'room', building:b.id, floor:floor.id, room:r.id}];
    return ['overview','main-floor','kitchen'].map((name, i) => ({name,
        async show() {
            signal?.throwIfAborted();
            if (view.levels.go(targets[i], {immediate:true}) === false) throw new Error('Could not show ' + name);
            await frame(); await frame();
            const deadline = now() + 120000;
            while (true) {
                signal?.throwIfAborted();
                const fades = view.viewingState().channels;
                if (!view.cameraTransition && fades.every(c => c.alpha === c.target) && await view.bakedViewer.settled()) break;
                if (now() >= deadline) throw new Error('The level, roof or finished light did not settle for ' + name + '.');
                await frame();
            }
            view.render();
        },
        get camera() { const c = view.camera; return {position:c.position, target:view.controls.target,
            up:c.up, fov:c.fov, near:c.near, far:c.far}; },
        get limits() { return Object.fromEntries(['minDistance','maxDistance','minPolarAngle','maxPolarAngle',
            'minAzimuthAngle','maxAzimuthAngle','minZoom','maxZoom','minTargetRadius','maxTargetRadius'].filter(k => Number.isFinite(view.controls[k])).map(k => [k,view.controls[k]])); },
    }));
}
