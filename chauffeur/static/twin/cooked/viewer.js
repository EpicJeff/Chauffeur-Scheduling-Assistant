import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {mountTierMenu} from '../quality_menu.js';
import {QUALITY_STORAGE} from '../twin_tiers.js';
import {configureHouseRenderer} from '../renderer_settings.js';
import {loadingPause} from '../loading_budget.js';
import {validateBaked} from '../baked/format.js';
import {createTileStore} from '../baked/tile_store.js';
import {createLightSum, lightSumSupported} from '../baked/sum.js';
import {rebuildTextures, rebuildMaterial} from './materials.js';
import {rebuildSun, rebuildReflections, uploadReflections, rebuildGlow, rebuildLamps, applySum} from './light.js';
import {rebuildSky} from './sky.js';
import {loadCooked, cookedError, messages} from './loader.js';

export const base = () => window.chfBase ?? '../';
export const api = (path, init) => {
    const url = base() + path;
    return fetch(window.chfAuthUrl?.(url) ?? url, init);
};

// Geometry variants share attributes, but own their already uploaded view index.
export async function rebuildDraws(saved, {readArray, files, materials, scene, pause}) {
    const attributes = [];
    for (const row of saved.geometries) {
      attributes.push(Object.fromEntries(Object.entries(row.attributes).map(([name, a]) => {
        const attr = new THREE.BufferAttribute(readArray(a, files), a.itemSize, a.normalized);
        if (row.gpuTypes?.[name]) attr.gpuType = row.gpuTypes[name];
        return [name, attr];
      })));
      await pause();
    }
    const depth = new THREE.Group(); depth.name = 'Baked depth pass'; depth.renderOrder = -Infinity; scene.add(depth);
    const rows = [], geometries = new Set(), diffusers = [];
    for (const draw of saved.draws) {
        const variants = draw.show.map(shown => {
            if (!shown) return null;
            const geometry = new THREE.BufferGeometry(); geometries.add(geometry);
            for (const [name, attr] of Object.entries(attributes[draw.geometry])) geometry.setAttribute(name, attr);
            if (shown.index) geometry.setIndex(new THREE.BufferAttribute(readArray(shown.index, files), 1));
            geometry.computeBoundingSphere();
            return {geometry, material:materials[shown.material]};
        });
        for (const row of draw.diffusers ?? []) diffusers.push({...row, base:readArray(row.base,files), attribute:attributes[draw.geometry].color});
        const first = variants.find(Boolean);
        let mesh;
        if (draw.instances) {
            const a = draw.instances.matrix;
            mesh = new THREE.InstancedMesh(first.geometry, first.material, a.length / 16);
            mesh.instanceMatrix = new THREE.InstancedBufferAttribute(readArray(a, files), 16, a.normalized);
            for (const [name, a] of Object.entries(draw.instances)) {
                if (name === 'matrix') continue;
                const attr = new THREE.InstancedBufferAttribute(readArray(a, files), a.itemSize, a.normalized);
                if (draw.instanceGpuTypes?.[name]) attr.gpuType = draw.instanceGpuTypes[name];
                if (name === 'instanceColor') mesh.instanceColor = attr;
                else variants.filter(Boolean).forEach(v => v.geometry.setAttribute(name, attr));
            }
            // Baked plant batches deliberately disable frustum culling.
            mesh.frustumCulled = false;
        } else mesh = new THREE.Mesh(first.geometry, first.material);
        mesh.name = draw.name; mesh.layers.mask = draw.layers; mesh.renderOrder = draw.renderOrder;
        mesh.matrixAutoUpdate = false; mesh.matrix.fromArray(draw.matrix);
        (draw.pass === 'depth' ? depth : scene).add(mesh);
        rows.push({mesh, variants, pass:draw.pass}); await pause();
    }
    return {rows, geometries, diffusers, show(view) {
        for (const {mesh, variants} of rows) {
            const next = variants[view]; mesh.visible = !!next;
            if (next) {mesh.geometry = next.geometry; mesh.material = next.material;}
        }
    }, dispose() {
        for (const {mesh} of rows) {mesh.dispose?.(); mesh.removeFromParent();}
        for (const geometry of geometries) geometry.dispose(); depth.removeFromParent();
    }};
}

export function mountCooked(el, {api:request = api, base:root = base, signal, load = loadCooked} = {}) {
    const started = performance.now(), lifetime = new AbortController();
    const status = text => {const node = document.getElementById('twin-status'); if (node) {node.textContent = text; node.hidden = !text;}};
    let disposed = false, failed = false, dirty = true, pending = 0, starTimer, draws, textures = [], materials = [],
        sum, store, sun, reflections, glow, sky, lamps, loaded, compileMs = 0, loadMs = 0, longestStallMs = 0;
    const renderer = new THREE.WebGLRenderer({antialias:true});
    configureHouseRenderer(renderer);
    renderer.shadowMap.enabled = false;
    renderer.domElement.style.visibility = 'hidden'; el.appendChild(renderer.domElement);
    const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera();
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    const pause = loadingPause({signal:lifetime.signal});
    // Observe event-loop lateness, rather than counting network/async compile
    // waits as CPU stalls. Synchronous drawing is measured directly below.
    let probeAt = performance.now();
    const stallProbe = setInterval(() => {
        const now = performance.now();
        longestStallMs = Math.max(longestStallMs, Math.max(0, now - probeAt - 50));
        probeAt = now;
    }, 50);
    const options = {signal:lifetime.signal};
    function check() {lifetime.signal.throwIfAborted(); if (failed) throw cookedError('lost');}
    function fail(error) {
        if (disposed) return;
        failed = true; cancelAnimationFrame(pending); pending = 0; clearTimeout(starTimer);
        status(error.code ? error.message : messages.damaged);
        document.querySelectorAll('#twin-cooked-controls button').forEach(b => {b.disabled = true;});
        dispose();
    }
    function draw() {
        sky?.frame(performance.now() / 1000); glow?.beforeRender(renderer);
        renderer.info.reset(); renderer.render(scene, camera);
    }
    function tick() {
        pending = 0; if (disposed || failed) return;
        try {
            const at = performance.now();
            const before = sum?.progress;
            const more = sum?.step({still:true, moving:false});
            if (sum?.problems.length) throw cookedError('light');
            if (dirty || before !== sum?.progress) {dirty = false; draw();}
            longestStallMs = Math.max(longestStallMs, performance.now() - at);
            if (more || !sum?.settled) render(false);
        } catch (error) {fail(error);}
    }
    function render(changed = true) {dirty ||= changed; if (!disposed && !failed && !pending) pending = requestAnimationFrame(tick);}
    function resize() {
        const width = Math.max(1, el.clientWidth), height = Math.max(1, el.clientHeight);
        renderer.setSize(width, height); camera.aspect = width / height; camera.updateProjectionMatrix();
        if (handle.readyState) render();
    }
    function go(name) {
        const index = loaded.scene.views.findIndex(v => v.name === name);
        if (index < 0) throw new Error('Unknown cooked view: ' + name);
        const view = loaded.scene.views[index], saved = view.camera;
        draws.show(index); handle.view = name;
        camera.position.fromArray(saved.position); camera.up.fromArray(saved.up);
        Object.assign(camera, {fov:saved.fov, near:saved.near, far:saved.far});
        // OrbitControls caches the up basis. update() refreshes it in r187.
        controls.target.fromArray(saved.target);
        for (const key of ['minDistance','maxDistance','minPolarAngle','maxPolarAngle','minAzimuthAngle','maxAzimuthAngle'])
            controls[key] = view.limits[key] ?? ({minDistance:0,maxDistance:Infinity,minPolarAngle:0,maxPolarAngle:Math.PI,minAzimuthAngle:-Infinity,maxAzimuthAngle:Infinity}[key]);
        camera.lookAt(controls.target); camera.updateProjectionMatrix(); controls.update();
        if (handle.readyState) render();
    }
    function textureBytes() {
        const seen = new Set(); let bytes = 0;
        const count = texture => {
            if (!texture?.isTexture || seen.has(texture)) return; seen.add(texture);
            const image = texture.isCubeTexture ? texture.image[0] : texture.image;
            if (texture.mipmaps?.length && texture.mipmaps[0].data) {
                bytes += texture.mipmaps.reduce((n, m) => n + m.data.byteLength, 0); return;
            }
            if (!image?.width) return;
            const channels = texture.format === THREE.RedFormat ? 1 : texture.format === THREE.RGBFormat ? 3 : 4;
            const packed = texture.type === THREE.UnsignedInt101111Type;
            const component = texture.type === THREE.HalfFloatType ? 2 : texture.type === THREE.FloatType ? 4 : 1;
            let w = image.width, h = image.height;
            do {bytes += w * h * (image.depth ?? 1) * (packed ? 4 : channels * component) * (texture.isCubeTexture ? 6 : 1);
                if (!texture.generateMipmaps || w === 1 && h === 1) break;
                w = Math.max(1, w >> 1); h = Math.max(1, h >> 1);
            } while (true);
        };
        textures.forEach(count); count(sun?.texture); count(reflections?.texture); count(scene.background);
        scene.traverse(o => {for (const u of Object.values(o.material?.uniforms ?? {})) count(u.value);});
        const gpu = sum?.stats().graphicsBytes ?? {};
        bytes += Object.entries(gpu).filter(([key]) => key !== 'instanceBuffers').reduce((n, [, v]) => n + v, 0);
        return bytes;
    }
    function releaseResources() {
        draws?.dispose(); draws = null;
        materials.forEach(m => m.dispose()); materials = [];
        textures.forEach(t => t.dispose()); textures = [];
        sky?.dispose(); sky = null; glow?.dispose(); glow = null;
        reflections?.dispose(); reflections = null; sun?.dispose(); sun = null;
        if (sum) {sum.dispose(); sum = null; store = null;}
        else {store?.dispose(); store = null;}
        loaded?.release?.();
    }
    function dispose() {
        if (disposed) return; disposed = true; lifetime.abort();
        cancelAnimationFrame(pending); clearTimeout(starTimer); clearInterval(stallProbe); observer.disconnect();
        controls.dispose(); releaseResources();
        renderer.dispose(); renderer.domElement.remove();
        signal?.removeEventListener('abort', dispose);
    }
    const observer = new ResizeObserver(resize); observer.observe(el);
    const handle = {ready:null, readyState:false, settled:() => handle.readyState && !failed && !!sum?.settled && !pending,
        views:[], view:null, camera, controls, renderer, scene, lamps:[], key:null, go, render,
        setLamps(list) {check(); lamps.setLamps(list); render();}, dispose,
        stats() {
            const arrays = new Set(); let bufferBytes = sum?.stats().graphicsBytes.instanceBuffers ?? 0;
            for (const g of draws?.geometries ?? []) for (const a of [...Object.values(g.attributes), g.index].filter(Boolean)) arrays.add(a.array);
            for (const {mesh} of draws?.rows ?? []) {if (mesh.instanceMatrix) arrays.add(mesh.instanceMatrix.array); if (mesh.instanceColor) arrays.add(mesh.instanceColor.array);}
            scene.traverse(o => {
                if (o.geometry) for (const a of [...Object.values(o.geometry.attributes), o.geometry.index].filter(Boolean)) arrays.add(a.array ?? a.data?.array);
            });
            for (const a of arrays) if (a) bufferBytes += a.byteLength;
            return {drawCalls:renderer.info.render.calls, triangles:renderer.info.render.triangles,
                programs:renderer.info.programs?.length ?? 0, geometries:renderer.info.memory.geometries,
                textures:renderer.info.memory.textures, textureBytes:textureBytes(), bufferBytes,
                loadMs, compileMs, longestStallMs, files:loaded?.cook.files.length ?? 0, bytes:loaded?.bytes ?? 0};
        }};
    controls.addEventListener('change', () => {if (handle.readyState) render();});
    renderer.domElement.addEventListener('webglcontextlost', event => {event.preventDefault(); fail(cookedError('lost'));}, options);
    signal?.addEventListener('abort', dispose, {once:true});
    handle.ready = (async () => {
        try {
            loaded = await load({api:request, signal:lifetime.signal, status, pause}); check();
            handle.key = loaded.cook.key; handle.views = loaded.scene.views.map(v => v.name);
            const saved = loaded.scene, light = saved.light;
            if (!light.sum || light.sum.baked !== loaded.cook.baked) throw cookedError('damaged');
            const reply = await request(`api/house/baked/${encodeURIComponent(light.sum.baked)}`, {signal:lifetime.signal});
            if (!reply.ok) throw cookedError('light');
            const manifest = validateBaked(await reply.json());
            if (manifest.key !== light.sum.baked) throw cookedError('light');
            if (!lightSumSupported(renderer, manifest).ok) throw cookedError('unsupported');
            const input = {files:loaded.files, readArray:loaded.readArray};
            sun = rebuildSun(light, input); reflections = rebuildReflections(light, input);
            uploadReflections(renderer, reflections);
            store = createTileStore({key:manifest.key, layers:manifest.layers, base:typeof root === 'function' ? root() : root});
            sum = createLightSum({renderer, manifest, store, direct:sun.direct, onChange:() => {if (handle.readyState) render();}});
            applySum(light, sum);
            const look = light.renderer;
            renderer.toneMapping = look.toneMapping; renderer.toneMappingExposure = look.exposure;
            renderer.outputColorSpace = look.outputColorSpace;
            scene.backgroundIntensity = look.backgroundIntensity; scene.environmentIntensity = look.environmentIntensity;
            // The haze patch reads its own saved values. Three compiles it only
            // while the scene has a fog, as the live house always has.
            if (saved.materials.some(m => m.bindings.some(name => name.startsWith('stage-haze-1#')))) scene.fog = new THREE.Fog(0, 0, 1);
            glow = rebuildGlow(light, {renderer, scene, camera});
            textures = await rebuildTextures(saved, loaded.files, {readArray:loaded.readArray, pause});
            loaded.releaseImages?.();
            for (const row of saved.materials) {materials.push(rebuildMaterial(row, {textures, bindings:saved.bindings,
                sum, manifest, reflections, placeGroup:reflections?.placeGroup})); await pause();}
            draws = await rebuildDraws(saved, {...input, materials, scene, pause});
            lamps = rebuildLamps(light, {sum, glow, diffusers:draws.diffusers}); handle.lamps = lamps.lamps;
            sky = await rebuildSky(light, {...input, renderer, pause}); scene.background = sky.background; scene.add(sky.object);
            await sky.ready; check(); loaded.release?.(); resize(); go(handle.views[0]);
            status('Adding up the cooked lamp light…');
            const deadline = performance.now() + 120000;
            while (!sum.settled) {
                check(); sum.step({still:true});
                if (sum.problems.length || performance.now() > deadline) throw cookedError('light');
                await new Promise(resolve => setTimeout(resolve, 16));
            }
            status('Preparing the cooked house shaders…');
            const compileStart = performance.now();
            for (let i = 0; i < handle.views.length; i++) {
                check(); go(handle.views[i]);
                if (renderer.compileAsync) await renderer.compileAsync(scene, camera); else renderer.compile(scene, camera);
                // Upload every index now, including views not yet shown to the person.
                draw(); await pause();
            }
            compileMs = performance.now() - compileStart;
            go(handle.views[0]); draw();
            loadMs = performance.now() - started; clearInterval(stallProbe); handle.readyState = true;
            renderer.domElement.style.visibility = ''; status('');
            if (light.sky?.stars?.visible) {
                const stars = () => {if (disposed || failed) return; render(); starTimer = setTimeout(stars, 1000 / 60);};
                starTimer = setTimeout(stars, 1000 / 60);
            }
            return handle;
        } catch (error) {if (!disposed) fail(error); else releaseResources(); throw error;}
    })();
    if (signal?.aborted) dispose();
    return handle;
}

export async function bootCooked() {
    let stored; try {stored = localStorage.getItem(QUALITY_STORAGE);} catch {}
    const unmenu = mountTierMenu('cooked', stored);
    // These controls belong to the live house. Keep the edit link available.
    document.documentElement.dataset.twinCooked = '';
    for (const selector of ['#twin-controls fieldset','#twin-preview-badge','#twin-glance-home','#twin-idle','[data-settings-for=twin]'])
        document.querySelectorAll(selector).forEach(node => {node.hidden = true;});
    let handle;
    try {
        handle = mountCooked(document.getElementById('twin-canvas'));
        window.__cooked = handle; await handle.ready;
        const host = document.createElement('section'); host.id = 'twin-cooked-controls';
        const button = (into, name, action) => {const b = document.createElement('button'); b.type = 'button'; b.textContent = name; b.addEventListener('click', action); into.append(b); return b;};
        const views = document.createElement('div'); views.setAttribute('role', 'group'); views.setAttribute('aria-label', 'Views'); host.append(views);
        for (const name of handle.views) {
            const plain = name.replaceAll('_', ' ').replaceAll('-', ' ');
            button(views, plain[0].toUpperCase() + plain.slice(1), () => handle.go(name, {immediate:true}));
        }
        // Closed until asked for, so the lamps never cover the house.
        const lampBox = document.createElement('details'), summary = document.createElement('summary'), note = document.createElement('p');
        summary.textContent = 'Lamps'; note.textContent = 'These change only this picture, never your real lamps.';
        lampBox.append(summary, note); host.append(lampBox);
        const refresh = [];
        for (const on of [true, false]) button(lampBox, on ? 'All on' : 'All off', () => {handle.setLamps(handle.lamps.map(l => ({id:l.id, on}))); refresh.forEach(f => f());});
        for (const lamp of handle.lamps) {
            const b = button(lampBox, lamp.name, () => {handle.setLamps([{id:lamp.id, on:!lamp.on}]); update();});
            const update = () => {b.textContent = `${lamp.name}: ${lamp.on ? 'On' : 'Off'}`; b.setAttribute('aria-pressed', String(lamp.on));};
            refresh.push(update); update();
        }
        document.body.append(host);
        window.addEventListener('pagehide', () => {handle.dispose(); host.remove(); unmenu();}, {once:true});
    } catch (error) {
        handle?.dispose();
        const node = document.getElementById('twin-status');
        node.textContent = error.code ? error.message : messages.damaged; node.hidden = false;
    }
}
