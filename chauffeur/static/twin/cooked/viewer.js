import {createPanelTest, createGpuTimer, panelTestNotice} from '../panel_test.js';
import {createCookedStages, COOKED_STAGES} from './panel_stages.js';
import {createBlockRecorder} from '../panel_blocks.js';
import {createBakedRecovery, stoppedMessage} from '../baked_recovery.js';
import * as THREE from 'three';
import {uploadDraws} from './upload.js';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {mountTierMenu} from '../quality_menu.js';
import {QUALITY_STORAGE} from '../twin_tiers.js';
import {configureHouseRenderer} from '../renderer_settings.js';
import {validateBaked} from '../baked/format.js';
import {createTileStore} from '../baked/tile_store.js';
import {createLightSum, lightSumSupported} from '../baked/sum.js';
import {rebuildTextures, rebuildMaterial} from './materials.js';
import {prepareLightArrays, rebuildSun, rebuildReflections, uploadReflections, rebuildGlow, rebuildLamps, applySum} from './light.js';
import {rebuildSky} from './sky.js';
import {createSumLoop} from './sum_loop.js';
import {loadCooked, cookedError, messages, fileAddress} from './loader.js';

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
      const position = attributes.at(-1).position;
      const box = new THREE.Box3(), point = new THREE.Vector3();
      for (let i = 0; i < position.count; i++) {
          point.fromBufferAttribute(position, i); box.expandByPoint(point);
          if (i % 4096 === 0) await pause();
      }
      const center = box.getCenter(new THREE.Vector3()); let radius2 = 0;
      for (let i = 0; i < position.count; i++) {
          point.fromBufferAttribute(position, i); radius2 = Math.max(radius2, center.distanceToSquared(point));
          if (i % 4096 === 0) await pause();
      }
      position._cookedSphere = new THREE.Sphere(center, Math.sqrt(radius2));
      await pause();
    }
    const depth = new THREE.Group(); depth.name = 'Baked depth pass'; depth.renderOrder = -Infinity; scene.add(depth);
    const rows = [], geometries = new Set(), diffusers = [];
    try {
        for (const draw of saved.draws) {
            const variantCache = new Map();
            const variants = draw.show.map(shown => {
                if (!shown) return null;
                const key=JSON.stringify(shown.index);
                let geometry=variantCache.get(key);
                if (!geometry) {geometry = new THREE.BufferGeometry(); geometries.add(geometry); variantCache.set(key,geometry);
                for (const [name, attr] of Object.entries(attributes[draw.geometry])) geometry.setAttribute(name, attr);
                if (shown.index) geometry.setIndex(new THREE.BufferAttribute(readArray(shown.index, files), 1));
                // Bounds are shared by all index variants. Slice the scan below.
                geometry.boundingSphere = attributes[draw.geometry].position._cookedSphere;
                }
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
            rows.push({mesh, variants, pass:draw.pass, bulb:draw.bulb, kinds:draw.kinds}); await pause();
        }
    } catch (error) {
        for (const {mesh} of rows) {mesh.dispose?.(); mesh.removeFromParent();}
        for (const geometry of geometries) geometry.dispose();
        depth.removeFromParent();
        throw error;
    }
    let shownView = 0, unlit = new Set();
    const isShown = row => !!row.variants[shownView] && !unlit.has(row.bulb);
    return {rows, geometries, diffusers, setBulbs(bulbs) {
        unlit = new Set(bulbs.filter(bulb => !bulb.on).map(bulb => bulb.key));
        for (const row of rows) if (row.bulb) row.mesh.visible = isShown(row);
    }, show(view) {
        shownView = view;
        for (const row of rows) {
            const {mesh, variants} = row, next = variants[view]; mesh.visible = isShown(row);
            if (next) {mesh.geometry = next.geometry; mesh.material = next.material;}
        }
    }, dispose() {
        for (const {mesh} of rows) {mesh.dispose?.(); mesh.removeFromParent();}
        for (const geometry of geometries) geometry.dispose(); depth.removeFromParent();
    }};
}

export function mountCooked(el, {api:request = api, base:root = base, signal, load = loadCooked, panel = null} = {}) {
    const started = performance.now(), lifetime = new AbortController();
    const status = text => {const node = document.getElementById('twin-status'); if (node) {node.textContent = text; node.hidden = !text;}};
    let disposed = false, failed = false, dirty = true, pending = 0, starTimer, draws, textures = [], materials = [],
        sum, sumLoop, orbiting = false, store, sun, reflections, glow, sky, lamps, loaded, compileMs = 0, fetchMs = 0, sumMs = 0, uploadMs = 0, loadMs = 0, longestStallMs = 0, longestStallIn = '', phase = 'fetch', manifest, panelTest, cookedStats;
    const renderer = new THREE.WebGLRenderer({antialias:true});
    configureHouseRenderer(renderer);
    const blockRecorder=panel ? createBlockRecorder(renderer.getContext()) : null;
    renderer.shadowMap.enabled = false;
    renderer.domElement.style.visibility = 'hidden'; el.appendChild(renderer.domElement);
    const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera();
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    function record(duration, where = phase) {
        if (duration > longestStallMs) {longestStallMs = duration; longestStallIn = where;}
    }
    const yieldTurn = () => new Promise(resolve => setTimeout(resolve, 0));
    let sliceStart = performance.now();
    const pause = async () => {
        check(); const elapsed = performance.now() - sliceStart;
        if (elapsed >= 12) {await yieldTurn(); sliceStart = performance.now(); check();}
    };
    // Observe event-loop lateness, rather than counting network/async compile
    // waits as CPU stalls. Synchronous drawing is measured directly below.
    let probeAt = performance.now();
    const stallProbe = setInterval(() => {
        const now = performance.now();
        record(Math.max(0, now - probeAt - 50));
        probeAt = now;
    }, 50);
    const options = {signal:lifetime.signal};
    function check() {lifetime.signal.throwIfAborted(); if (failed) throw cookedError('lost');}
    function fail(error) {
        if (disposed) return;
        if (error.code !== 'lost') void (handle.readyState ? panelTest?.failRun() : panelTest?.failLoad()); failed = true; cancelAnimationFrame(pending); pending = 0; clearTimeout(starTimer);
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
            panelTest?.beforeFrame(at);
            const drawn=handle.readyState && (dirty || !!sky || !!(panelTest && !panelTest.done));
            if (drawn) {panelTest?.beforeDraw(); dirty = false; try {draw();} finally {panelTest?.afterDraw();}}
            panelTest?.afterFrame(at,performance.now()-at,drawn);
            if (panelTest && !panelTest.done) render(false);
            record(performance.now() - at, 'draw');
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
        if (disposed) return;
        if (panelTest && !panelTest.done) void panelTest.stop();
        disposed = true; lifetime.abort(); blockRecorder?.restore();
        cancelAnimationFrame(pending); clearTimeout(starTimer); clearInterval(stallProbe); observer.disconnect();
        controls.dispose(); releaseResources();
        renderer.dispose(); renderer.domElement.remove();
        signal?.removeEventListener('abort', dispose);
    }
    const observer = new ResizeObserver(resize); observer.observe(el);
    const handle = {ready:null, readyState:false, settled:() => handle.readyState && !failed && !disposed && !!sum?.settled && !dirty,
        views:[], view:null, camera, controls, renderer, scene, lamps:[], key:null, go, render,
        get lightRevision() {return (sum?.stats().tilesRebuilt ?? 0)
            + (glow?.mesh.geometry.attributes.iColor?.data.version ?? 0)
            + (draws?.diffusers.reduce((n,row)=>n+row.attribute.version,0) ?? 0);},
        get skyObject() {return sky?.object;},
        async waitForLight() {await sumLoop.run();}, get saved() {return loaded?.scene;},
        get draws() {return draws;}, get textures() {return textures;}, get panelTest() {return panelTest;},
        get failed() {return failed;},
        buildMaterial(data, maps) {return rebuildMaterial(data,{textures:maps,bindings:loaded.scene.bindings,sum,manifest,reflections,placeGroup:reflections?.placeGroup});},
        async compile() {if(renderer.compileAsync) await renderer.compileAsync(scene,camera); else renderer.compile(scene,camera);},
        setLamps(list) {check(); lamps.setLamps(list);
            draws.setBulbs(lamps.bulbs); render();
            sumLoop.run().catch(error => {if (!disposed) fail(error);});}, dispose,
        frameStats() {return {drawCalls:renderer.info.render.calls,triangles:renderer.info.render.triangles,
            baked:{sum:sum?.stats() ?? null}};},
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
                loadMs, fetchMs, sumMs, uploadMs, compileMs, longestStallMs, longestStallIn, files:loaded?.cook.files.length ?? 0, bytes:loaded?.bytes ?? 0};
        }};
    if (panel) {
        const cooked=()=>{
            if (!handle.readyState) return null;
            if (cookedStats) return cookedStats;
            const s=handle.stats();
            return cookedStats={key:handle.key.slice(0,12),files:s.files,bytes:s.bytes,fetch_ms:s.fetchMs,sum_ms:s.sumMs,
                upload_ms:s.uploadMs,compile_ms:s.compileMs,longest_stall_ms:s.longestStallMs,longest_stall_in:s.longestStallIn,
                programs:s.programs,geometries:s.geometries,textures:s.textures,texture_bytes:s.textureBytes,buffer_bytes:s.bufferBytes};
        };
        let gpu=null;
        try {const gl=renderer.getContext(),ext=gl.getExtension('WEBGL_debug_renderer_info');
            if (ext) gpu=gl.getParameter(ext.UNMASKED_RENDERER_WEBGL);} catch {}
        panelTest=createPanelTest({gpu,id:panel.id,tier:'cooked',plantCards:'baked',stages:COOKED_STAGES,canvas:renderer.domElement,text:panel.text,
            ready:()=>handle.readyState,settled:()=>handle.settled(),unavailable:()=>failed,
            lightingState:()=>failed?'failed':handle.readyState?'ready':'loading',stats:()=>handle.frameStats(),
            lightingWaits:()=>handle.readyState?[]:['house'],enter:createCookedStages(handle),save:panel.save,
            cooked,blockRecorder,gpuTimer:()=>createGpuTimer(renderer.getContext())});
        render(false);
    }
    controls.addEventListener('start', () => {orbiting = true;});
    controls.addEventListener('end', () => {orbiting = false; sumLoop?.changed();});
    controls.addEventListener('change', () => {if (handle.readyState) render();});
    renderer.domElement.addEventListener('webglcontextlost', event => {event.preventDefault(); fail(cookedError('lost'));}, options);
    signal?.addEventListener('abort', dispose, {once:true});
    handle.ready = (async () => {
        try {
            loaded = await load({api:request, address:path => fileAddress(path, {base:typeof root === 'function' ? root() : root}), signal:lifetime.signal, status, pause}); check();
            fetchMs = performance.now() - started; phase = 'rebuild'; sliceStart = performance.now();
            handle.key = loaded.cook.key; handle.views = loaded.scene.views.map(v => v.name);
            const saved = loaded.scene, light = saved.light;
            if (!light.sum || light.sum.baked !== loaded.cook.baked) throw cookedError('damaged');
            const reply = await request(`api/house/baked/${encodeURIComponent(light.sum.baked)}`, {signal:lifetime.signal});
            if (!reply.ok) throw cookedError('light');
            manifest = validateBaked(await reply.json());
            if (manifest.key !== light.sum.baked) throw cookedError('light');
            if (!lightSumSupported(renderer, manifest).ok) throw cookedError('unsupported');
            const input = {files:loaded.files, readArray:loaded.readArray};
            input.joined = await prepareLightArrays(light, input, pause);
            sun = rebuildSun(light, input); reflections = rebuildReflections(light, input);
            phase = 'reflection upload'; const reflectionUploadAt = performance.now();
            uploadReflections(renderer, reflections);
            uploadMs += performance.now() - reflectionUploadAt; record(performance.now() - reflectionUploadAt);
            await pause(); phase = 'rebuild';
            store = createTileStore({key:manifest.key, layers:manifest.layers, base:typeof root === 'function' ? root() : root});
            sum = createLightSum({renderer, manifest, store, direct:sun.direct, onChange:() => {sumLoop?.changed(); if (handle.readyState) render();}});
            sumLoop = createSumLoop({sum, signal:lifetime.signal, moving:() => orbiting,
                check:() => {check(); if (sum.problems.length) throw cookedError('light');},
                onProgress:duration => {record(duration, 'sum'); if (handle.readyState) render();}, yieldTurn});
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
            lamps = rebuildLamps(light, {sum, glow, diffusers:draws.diffusers}); handle.lamps = lamps.lamps; draws.setBulbs(lamps.bulbs);
            sky = await rebuildSky(light, {...input, renderer, pause}); scene.background = sky.background; scene.add(sky.object);
            await sky.ready; check(); loaded.release?.(); resize(); go(handle.views[0]);
            status('Adding up the cooked lamp light…');
            phase = 'sum'; const sumStart = performance.now();
            const sumTimeout = setTimeout(() => lifetime.abort(cookedError('light')), 120000);
            try {await sumLoop.run();} finally {clearTimeout(sumTimeout);}
            sumMs = performance.now() - sumStart;
            status('Preparing the cooked house shaders…');
            phase = 'compile'; const compileStart = performance.now();
            for (let i = 0; i < handle.views.length; i++) {
                check(); go(handle.views[i]);
                if (renderer.compileAsync) await renderer.compileAsync(scene, camera); else renderer.compile(scene, camera);
                await pause();
            }
            compileMs = performance.now() - compileStart;
            phase = 'upload'; const uploadStart = performance.now();
            // Initialize material textures one at a time before the first draw.
            const uploads = new Set(textures);
            scene.traverse(node => {
                for (const value of Object.values(node.material ?? {})) if (value?.isTexture) uploads.add(value);
                for (const u of Object.values(node.material?.uniforms ?? {})) if (u.value?.isTexture) uploads.add(u.value);
            });
            await uploadDraws({renderer, scene, camera, rows:draws.rows, textures:[...uploads], check, yieldTurn, record});
            uploadMs += performance.now() - uploadStart;
            go(handle.views[0]); const firstDraw = performance.now(); dirty=false; draw(); record(performance.now() - firstDraw, 'first draw');
            loadMs = performance.now() - started; clearInterval(stallProbe); handle.readyState = true;
            renderer.domElement.style.visibility = ''; status(''); if (panelTest && !panelTest.done) render();
            if (light.sky?.stars?.visible) {
                const stars = () => {if (disposed || failed) return; render(false); starTimer = setTimeout(stars, 1000 / 60);};
                starTimer = setTimeout(stars, 1000 / 60);
            }
            return handle;
        } catch (error) {if (!disposed) fail(error); else releaseResources(); throw error;}
    })();
    if (signal?.aborted) dispose();
    return handle;
}

// A lamp Home Assistant gave no name is saved by its id: light.porch_left reads Porch left.
export function lampLabel(name) {
    return name.replace(/\blight\.([a-z0-9_]+)/g, (_, id) => {
        const plain = id.replaceAll('_', ' ').trim() || id;
        return plain[0].toUpperCase() + plain.slice(1);
    });
}

export async function bootCooked() {
    let stored; try {stored = localStorage.getItem(QUALITY_STORAGE);} catch {}
    const unmenu = mountTierMenu('cooked', stored);
    // These controls belong to the live house. Keep the edit link available.
    document.documentElement.dataset.twinCooked = '';
    for (const selector of ['#twin-controls fieldset','#twin-preview-badge','#twin-glance-home','#twin-idle','[data-settings-for=twin]'])
        document.querySelectorAll(selector).forEach(node => {node.hidden = true;});
    let handle, panel, recovery;
    const search=new URLSearchParams(location.search);
    recovery=createBakedRecovery({enabled:true,choice:'cooked',standalone:!!window.matchMedia?.('(display-mode: standalone)').matches});
    if (recovery.panelStopped) panelTestNotice(document.body,stoppedMessage);
    if (!recovery.panelStopped && search.get('paneltest')==='1') {
        panel={id:[...crypto.getRandomValues(new Uint8Array(16))].map(v=>v.toString(16).padStart(2,'0')).join(''),
            text:panelTestNotice(document.body), save:async data=>{
                const halt=new AbortController(),timer=setTimeout(()=>halt.abort(),8000);
                try {const response=await api('api/house/panel-tests',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),signal:halt.signal});
                    if (!response.ok) throw Object.assign(new Error('Panel test save failed.'),{status:response.status});
                } finally {clearTimeout(timer);}
            }};
    }
    try {
        let host;
        handle = mountCooked(document.getElementById('twin-canvas'),{panel});
        window.__cooked = handle;
        window.addEventListener('pagehide',()=>{handle.dispose();host?.remove();unmenu();recovery.dispose();},{once:true});
        handle.renderer.domElement.addEventListener('webglcontextlost',()=>recovery.lost({baked:true,panel:!!handle.panelTest,save:()=>handle.panelTest?.saved}));
        await handle.ready;
        host = document.createElement('section'); host.id = 'twin-cooked-controls';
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
            const label = lampLabel(lamp.name), b = button(lampBox, label, () => {handle.setLamps([{id:lamp.id, on:!lamp.on}]); update();});
            const update = () => {b.textContent = `${label}: ${lamp.on ? 'On' : 'Off'}`; b.setAttribute('aria-pressed', String(lamp.on));};
            refresh.push(update); update();
        }
        document.body.append(host);
        api('api/house/cooked-status').then(r => r.ok ? r.json() : null).then(value => {
            if (value?.current === false && host.isConnected) {
                const note = document.createElement('p');
                note.textContent = 'The published house is newer than this cooked house.'; host.append(note);
            }
        }).catch(() => {});
    } catch (error) {
        if (panel && !handle) {
            const failed=createPanelTest({id:panel.id,tier:'cooked',stages:COOKED_STAGES,canvas:document.createElement('canvas'),text:panel.text,
                ready:()=>false,settled:()=>false,lightingState:()=>'failed',stats:()=>({}),enter:()=>({}),save:panel.save});
            await failed.failLoad();
        }
        handle?.dispose();
        const node = document.getElementById('twin-status');
        node.textContent = error.code ? error.message : messages.damaged; node.hidden = false;
    }
}
