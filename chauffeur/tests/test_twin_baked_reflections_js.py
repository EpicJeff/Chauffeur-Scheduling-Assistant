"""Exercise Baked reflection store, richKind, rich materials, seam-free octahedral blur, and scheduling in Node and WebGL2."""
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

from test_twin_baked_layout_js import PREFIX, ROOT, run

NODE_SCRIPT = r"""
import crypto from 'node:crypto';

// Inspect ownership without adding a production debug API.
registerHooks({load(url, ctx, next) {
    const loaded = next(url, ctx);
    if (url.endsWith('/baked/reflections.js')) return {...loaded, source: loaded.source.toString().replace(
        'const api = {', 'const api = { __reviewState: () => ({activeJob, targetGen, arrayTarget, freeLayers, pendingGrowth}),')};
    return loaded;
}});

const {bakedMaterial, richKind} = await baked('frame_material');
const {createReflections, tableCapacityFor} = await baked('reflections');
const {createBakedFrame} = await baked('frame');

const sha = s => crypto.createHash('sha256').update(s).digest('hex');

function makeDataTexture(width, height, fill) {
    const data = new Uint8Array(width * height * 4);
    for (let y = 0; y < height; y++) {
        for (let x = 0; x < width; x++) {
            const i = (y * width + x) * 4;
            const [r, g, b, a = 255] = fill(x, y, width, height);
            data[i] = r; data[i + 1] = g; data[i + 2] = b; data[i + 3] = a;
        }
    }
    const tex = new THREE.DataTexture(data, width, height, THREE.RGBAFormat);
    tex.needsUpdate = true;
    return tex;
}

// =========================================================================
// 1. richKind table of materials, including metal known only from maps
// =========================================================================
{
    const mat = (opts = {}, flags = {}) => {
        const m = new THREE.MeshStandardMaterial(opts);
        Object.assign(m.userData, flags);
        return m;
    };
    const ormMatte = makeDataTexture(16, 16, () => [255, Math.round(0.85 * 255), 0]);
    const ormMetal = makeDataTexture(16, 16, () => [255, Math.round(0.28 * 255), Math.round(0.92 * 255)]);
    const ormMixedTrim = makeDataTexture(16, 16, (x) => x < 4 ? [255, 40, 255] : [255, 220, 0]);
    const roughShiny = makeDataTexture(16, 16, () => [255, Math.round(0.32 * 255), 0]);
    const roughMatte = makeDataTexture(16, 16, () => [255, Math.round(0.82 * 255), 0]);
    const roughFloor58 = makeDataTexture(16, 16, () => [255, Math.round(0.58 * 255), 0]);

    const cases = [
        // Metals by scalar
        ['stainless scalar', mat({name: 'stainless', roughness: 0.3, metalness: 0.8}), null, 'rich'],
        ['chrome fixture', mat({name: 'chrome', roughness: 0.12, metalness: 0.95}), null, 'rich'],
        ['metal threshold 0.3', mat({name: 'trim_metal', roughness: 0.7, metalness: 0.3}), null, 'rich'],
        ['metal below threshold', mat({name: 'plastic', roughness: 0.7, metalness: 0.2}), null, null],

        // Glossy non-metals by scalar
        ['bath porcelain', mat({name: 'bath-fixture', roughness: 0.2, metalness: 0}), null, 'rich'],
        ['shower tile', mat({name: 'ceramic', roughness: 0.35, metalness: 0}), null, 'rich'],
        ['roughness threshold 0.5', mat({name: 'lacquer', roughness: 0.5, metalness: 0}), null, 'rich'],
        ['roughness 0.55 generic', mat({name: 'cabinet', roughness: 0.55, metalness: 0}), null, null],
        ['matte cabinet', mat({name: 'cabinet', roughness: 0.8, metalness: 0}), null, null],

        // Imported models with factor=1 metal/roughness, real values in maps
        ['gltf matte wood ORM', mat({name: 'table', roughness: 1, metalness: 1, roughnessMap: ormMatte, metalnessMap: ormMatte}), null, null],
        ['gltf stainless ORM', mat({name: 'fridge', roughness: 1, metalness: 1, roughnessMap: ormMetal, metalnessMap: ormMetal}), null, 'rich'],
        ['gltf mixed trim ORM', mat({name: 'range', roughness: 1, metalness: 1, roughnessMap: ormMixedTrim, metalnessMap: ormMixedTrim}), null, 'rich'],
        ['shiny roughnessMap only', mat({name: 'tile', roughness: 1, metalness: 0, roughnessMap: roughShiny}), null, 'rich'],
        ['matte roughnessMap only', mat({name: 'wood', roughness: 1, metalness: 0, roughnessMap: roughMatte}), null, null],

        // Floors and counters up to roughness 0.6
        ['wood floor 0.58', mat({name: 'floor', roughness: 0.58, metalness: 0}), null, 'rich'],
        ['wood floor 0.58 map', mat({name: 'floor', roughness: 1, metalness: 0, roughnessMap: roughFloor58}), null, 'rich'],
        ['wood floor 0.65', mat({name: 'floor', roughness: 0.65, metalness: 0}), null, null],
        ['stone counter 0.55', mat({name: 'counter', roughness: 0.55, metalness: 0}), null, 'rich'],
        ['granite counter 0.6', mat({name: 'granite', roughness: 0.6, metalness: 0}), null, 'rich'],
        ['rough counter 0.7', mat({name: 'counter', roughness: 0.7, metalness: 0}), null, null],
        ['stair tread 0.55', mat({name: 'stair_tread', roughness: 0.55, metalness: 0}), null, 'rich'],

        // Never list (even with low roughness or metalness!)
        ['lawn', mat({name: 'lawn', roughness: 0.2, metalness: 0}, {seasonLawn: true}), null, null],
        ['terrain heightfield', mat({name: 'ground', roughness: 0.2, metalness: 0}), {attributes: {}, userData: {bakeHeightfield: true}}, null],
        ['paving concrete', mat({name: 'paving', roughness: 0.3, metalness: 0}), null, null],
        ['ground reflection', mat({name: 'patio', roughness: 0.25, metalness: 0}, {reflection: {kind: 'ground'}}), null, null],
        ['interior wall glossy', mat({name: 'interior_wall', roughness: 0.35, metalness: 0}), null, null],
        ['exterior siding', mat({name: 'siding', roughness: 0.35, metalness: 0}), null, null],
        ['ceiling', mat({name: 'ceiling', roughness: 0.3, metalness: 0}), null, null],
        ['porch ceiling', mat({name: 'porch_ceiling', roughness: 0.3, metalness: 0}), null, null],
        ['fabric sofa', mat({name: 'fabric', roughness: 0.3, metalness: 0}), null, null],
        ['carpet floor', mat({name: 'carpet', roughness: 0.3, metalness: 0}), null, null],
        ['shingle roof 0.85', mat({name: 'roof', roughness: 0.85, metalness: 0}), null, null],
        ['matte roof 0.45', mat({name: 'roof', roughness: 0.45, metalness: 0.45}), null, null],
        ['metal roof 0.35', mat({name: 'roof', roughness: 0.35, metalness: 0.8}), null, 'rich'],
        ['plant card', mat({name: 'foliage', roughness: 0.2, metalness: 0}, {seasonFoliage: 'card'}), null, null],
        ['plant wind', mat({name: 'leaves', roughness: 0.2, metalness: 0}, {plantWind: 'leaves'}), null, null],
        ['plant geometry', mat({name: 'bush', roughness: 0.2, metalness: 0}), {attributes: {plantCardNormal: {}}, userData: {}}, null],

        // Optical surfaces
        ['glass name', mat({name: 'glass', transparent: true, opacity: 0.26, roughness: 0.1}), null, 'glass'],
        ['glass transmission', new THREE.MeshPhysicalMaterial({name: 'pane', transmission: 0.9, roughness: 0.1}), null, 'glass'],
        ['mirror name', mat({name: 'bath-mirror', roughness: 0.03, metalness: 1}), null, 'mirror'],
        ['mirror builtin', mat({name: 'plate', roughness: 0.03, metalness: 1}, {bakeMaterialId: 'mirror'}), null, 'mirror'],
        ['water name', mat({name: 'water', transparent: true, opacity: 0.65, roughness: 0.12}), null, 'water'],
        ['water flag', mat({name: 'pool', transparent: true, opacity: 0.65}, {waterSurface: {waterTime: {value: 0}}}), null, 'water'],
    ];

    for (const [label, material, geometry, expected] of cases) {
        assert.equal(richKind(material, geometry), expected, `richKind mismatch for ${label}`);
    }
}

// =========================================================================
// 2. Plain materials keep exact stored program key and shader text hashes
// =========================================================================
{
    const sum = {texture: new THREE.DataArrayTexture()};
    const manifest = {page: 1024, pages: 2};
    const baseline = {
        surface_plain: {
            key: 'baked-frame-2:surface:false:false:',
            textureUnits: 1,
            vertexHash: 'c6052928647ddbd08081b3ccf9b428db4bff43313655510f17f1d4afce08db32',
            fragmentHash: '89821a00412ae66131ef3c3d83d6832da09dac84016e40f1f36f996d15238cd1',
        },
        surface_glow: {
            key: 'baked-frame-2:surface:false:true:',
            textureUnits: 1,
            vertexHash: '2788002849e2196c1177c05982904ce0c4a1de681364763269c6c3f71c3f93cf',
            fragmentHash: '796cfdb01cd0d055d1b2f63501c14655d63fcb284cacc0e14648cb66541b6473',
        },
        model_plain: {
            key: 'baked-frame-2:model:false:false:',
            textureUnits: 1,
            vertexHash: 'c87625a2905b93a9205cebdfdcd331bab915203a52c935ecdeefa4ca043959d1',
            fragmentHash: '79ed892efbc0c6023289775fa0d8d2911824060bad8dc4c116fa14f006c263af',
        },
        model_glow: {
            key: 'baked-frame-2:model:false:true:',
            textureUnits: 1,
            vertexHash: '08c047e0d93c900e89f6f8fd1b5824e36b1a884e07845540d6bf974ef882b930',
            fragmentHash: '59fff4741aa0050bc1b078c0750f055907c36f785de10129dad5aeeaa66abe28',
        },
    };
    for (const [name, expected] of Object.entries(baseline)) {
        const kind = name.startsWith('surface') ? 'surface' : 'model';
        const vertexGlow = name.endsWith('glow');
        const src = new THREE.MeshStandardMaterial({name: 'wall', color: 0xffffff, roughness: 0.85, metalness: 0});
        const mat = bakedMaterial(src, {sum, detail: null, manifest, kind, vertexGlow});
        const shader = {...THREE.ShaderLib.basic, uniforms: {}};
        mat.onBeforeCompile(shader);
        assert.equal(mat.customProgramCacheKey(), expected.key, `${name} key`);
        assert.equal(mat.userData.textureUnits, expected.textureUnits, `${name} textureUnits`);
        assert.equal(sha(shader.vertexShader), expected.vertexHash, `${name} vertexShader`);
        assert.equal(sha(shader.fragmentShader), expected.fragmentHash, `${name} fragmentShader`);
        mat.dispose();
    }

    // Rich material texture unit limit (<= 5 even with map + normalMap + separate roughnessMap & metalnessMap)
    const texA = makeDataTexture(8, 8, () => [200, 128, 128]);
    const texB = makeDataTexture(8, 8, () => [128, 128, 255]);
    const texR = makeDataTexture(8, 8, () => [0, 80, 0]);
    const texM = makeDataTexture(8, 8, () => [0, 0, 230]);
    const capStub = tableCapacityFor(1);
    const reflStub = {
        texture: new THREE.DataArrayTexture(),
        tableCapacity: capStub,
        uniforms: {
            bakedRefl: {value: new THREE.DataArrayTexture()},
            bakedReflMaxLod: {value: 5},
            bakedReflSize: {value: 128},
            bakedPlaceCount: {value: 1},
            bakedPlaceCentre: {value: Array.from({length: capStub}, () => new THREE.Vector4(0, 0, 0, -1))},
            bakedPlaceMin: {value: Array.from({length: capStub}, () => new THREE.Vector4())},
            bakedPlaceMax: {value: Array.from({length: capStub}, () => new THREE.Vector4())},
            bakedPlaceAvg: {value: Array.from({length: capStub}, () => new THREE.Vector4())},
            bakedCaptureMode: {value: 0},
        },
    };
    const fullRichSrc = new THREE.MeshStandardMaterial({
        name: 'stainless', map: texA, normalMap: texB, roughnessMap: texR, metalnessMap: texM,
        roughness: 1, metalness: 1,
    });
    const richMat = bakedMaterial(fullRichSrc, {sum, detail: null, manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: reflStub});
    assert.ok(richMat.userData.textureUnits <= 5, `rich textureUnits=${richMat.userData.textureUnits} > 5`);
    const richShader = {...THREE.ShaderLib.basic, uniforms: {}};
    richMat.onBeforeCompile(richShader);
    assert.ok(richShader.uniforms.bakedRefl, 'rich shader binds bakedRefl');
    assert.ok(richShader.uniforms.bakedSum, 'rich shader binds bakedSum');
    for (const kind of ['surface', 'model']) for (const rich of ['rich', 'mirror']) {
        const src = new THREE.MeshStandardMaterial({color:0xffffff,roughness:.2,metalness:1});
        const mat = bakedMaterial(src,{sum,manifest,kind,vertexGlow:false,rich,reflections:reflStub});
        const shader = {...THREE.ShaderLib.basic,uniforms:{}};
        mat.onBeforeCompile(shader);
        assert(shader.fragmentShader.includes('flatPlace ? max(bakedLight, vec3(0.0)) : richSampleOct('),
            `${kind} ${rich}: a missing picture uses the actual day/night surface light, including pure metal`);
        assert(shader.fragmentShader.includes('bakedPlaceAvg[idx].w >= 0.0'),
            'deliberately flat indoor places cannot borrow an old/outdoor picture');
        assert.equal(mat.userData.textureUnits,2,'flat light reuses existing samplers');
        assert.equal(mat.customProgramCacheKey().includes('flat'),false,'no flat shader variant');
        mat.dispose();src.dispose();
    }
    for (const rich of ['glass', 'water']) {
        const src = new THREE.MeshStandardMaterial({color:0xffffff,transparent:true,opacity:.3});
        const mat = bakedMaterial(src,{sum,manifest,kind:'surface',vertexGlow:false,rich,reflections:reflStub});
        const shader = {...THREE.ShaderLib.basic,uniforms:{}};mat.onBeforeCompile(shader);
        assert(shader.fragmentShader.includes('if (layer < -0.5) return bakedPlaceAvg[idx].w < 0.0 ? richFlatAmbient(dir, idx) : vec3(0.0);'));
        assert(shader.fragmentShader.includes('return vec3(max(fill, 0.02));'),'optical fallback is nonblack at night too');
        assert(shader.uniforms.bakedSkyFillLum,'optical fallback uses the existing live hemisphere uniform');
        assert(!shader.uniforms.bakedSum,'optical fallback adds no light-chart sampler');
        assert.equal(mat.userData.textureUnits,1);mat.dispose();src.dispose();
    }
    richMat.dispose();
}

// =========================================================================
// 5 & 7 (CPU). Scheduling, priority, debounce, old-until-swap, dispose,
//              context loss recovery, and renderer state/stats preservation
// =========================================================================
{
    class MockRenderer {
        domElement = new EventTarget();
        autoClear = true;
        localClippingEnabled = true;
        clippingPlanes = [new THREE.Plane(new THREE.Vector3(0, -1, 0), 5)];
        toneMapping = THREE.ACESFilmicToneMapping;
        xr = {enabled: true};
        shadowMap = {enabled: true, autoUpdate: true, needsUpdate: true};
        info = {autoReset: true, render: {frame: 42, calls: 17, triangles: 1234, points: 0, lines: 0}};
        target = {viewport: new THREE.Vector4(0, 0, 800, 600), scissor: new THREE.Vector4(0, 0, 800, 600), scissorTest: false};
        cubeFace = 2;
        mipLevel = 1;
        viewport = new THREE.Vector4(10, 20, 640, 480);
        scissor = new THREE.Vector4(5, 6, 300, 200);
        currentViewport = new THREE.Vector4(10, 20, 640, 480);
        currentScissor = new THREE.Vector4(5, 6, 300, 200);
        scissorTest = true;
        currentScissorTest = true;
        clearColor = new THREE.Color(0.2, 0.3, 0.4);
        clearAlpha = 0.75;
        renderLog = [];
        lost = false;
        state = {
            viewport: v => this.currentViewport.copy(v),
            scissor: v => this.currentScissor.copy(v),
            setScissorTest: v => { this.currentScissorTest = v; },
            buffers: {color: {setMask() {}}},
        };
        gl = {
            FRAMEBUFFER: 1, FRAMEBUFFER_COMPLETE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
            MAX_ARRAY_TEXTURE_LAYERS: 5, MAX_TEXTURE_SIZE: 6,
            getExtension: () => ({}),
            isContextLost: () => this.lost,
            getParameter: k => k === 5 ? 256 : k === 6 ? 4096 : this.currentScissor.toArray(),
            isEnabled: () => this.currentScissorTest,
            checkFramebufferStatus: () => 2,
        };
        getContext() { return this.gl; }
        getRenderTarget() { return this.target; }
        getActiveCubeFace() { return this.cubeFace; }
        getActiveMipmapLevel() { return this.mipLevel; }
        setRenderTarget(t, face = 0, mip = 0) {
            this.target = t; this.cubeFace = face; this.mipLevel = mip;
        }
        getViewport(out) { return out.copy(this.viewport); }
        getCurrentViewport(out) { return out.copy(this.currentViewport); }
        getScissor(out) { return out.copy(this.scissor); }
        getScissorTest() { return this.scissorTest; }
        setViewport(v) { this.viewport.copy(v); this.currentViewport.copy(v); }
        setScissor(v) { this.scissor.copy(v); this.currentScissor.copy(v); }
        setScissorTest(v) { this.scissorTest = v; this.currentScissorTest = v; }
        getClearColor(out) { return out.copy(this.clearColor); }
        getClearAlpha() { return this.clearAlpha; }
        setClearColor(c, a = 1) { this.clearColor.set(c); this.clearAlpha = a; }
        clear() {}
        render(scene, cam) {
            this.info.render.calls += 3;
            this.info.render.triangles += 99;
            this.renderLog.push({
                target: this.target,
                face: this.cubeFace,
                mip: this.mipLevel,
                camPos: cam?.getWorldPosition ? cam.getWorldPosition(new THREE.Vector3()) : null,
                toneMapping: this.toneMapping,
                sceneName: scene?.name || '',
            });
            this.onRender?.(scene, cam);
        }
        readRenderTargetPixels(_rt, _x, _y, _w, _h, out) {
            out.set([0.4, 0.4, 0.4, 1.0]);
        }
    }

    const plan = {
        buildings: [{
            id: 'b1',
            position: [0, 0],
            rotation: 0,
            levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [
                {id: 'kitchen', level: 'L1', polygon: [[0, 0], [16, 0], [16, 12], [0, 12]]},
                {id: 'bath', level: 'L1', polygon: [[20, 0], [30, 0], [30, 10], [20, 10]]},
            ],
        }],
        site: {lot: [[-20, -20], [50, -20], [50, 40], [-20, 40]]},
    };
    const scene = new THREE.Scene();
    scene.name = 'baked-refl-capture';
    scene.background = new THREE.Color(0.1, 0.2, 0.3);
    const cam = new THREE.PerspectiveCamera(60, 1.5, 0.1, 100);
    // Put camera inside the bathroom looking at bathroom
    cam.position.set(25 * 0.3048, 1.5, -5 * 0.3048);
    cam.lookAt(25 * 0.3048, 1.5, -8 * 0.3048);
    cam.updateMatrixWorld(true);
    cam.updateProjectionMatrix();

    const renderer = new MockRenderer();
    // Bounded rounds use real places, the fake renderer and a fake light clock.
    {
        const limitedPlan = {buildings:[{id:'bounded',levels:[{id:'L',elevation:0,ceiling:9}],
            rooms:Array.from({length:9},(_,i)=>({id:'r'+i,level:'L',
                polygon:[[i*30,0],[i*30+20,0],[i*30+20,10],[i*30,10]]}))}],
            site:{lot:[[-20,-20],[300,-20],[300,40],[-20,40]]}};
        function fixture(placeLimit=3, testPlan=limitedPlan) {
            let time=1000;
            const mock=new MockRenderer(), light={settled:true};
            const eye=new THREE.OrthographicCamera(-200,200,200,-200,-500,500);
            const move=i=>{eye.position.set((i*30+10)*.3048,1.5,-5*.3048);
                eye.lookAt(eye.position.x+1,1.5,eye.position.z);eye.updateMatrixWorld(true);};
            move(0);
            const limitedScene=new THREE.Scene();limitedScene.name='baked-refl-capture';
            const r=createReflections({renderer:mock,scene:limitedScene,plan:testPlan,
                sum:light,camera:eye,clock:()=>time,...(placeLimit===null?{}:{placeLimit})});
            r.apply();
            const priority=()=>[...r.places].filter(p=>p.needed).sort((a,b)=>{
                const inside=p=>p.kind==='room'&&p.box.containsPoint(eye.position)?0:1;
                return inside(a)-inside(b)||a.centre.distanceToSquared(eye.position)-b.centre.distanceToSquared(eye.position);
            });
            const drain=()=>{let n=0;while(r.step({still:true})&&++n<2000){}assert(n<2000,'round terminates');};
            const request=()=>{r.request();time+=500;};
            const order=()=>mock.renderLog.filter(e=>e.sceneName==='baked-refl-capture'&&e.face===0)
                .map(e=>r.places.find(p=>p.centre.distanceTo(e.camPos)<1e-6).id);
            return {r,mock,light,eye,move,priority,drain,request,order,tick:ms=>time+=ms};
        }
        const reviewFailures=[];
        function review(name, check) {
            try { check(); console.log('PASS A2 follow-up: '+name); }
            catch(error) { reviewFailures.push(name); console.error('FAIL A2 follow-up: '+name, error); }
        }
        function checkLayers(f) {
            const {activeJob:job,targetGen,arrayTarget,freeLayers}=f.r.__reviewState();
            if (!arrayTarget) return;
            const used=f.r.places.filter(p=>p.ready).map(p=>p.layer);
            if(job) {
                assert.equal(job.targetGen,targetGen,'active capture belongs to the current array');
                if(job.dstLayer>=0)used.push(job.dstLayer);
            }
            assert.equal(new Set(used).size,used.length,'no shared picture or job layers');
            assert.equal(new Set(freeLayers).size,freeLayers.length,'no duplicate free layers');
            assert(used.every(layer=>layer>=0&&layer<arrayTarget.depth&&!freeLayers.includes(layer)));
            assert.equal(used.length+freeLayers.length,arrayTarget.depth,'no lost layers');
        }
        function settle100(f, usedSteps=0) {
            for(let i=usedSteps;i<100&&!f.r.settled;i++) {
                f.r.step({still:true});checkLayers(f);assert(f.r.stats().capturedThisRound<=3);
            }
            assert(f.r.settled,'round settles within 100 steps');
            assert.equal(f.r.stats().pending,0);assert.equal(f.r.step({still:true}),false);
        }
        function until(f, predicate) {
            for(let i=0;i<100&&!predicate(f.r.__reviewState().activeJob);i++)f.r.step({still:true});
            assert(predicate(f.r.__reviewState().activeJob),'reach the requested capture stage');
        }
        for(const action of ['grow','shrink-direct','shrink-copy'])for(const ownsLayer of [false,true])
            review(`${action}, ${ownsLayer?'reserved layer':'staged cube'}`,()=>{
                const f=fixture();let version=1,hold=false,deleted=0;
                f.mock.readRenderTargetPixels=(_rt,_x,_y,_w,_h,out)=>out.set([version,version,version,1]);
                try {
                    f.request();settle100(f);
                    if(ownsLayer)Object.assign(f.mock.gl,{
                        PIXEL_PACK_BUFFER:20,STREAM_READ:21,RGBA:22,FLOAT:23,SYNC_GPU_COMMANDS_COMPLETE:24,
                        createBuffer:()=>({}),bindBuffer(){},bufferData(){},readPixels(){},deleteBuffer(){},
                        fenceSync:()=>({}),deleteSync(){deleted++;},flush(){},
                        clientWaitSync:()=>hold?0x911B:0x911A,
                        getBufferSubData(_t,_o,out){out.set([version,version,version,1]);},
                    });
                    if(action==='grow') { version=2;f.request(); }
                    else { f.move(8);f.r.viewChanged(); }
                    const completed=action==='shrink-direct'?3:4;
                    until(f,()=>f.r.stats().captures===completed);
                    hold=ownsLayer;
                    until(f,j=>j&&j.stage===(ownsLayer?'readback':'fold'));
                    const job=f.r.__reviewState().activeJob, depth=f.r.stats().allocatedLayers;
                    assert.equal(job.dstLayer>=0,ownsLayer);
                    if(action==='grow') { f.move(2);f.r.viewChanged(); }
                    else { version=2;f.request(); }
                    // Resize happens in step; post-cube work must survive or be requeued.
                    let resizeSteps=0;
                    while(resizeSteps<10&&f.r.stats().allocatedLayers===depth) { f.r.step({still:true});resizeSteps++; }
                    assert(action==='grow'?f.r.stats().allocatedLayers>depth:f.r.stats().allocatedLayers<depth);
                    if(ownsLayer) {
                        assert.notEqual(f.r.__reviewState().activeJob,job,'old array layer cancels the job');
                        assert(deleted>0,'cancelled readback fence released');
                        assert.equal(job.avgSync,null);assert.equal(job.dstLayer,-1);
                    } else assert.equal(f.r.__reviewState().activeJob,job,'staging targets survive the array swap');
                    hold=false;settle100(f,resizeSteps);
                    // A view change retains the first room already finished in this light.
                    const fresh=f.r.places.filter(p=>p.fresh);assert.equal(fresh.length,action==='grow'?4:3);
                    assert(f.priority().slice(0,3).every(p=>p.fresh),'all three selected places finish');
                    for(const p of fresh)assert.deepEqual(p.avg.toArray(),[2,2,2]);
                    version=3;f.request();settle100(f);
                    for(const p of f.r.places.filter(p=>p.fresh))assert.deepEqual(p.avg.toArray(),[3,3,3]);
                } finally { f.r.dispose(); }
            });
        review('one view change keeps a capture exactly once',()=>{
            const f=fixture();
            try {
                f.move(1);f.request();until(f,j=>j?.stage==='fold');
                // r2's view still includes the running r1 capture but adds r3.
                f.move(2);f.r.viewChanged();settle100(f);
                assert.equal(f.r.stats().captures,3,'one capture for each selected place');
                assert.equal(new Set(f.order()).size,3);
            } finally { f.r.dispose(); }
        });
        for(const mode of ['failed-average','dark-captures','dim-captures'])review('flat indoor floor: '+mode,()=>{
            const f=fixture();
            try {
                f.mock.readRenderTargetPixels=(_rt,_x,_y,_w,_h,out)=>out.set(mode==='dark-captures'?[0,0,0,1]:[0,.005,.015,1]);
                f.request();settle100(f);
                if(mode==='failed-average') {
                    f.mock.readRenderTargetPixels=(_rt,_x,_y,_w,_h,out)=>out.fill(NaN);
                    f.request();f.drain();assert.equal(f.r.stats().exhaustedPlaces,3);
                }
                for(const p of f.r.places) {
                    const avg=f.r.uniforms.bakedPlaceAvg.value[p.slot].toArray();
                    if(p.index===0||p.ready)assert.deepEqual(avg.slice(0,3),p.avg.toArray(),'yard and captured colours unchanged');
                    else assert.deepEqual(avg,[.02,.02,.02,-1],'each flat indoor channel has the floor');
                }
            } finally { f.r.dispose(); }
        });
        for(const [name,frameMs,lateMs] of [['three second frames',3000,9000],['fast frames, signal one second late',4,1000],['no signal at all',16,Infinity]])
            review('late graphics signal: '+name,()=>{
                const f=fixture();let now=0;const born=new WeakMap();
                Object.assign(f.mock.gl,{
                    PIXEL_PACK_BUFFER:20,STREAM_READ:21,RGBA:22,FLOAT:23,SYNC_GPU_COMMANDS_COMPLETE:24,
                    createBuffer:()=>({}),bindBuffer(){},bufferData(){},readPixels(){},deleteBuffer(){},deleteSync(){},flush(){},
                    fenceSync:()=>{const sync={};born.set(sync,now);return sync;},
                    clientWaitSync:sync=>now-born.get(sync)<lateMs?0x911B:0x911A,
                    getBufferSubData(_t,_o,out){out.set([1,1,1,1]);},
                });
                try {
                    f.request();let steps=0;
                    while(!f.r.settled&&steps++<5000){f.r.step({still:true});f.tick(frameMs);now+=frameMs;}
                    assert(f.r.settled,'round ends');
                    const {captures,readbackFailures}=f.r.stats();
                    if(lateMs===Infinity){assert.equal(captures,0);assert.equal(readbackFailures,9,'three tries for each of three places');}
                    else {assert.equal(readbackFailures,0,'a late signal is waited for');assert.equal(captures,3);}
                } finally { f.r.dispose(); }
            });
        assert.deepEqual(reviewFailures,[],'all A2 follow-up reflection regressions');
        // One selected place too: its kept capture must not lose the deadline when the queue is empty.
        for(const interval of [600,1000])for(const limit of [3,1])for(const settled of [true,false]) {
            const burst=fixture(limit);let lightVersion=1;burst.light.settled=settled;
            burst.mock.readRenderTargetPixels=(_rt,_x,_y,_w,_h,out)=>out.set([lightVersion,lightVersion,lightVersion,1]);
            burst.r.request();let last=0,previous=0;
            for(let ms=100;ms<=60000;ms+=100) {
                burst.tick(100);if(ms%interval===0){lightVersion++;burst.r.request();}
                burst.r.step({still:true});
                const n=burst.r.stats().captures;if(n>previous){last=ms;previous=n;}
                assert(ms-last<=10000,`light every ${interval}, limit ${limit}, settled ${settled}: a capture in every ten seconds`);
                assert(burst.r.stats().capturedThisRound<=limit);
            }
            assert(previous>0);burst.light.settled=true;burst.tick(500);burst.drain();
            assert(burst.r.settled);assert.equal(burst.r.places.filter(p=>p.fresh).length,limit);
            for(const p of burst.r.places.filter(p=>p.fresh))assert.deepEqual(p.avg.toArray(),[lightVersion,lightVersion,lightVersion]);
            burst.r.dispose();
        }
        // The sum becomes unsettled only after the faces of the one place in view; a view change started the capture.
        for(const interval of [600,1000]) {
            const single=fixture(1);let lightVersion=1;
            single.mock.readRenderTargetPixels=(_rt,_x,_y,_w,_h,out)=>out.set([lightVersion,lightVersion,lightVersion,1]);
            single.request();single.drain();single.move(8);single.r.viewChanged();
            until(single,j=>j?.stage==='fold');single.light.settled=false;
            let last=0,previous=single.r.stats().captures;
            for(let ms=100;ms<=60000;ms+=100) {
                single.tick(100);if(ms%interval===0){lightVersion++;single.r.request();}
                single.r.step({still:true});
                const n=single.r.stats().captures;if(n>previous){last=ms;previous=n;}
                assert(ms-last<=10000,`unsettled after the faces, light every ${interval}: a capture in every ten seconds`);
            }
            single.light.settled=true;single.tick(500);single.drain();assert(single.r.settled);
            const last1=single.r.places.filter(p=>p.fresh);assert.equal(last1.length,1);
            assert.deepEqual(last1[0].avg.toArray(),[lightVersion,lightVersion,lightVersion],'the place ends with the last light');
            single.r.dispose();
        }
        const flat=fixture();flat.request();
        const indoor=flat.r.places.find(p=>p.index>0);
        assert.deepEqual(flat.r.uniforms.bakedPlaceAvg.value[indoor.slot].toArray(),[.02,.02,.02,-1]);
        flat.drain();
        const fresh=flat.r.places.filter(p=>p.index>0&&p.fresh);
        const mean=new THREE.Vector3();for(const p of fresh)mean.add(p.avg);mean.divideScalar(fresh.length);
        for(const p of flat.r.places.filter(p=>p.index>0&&!p.ready))
            assert.deepEqual(flat.r.uniforms.bakedPlaceAvg.value[p.slot].toArray(),[...mean.toArray(),-1]);
        flat.r.dispose();
        const f=fixture(), expected=f.priority().slice(0,3).map(p=>p.id);
        f.request();f.drain();
        assert.deepEqual(f.order(),expected,'camera room then nearest visible places');
        assert.equal(f.r.stats().captures,3);
        assert.equal(f.r.stats().placeLimit,3);
        assert.equal(f.r.stats().capturedThisRound,3);
        assert.equal(f.r.stats().flatPlaces,7);
        assert.equal(f.r.stats().allocatedLayers,4,'three residents plus atomic swap');
        assert(f.r.settled);assert.equal(f.r.step({still:true}),false);
        const old=f.r.places.filter(p=>p.ready).map(p=>[p,p.layer]);
        f.request();
        for(const [p,layer] of old)assert(p.ready&&p.layer===layer,'selected old image held until swap');
        f.drain();assert.equal(f.r.stats().captures,6);assert.equal(f.r.stats().flatPlaces,7);
        f.move(8);f.r.viewChanged();const away=f.priority().slice(0,3).map(p=>p.id);
        f.drain();assert.deepEqual(f.order().slice(6),away);
        assert.equal(f.r.stats().captures,9);assert.equal(f.r.stats().allocatedLayers,7,'grow only for actual retained pictures');
        f.move(0);f.r.viewChanged();f.drain();assert.equal(f.r.stats().captures,9,'return to fresh view is free');
        f.request();
        for(const p of f.r.places.filter(p=>!expected.includes(p.id))) {
            assert(!p.ready);assert.equal(p.layer,-1);
            assert.equal(f.r.uniforms.bakedPlaceCentre.value[p.slot].w,-1);
            assert.equal(f.r.uniforms.bakedPlaceAvg.value[p.slot].w,-1,'flat room cannot borrow the yard picture');
        }
        f.drain();assert.equal(f.r.stats().captures,12);assert.equal(f.r.stats().allocatedLayers,4,'shrink after old light is released');
        f.r.dispose();
        const bad=fixture();bad.mock.readRenderTargetPixels=(_rt,_x,_y,_w,_h,out)=>out.fill(NaN);
        bad.request();bad.drain();assert(bad.r.settled);assert.equal(bad.r.stats().exhaustedPlaces,3);
        assert.equal(new Set(bad.order()).size,3);assert.equal(bad.r.stats().capturedThisRound,0);bad.r.dispose();
        for(const count of [2,7,9,12]) {
            const mid=fixture();mid.request();for(let i=0;i<count;i++)mid.r.step({still:true});
            mid.request();mid.drain();
            assert.equal(mid.r.stats().captures,count>=7?4:3,'completed cube publishes then is repaired under the last light');
            assert.equal(mid.r.places.filter(p=>p.fresh).length,3);
            assert(mid.r.settled);mid.r.dispose();
        }
        const failedOld=fixture();failedOld.request();failedOld.drain();
        failedOld.mock.readRenderTargetPixels=(_rt,_x,_y,_w,_h,out)=>out.fill(NaN);
        failedOld.request();failedOld.drain();assert(failedOld.r.settled);assert.equal(failedOld.r.stats().flatPlaces,10,
            'permanent failures also release selected pictures from the previous light');failedOld.r.dispose();
        const overlap=fixture();overlap.request();overlap.drain();overlap.move(2);overlap.r.viewChanged();overlap.drain();
        assert.equal(overlap.r.stats().captures,4,'two fresh nearest places count toward the next view limit');
        assert.equal(overlap.r.stats().capturedThisRound,1);assert(overlap.r.settled);
        overlap.r.dispose();
        const compact=fixture();compact.request();compact.drain();compact.move(8);compact.r.viewChanged();compact.drain();
        const blits=[], gl=compact.mock.gl;
        Object.assign(gl,{READ_FRAMEBUFFER:7,DRAW_FRAMEBUFFER:8,COLOR_ATTACHMENT0:9,COLOR_BUFFER_BIT:10,NEAREST:11,
            createFramebuffer:()=>({}),deleteFramebuffer(){},bindFramebuffer(){},
            framebufferTextureLayer(target,_a,_t,mip,layer){blits.push({target,mip,layer});},blitFramebuffer(){}});
        const high=compact.r.places.filter(p=>p.fresh&&p.roomId&&['r6','r7','r8'].includes(p.roomId));
        assert(high.some(p=>p.layer>=4));const layers=high.map(p=>p.layer);
        compact.request();assert.deepEqual(high.map(p=>p.layer),layers,'old selected images survive until compact copy is complete');
        compact.r.step({still:true});assert.equal(compact.r.stats().allocatedLayers,4);
        assert(blits.filter(b=>b.target===gl.READ_FRAMEBUFFER).some(b=>b.layer>=4),'read high old layers');
        assert(blits.filter(b=>b.target===gl.DRAW_FRAMEBUFFER).every(b=>b.layer<3),'pack retained images below the spare');
        assert(high.every(p=>p.layer<3&&compact.r.uniforms.bakedPlaceCentre.value[p.slot].w===p.layer));
        compact.drain();assert.equal(compact.r.stats().captures,9);compact.r.dispose();
        const repair=fixture();repair.light.settled=false;repair.request();repair.tick(5000);
        for(let i=0;i<500&&repair.r.stats().captures<3;i++)repair.r.step({still:true});
        assert.equal(repair.r.stats().captures,3);assert(!repair.r.settled);
        repair.light.settled=true;repair.drain();assert.equal(repair.r.stats().captures,6);
        assert.equal(new Set(repair.order()).size,3);assert.equal(repair.r.stats().capturedThisRound,3);assert(repair.r.settled);repair.r.dispose();
        const full=fixture(Infinity), normal=fixture(null), all=full.priority().map(p=>p.id);
        full.request();full.drain();normal.request();normal.drain();
        assert.deepEqual(full.order(),all);assert.deepEqual(full.order(),normal.order(),'Infinity and omitted limit are identical');
        assert.equal(full.r.stats().captures,10);assert(full.r.settled);full.r.dispose();normal.r.dispose();
        const large=structuredClone(limitedPlan), sample=large.buildings[0].rooms[0];
        large.buildings[0].rooms=Array.from({length:53},(_,i)=>({...structuredClone(sample),id:'room'+i,
            polygon:[[i*30,0],[i*30+20,0],[i*30+20,10],[i*30,10]]}));
        const before=fixture(Infinity,large), after=fixture(3,large);before.request();before.drain();after.request();after.drain();
        assert.equal(before.r.stats().captures,54);assert.equal(after.r.stats().captures,3);
        assert.equal(before.r.stats().steps,702);assert.equal(after.r.stats().steps,39);
        assert.equal(after.r.stats().allocatedLayers,4);assert.equal(after.r.stats().flatPlaces,51);
        console.log('54-place light change',JSON.stringify({before:before.r.stats().steps,after:after.r.stats().steps,
            beforeLayers:before.r.stats().allocatedLayers,afterLayers:after.r.stats().allocatedLayers}));
        before.r.dispose();after.r.dispose();
    }

    let now = 1000;
    const sum = {settled: false};
    const refl = createReflections({
        renderer, scene, plan, sum, camera: cam, size: 128, clock: () => now,
    });
    refl.apply();

    assert.equal(refl.places.length, 3, 'yard + kitchen + bath');
    // Boundary lookup: floor corner on room edge stays in room (never yard 0),
    // while exterior wall face (+z outward) and roof eave above ceiling resolve to yard 0.
    assert.equal(refl.placeForPoint(new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 1, 0)), 1,
        'kitchen floor corner on polygon boundary stays in kitchen');
    assert.equal(refl.placeForPoint(new THREE.Vector3(16 * 0.3048, 0, -12 * 0.3048), new THREE.Vector3(0, 1, 0)), 1,
        'kitchen far floor corner on polygon boundary stays in kitchen');
    assert.equal(refl.placeForPoint(new THREE.Vector3(2 * 0.3048, 1.5, 0), new THREE.Vector3(0, 0, 1)), 0,
        'exterior south window face resolves to yard 0');
    assert.equal(refl.placeForPoint(new THREE.Vector3(4 * 0.3048, 9.1 * 0.3048, -4 * 0.3048), new THREE.Vector3(0, 0.9, 0.4)), 0,
        'metal roof eave just above ceiling resolves to yard 0');
    assert.equal(refl.settled, false);
    assert.ok(refl.stats().graphicsBytes.total > 0);
    // 40-place memory check: scale array bytes to 40 places
    const perPlaceArrayBytes = refl.stats().graphicsBytes.array / refl.places.length;
    const est40 = perPlaceArrayBytes * 40 + refl.stats().graphicsBytes.cube + refl.stats().graphicsBytes.staging;
    assert.ok(est40 <= 8 * 1024 * 1024, `40-place VRAM ${est40} exceeds 8 MB`);

    // Nothing while sum is unsettled
    assert.equal(refl.step({still: true}), false);
    assert.equal(renderer.renderLog.length, 0);

    // Nothing while camera is moving
    sum.settled = true;
    assert.equal(refl.step({still: false}), false);
    assert.equal(renderer.renderLog.length, 0);

    // Snapshot renderer state before step
    const beforeState = {
        target: renderer.target, face: renderer.cubeFace, mip: renderer.mipLevel,
        autoClear: renderer.autoClear, localClipping: renderer.localClippingEnabled,
        toneMapping: renderer.toneMapping, xr: renderer.xr.enabled,
        shadowEnabled: renderer.shadowMap.enabled, shadowAuto: renderer.shadowMap.autoUpdate,
        calls: renderer.info.render.calls, triangles: renderer.info.render.triangles,
        autoReset: renderer.info.autoReset,
        viewport: renderer.viewport.toArray(), scissor: renderer.scissor.toArray(),
        scissorTest: renderer.scissorTest,
        clearColor: renderer.clearColor.toArray(), clearAlpha: renderer.clearAlpha,
        background: scene.background,
    };

    // First step does at most 1 unit of work (1 cube face) for the bathroom (place in view!)
    const bathPlace = refl.places.find(p => p.roomId === 'bath');
    assert.ok(bathPlace);
    assert.equal(refl.step({still: true}), true);
    assert.equal(renderer.renderLog.length, 1, 'at most one face or pass per step');
    assert.ok(renderer.renderLog[0].camPos.distanceTo(bathPlace.centre) < 1e-4, 'captures place in view first');
    assert.equal(renderer.renderLog[0].toneMapping, THREE.NoToneMapping, 'captures linear HDR');

    // Verify renderer state & stats completely restored
    assert.equal(renderer.target, beforeState.target);
    assert.equal(renderer.cubeFace, beforeState.face);
    assert.equal(renderer.mipLevel, beforeState.mip);
    assert.equal(renderer.autoClear, beforeState.autoClear);
    assert.equal(renderer.localClippingEnabled, beforeState.localClipping);
    assert.equal(renderer.toneMapping, beforeState.toneMapping);
    assert.equal(renderer.xr.enabled, beforeState.xr);
    assert.equal(renderer.shadowMap.enabled, beforeState.shadowEnabled);
    assert.equal(renderer.shadowMap.autoUpdate, beforeState.shadowAuto);
    assert.equal(renderer.info.render.calls, beforeState.calls, 'frame draw count untouched');
    assert.equal(renderer.info.render.triangles, beforeState.triangles, 'frame triangle count untouched');
    assert.equal(renderer.info.autoReset, beforeState.autoReset);
    assert.deepEqual(renderer.viewport.toArray(), beforeState.viewport);
    assert.deepEqual(renderer.scissor.toArray(), beforeState.scissor);
    assert.equal(renderer.scissorTest, beforeState.scissorTest);
    assert.deepEqual(renderer.clearColor.toArray(), beforeState.clearColor);
    assert.equal(renderer.clearAlpha, beforeState.clearAlpha);
    assert.equal(scene.background, beforeState.background);

    // Step until visible places (bath + yard) finish; kitchen is out of view so it waits (still marked stale)!
    const kitchenPlace = refl.places.find(p => p.roomId === 'kitchen');
    assert.ok(kitchenPlace);
    let guard = 0;
    while (refl.step({still: true}) && guard++ < 200) {}
    assert.equal(bathPlace.fresh, true, 'in-view bath finished');
    assert.equal(bathPlace.ready, true);
    assert.equal(bathPlace.captures, 1);
    assert.equal(kitchenPlace.fresh, false, 'out-of-view kitchen stays stale');
    assert.equal(kitchenPlace.captures, 0, 'out-of-view kitchen not captured');
    assert.equal(refl.settled, false, 'unsettled while out-of-view kitchen is stale');

    // S2: an out-of-view stale place must not spend the next light's deadline.
    {
        let t = 1000;
        const light = {settled:true}, mock = new MockRenderer();
        const r = createReflections({renderer:mock,scene:new THREE.Scene(),plan,sum:light,camera:cam,size:128,clock:()=>t});
        r.apply(); r.request('light');t+=500;
        for(let i=0;i<200;i++)r.step({still:true});
        const kitchen = r.places.find(p=>p.roomId==='kitchen');
        assert(!kitchen.fresh);
        t+=6000; light.settled=false; r.request('light');
        cam.position.set(8*.3048,1.5,-6*.3048);cam.lookAt(2*.3048,1.5,-6*.3048);cam.updateMatrixWorld(true);
        const renders=mock.renderLog.length;
        for(let i=0;i<20;i++){t+=50;r.step({still:true});}
        assert.equal(mock.renderLog.length,renders,'new light gets its own wait for settled sum');
        light.settled=true;
        for(let i=0;i<200;i++)r.step({still:true});
        assert(kitchen.fresh);assert.equal(kitchen.captures,1);
        r.dispose();
    }

    // Turn camera to look at kitchen -> now kitchen captures and everything settles!
    cam.position.set(8 * 0.3048, 1.5, -6 * 0.3048);
    cam.lookAt(2 * 0.3048, 1.5, -6 * 0.3048);
    cam.updateMatrixWorld(true);
    guard = 0;
    while (refl.step({still: true}) && guard++ < 200) {}
    assert.equal(refl.settled, true, 'settled after viewing all places');
    assert.ok(refl.places.every(p => p.fresh && p.ready && p.captures === 1));

    // No work once settled
    const settledRenders = renderer.renderLog.length;
    assert.equal(refl.step({still: true}), false);
    assert.equal(renderer.renderLog.length, settledRenders);

    // Put camera high above looking down so all places are in view for burst + context loss checks
    cam.position.set(15 * 0.3048, 25, 10);
    cam.lookAt(15 * 0.3048, 0, -6 * 0.3048);
    cam.updateMatrixWorld(true);

    // Burst of light changes: 500 ms debounce, old picture stays ready until swap, ONE refresh
    for (let i = 0; i < 6; i++) {
        now += 50;
        refl.request('light');
        assert.equal(refl.step({still: true}), false, 'debounced during burst');
        // Old picture stays ready while waiting!
        assert.ok(refl.places.every(p => p.ready), 'old picture stays shown during debounce');
    }
    assert.equal(renderer.renderLog.length, settledRenders, 'zero renders during burst');
    now += 499;
    assert.equal(refl.step({still: true}), false, 'still waiting at 499 ms');
    now += 1;
    assert.equal(refl.step({still: true}), true, 'starts refresh at 500 ms');
    // Old picture is STILL ready while new capture is midway!
    assert.ok(refl.places.every(p => p.ready), 'old picture stays shown mid-capture');
    assert.equal(refl.places.every(p => p.captures === 1), true, 'not swapped yet after 1 face');
    guard = 0;
    while (!refl.settled && guard++ < 200) refl.step({still: true});
    assert.equal(refl.settled, true);
    assert.ok(refl.places.every(p => p.captures === 2), 'exactly one refresh for burst');

    // Nit: Context loss injected from actual render callbacks for face, fold, blur, avg, and copy (swap)
    for (const [stageName, targetScene] of [
        ['face', 'baked-refl-capture'],
        ['fold', 'baked-refl-fold'],
        ['blur', 'baked-refl-blur'],
        ['avg', 'baked-refl-avg'],
        ['swap', 'baked-refl-copy'],
    ]) {
        const prevLayers = refl.places.map(p => p.layer);
        const prevCaptures = refl.places.map(p => p.captures);
        let firedScene = null;
        renderer.onRender = sc => {
            if (!firedScene && sc?.name === targetScene) {
                firedScene = sc.name;
                assert.deepEqual(refl.places.map(p => p.layer), prevLayers, `layers intact at loss in ${stageName}`);
                renderer.lost = true;
                const lostEvent = new Event('webglcontextlost', {cancelable: true});
                renderer.domElement.dispatchEvent(lostEvent);
                assert.equal(lostEvent.defaultPrevented, true);
            }
        };
        refl.request('immediate');
        for (let s = 0; s < 40 && !firedScene; s++) refl.step({still: true});
        renderer.onRender = null;
        assert.equal(firedScene, targetScene, `expected context loss inside ${targetScene}, got ${firedScene}`);
        assert.equal(refl.settled, false);
        assert.deepEqual(refl.places.map(p => p.captures), prevCaptures, `loss inside ${stageName} published nothing`);
        assert.equal(refl.step({still: true}), false, `no work while context lost in ${stageName}`);
        renderer.lost = false;
        renderer.domElement.dispatchEvent(new Event('webglcontextrestored'));
        guard = 0;
        while (!refl.settled && guard++ < 200) refl.step({still: true});
        assert.equal(refl.settled, true, `recovered after context loss during ${stageName}`);
        assert.ok(refl.places.every((p, idx) => p.captures === prevCaptures[idx] + 1 && p.ready && p.layer >= 0),
            `first post-restore capture succeeded cleanly after ${stageName}`);
    }

    // Dispose stops all work
    refl.dispose();
    const afterDispose = renderer.renderLog.length;
    refl.request('light');
    now += 1000;
    assert.equal(refl.step({still: true}), false);
    assert.equal(renderer.renderLog.length, afterDispose);
}

// =========================================================================
// 6. Round-1 fixes: atomic spare-layer swap, packed ORM lifecycle & UVs,
//    80-room dynamic table, rich-only allocation, continuous light 5s cap,
//    UV-sampled atlas richKind, and VRAM allocated-depth stats
// =========================================================================
{
    // A4 (Must 7 & Should 2): packed ORM version update, disposal ownership, UV channels, incompatible pair
    const sumStub = {texture: new THREE.DataArrayTexture()};
    const manifestStub = {page: 1024, pages: 1};
    const reflStub = {
        texture: new THREE.DataArrayTexture(),
        uniforms: {
            bakedRefl: {value: new THREE.DataArrayTexture()},
            bakedReflMaxLod: {value: 5},
            bakedReflSize: {value: 128},
            bakedPlaceCount: {value: 1},
            bakedPlaceCentre: {value: Array.from({length: 32}, () => new THREE.Vector4(0, 0, 0, -1))},
            bakedPlaceMin: {value: Array.from({length: 32}, () => new THREE.Vector4())},
            bakedPlaceMax: {value: Array.from({length: 32}, () => new THREE.Vector4())},
            bakedPlaceAvg: {value: Array.from({length: 32}, () => new THREE.Vector4())},
            bakedCaptureMode: {value: 0},
            bakedSunDir: {value: new THREE.Vector3(0, 1, 0)},
            bakedSunRgb: {value: new THREE.Vector3(0, 0, 0)},
            bakedSkyFillLum: {value: new THREE.Vector3(0, 0, 0)},
        },
        tableCapacity: 32,
    };
    const baseTex = makeDataTexture(4, 4, () => [200, 200, 200]);
    const normTex = makeDataTexture(4, 4, () => [128, 128, 255]);
    const roughTex = makeDataTexture(4, 4, () => [0, 50, 0]);
    const metalTex = makeDataTexture(4, 4, () => [0, 0, 220]);
    let roughDisposed = 0, metalDisposed = 0;
    roughTex.addEventListener('dispose', () => { roughDisposed++; });
    metalTex.addEventListener('dispose', () => { metalDisposed++; });

    const src = new THREE.MeshStandardMaterial({
        name: 'stainless', map: baseTex, normalMap: normTex, roughnessMap: roughTex, metalnessMap: metalTex,
        roughness: 1, metalness: 1,
    });
    const m1 = bakedMaterial(src, {sum: sumStub, manifest: manifestStub, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: reflStub});
    const s1 = {...THREE.ShaderLib.basic, uniforms: {}};
    m1.onBeforeCompile(s1);
    const packed1 = s1.uniforms.uRichOrmMap?.value;
    assert.ok(packed1 && packed1 !== roughTex && packed1 !== metalTex, 'separate rough+metal packed into ORM');
    assert.equal(packed1.image.data[1], 50, 'initial packed roughness pixel is 50');
    let packed1Disposed = 0;
    packed1.addEventListener('dispose', () => { packed1Disposed++; });

    // Mutate source pixels + needsUpdate -> next material must remake packed texture!
    for (let i = 0; i < roughTex.image.data.length; i += 4) roughTex.image.data[i + 1] = 180;
    roughTex.needsUpdate = true;
    const m2 = bakedMaterial(src, {sum: sumStub, manifest: manifestStub, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: reflStub});
    const s2 = {...THREE.ShaderLib.basic, uniforms: {}};
    m2.onBeforeCompile(s2);
    const packed2 = s2.uniforms.uRichOrmMap?.value;
    assert.notEqual(packed2, packed1, 'source version change remakes packed texture');
    assert.equal(packed2.image.data[1], 180, 'remade packed texture has fresh pixels');
    let packed2Disposed = 0;
    packed2.addEventListener('dispose', () => { packed2Disposed++; });
    m1.dispose();
    assert.equal(packed1Disposed, 1, 'disposing m1 disposes packed1');
    m2.dispose();
    assert.equal(packed2Disposed, 1, 'disposing m2 disposes packed2');
    assert.equal(roughDisposed, 0, 'source roughTex never disposed');
    assert.equal(metalDisposed, 0, 'source metalTex never disposed');

    // UV channel & transform selection (Should 2)
    const normUv1 = makeDataTexture(4, 4, () => [128, 128, 255]);
    normUv1.channel = 1;
    normUv1.repeat.set(2, 3);
    const srcUv1 = new THREE.MeshStandardMaterial({name: 'metal', roughness: 0.2, metalness: 0.8, normalMap: normUv1});
    const mUv1 = bakedMaterial(srcUv1, {sum: sumStub, manifest: manifestStub, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: reflStub});
    const sUv1 = {...THREE.ShaderLib.basic, uniforms: {}};
    mUv1.onBeforeCompile(sUv1);
    assert.ok(sUv1.vertexShader.includes('uv1'), 'normalMap on channel 1 reads uv1');
    assert.ok(sUv1.vertexShader.includes('#ifndef USE_UV1'), 'declares uv1 attribute guard');
    const srcUv0 = new THREE.MeshStandardMaterial({name: 'metal', roughness: 0.2, metalness: 0.8, normalMap: normTex});
    const mUv0 = bakedMaterial(srcUv0, {sum: sumStub, manifest: manifestStub, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: reflStub});
    assert.notEqual(mUv1.customProgramCacheKey(), mUv0.customProgramCacheKey(), 'UV channel choice enters program key');
    mUv1.dispose(); mUv0.dispose();

    // Incompatible rough+metal transforms/wrapping must NOT pack; drop normalMap to stay <= 5 units
    const metalRot = makeDataTexture(4, 4, () => [0, 0, 220]);
    metalRot.rotation = 0.5;
    const srcIncompat = new THREE.MeshStandardMaterial({
        name: 'metal', map: baseTex, normalMap: normTex, roughnessMap: roughTex, metalnessMap: metalRot,
        roughness: 1, metalness: 1,
    });
    const mIncompat = bakedMaterial(srcIncompat, {sum: sumStub, manifest: manifestStub, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: reflStub});
    const sIncompat = {...THREE.ShaderLib.basic, uniforms: {}};
    mIncompat.onBeforeCompile(sIncompat);
    assert.ok(mIncompat.userData.textureUnits <= 5, 'incompatible pair stays <= 5 texture units');
    assert.equal(sIncompat.uniforms.uRichOrmMap, undefined, 'incompatible rough+metal not packed');
    assert.equal(sIncompat.uniforms.uRichNormalMap, undefined, 'normalMap dropped to keep 5 units');
    assert.equal(sIncompat.uniforms.uRichRoughMap?.value, roughTex, 'roughMap kept separate');
    assert.equal(sIncompat.uniforms.uRichMetalMap?.value, metalRot, 'metalMap kept separate');
    mIncompat.dispose();

    // B6: UV-area-weighted atlas sampling for richKind(material, geometry)
    const atlasTex = makeDataTexture(16, 16, (x) => x < 8 ? [255, 25, 240] : [255, 230, 0]);
    const atlasMat = new THREE.MeshStandardMaterial({name: 'merged_model', roughness: 1, metalness: 1, roughnessMap: atlasTex, metalnessMap: atlasTex});
    const makeUvPlane = (u0, u1) => {
        const g = new THREE.PlaneGeometry(1, 1);
        const uv = g.attributes.uv;
        for (let i = 0; i < uv.count; i++) uv.setX(i, u0 + uv.getX(i) * (u1 - u0));
        uv.needsUpdate = true;
        return g;
    };
    const metalGeo = makeUvPlane(0.05, 0.45);
    const matteGeo = makeUvPlane(0.55, 0.95);
    assert.equal(richKind(atlasMat, metalGeo), 'rich', 'UV island in shiny metal half is rich');
    assert.equal(richKind(atlasMat, matteGeo), null, 'UV island in matte half is NOT rich');
    // Flip atlas pixels + needsUpdate -> cache invalidates!
    for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) {
        const idx = (y * 16 + x) * 4;
        if (x < 8) { atlasTex.image.data[idx + 1] = 230; atlasTex.image.data[idx + 2] = 0; }
        else { atlasTex.image.data[idx + 1] = 25; atlasTex.image.data[idx + 2] = 240; }
    }
    atlasTex.needsUpdate = true;
    assert.equal(richKind(atlasMat, metalGeo), null, 'atlas cache updates after version bump (now matte)');
    assert.equal(richKind(atlasMat, matteGeo), 'rich', 'atlas cache updates after version bump (now rich)');

    // A1 (Must 6) + B5 + B3 (80 rooms & rich-only) + Nit (VRAM allocated depth)
    function makeSimpleMockRenderer() {
        const r = {
            domElement: new EventTarget(),
            autoClear: true, localClippingEnabled: true, clippingPlanes: [],
            toneMapping: THREE.ACESFilmicToneMapping, xr: {enabled: false},
            shadowMap: {enabled: false, autoUpdate: true, needsUpdate: false},
            info: {autoReset: true, render: {frame: 1, calls: 0, triangles: 0, points: 0, lines: 0}},
            viewport: new THREE.Vector4(0, 0, 100, 100), scissor: new THREE.Vector4(0, 0, 100, 100),
            scissorTest: false, clearColor: new THREE.Color(), clearAlpha: 1, target: null, face: 0, mip: 0,
            failOnCopyMip: -1, copyLayers: [],
            state: {viewport() {}, scissor() {}, setScissorTest() {}, buffers: {color: {setMask() {}}}},
            gl: {
                FRAMEBUFFER: 1, FRAMEBUFFER_COMPLETE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
                MAX_ARRAY_TEXTURE_LAYERS: 5, MAX_TEXTURE_SIZE: 6,
                getExtension: () => ({}), isContextLost: () => false,
                getParameter: k => k === 5 ? 256 : k === 6 ? 4096 : [0, 0, 100, 100],
                isEnabled: () => false, checkFramebufferStatus: () => 2,
            },
            getContext() { return this.gl; },
            getRenderTarget() { return this.target; },
            getActiveCubeFace() { return this.face; }, getActiveMipmapLevel() { return this.mip; },
            setRenderTarget(t, face = 0, mip = 0) { this.target = t; this.face = face; this.mip = mip; },
            getViewport(o) { return o.copy(this.viewport); }, getCurrentViewport(o) { return o.copy(this.viewport); },
            getScissor(o) { return o.copy(this.scissor); }, getScissorTest: () => false,
            setViewport() {}, setScissor() {}, setScissorTest() {},
            getClearColor(o) { return o.copy(this.clearColor); }, getClearAlpha: () => 1,
            setClearColor() {}, clear() {},
            render(sc) {
                if (sc?.name === 'baked-refl-copy') {
                    this.copyLayers.push({layer: this.face, mip: this.mip});
                    if (this.failOnCopyMip >= 0 && this.mip === this.failOnCopyMip) {
                        throw new Error('simulated mip copy failure');
                    }
                }
                this.onRender?.(sc);
            },
            readRenderTargetPixels(_rt, _x, _y, _w, _h, out) {
                out.set([0.4, 0.4, 0.4, 1.0]);
            },
        };
        return r;
    }

    // Must 6: failed swap writes to spare layer and leaves displayed layer & uniform table completely unchanged
    {
        const mockR = makeSimpleMockRenderer();
        const plan1 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const r = createReflections({renderer: mockR, scene: new THREE.Scene(), plan: plan1, sum: {settled: true}, size: 64});
        r.apply();
        let g = 0; while (!r.settled && g++ < 100) r.step({still: true});
        const p1 = r.places[1];
        const origLayer = p1.layer;
        assert.ok(origLayer >= 0 && p1.ready);
        assert.equal(r.uniforms.bakedPlaceCentre.value[p1.index].w, origLayer, 'uniform table holds published layer');

        // Refresh, fail on mip 1 of copy!
        mockR.copyLayers.length = 0;
        mockR.failOnCopyMip = 1;
        r.request('immediate');
        let threw = false;
        for (let s = 0; s < 30; s++) {
            try { r.step({still: true}); } catch (e) { if (/simulated mip copy/.test(e.message)) { threw = true; break; } throw e; }
        }
        assert.equal(threw, true, 'copy failure surfaced');
        assert.equal(p1.layer, origLayer, 'failed copy kept original layer');
        assert.equal(r.uniforms.bakedPlaceCentre.value[p1.index].w, origLayer, 'uniform table unchanged after failed copy');
        assert.equal(p1.ready, true, 'place stays ready with coherent old layer');
        assert.ok(mockR.copyLayers.every(c => c.layer !== origLayer), 'failed copy wrote to spare layer, never over displayed layer');
        r.dispose();
    }

    // B5: constant light change finishes >= 1 in-view place every 5 s, and post-cube stage not dropped by request()
    {
        const mockR = makeSimpleMockRenderer();
        const plan1 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        let t = 1000;
        const r = createReflections({renderer: mockR, scene: new THREE.Scene(), plan: plan1, sum: {settled: true}, size: 64, clock: () => t});
        r.apply();
        let g = 0; while (!r.settled && g++ < 100) r.step({still: true});
        const capsBefore = r.places.reduce((s, p) => s + p.captures, 0);
        // Fire request('light') every 200 ms for 6 seconds while stepping every 50 ms
        for (let ms = 0; ms < 6500; ms += 50) {
            t += 50;
            if (ms % 200 === 0) r.request('light');
            r.step({still: true});
        }
        const capsAfter = r.places.reduce((s, p) => s + p.captures, 0);
        assert.ok(capsAfter > capsBefore, `continuous light changes must finish >= 1 place within 5s (before=${capsBefore}, after=${capsAfter})`);

        // Mid-face request('light') drops activeJob (prevents mixing lights), while fold/blur request('light') does NOT drop it!
        r.request('immediate');
        r.step({still: true}); // face 0
        r.step({still: true}); // face 1
        assert.equal(r.stats().activeCapture, true);
        r.request('light');
        assert.equal(r.stats().activeCapture, false, 'mid-face request drops active capture to avoid mixing lights');

        r.request('immediate');
        for (let i = 0; i < 6; i++) r.step({still: true}); // all 6 faces done, now at fold!
        assert.equal(r.stats().activeCapture, true);
        r.request('light');
        assert.equal(r.stats().activeCapture, true, 'post-cube fold/blur capture is NOT dropped by light change');
        r.dispose();
    }

    // B3: 80-room house works (no 48 cap!) + rich-only layer allocation + Nit (allocated depth after shrink)
    {
        const mockR = makeSimpleMockRenderer();
        const rooms80 = Array.from({length: 80}, (_, i) => {
            const x = (i % 10) * 12, y = Math.floor(i / 10) * 12;
            return {id: `rm${i}`, level: 'L1', polygon: [[x, y], [x + 10, y], [x + 10, y + 10], [x, y + 10]]};
        });
        const plan80 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}], rooms: rooms80}]};
        const r80 = createReflections({renderer: mockR, scene: new THREE.Scene(), plan: plan80, sum: {settled: true}, size: 64});
        r80.apply();
        assert.equal(r80.places.length, 81, '80-room plan has all 81 places (no 48 cap)');
        assert.ok(r80.tableCapacity >= 81, `tableCapacity ${r80.tableCapacity} covers 81 places`);

        // Nit: shrink from 80 rooms down to 2 rooms -> graphicsBytes.array reflects allocated depth!
        const bytesBeforeShrink = r80.stats().graphicsBytes.array;
        const allocBeforeShrink = r80.stats().allocatedLayers;
        plan80.buildings[0].rooms = rooms80.slice(0, 2);
        r80.apply();
        const statsAfterShrink = r80.stats();
        assert.equal(statsAfterShrink.allocatedLayers, allocBeforeShrink, 'backing array target kept allocated depth');
        assert.equal(statsAfterShrink.graphicsBytes.array, bytesBeforeShrink, 'graphicsBytes.array uses allocated depth');
        assert.ok(statsAfterShrink.graphicsBytes.logicalArray < bytesBeforeShrink, 'logicalArray exposes smaller logical usage');
        r80.dispose();

        // Rich-only allocation: 3 rooms, only room 0 has a rich mesh -> only room 0 gets a layer!
        const scene3 = new THREE.Scene();
        const plan3 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: rooms80.slice(0, 3)}]};
        const makeRoomMesh = (xFt, yFt, mat) => {
            const g = new THREE.PlaneGeometry(1, 1);
            g.setAttribute('uv3', g.attributes.uv.clone());
            g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
            const m = new THREE.Mesh(g, mat);
            m.position.set(xFt * 0.3048, 1.0, -yFt * 0.3048);
            return m;
        };
        scene3.add(
            makeRoomMesh(5, 5, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9})),
            makeRoomMesh(17, 5, new THREE.MeshStandardMaterial({name: 'interior_wall', roughness: 0.9, metalness: 0})),
            makeRoomMesh(29, 5, new THREE.MeshStandardMaterial({name: 'interior_wall', roughness: 0.9, metalness: 0})),
        );
        const r3 = createReflections({renderer: mockR, scene: scene3, plan: plan3, sum: {settled: true}, size: 64});
        const f3 = createBakedFrame({renderer: {}, scene: scene3, plan: plan3, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: r3});
        r3.apply(f3);
        await f3.apply();
        assert.equal(r3.places.filter(p => p.needed).length, 1, 'only the 1 room with rich vertices is needed');
        assert.equal(r3.places.find(p => p.roomId === 'rm0').needed, true);
        assert.equal(r3.places.find(p => p.roomId === 'rm1').needed, false);
        assert.equal(r3.places.find(p => p.roomId === 'rm2').needed, false);
        let g3 = 0; while (!r3.settled && g3++ < 100) r3.step({still: true});
        assert.equal(r3.places.find(p => p.roomId === 'rm0').captures, 1);
        assert.equal(r3.places.find(p => p.roomId === 'rm1').captures, 0, 'matte room never captured');
        assert.equal(r3.places.find(p => p.roomId === 'rm2').captures, 0, 'matte room never captured');
        f3.dispose();
        r3.dispose();
    }

    // B1: Capture warmup compiles capture programs (using plain capture material for rich surfaces)
    // and never starts a face while any capture program is still linking!
    {
        const sceneW = new THREE.Scene();
        const planW = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const g = new THREE.PlaneGeometry(1, 1);
        g.setAttribute('uv3', g.attributes.uv.clone());
        g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
        const richMesh = new THREE.Mesh(g, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
        richMesh.position.set(5 * 0.3048, 1.0, -5 * 0.3048);
        const lowExtra = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({name: 'extra_low', transparent: true, opacity: 0.5}));
        lowExtra.position.set(5 * 0.3048, 1.0, -5 * 0.3048);
        sceneW.add(richMesh, lowExtra);

        let linkReady = false;
        const warmedKeys = [];
        let faceDraws = 0;
        const mockW = makeSimpleMockRenderer();
        mockW.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const m of meshes) {
                const mat = opts.materials?.get(m) || m.material;
                const k = mat.customProgramCacheKey?.() || mat.name;
                warmedKeys.push(k);
                yield {isReady: () => linkReady, getUniforms() {}};
            }
        };
        const origRender = mockW.render.bind(mockW);
        mockW.render = (sc, cam) => {
            if (sc?.name === 'baked-refl-capture') {
                faceDraws++;
                // Every captured mesh must be Baked plain (or plant), NEVER rich or non-baked Low!
                for (const child of sc.children) {
                    assert.equal(child.material.userData?.bakedRich ?? null, null, 'rich surface drawn plain in capture');
                    assert.notEqual(child.material.name, 'extra_low', 'non-baked Low excluded from capture');
                }
            }
            origRender(sc, cam);
        };
        const rW = createReflections({renderer: mockW, scene: sceneW, plan: planW, sum: {settled: true}, size: 64});
        const fW = createBakedFrame({renderer: {}, scene: sceneW, plan: planW, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rW});
        rW.apply(fW);
        await fW.apply();

        // First step submits warmup batch; while linkReady === false, NO face may render!
        assert.equal(rW.step({still: true}), true);
        assert.equal(faceDraws, 0, 'no face drawn during warmup submit');
        assert.equal(rW.step({still: true}), true);
        assert.equal(faceDraws, 0, 'no face drawn while capture program is still linking');
        assert.ok(warmedKeys.every(k => !String(k).startsWith('baked-rich-')), `rich program must NOT be warmed for capture: ${warmedKeys}`);

        // Once linking finishes, warmup completes and then face 0 starts!
        linkReady = true;
        let gw = 0;
        while (!rW.settled && gw++ < 100) rW.step({still: true});
        assert.equal(rW.settled, true);
        assert.equal(faceDraws, 6, 'all 6 faces rendered after capture warmup completed');
        fW.dispose();
        rW.dispose();
    }

    // =========================================================================
    // Round-2 Node tests: Must 2, Must 3, Should 3, Should 4 (stats), Should 6
    // =========================================================================
    function makePboMockRenderer() {
        let pboCounter = 1, syncCounter = 1, lost = false;
        const pboData = new Float32Array(4);
        const r = makeSimpleMockRenderer();
        delete r.readRenderTargetPixels;
        r.pboData = pboData;
        r.fenceMode = 'signaled'; // 'signaled' | 'pending' | 'failed'
        r.deletedSyncs = 0;
        r.onClientWaitSync = null;
        r.setLost = v => { lost = v; };
        Object.assign(r.gl, {
            PIXEL_PACK_BUFFER: 0x88EB,
            STREAM_READ: 0x88E1,
            RGBA: 0x1908,
            FLOAT: 0x1406,
            SYNC_GPU_COMMANDS_COMPLETE: 0x9117,
            SYNC_FLUSH_COMMANDS_BIT: 1,
            ALREADY_SIGNALED: 0x911A,
            TIMEOUT_EXPIRED: 0x911B,
            CONDITION_SATISFIED: 0x911C,
            WAIT_FAILED: 0x911D,
            isContextLost: () => lost,
            createBuffer: () => ({id: pboCounter++}),
            deleteBuffer: () => {},
            bindBuffer: () => {},
            bufferData: (_t, dataOrSize) => {
                if (ArrayBuffer.isView(dataOrSize)) pboData.set(dataOrSize);
                else pboData.fill(0);
            },
            bufferSubData: (_t, _off, data) => { pboData.set(data); },
            readPixels: () => {
                if (r.writeValidAvg !== false) pboData.set(r.nextAvg || [0.3, 0.5, 0.7, 1.0]);
            },
            fenceSync: () => ({id: syncCounter++}),
            flush: () => {},
            deleteSync: () => { r.deletedSyncs++; },
            clientWaitSync: (sync, flags, timeout) => {
                if (r.onClientWaitSync) r.onClientWaitSync(sync, flags, timeout);
                if (lost) return 0x911D;
                if (r.fenceMode === 'pending') return 0x911B;
                if (r.fenceMode === 'failed') return 0x911D;
                return 0x911A;
            },
            getBufferSubData: (_t, _off, out) => { out.set(pboData); },
        });
        return r;
    }

    // Must 2: cancel, dispose, and context loss inside copy AND while PBO fence is pending
    {
        const plan1 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};

        // 2a. cancelCapture() during mip 0 of copy -> stops immediately, publishes nothing, no layer leak!
        const mA = makePboMockRenderer();
        const rA = createReflections({renderer: mA, scene: new THREE.Scene(), plan: plan1, sum: {settled: true}, size: 64});
        rA.apply();
        let g = 0; while (!rA.settled && g++ < 100) rA.step({still: true});
        const capsBefore = rA.stats().captures;
        const layersBefore = rA.places.map(p => p.layer);
        let copyCalls = 0;
        mA.onRender = sc => {
            if (sc?.name === 'baked-refl-copy') {
                copyCalls++;
                if (copyCalls === 1) rA.cancelCapture();
            }
        };
        rA.request('immediate');
        for (let s = 0; s < 20 && copyCalls === 0; s++) rA.step({still: true});
        mA.onRender = null;
        assert.equal(copyCalls, 1, 'copy loop must stop after mid-copy cancelCapture()');
        assert.equal(rA.stats().captures, capsBefore, 'cancelled mid-copy capture must NOT publish');
        assert.deepEqual(rA.places.map(p => p.layer), layersBefore, 'displayed layers unchanged after mid-copy cancel');
        // Must still be able to complete next capture cleanly (no leaked spare layer!)
        g = 0; while (!rA.settled && g++ < 100) rA.step({still: true});
        assert.equal(rA.settled, true, 'recovers and finishes after mid-copy cancel');
        rA.dispose();

        // 2b. dispose() inside copy -> stops immediately, publishes nothing!
        const mB = makePboMockRenderer();
        const rB = createReflections({renderer: mB, scene: new THREE.Scene(), plan: plan1, sum: {settled: true}, size: 64});
        rB.apply();
        let disposedInCopy = false;
        mB.onRender = sc => {
            if (sc?.name === 'baked-refl-copy' && !disposedInCopy) {
                disposedInCopy = true;
                rB.dispose();
            }
        };
        for (let s = 0; s < 25 && !disposedInCopy; s++) rB.step({still: true});
        assert.equal(disposedInCopy, true, 'dispose fired inside copy');
        assert.equal(rB.stats().captures, 0, 'dispose inside copy must publish nothing');

        // 2c. cancelCapture() & context loss while PBO fence is pending (readback stage)
        const mC = makePboMockRenderer();
        const rC = createReflections({renderer: mC, scene: new THREE.Scene(), plan: plan1, sum: {settled: true}, size: 64});
        rC.apply();
        mC.fenceMode = 'pending';
        for (let s = 0; s < 15; s++) rC.step({still: true}); // enters readback stage with pending fence
        assert.equal(rC.stats().captures, 0, 'pending fence has not published yet');
        const syncsBeforeCancel = mC.deletedSyncs;
        rC.cancelCapture();
        assert.ok(mC.deletedSyncs > syncsBeforeCancel, 'cancelling while fence pending deletes GL sync');
        assert.equal(rC.stats().captures, 0, 'cancelled pending fence published nothing');

        // Context loss inside clientWaitSync callback!
        let fenceLossRan = false;
        mC.onClientWaitSync = () => {
            if (!fenceLossRan) {
                fenceLossRan = true;
                mC.setLost(true);
                mC.domElement.dispatchEvent(new Event('webglcontextlost', {cancelable: true}));
            }
        };
        for (let s = 0; s < 20 && !fenceLossRan; s++) rC.step({still: true});
        mC.onClientWaitSync = null;
        assert.equal(fenceLossRan, true, 'context loss fired inside fence callback');
        assert.equal(rC.stats().captures, 0, 'context loss during fence published nothing');
        mC.setLost(false);
        mC.fenceMode = 'signaled';
        mC.domElement.dispatchEvent(new Event('webglcontextrestored'));
        g = 0; while (!rC.settled && g++ < 100) rC.step({still: true});
        assert.equal(rC.settled, true, 'recovers cleanly after fence context loss');
        rC.dispose();
    }

    // Must 3: No invented grey averages; invalid sample/missing readback/failed fence keeps old picture+avg,
    // leaves first-time place unready, retries at most 3 times then waits for next request().
    {
        const plan1 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};

        // 3a. Renderer with NO readback at all -> NEVER publishes [0.5, 0.5, 0.5], retries 3 times then stops!
        const mNoRb = makeSimpleMockRenderer();
        delete mNoRb.readRenderTargetPixels;
        const rNoRb = createReflections({renderer: mNoRb, scene: new THREE.Scene(), plan: plan1, sum: {settled: true}, size: 64});
        rNoRb.apply();
        let activeSteps = 0;
        for (let s = 0; s < 200; s++) {
            if (rNoRb.step({still: true})) activeSteps++;
            else break;
        }
        assert.equal(rNoRb.stats().captures, 0, 'missing readback must NEVER publish a capture');
        assert.ok(rNoRb.places.every(p => !p.ready && !p.fresh), 'first-time places stay unready on missing readback');
        assert.equal(rNoRb.step({still: true}), false, 'stops after bounded 3 retries and waits for next request()');
        assert.ok(rNoRb.stats().readbackFailures >= 3, `expected >= 3 readbackFailures, got ${rNoRb.stats().readbackFailures}`);
        rNoRb.dispose();

        // 3b. Previously ready place with valid avg [0.2, 0.6, 0.8] -> subsequent alpha=0 invalid sample
        //     keeps old layer & old avg together, retries 3 times then waits for next request()!
        const mInv = makePboMockRenderer();
        mInv.nextAvg = [0.2, 0.6, 0.8, 1.0];
        const rInv = createReflections({renderer: mInv, scene: new THREE.Scene(), plan: plan1, sum: {settled: true}, size: 64});
        rInv.apply();
        let g = 0; while (!rInv.settled && g++ < 100) rInv.step({still: true});
        const p1 = rInv.places[1];
        const savedLayer = p1.layer;
        const savedAvg = p1.avg.toArray();
        assert.ok(Math.abs(savedAvg[0] - 0.2) < 1e-4 && Math.abs(savedAvg[2] - 0.8) < 1e-4);

        // Now simulate silent readPixels failure (leaves buffer zeroed -> alpha = 0!)
        mInv.writeValidAvg = false;
        rInv.request('immediate');
        for (let s = 0; s < 200; s++) {
            if (!rInv.step({still: true})) break;
        }
        assert.equal(p1.layer, savedLayer, 'invalid sample keeps old layer');
        assert.deepEqual(p1.avg.toArray(), savedAvg, 'invalid sample keeps old avg');
        assert.equal(p1.ready, true, 'previously ready place stays ready with old picture+avg');
        assert.equal(p1.fresh, false, 'failed refresh stays not fresh');
        assert.equal(rInv.step({still: true}), false, 'stopped after 3 failed tries');

        // Next request() with valid readback succeeds!
        mInv.writeValidAvg = true;
        mInv.nextAvg = [0.9, 0.1, 0.3, 1.0];
        rInv.request('immediate');
        g = 0; while (!rInv.settled && g++ < 100) rInv.step({still: true});
        assert.equal(p1.fresh, true, 'subsequent request() succeeds after valid readback');
        assert.ok(Math.abs(p1.avg.x - 0.9) < 1e-4, 'updated avg published');
        rInv.dispose();
    }

    // Should 3: Link deadline (20 s), rebuild keeps valid warm programs, context loss drops all refs
    {
        const sceneD = new THREE.Scene();
        const planD = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const mkMesh = (x, name, extra = {}) => {
            const g = new THREE.PlaneGeometry(1, 1);
            g.setAttribute('uv3', g.attributes.uv.clone());
            g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
            const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({name, roughness: 0.9, metalness: 0, ...extra}));
            m.position.set(x * 0.3048, 1, -5 * 0.3048);
            return m;
        };
        sceneD.add(
            mkMesh(4, 'stainless', {roughness: 0.2, metalness: 0.9}),
            mkMesh(6, 'stuck_wall', {side: THREE.DoubleSide}),
        );

        let nowMs = 1000;
        let stuckReady = false;
        let warmSubmits = 0;
        let stuckUniformsFetched = 0;
        const mockD = makeSimpleMockRenderer();
        mockD.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const m of meshes) {
                const mat = opts.materials?.get(m) || m.material;
                const k = mat.name;
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                warmSubmits++;
                const isStuck = k.includes('stuck_wall');
                yield {
                    isReady: () => isStuck ? stuckReady : true,
                    getUniforms() { if (isStuck) stuckUniformsFetched++; },
                };
            }
        };
        const rD = createReflections({renderer: mockD, scene: sceneD, plan: planD, sum: {settled: true}, size: 64, clock: () => nowMs});
        const fD = createBakedFrame({renderer: {}, scene: sceneD, plan: planD, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rD});
        rD.apply(fD);
        await fD.apply();

        // Advance at 16 ms cadence across 25 seconds! Stuck program never becomes ready.
        for (let step = 0; step < 2000 && !rD.settled; step++) {
            nowMs += 16;
            rD.step({still: true});
        }
        assert.equal(rD.settled, true, 'capture must complete after 20 s link deadline instead of hanging forever');
        assert.equal(stuckUniformsFetched, 0, 'must NOT synchronously fetch uniforms of timed-out program');
        assert.ok(rD.stats().timedOutPrograms >= 1, 'stats() counts timed-out programs');
        assert.equal(rD.stats().shrinkPolicy, 'never', 'Should 4: stats() states no-shrink policy');

        // Rebuild keeps still-valid warm programs (no re-submits for unchanged good programs!)
        // Nit: actually request a capture after commit so warm-up runs, cached keys are reused,
        // and the previously timed-out key IS retried!
        const submittedAfterRebuild = [];
        const origWarmup = mockD.createProgramWarmup;
        mockD.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const m of meshes) {
                const mat = opts.materials?.get(m) || m.material;
                const k = mat.name;
                opts.onProgramKey?.(m, mat, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                warmSubmits++;
                submittedAfterRebuild.push(k);
                const isStuck = k.includes('stuck_wall');
                yield {
                    isReady: () => isStuck ? stuckReady : true,
                    getUniforms() { if (isStuck) stuckUniformsFetched++; },
                };
            }
        };
        const submitsBeforeRebuild = warmSubmits;
        const capsBeforeRebuild = rD.stats().captures;
        const draft = rD.draftTable();
        rD.commitTable(draft);
        rD.request('immediate');
        nowMs += 16;
        stuckReady = true;
        for (let step = 0; step < 100 && !rD.settled; step++) { nowMs += 16; rD.step({still: true}); }
        assert.equal(rD.settled, true, 'Nit: post-rebuild requested capture settled');
        assert.ok(rD.stats().captures > capsBeforeRebuild, 'Nit: post-rebuild capture actually ran');
        assert.equal(rD.stats().captureWarmed, true, 'Nit: warm-up actually ran after rebuild');
        assert.equal(warmSubmits - submitsBeforeRebuild, 1, `Nit: expected exactly 1 re-submit (the timed-out stuck_wall), got ${submittedAfterRebuild}`);
        assert.ok(submittedAfterRebuild[0].includes('stuck_wall'), `Nit: retried key must be stuck_wall, got ${submittedAfterRebuild}`);
        mockD.createProgramWarmup = origWarmup;

        // Context loss drops all old program refs -> re-warms everything after restore!
        const submitsBeforeLoss = warmSubmits;
        mockD.domElement.dispatchEvent(new Event('webglcontextlost', {cancelable: true}));
        mockD.domElement.dispatchEvent(new Event('webglcontextrestored'));
        for (let step = 0; step < 100 && !rD.settled; step++) { nowMs += 16; rD.step({still: true}); }
        assert.ok(warmSubmits > submitsBeforeLoss + 1, 'context loss must drop old program refs and re-warm');
        fD.dispose();
        rD.dispose();
    }

    // S2: one overdue picture, then one repair after the sum settles; no spin captures.
    {
        let t=1000;const light={settled:false};
        const r=createReflections({renderer:makeSimpleMockRenderer(),scene:new THREE.Scene(),plan:{buildings:[]},sum:light,size:64,clock:()=>t});
        r.apply();r.request('light');
        for(let i=0;i<100;i++){t+=50;r.request('light');r.step({still:true});}
        for(let i=0;i<200;i++){t+=16;r.step({still:true});}
        assert.equal(r.stats().captures,1,'one overdue capture while light never settles');
        assert.equal(r.settled,false,'overdue picture still owes a settled repair');
        light.settled=true;
        for(let i=0;i<200;i++){t+=16;r.step({still:true});}
        assert.equal(r.stats().captures,2,'exactly one settled repair');
        assert(r.places.every(p=>!p.needed||p.fresh));assert(r.settled);
        assert.equal(r.step({still:true}),false);r.dispose();
    }

    // Should 6: Unsettled sum + constant light changes -> after 5 s a place finishes with <= 1 face per step!
    {
        const mockU = makeSimpleMockRenderer();
        let facesThisStep = 0, maxFacesPerStep = 0;
        mockU.onRender = sc => { if (sc?.name === 'baked-refl-capture' || sc?.name === '') facesThisStep++; };
        const plan1 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        let t = 1000;
        const neverSettledSum = {settled: false};
        const rU = createReflections({renderer: mockU, scene: new THREE.Scene(), plan: plan1, sum: neverSettledSum, size: 64, clock: () => t});
        rU.apply();
        rU.request('light');
        // Keep firing request('light') every 50 ms for 8 seconds while sum.settled stays false!
        for (let ms = 0; ms < 8000; ms += 50) {
            t += 50;
            rU.request('light');
            facesThisStep = 0;
            rU.step({still: true});
            if (facesThisStep > maxFacesPerStep) maxFacesPerStep = facesThisStep;
        }
        assert.ok(rU.stats().captures >= 1, 'place must finish after 5 s even when sum.settled stays false');
        assert.ok(maxFacesPerStep <= 1, `must never burst 6 faces in one step (maxFacesPerStep=${maxFacesPerStep})`);
        rU.dispose();
    }

    // =========================================================================
    // Round-3 Node tests: Must 1, Should 2, Should 4, Should 5 & 7
    // =========================================================================
    const r3Failures = [];
    const r3Check = async (name, fn) => {
        try { await fn(); } catch (err) { r3Failures.push(new Error(`Round-3 ${name}: ${err.message}`, {cause: err})); }
    };

    // Must 1a: Two capture meshes sharing a stalled key -> NEITHER is drawn in capture faces!
    await r3Check('Must 1a shared stalled key', async () => {
        const sceneS = new THREE.Scene();
        const planS = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const mkWall = (x, name, extra = {}) => {
            const g = new THREE.PlaneGeometry(1, 1);
            g.setAttribute('uv3', g.attributes.uv.clone());
            g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
            const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({name, roughness: 0.9, metalness: 0, ...extra}));
            m.position.set(x * 0.3048, 1, -5 * 0.3048);
            return m;
        };
        // Two separate batches (different renderOrder) that share the SAME shader program key!
        const stalled1 = mkWall(3, 'wallA', {side: THREE.DoubleSide});
        stalled1.renderOrder = 1;
        const stalled2 = mkWall(5, 'wallB', {side: THREE.DoubleSide});
        stalled2.renderOrder = 2;
        const healthy = mkWall(7, 'stainless', {roughness: 0.2, metalness: 0.9});
        sceneS.add(stalled1, stalled2, healthy);

        let nowMs = 1000;
        const drawnInFaces = [];
        const mockS = makeSimpleMockRenderer();
        mockS.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const m of meshes) {
                const mat = opts.materials?.get(m) || m.material;
                // Both stalled1 and stalled2 map to the exact same key 'stalled-shared-key'!
                const k = mat.side === THREE.DoubleSide ? 'stalled-shared-key' : mat.name;
                opts.onProgramKey?.(m, mat, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                yield {
                    isReady: () => k !== 'stalled-shared-key',
                    getUniforms() {},
                };
            }
        };
        const origR = mockS.render.bind(mockS);
        mockS.render = (sc, cam) => {
            if (sc?.name === 'baked-refl-capture') {
                for (const c of sc.children) drawnInFaces.push(c.material.side === THREE.DoubleSide ? 'stalled' : 'healthy');
            }
            origR(sc, cam);
        };
        const rS = createReflections({renderer: mockS, scene: sceneS, plan: planS, sum: {settled: true}, size: 64, clock: () => nowMs});
        const fS = createBakedFrame({renderer: {}, scene: sceneS, plan: planS, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rS});
        rS.apply(fS);
        await fS.apply();
        for (let step = 0; step < 2000 && !rS.settled; step++) { nowMs += 16; rS.step({still: true}); }
        assert.equal(rS.settled, true, 'settled after shared key timeout');
        assert.equal(drawnInFaces.filter(x => x === 'stalled').length, 0, 'neither mesh sharing stalled key may be drawn in capture faces');
        assert.ok(drawnInFaces.filter(x => x === 'healthy').length >= 1, 'healthy mesh still drawn');
        fS.dispose(); rS.dispose();
    });

    // Must 1b: Stalled utility pass -> ZERO capture draws, keeps old picture/fallback, stats() says so, no retry loop
    await r3Check('Must 1b stalled utility pass', async () => {
        const planU = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        let nowMs = 1000, faceDraws = 0, utilitySubmits = 0, foldReady = false;
        const mockU = makeSimpleMockRenderer();
        mockU.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const m of meshes) {
                const mat = opts.materials?.get(m) || m.material;
                const k = mat.name;
                opts.onProgramKey?.(m, mat, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                if (k === 'baked-refl-fold') utilitySubmits++;
                yield {isReady: () => k === 'baked-refl-fold' ? foldReady : true, getUniforms() {}};
            }
        };
        const origR = mockU.render.bind(mockU);
        mockU.render = (sc, cam) => {
            if (sc?.name === 'baked-refl-capture' || sc?.name === '') faceDraws++;
            origR(sc, cam);
        };
        const rU = createReflections({renderer: mockU, scene: new THREE.Scene(), plan: planU, sum: {settled: true}, size: 64, clock: () => nowMs});
        rU.apply();
        for (let step = 0; step < 2000; step++) {
            nowMs += 16;
            if (!rU.step({still: true})) break;
        }
        assert.equal(faceDraws, 0, 'stalled utility pass must execute ZERO capture face draws');
        assert.equal(rU.stats().captures, 0, 'stalled utility pass publishes zero captures');
        assert.equal(rU.stats().utilityTimedOut, true, 'stats() reports utilityTimedOut');
        assert.equal(rU.step({still: true}), false, 'stalled utility pass does not retry in a loop');
        const submitsAfterStall = utilitySubmits;
        rU.request('immediate');
        assert.equal(rU.step({still: true}), false, 'plain request() does not loop stalled utility pass');
        assert.equal(utilitySubmits, submitsAfterStall, 'timed-out utility pass not retried in a loop');

        // Context restore retries the timed-out utility pass!
        foldReady = true;
        mockU.domElement.dispatchEvent(new Event('webglcontextlost', {cancelable: true}));
        mockU.domElement.dispatchEvent(new Event('webglcontextrestored'));
        for (let step = 0; step < 200 && !rU.settled; step++) { nowMs += 16; rU.step({still: true}); }
        assert.equal(rU.stats().utilityTimedOut, false, 'utilityTimedOut cleared after context restore');
        assert.ok(rU.stats().captures >= 1, 'captures succeed after context restore');
        rU.dispose();
    });

    // Must 1c: Stalled texture background -> captures with plain clear colour (null background)
    await r3Check('Must 1c stalled texture background', async () => {
        const planB = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const sceneB = new THREE.Scene();
        const g = new THREE.PlaneGeometry(1, 1);
        g.setAttribute('uv3', g.attributes.uv.clone());
        g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
        const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
        m.position.set(5 * 0.3048, 1, -5 * 0.3048);
        sceneB.add(m);
        const skyTex = makeDataTexture(4, 4, () => [100, 150, 255]);
        let nowMs = 1000;
        const faceBackgrounds = [];
        const mockB = makeSimpleMockRenderer();
        mockB.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            if (opts.background) {
                for (const tex of opts.background) {
                    const k = 'bg-tex-stalled';
                    opts.onProgramKey?.({}, {}, k);
                    if (opts.programKeys?.has(k)) continue;
                    opts.programKeys?.add(k);
                    yield {isReady: () => false, getUniforms() {}};
                }
            }
            for (const mesh of meshes) {
                const mat = opts.materials?.get(mesh) || mesh.material;
                const k = mat.name;
                opts.onProgramKey?.(mesh, mat, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                yield {isReady: () => true, getUniforms() {}};
            }
        };
        const origR = mockB.render.bind(mockB);
        mockB.render = (sc, cam) => {
            if (sc?.name === 'baked-refl-capture') faceBackgrounds.push(sc.background);
            origR(sc, cam);
        };
        const rB = createReflections({
            renderer: mockB, scene: sceneB, plan: planB, sum: {settled: true}, size: 64,
            clock: () => nowMs, sky: () => skyTex,
        });
        const fB = createBakedFrame({renderer: {}, scene: sceneB, plan: planB, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rB});
        rB.apply(fB);
        await fB.apply();
        for (let step = 0; step < 2000 && !rB.settled; step++) { nowMs += 16; rB.step({still: true}); }
        assert.equal(rB.settled, true, 'settled with plain clear colour after background timeout');
        assert.ok(faceBackgrounds.length >= 6, 'faces still captured');
        assert.ok(faceBackgrounds.every(bg => bg === null), `stalled texture background must fall back to null/clear colour, got ${faceBackgrounds}`);
        fB.dispose(); rB.dispose(); skyTex.dispose();
    });

    // Must 1d: Late mesh added after warm-up is warmed before drawn, never linked inside a face
    await r3Check('Must 1d late mesh warmed before draw', async () => {
        const planL = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const sceneL = new THREE.Scene();
        const g = new THREE.PlaneGeometry(1, 1);
        g.setAttribute('uv3', g.attributes.uv.clone());
        g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
        const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
        m.position.set(5 * 0.3048, 1, -5 * 0.3048);
        sceneL.add(m);
        let lateReady = false;
        const warmedLateKeys = new Set();
        let lateDrawnBeforeReady = false;
        const mockL = makeSimpleMockRenderer();
        mockL.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const mesh of meshes) {
                const mat = opts.materials?.get(mesh) || mesh.material;
                const k = mat.name;
                opts.onProgramKey?.(mesh, mat, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                const isLate = k.includes('late_plant');
                if (isLate) warmedLateKeys.add(k);
                yield {isReady: () => isLate ? lateReady : true, getUniforms() {}};
            }
        };
        const origR = mockL.render.bind(mockL);
        mockL.render = (sc, cam) => {
            if (sc?.name === 'baked-refl-capture') {
                for (const c of sc.children) {
                    if (c.material.name.includes('late_plant') && !lateReady) lateDrawnBeforeReady = true;
                }
            }
            origR(sc, cam);
        };
        const rL = createReflections({renderer: mockL, scene: sceneL, plan: planL, sum: {settled: true}, size: 64});
        const fL = createBakedFrame({renderer: {}, scene: sceneL, plan: planL, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rL});
        rL.apply(fL);
        await fL.apply();
        for (let s = 0; s < 100 && !rL.settled; s++) rL.step({still: true});
        assert.equal(rL.settled, true);

        // Add a new plant card AFTER initial warm-up via refreshPlants()!
        const pg = new THREE.PlaneGeometry(1, 2);
        const vc = pg.attributes.position.count;
        const cr = new Float32Array(vc * 9);
        for (let i = 0; i < vc; i++) { cr[i * 9] = 0.5; cr[i * 9 + 4] = 0.5; cr[i * 9 + 8] = 1; }
        pg.setAttribute('plantCardCrown', new THREE.BufferAttribute(cr, 9));
        const ptex = makeDataTexture(2, 2, () => [0, 180, 0]);
        const pmat = new THREE.MeshStandardMaterial({name: 'late_plant', map: ptex, alphaTest: 0.5});
        pmat.userData.seasonFoliage = 'card';
        const latePlant = new THREE.Mesh(pg, pmat);
        latePlant.position.set(5 * 0.3048, 1, -5 * 0.3048);
        sceneL.add(latePlant);
        fL.refreshPlants();
        rL.request('immediate');
        rL.step({still: true});
        rL.step({still: true});
        assert.ok(warmedLateKeys.size >= 1, 'late plant was submitted to warm-up before capture');
        assert.equal(lateDrawnBeforeReady, false, 'late plant must NEVER draw before its program is warmed');
        lateReady = true;
        for (let s = 0; s < 100 && !rL.settled; s++) rL.step({still: true});
        assert.equal(rL.settled, true);
        fL.dispose(); rL.dispose(); pg.dispose(); pmat.dispose(); ptex.dispose();
    });

    // Should 2: Three bad readbacks -> settled true, exhaustedPlaces 1, old picture kept; request() recovers!
    await r3Check('Should 2 retry exhaustion settles', async () => {
        const plan1 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const sceneE = new THREE.Scene();
        const g = new THREE.PlaneGeometry(1, 1);
        g.setAttribute('uv3', g.attributes.uv.clone());
        g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
        const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
        m.position.set(5 * 0.3048, 1, -5 * 0.3048);
        sceneE.add(m);
        const mE = makePboMockRenderer();
        mE.nextAvg = [0.25, 0.5, 0.75, 1.0];
        const rE = createReflections({renderer: mE, scene: sceneE, plan: plan1, sum: {settled: true}, size: 64});
        const fE = createBakedFrame({renderer: {}, scene: sceneE, plan: plan1, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rE});
        rE.apply(fE);
        await fE.apply();
        for (let s = 0; s < 100 && !rE.settled; s++) rE.step({still: true});
        const p1 = rE.places[1];
        const savedLayer = p1.layer;
        const savedAvg = p1.avg.toArray();

        // Force 3 bad readbacks on the 1 needed room
        mE.writeValidAvg = false;
        rE.request('immediate');
        for (let s = 0; s < 200; s++) { if (!rE.step({still: true})) break; }
        assert.equal(rE.settled, true, 'settled must be true when only remaining place is exhausted');
        assert.equal(rE.stats().exhaustedPlaces, 1, 'stats().exhaustedPlaces must be 1');
        assert.equal(rE.stats().pending, 0, 'pending must be 0');
        assert.equal(rE.step({still: true}), false, 'step() returns false when exhausted');
        assert.equal(p1.layer, savedLayer, 'old layer kept');
        assert.deepEqual(p1.avg.toArray(), savedAvg, 'old avg kept');

        // Next request() clears tries and recovers it!
        mE.writeValidAvg = true;
        mE.nextAvg = [0.8, 0.2, 0.1, 1.0];
        rE.request('immediate');
        assert.equal(rE.stats().exhaustedPlaces, 0, 'request() clears exhausted count');
        assert.equal(rE.settled, false, 'request() marks unsettled');
        for (let s = 0; s < 100 && !rE.settled; s++) rE.step({still: true});
        assert.equal(rE.settled, true, 'recovered after request()');
        assert.equal(rE.stats().exhaustedPlaces, 0);
        assert.ok(Math.abs(p1.avg.x - 0.8) < 1e-4, 'updated avg published on recovery');
        fE.dispose(); rE.dispose();
    });

    // Should 4: Uniform block limit (16 KiB = 256 slots): 256 needed, 257 needed (overflow smallest rich area), 300 rooms with 5 needed
    await r3Check('Should 4 uniform block limit & rich-only slots', async () => {
        const FT = 0.3048;
        const makeMock16K = () => {
            const m = makeSimpleMockRenderer();
            m.gl.MAX_UNIFORM_BLOCK_SIZE = 0x8A30;
            const origGetP = m.gl.getParameter;
            m.gl.getParameter = k => k === 0x8A30 ? 16384 : k === m.gl.MAX_ARRAY_TEXTURE_LAYERS ? 2048 : origGetP(k);
            return m;
        };
        const makeHouse = (roomCount, richIndices, areaOf) => {
            const rooms = Array.from({length: roomCount}, (_, i) => {
                const x = (i % 20) * 14, y = Math.floor(i / 20) * 14;
                return {id: `rm${i}`, level: 'L1', polygon: [[x, y], [x + 10, y], [x + 10, y + 10], [x, y + 10]]};
            });
            const plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}], rooms}]};
            const sc = new THREE.Scene();
            const rMat = new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9});
            for (const idx of richIndices) {
                const side = Math.sqrt(areaOf ? areaOf(idx) : 1.0);
                const g = new THREE.PlaneGeometry(side, side);
                g.setAttribute('uv3', g.attributes.uv.clone());
                g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
                const mesh = new THREE.Mesh(g, rMat);
                if (idx < 0) {
                    // Yard exterior rich surface
                    mesh.position.set(-20 * FT, 1, 20 * FT);
                } else {
                    const x = (idx % 20) * 14 + 5, y = Math.floor(idx / 20) * 14 + 5;
                    mesh.position.set(x * FT, 1, -y * FT);
                }
                sc.add(mesh);
            }
            return {plan, sc};
        };

        // Case 1: 256 needed places (yard + 255 rooms) at 16 KiB -> fits exactly, 0 overflow!
        {
            const h256 = makeHouse(255, [-1, ...Array.from({length: 255}, (_, i) => i)]);
            const r = createReflections({renderer: makeMock16K(), scene: h256.sc, plan: h256.plan, sum: {settled: true}, size: 32});
            const f = createBakedFrame({renderer: {}, scene: h256.sc, plan: h256.plan, manifest: {page: 32, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: r});
            r.apply(f);
            await f.apply();
            assert.equal(r.stats().tableCapacity, 256, '256 needed fits in 256-slot (16 KiB) block');
            assert.equal(r.stats().overflowPlaces, 0, '256 needed has 0 overflowPlaces');
            assert.equal(r.stats().neededPlaces, 256);
            f.dispose(); r.dispose();
        }

        // Case 2: 257 needed places (yard + 256 rooms, room 7 has smallest rich area 0.04 m^2) -> 1 overflow (room 7 uses yard slot 0)!
        {
            const h257 = makeHouse(256, [-1, ...Array.from({length: 256}, (_, i) => i)], idx => idx === 7 ? 0.04 : (idx < 0 ? 1.0 : 2.0 + idx * 0.01));
            const r = createReflections({renderer: makeMock16K(), scene: h257.sc, plan: h257.plan, sum: {settled: true}, size: 32});
            const f = createBakedFrame({renderer: {}, scene: h257.sc, plan: h257.plan, manifest: {page: 32, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: r});
            r.apply(f);
            await f.apply();
            assert.equal(r.stats().tableCapacity, 256, '257 needed stays capped at 256 slots (16 KiB)');
            assert.equal(r.stats().overflowPlaces, 1, '257 needed reports overflowPlaces === 1');
            const rm7 = r.places.find(p => p.roomId === 'rm7');
            assert.equal(rm7.slot, 0, 'smallest rich area room (rm7) overflows to yard slot 0');
            const rm0 = r.places.find(p => p.roomId === 'rm0');
            assert.ok(rm0.slot > 0 && rm0.slot < 256, 'larger room keeps its own table slot');
            f.dispose(); r.dispose();
        }

        // Case 3: 300 rooms of which 5 are needed -> tableCapacity 32 (not 320!), overflowPlaces 0!
        {
            const h300 = makeHouse(300, [0, 50, 120, 210, 299]);
            const r = createReflections({renderer: makeMock16K(), scene: h300.sc, plan: h300.plan, sum: {settled: true}, size: 32});
            const f = createBakedFrame({renderer: {}, scene: h300.sc, plan: h300.plan, manifest: {page: 32, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: r});
            r.apply(f);
            await f.apply();
            assert.equal(r.stats().places, 301, 'all 300 rooms + yard tracked');
            assert.equal(r.stats().neededPlaces, 5, 'only 5 rooms needed');
            assert.equal(r.stats().tableCapacity, 32, '300 rooms with 5 needed uses only 32-slot UBO');
            assert.equal(r.stats().overflowPlaces, 0, '0 overflowPlaces');
            assert.equal(r.stats().allocatedLayers, 6, 'Should 7: array sized strictly to needed (5) + 1 = 6 layers');
            f.dispose(); r.dispose();
        }
    });

    // Should 5 & 7: Lazy array allocation (needed+1, 0 when no rich), growth error recovery, pre-event context loss
    await r3Check('Should 5 & 7 lazy array sizing, growth error & pre-event loss', async () => {
        const FT = 0.3048;
        // 5a. House without rich surfaces allocates 0 layers!
        {
            const planNoRich = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
                rooms: Array.from({length: 10}, (_, i) => ({id: `r${i}`, level: 'L1', polygon: [[i * 12, 0], [i * 12 + 10, 0], [i * 12 + 10, 10], [i * 12, 10]]}))}]};
            const sc = new THREE.Scene();
            const g = new THREE.PlaneGeometry(1, 1);
            g.setAttribute('uv3', g.attributes.uv.clone());
            g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
            sc.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial({name: 'interior_wall', roughness: 0.9})));
            const r = createReflections({renderer: makeSimpleMockRenderer(), scene: sc, plan: planNoRich, sum: {settled: true}, size: 64});
            const f = createBakedFrame({renderer: {}, scene: sc, plan: planNoRich, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: r});
            r.apply(f);
            await f.apply();
            assert.equal(r.stats().neededPlaces, 0);
            assert.equal(r.stats().allocatedLayers, 0, 'house without rich surfaces must allocate 0 array layers');
            assert.equal(r.stats().graphicsBytes.array, 0);
            assert.equal(r.settled, true);
            f.dispose(); r.dispose();
        }

        // 5b. Error in the middle of growth drops new array, keeps old array, waits for next request(), then succeeds
        {
            const mG = makeSimpleMockRenderer();
            let blitCalls = 0, failBlit = true, lostFlag = false;
            mG.initRenderTarget = () => {};
            mG.gl.isContextLost = () => lostFlag;
            mG.gl.COLOR_BUFFER_BIT = 0x4000;
            mG.gl.NEAREST = 0x2600;
            mG.gl.READ_FRAMEBUFFER = 0x8CA8;
            mG.gl.DRAW_FRAMEBUFFER = 0x8CA9;
            mG.gl.COLOR_ATTACHMENT0 = 0x8CE0;
            mG.gl.createFramebuffer = () => ({});
            mG.gl.deleteFramebuffer = () => {};
            mG.gl.bindFramebuffer = () => {};
            mG.gl.framebufferTextureLayer = () => {};
            mG.gl.blitFramebuffer = () => {
                blitCalls++;
                if (failBlit && blitCalls === 2) throw new Error('boom mid growth blit');
            };
            const planG = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
                rooms: [{id: 'keep', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
            const rG = createReflections({renderer: mG, scene: new THREE.Scene(), plan: planG, sum: {settled: true}, size: 64});
            rG.apply();
            for (let s = 0; s < 100 && !rG.settled; s++) rG.step({still: true});
            const oldTex = rG.texture;
            const oldDepth = rG.stats().allocatedLayers;
            assert.equal(oldDepth, 3, '2 places (yard+keep) -> 3 layers');
            assert.equal(rG.places[1].ready, true);

            // Grow to 6 places -> needs 7 layers -> blit throws on mip 1!
            for (let k = 1; k < 5; k++) {
                planG.buildings[0].rooms.push({id: `rm${k}`, level: 'L1', polygon: [[k * 15, 0], [k * 15 + 10, 0], [k * 15 + 10, 10], [k * 15, 10]]});
            }
            rG.apply();
            rG.step({still: true}); // throws internally -> caught, drops new array, keeps old array!
            assert.equal(rG.texture, oldTex, 'error mid-growth keeps old array bound');
            assert.equal(rG.stats().allocatedLayers, oldDepth, 'error mid-growth keeps old depth');
            assert.equal(rG.places[1].ready, true, 'kept place stays ready in old array');
            const callsAfterFail = blitCalls;
            assert.equal(rG.step({still: true}), false, 'does not loop retrying growth before next request()');
            assert.equal(rG.settled, true, 'failed growth is settled: nothing more happens before the next request()');
            assert.equal(blitCalls, callsAfterFail, 'no extra blit before next request()');

            // Next request() tries growth once more and succeeds!
            failBlit = false;
            rG.request('immediate');
            for (let s = 0; s < 300 && !rG.settled; s++) rG.step({still: true});
            assert.equal(rG.settled, true, 'growth succeeds after next request()');
            assert.equal(rG.stats().allocatedLayers, 7, 'grown to needed (6) + 1 = 7 layers');
            assert.notEqual(rG.texture, oldTex, 'new array published after full copy');

            // 5c. Loss in the middle of growth BEFORE webglcontextlost event arrives -> drops both, marks all not ready!
            for (let k = 5; k < 12; k++) {
                planG.buildings[0].rooms.push({id: `rm${k}`, level: 'L1', polygon: [[k * 15, 0], [k * 15 + 10, 0], [k * 15 + 10, 10], [k * 15, 10]]});
            }
            let lossTriggered = false;
            mG.gl.blitFramebuffer = () => {
                if (!lossTriggered) { lossTriggered = true; lostFlag = true; }
            };
            rG.apply();
            rG.step({still: true});
            assert.equal(lossTriggered, true, 'loss injected mid-growth before event');
            assert.equal(rG.texture, null, 'pre-event loss drops both arrays (never publishes unfilled array)');
            assert.equal(rG.stats().allocatedLayers, 0, 'allocatedLayers is 0 after pre-event loss');
            assert.ok(rG.places.every(p => !p.ready && p.layer === -1), 'every place marked not ready on pre-event loss');
            rG.dispose();
        }
    });

    if (r3Failures.length) throw new AggregateError(r3Failures);

    // =========================================================================
    // Round-4 Node tests: Must 1, Must 2 & 3, Should 1
    // =========================================================================
    const r4Failures = [];
    const r4Check = async (name, fn) => {
        try { await fn(); } catch (err) { r4Failures.push(new Error(`Round-4 ${name}: ${err.message}`, {cause: err})); }
    };

    const makeR4PlantCard = (xFt, zFt, name, tex, extraMat = {}) => {
        const pg = new THREE.PlaneGeometry(1, 2);
        const vc = pg.attributes.position.count;
        const cr = new Float32Array(vc * 9);
        for (let i = 0; i < vc; i++) { cr[i * 9] = 0.5; cr[i * 9 + 4] = 0.5; cr[i * 9 + 8] = 1; }
        pg.setAttribute('plantCardCrown', new THREE.BufferAttribute(cr, 9));
        const pmat = new THREE.MeshStandardMaterial({name, map: tex, alphaTest: 0.5, ...extraMat});
        pmat.userData.seasonFoliage = 'card';
        const mesh = new THREE.Mesh(pg, pmat);
        mesh.position.set(xFt * 0.3048, 1.0, -zFt * 0.3048);
        return {mesh, geo: pg, mat: pmat};
    };

    // Must 1a: Non-throwing GL error at second mip of growth blit -> old array stays, ready rooms keep picture,
    //          getError is NOT polled per blit, and a later request() recovers!
    await r4Check('Must 1a non-throwing GL error at second mip', async () => {
        const mG = makeSimpleMockRenderer();
        let blitCalls = 0, failMip1 = true, glErrorCode = 0, getErrorCalls = 0;
        const propMap = new WeakMap();
        const ensureProps = obj => {
            let p = propMap.get(obj);
            if (!p) { p = {}; propMap.set(obj, p); }
            return p;
        };
        mG.properties = {get: ensureProps};
        mG.initRenderTarget = rt => {
            if (!rt) return;
            ensureProps(rt).__webglFramebuffer = [{fbo: 1}, {fbo: 2}];
            if (rt.texture) ensureProps(rt.texture).__webglTexture = {tex: rt.depth || 1};
        };
        const origSetRT = mG.setRenderTarget.bind(mG);
        mG.setRenderTarget = (t, face = 0, mip = 0) => {
            if (t) mG.initRenderTarget(t);
            origSetRT(t, face, mip);
        };
        mG.gl.NO_ERROR = 0;
        mG.gl.INVALID_FRAMEBUFFER_OPERATION = 0x0506;
        mG.gl.COLOR_BUFFER_BIT = 0x4000;
        mG.gl.NEAREST = 0x2600;
        mG.gl.READ_FRAMEBUFFER = 0x8CA8;
        mG.gl.DRAW_FRAMEBUFFER = 0x8CA9;
        mG.gl.COLOR_ATTACHMENT0 = 0x8CE0;
        mG.gl.createFramebuffer = () => ({fbo: true});
        mG.gl.deleteFramebuffer = () => {};
        mG.gl.bindFramebuffer = () => {};
        mG.gl.framebufferTextureLayer = () => {};
        mG.gl.getError = () => {
            getErrorCalls++;
            const err = glErrorCode;
            glErrorCode = 0;
            return err;
        };
        mG.gl.blitFramebuffer = () => {
            blitCalls++;
            if (failMip1 && blitCalls === 2) glErrorCode = mG.gl.INVALID_FRAMEBUFFER_OPERATION;
        };
        const planG = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'keep', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const rG = createReflections({renderer: mG, scene: new THREE.Scene(), plan: planG, sum: {settled: true}, size: 64});
        rG.apply();
        for (let s = 0; s < 100 && !rG.settled; s++) rG.step({still: true});
        const oldTex = rG.texture;
        const oldDepth = rG.stats().allocatedLayers;
        assert.equal(oldDepth, 3);
        assert.equal(rG.places[1].ready, true);

        // Normal warm capture must NOT call gl.getError!
        const errsBeforeNormal = getErrorCalls;
        rG.request('immediate');
        for (let s = 0; s < 100 && !rG.settled; s++) rG.step({still: true});
        assert.equal(getErrorCalls, errsBeforeNormal, 'normal capture must never call gl.getError');
        const oldKeepLayer = rG.places[1].layer;

        // Grow to 6 places -> needs 7 layers -> mip 1 sets GL error WITHOUT throwing!
        for (let k = 1; k < 5; k++) {
            planG.buildings[0].rooms.push({id: `rm${k}`, level: 'L1', polygon: [[k * 15, 0], [k * 15 + 10, 0], [k * 15 + 10, 10], [k * 15, 10]]});
        }
        rG.apply();
        const errCallsBeforeGrow = getErrorCalls;
        blitCalls = 0;
        rG.step({still: true});
        const errCallsDuringGrow = getErrorCalls - errCallsBeforeGrow;
        assert.ok(blitCalls >= 2, `expected blits to run, got ${blitCalls}`);
        assert.ok(errCallsDuringGrow <= 2, `getError must be called once for drain + once after step (not per blit), got ${errCallsDuringGrow}`);
        assert.equal(rG.texture, oldTex, 'non-throwing GL error mid-growth keeps old array bound');
        assert.equal(rG.stats().allocatedLayers, oldDepth, 'old array depth kept after non-throwing GL error');
        assert.equal(rG.places[1].ready, true, 'ready room keeps its picture');
        assert.equal(rG.places[1].layer, oldKeepLayer, 'ready room keeps its old layer');
        assert.ok(rG.stats().growthErrors >= 1, 'growthErrors counted');
        assert.equal(rG.settled, true, 'failed growth settles until next request()');
        assert.equal(rG.step({still: true}), false, 'does not retry before next request()');

        // Next request() clears error and recovers!
        failMip1 = false;
        rG.request('immediate');
        for (let s = 0; s < 300 && !rG.settled; s++) rG.step({still: true});
        assert.equal(rG.settled, true, 'recovers after next request()');
        assert.equal(rG.stats().allocatedLayers, 7, 'grown to 7 layers after recovery');
        assert.notEqual(rG.texture, oldTex, 'new array published on recovery');
        rG.dispose();
    });

    // Must 1b: Non-throwing GL error on FIRST allocation -> surfaces keep fallback, stats() counts it,
    //          nothing captured into bad target, later request() recovers!
    await r4Check('Must 1b non-throwing GL error on first allocation', async () => {
        const mF = makeSimpleMockRenderer();
        let failFirstAlloc = true, glErrorCode = 0, faceRenders = 0;
        mF.gl.NO_ERROR = 0;
        mF.gl.INVALID_FRAMEBUFFER_OPERATION = 0x0506;
        mF.gl.getError = () => {
            const err = glErrorCode;
            glErrorCode = 0;
            return err;
        };
        const origSetRT = mF.setRenderTarget.bind(mF);
        mF.setRenderTarget = (t, face = 0, mip = 0) => {
            origSetRT(t, face, mip);
            if (failFirstAlloc && t && mip === 1) glErrorCode = mF.gl.INVALID_FRAMEBUFFER_OPERATION;
        };
        mF.onRender = sc => { if (sc?.name === 'baked-refl-capture' || sc?.name === '') faceRenders++; };
        const planF = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const rF = createReflections({renderer: mF, scene: new THREE.Scene(), plan: planF, sum: {settled: true}, size: 64});
        rF.apply();
        assert.equal(rF.texture, null, 'failed first allocation publishes no bad array texture');
        assert.equal(rF.stats().allocatedLayers, 0, 'allocatedLayers stays 0 on failed first allocation');
        assert.ok(rF.stats().growthErrors >= 1, 'stats() counts first allocation failure');
        assert.equal(rF.uniforms.bakedPlaceCentre.value[1].w, -1, 'surfaces keep fallback layer -1');
        assert.equal(rF.uniforms.bakedPlaceAvg.value[1].w, 0, 'surfaces keep fallback avg flag 0');
        assert.equal(rF.step({still: true}), false, 'nothing captured into bad target');
        assert.equal(faceRenders, 0, 'zero face renders on failed first allocation');
        assert.equal(rF.settled, true, 'waits for next request()');

        // Later request() clears fault and recovers!
        failFirstAlloc = false;
        rF.request('immediate');
        for (let s = 0; s < 100 && !rF.settled; s++) rF.step({still: true});
        assert.equal(rF.settled, true, 'first allocation recovers on later request()');
        assert.ok(rF.texture !== null && rF.stats().allocatedLayers === 3, 'valid array allocated on recovery');
        assert.ok(rF.places[1].ready && rF.stats().captures >= 1, 'captured cleanly after recovery');
        rF.dispose();
    });

    // Must 1c: Null framebuffer handle (both during first allocation and during growth blit)
    await r4Check('Must 1c null framebuffer handle', async () => {
        // 1c-i: Null framebuffer handle returned by createFramebuffer during growth blit
        const mNull = makeSimpleMockRenderer();
        let allowFbo = false, blitRan = 0;
        const propMap = new WeakMap();
        const ensureProps = obj => {
            let p = propMap.get(obj);
            if (!p) { p = {}; propMap.set(obj, p); }
            return p;
        };
        mNull.properties = {get: ensureProps};
        mNull.initRenderTarget = rt => {
            if (!rt) return;
            ensureProps(rt).__webglFramebuffer = [{fbo: 1}, {fbo: 2}];
            if (rt.texture) ensureProps(rt.texture).__webglTexture = {tex: rt.depth || 1};
        };
        const origSetRT = mNull.setRenderTarget.bind(mNull);
        mNull.setRenderTarget = (t, face = 0, mip = 0) => {
            if (t) mNull.initRenderTarget(t);
            origSetRT(t, face, mip);
        };
        mNull.gl.NO_ERROR = 0;
        mNull.gl.COLOR_BUFFER_BIT = 0x4000;
        mNull.gl.NEAREST = 0x2600;
        mNull.gl.READ_FRAMEBUFFER = 0x8CA8;
        mNull.gl.DRAW_FRAMEBUFFER = 0x8CA9;
        mNull.gl.COLOR_ATTACHMENT0 = 0x8CE0;
        mNull.gl.getError = () => 0;
        mNull.gl.createFramebuffer = () => allowFbo ? {fbo: true} : null;
        mNull.gl.deleteFramebuffer = () => {};
        mNull.gl.bindFramebuffer = () => {};
        mNull.gl.framebufferTextureLayer = () => {};
        mNull.gl.blitFramebuffer = () => { blitRan++; };

        const planN = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'keep', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const rN = createReflections({renderer: mNull, scene: new THREE.Scene(), plan: planN, sum: {settled: true}, size: 64});
        rN.apply();
        for (let s = 0; s < 100 && !rN.settled; s++) rN.step({still: true});
        const oldTex = rN.texture;
        assert.equal(rN.stats().allocatedLayers, 3);
        for (let k = 1; k < 5; k++) {
            planN.buildings[0].rooms.push({id: `rm${k}`, level: 'L1', polygon: [[k * 15, 0], [k * 15 + 10, 0], [k * 15 + 10, 10], [k * 15, 10]]});
        }
        rN.apply();
        rN.step({still: true});
        assert.equal(blitRan, 0, 'must NOT blit when createFramebuffer returns null');
        assert.equal(rN.texture, oldTex, 'null framebuffer keeps old array bound');
        assert.equal(rN.stats().allocatedLayers, 3, 'null framebuffer keeps old depth');
        assert.ok(rN.stats().growthErrors >= 1, 'null framebuffer counted in growthErrors');
        allowFbo = true;
        rN.request('immediate');
        for (let s = 0; s < 300 && !rN.settled; s++) rN.step({still: true});
        assert.equal(rN.stats().allocatedLayers, 7, 'recovers once createFramebuffer succeeds');

        // A larger array that cannot be allocated, twice: the step that retries must stop there,
        // not warm or draw for the array that is too small.
        const goodTex = rN.texture;
        let failAlloc = true, code = 0;
        mNull.gl.NO_ERROR = 0;
        mNull.gl.getError = () => { const c = code; code = 0; return c; };
        const setRT = mNull.setRenderTarget.bind(mNull);
        mNull.setRenderTarget = (t, face = 0, mip = 0) => {
            setRT(t, face, mip);
            if (failAlloc && t?.depth > 7) code = 0x0506;
        };
        for (let k = 5; k < 8; k++) {
            planN.buildings[0].rooms.push({id: `rm${k}`, level: 'L1', polygon: [[k * 15, 0], [k * 15 + 10, 0], [k * 15 + 10, 10], [k * 15, 10]]});
        }
        rN.apply();
        const errorsBefore = rN.stats().growthErrors;
        rN.request('immediate');
        assert.equal(rN.step({still: true}), false, 'a failed retry does no capture work in the same step');
        assert.equal(rN.stats().growthErrors, errorsBefore + 1, 'one retry per request');
        assert.equal(rN.texture, goodTex, 'failed retry keeps the old array bound');
        failAlloc = false;
        rN.request('immediate');
        for (let s = 0; s < 400 && !rN.settled; s++) rN.step({still: true});
        assert.equal(rN.stats().allocatedLayers, 10, 'recovers once the allocation succeeds');
        planN.buildings[0].rooms.length = 5;   // the case below uses the five rooms
        assert.ok(blitRan > 0, 'blitted after framebuffer creation succeeded');
        rN.dispose();

        // 1c-ii: Null __webglFramebuffer handle on first allocation (real renderer properties path)
        const mNullAlloc = makeSimpleMockRenderer();
        let allocFboNull = true;
        const pMap2 = new WeakMap();
        const getP2 = obj => { let p = pMap2.get(obj); if (!p) { p = {}; pMap2.set(obj, p); } return p; };
        mNullAlloc.properties = {get: getP2};
        const origSetRT2 = mNullAlloc.setRenderTarget.bind(mNullAlloc);
        mNullAlloc.setRenderTarget = (t, face = 0, mip = 0) => {
            if (t) {
                getP2(t).__webglFramebuffer = allocFboNull ? [null, null] : [{fbo: 1}, {fbo: 2}];
                if (t.texture) getP2(t.texture).__webglTexture = {tex: 1};
            }
            origSetRT2(t, face, mip);
        };
        mNullAlloc.gl.NO_ERROR = 0;
        mNullAlloc.gl.getError = () => 0;
        const rNA = createReflections({renderer: mNullAlloc, scene: new THREE.Scene(), plan: planN, sum: {settled: true}, size: 64});
        rNA.apply();
        assert.equal(rNA.texture, null, 'null __webglFramebuffer fails first allocation');
        assert.equal(rNA.stats().allocatedLayers, 0, 'allocatedLayers 0 on null __webglFramebuffer');
        assert.ok(rNA.stats().growthErrors >= 1, 'growthErrors counted on null __webglFramebuffer');
        assert.equal(rNA.step({still: true}), false, 'nothing captured when allocation failed');
        allocFboNull = false;
        rNA.request('immediate');
        for (let s = 0; s < 300 && !rNA.settled; s++) rNA.step({still: true});
        assert.ok(rNA.texture !== null && rNA.stats().allocatedLayers === 7, 'recovers after null __webglFramebuffer clears');
        rNA.dispose();
    });

    // Must 1d: MAX_ARRAY_TEXTURE_LAYERS = 256 with 256 needed places -> caps to 255 needed + 1 spare = 256 layers,
    //          smallest rich area room overflows to yard (slot 0), never asks for 257 layers!
    await r4Check('Must 1d MAX_ARRAY_TEXTURE_LAYERS 256 with 256 needed places', async () => {
        const FT = 0.3048;
        const m256 = makeSimpleMockRenderer();
        m256.gl.MAX_ARRAY_TEXTURE_LAYERS = 0x88FF;
        m256.gl.MAX_UNIFORM_BLOCK_SIZE = 0x8A30;
        let maxDepthSeen = 0;
        const origSetRT = m256.setRenderTarget.bind(m256);
        m256.setRenderTarget = (t, face = 0, mip = 0) => {
            if (t?.isWebGLArrayRenderTarget && t.depth > maxDepthSeen) maxDepthSeen = t.depth;
            origSetRT(t, face, mip);
        };
        m256.gl.getParameter = k => {
            if (k === 0x88FF) return 256;
            if (k === 0x8A30) return 65536; // plenty of UBO slots so array layer limit is the constraint!
            return [0, 0, 100, 100];
        };
        const rooms = Array.from({length: 255}, (_, i) => {
            const x = (i % 20) * 14, y = Math.floor(i / 20) * 14;
            return {id: `rm${i}`, level: 'L1', polygon: [[x, y], [x + 10, y], [x + 10, y + 10], [x, y + 10]]};
        });
        const plan256 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}], rooms}]};
        const sc = new THREE.Scene();
        const rMat = new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9});
        // Yard exterior rich surface (1) + 255 room rich surfaces = 256 needed places! rm7 has smallest rich area.
        const addRich = (xFt, zFt, area) => {
            const side = Math.sqrt(area);
            const g = new THREE.PlaneGeometry(side, side);
            g.setAttribute('uv3', g.attributes.uv.clone());
            g.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(g.attributes.position.count).fill(0), 1));
            const mesh = new THREE.Mesh(g, rMat);
            mesh.position.set(xFt * FT, 1, zFt * FT);
            sc.add(mesh);
        };
        addRich(-20, 20, 1.0);
        for (let i = 0; i < 255; i++) {
            const x = (i % 20) * 14 + 5, y = Math.floor(i / 20) * 14 + 5;
            addRich(x, -y, i === 7 ? 0.04 : 2.0 + i * 0.01);
        }
        const r = createReflections({renderer: m256, scene: sc, plan: plan256, sum: {settled: true}, size: 32});
        const f = createBakedFrame({renderer: {}, scene: sc, plan: plan256, manifest: {page: 32, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: r});
        r.apply(f);
        await f.apply();
        assert.ok(maxDepthSeen <= 256, `must NEVER ask for more than 256 array layers, asked for ${maxDepthSeen}`);
        assert.equal(r.stats().allocatedLayers, 256, 'allocatedLayers capped at 256 (255 needed + 1 spare)');
        assert.equal(r.stats().neededPlaces, 255, 'neededPlaces capped at 255 so spare layer fits in 256');
        assert.equal(r.stats().overflowPlaces, 1, '256th needed place overflows to yard');
        const rm7 = r.places.find(p => p.roomId === 'rm7');
        assert.equal(rm7.slot, 0, 'smallest rich area room (rm7) uses yard slot 0');
        assert.equal(rm7.needed, false, 'overflowed room does not allocate its own layer');
        f.dispose(); r.dispose(); rMat.dispose();
    });

    // Must 2: 100 plant refreshes without a new frame -> number of warmup records, keys and queued items stay flat!
    await r4Check('Must 2 100 plant refreshes flat warmup state', async () => {
        const planP = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const sc = new THREE.Scene();
        const wallGeo = new THREE.PlaneGeometry(1, 1);
        wallGeo.setAttribute('uv3', wallGeo.attributes.uv.clone());
        wallGeo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(wallGeo.attributes.position.count).fill(0), 1));
        const metal = new THREE.Mesh(wallGeo, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
        metal.position.set(5 * 0.3048, 1, -5 * 0.3048);
        sc.add(metal);
        const ptex = makeDataTexture(2, 2, () => [0, 180, 0]);
        let currentCard = makeR4PlantCard(5, 5, 'plant_0', ptex);
        sc.add(currentCard.mesh);

        const progByKey = new Map();
        const mockP = makeSimpleMockRenderer();
        mockP.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const mesh of meshes) {
                const mat = opts.materials?.get(mesh) || mesh.material;
                const k = mat.customProgramCacheKey?.() || mat.name;
                opts.onProgramKey?.(mesh, mat, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                const prog = {usedTimes: 1, program: {}, isReady: () => true, getUniforms() {}};
                progByKey.set(k, prog);
                yield prog;
            }
        };
        const rP = createReflections({renderer: mockP, scene: sc, plan: planP, sum: {settled: true}, size: 64});
        const fP = createBakedFrame({renderer: {}, scene: sc, plan: planP, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rP});
        rP.apply(fP);
        await fP.apply();
        for (let s = 0; s < 100 && !rP.settled; s++) rP.step({still: true});
        const baseline = rP.stats();
        assert.equal(typeof baseline.warmupTargets, 'number', 'stats() exposes warmupTargets');
        assert.equal(typeof baseline.warmupPrograms, 'number', 'stats() exposes warmupPrograms');
        assert.equal(typeof baseline.warmupQueued, 'number', 'stats() exposes warmupQueued');

        for (let i = 1; i <= 100; i++) {
            sc.remove(currentCard.mesh);
            currentCard.geo.dispose();
            currentCard.mat.dispose();
            currentCard = makeR4PlantCard(5, 5, `plant_${i}`, ptex);
            sc.add(currentCard.mesh);
            fP.refreshPlants();
            rP.request('immediate');
            for (let s = 0; s < 50 && !rP.settled; s++) rP.step({still: true});
        }
        const after = rP.stats();
        assert.equal(after.warmupTargets, baseline.warmupTargets, `warmupTargets grew: ${baseline.warmupTargets} -> ${after.warmupTargets}`);
        assert.equal(after.warmupPrograms, baseline.warmupPrograms, `warmupPrograms grew: ${baseline.warmupPrograms} -> ${after.warmupPrograms}`);
        assert.equal(after.warmupQueued, 0, `warmupQueued not empty: ${after.warmupQueued}`);
        assert.equal(after.warmupPending, 0, `warmupPending not empty: ${after.warmupPending}`);
        assert.equal(after.warmupDrawQueued, 0, `warmupDrawQueued not empty: ${after.warmupDrawQueued}`);
        fP.dispose(); rP.dispose(); currentCard.geo.dispose(); currentCard.mat.dispose(); ptex.dispose();
    });

    // Must 3: Card replaced by one with same shader parameters after its program was destroyed ->
    //         submitted again, no face draws it before ready, shared live mesh warmed again too;
    //         while a program that is alive and shared is NOT compiled again!
    await r4Check('Must 3 destroyed shared program re-warmed, alive shared program reused', async () => {
        const plan3 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const sc = new THREE.Scene();
        const wallGeo = new THREE.PlaneGeometry(1, 1);
        wallGeo.setAttribute('uv3', wallGeo.attributes.uv.clone());
        wallGeo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(wallGeo.attributes.position.count).fill(0), 1));
        const metal = new THREE.Mesh(wallGeo, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
        metal.position.set(5 * 0.3048, 1, -5 * 0.3048);
        sc.add(metal);
        const ptex = makeDataTexture(2, 2, () => [0, 180, 0]);
        const cardA = makeR4PlantCard(4, 5, 'card_A', ptex);
        const cardB = makeR4PlantCard(6, 5, 'card_B', ptex);
        sc.add(cardA.mesh, cardB.mesh);

        let plantLinkReady = true;
        let plantCompiles = 0;
        let currentPlantProg = null;
        let faceDrawsWhilePlantCold = 0;
        const mock3 = makeSimpleMockRenderer();
        mock3.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const mesh of meshes) {
                const mat = opts.materials?.get(mesh) || mesh.material;
                const k = mat.userData?.bakedPlant ? 'shared-plant-key' : mat.name;
                opts.onProgramKey?.(mesh, mat, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                if (k === 'shared-plant-key') {
                    plantCompiles++;
                    currentPlantProg = {
                        usedTimes: 2,
                        program: {id: plantCompiles},
                        isReady: () => plantLinkReady,
                        getUniforms() {},
                    };
                    yield currentPlantProg;
                } else {
                    yield {usedTimes: 1, program: {}, isReady: () => true, getUniforms() {}};
                }
            }
        };
        const origR = mock3.render.bind(mock3);
        mock3.render = (sceneArg, camArg) => {
            if (sceneArg?.name === 'baked-refl-capture') {
                for (const c of sceneArg.children) {
                    if (c.material?.userData?.bakedPlant && !plantLinkReady) faceDrawsWhilePlantCold++;
                }
            }
            origR(sceneArg, camArg);
        };
        const r3 = createReflections({renderer: mock3, scene: sc, plan: plan3, sum: {settled: true}, size: 64});
        const f3 = createBakedFrame({renderer: {}, scene: sc, plan: plan3, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: r3});
        r3.apply(f3);
        await f3.apply();
        for (let s = 0; s < 100 && !r3.settled; s++) r3.step({still: true});
        assert.equal(plantCompiles, 1, 'initial compile of shared plant key');

        // Case A: Alive & shared program -> replace cardA with cardA2 (same key, program still alive: usedTimes=1) -> NO recompile!
        const cardA2 = makeR4PlantCard(4, 5, 'card_A2', ptex);
        sc.remove(cardA.mesh);
        sc.add(cardA2.mesh);
        f3.refreshPlants();
        r3.request('immediate');
        for (let s = 0; s < 100 && !r3.settled; s++) r3.step({still: true});
        assert.equal(plantCompiles, 1, 'alive shared program must NOT be compiled again');

        // Case B: Destroy the shared plant program (usedTimes = 0, program = undefined), replace cardA2 with cardA3 (same key)!
        // Hold new link pending -> MUST resubmit, ZERO face draws of cardA3 or live cardB before ready!
        currentPlantProg.usedTimes = 0;
        currentPlantProg.program = undefined;
        plantLinkReady = false;
        const cardA3 = makeR4PlantCard(4, 5, 'card_A3', ptex);
        sc.remove(cardA2.mesh);
        sc.add(cardA3.mesh);
        f3.refreshPlants();
        r3.request('immediate');
        for (let s = 0; s < 5; s++) r3.step({still: true});
        assert.equal(plantCompiles, 2, 'destroyed shared program MUST be submitted again');
        assert.equal(faceDrawsWhilePlantCold, 0, 'neither replacement nor shared live mesh may draw in a face before ready');

        // Release link -> settles and both cardA3 and live cardB draw in faces!
        plantLinkReady = true;
        const drawnPlantProxies = new Set();
        mock3.render = (sceneArg, camArg) => {
            if (sceneArg?.name === 'baked-refl-capture') {
                for (const c of sceneArg.children) {
                    if (c.material?.userData?.bakedPlant) drawnPlantProxies.add(c);
                }
            }
            origR(sceneArg, camArg);
        };
        for (let s = 0; s < 100 && !r3.settled; s++) r3.step({still: true});
        assert.equal(r3.settled, true);
        assert.equal(drawnPlantProxies.size, 2, `both replacement cardA3 and live shared cardB must warm and draw (got ${drawnPlantProxies.size})`);
        f3.dispose(); r3.dispose();
        cardA.geo.dispose(); cardA.mat.dispose();
        cardA2.geo.dispose(); cardA2.mat.dispose();
        cardA3.geo.dispose(); cardA3.mat.dispose();
        cardB.geo.dispose(); cardB.mat.dispose();
        ptex.dispose();
    });

    // Should 1: Transparent double-sided card: back linked, front held -> NO scratch draw;
    //           both linked -> ONE scratch draw; front timed out -> ZERO scratch draws & card not in any face!
    await r4Check('Should 1 wait for all variants before scratch draw', async () => {
        const runVariantCase = async ({timeOutFront}) => {
            const planS1 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
                rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
            const sc = new THREE.Scene();
            const wallGeo = new THREE.PlaneGeometry(1, 1);
            wallGeo.setAttribute('uv3', wallGeo.attributes.uv.clone());
            wallGeo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(wallGeo.attributes.position.count).fill(0), 1));
            const metal = new THREE.Mesh(wallGeo, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
            metal.position.set(5 * 0.3048, 1, -5 * 0.3048);
            sc.add(metal);
            const ptex = makeDataTexture(2, 2, () => [0, 180, 0]);
            const card = makeR4PlantCard(5, 5, 'double_trans_card', ptex, {
                transparent: true, side: THREE.DoubleSide, forceSinglePass: false,
            });
            sc.add(card.mesh);

            let nowMs = 1000;
            let backReady = true, frontReady = false;
            let cardScratchDraws = 0, cardFaceDraws = 0;
            const mockS1 = makeSimpleMockRenderer();
            mockS1.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
                for (const mesh of meshes) {
                    const mat = opts.materials?.get(mesh) || mesh.material;
                    if (mat.userData?.bakedPlant && mat.transparent && mat.side === THREE.DoubleSide && !mat.forceSinglePass) {
                        const kBack = 'plant-back';
                        const kFront = 'plant-front';
                        opts.onProgramKey?.(mesh, mat, kBack);
                        if (!opts.programKeys?.has(kBack)) {
                            opts.programKeys?.add(kBack);
                            yield {usedTimes: 1, program: {}, isReady: () => backReady, getUniforms() {}};
                        }
                        opts.onProgramKey?.(mesh, mat, kFront);
                        if (!opts.programKeys?.has(kFront)) {
                            opts.programKeys?.add(kFront);
                            yield {usedTimes: 1, program: {}, isReady: () => frontReady, getUniforms() {}};
                        }
                    } else {
                        const k = mat.name;
                        opts.onProgramKey?.(mesh, mat, k);
                        if (!opts.programKeys?.has(k)) {
                            opts.programKeys?.add(k);
                            yield {usedTimes: 1, program: {}, isReady: () => true, getUniforms() {}};
                        }
                    }
                }
            };
            const origR = mockS1.render.bind(mockS1);
            mockS1.render = (sceneArg, camArg) => {
                if (sceneArg?.name === 'baked-refl-warm') {
                    for (const c of sceneArg.children) {
                        if (c.material?.userData?.bakedPlant) cardScratchDraws++;
                    }
                } else if (sceneArg?.name === 'baked-refl-capture') {
                    for (const c of sceneArg.children) {
                        if (c.material?.userData?.bakedPlant) cardFaceDraws++;
                    }
                }
                origR(sceneArg, camArg);
            };
            const rS1 = createReflections({renderer: mockS1, scene: sc, plan: planS1, sum: {settled: true}, size: 64, clock: () => nowMs});
            const fS1 = createBakedFrame({renderer: {}, scene: sc, plan: planS1, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rS1});
            rS1.apply(fS1);
            await fS1.apply();

            // Step while backReady=true and frontReady=false (stay well below 20s timeout)
            for (let s = 0; s < 30; s++) {
                nowMs += 16;
                rS1.step({still: true});
            }
            const scratchWhileFrontHeld = cardScratchDraws;
            const faceWhileFrontHeld = cardFaceDraws;

            if (!timeOutFront) {
                frontReady = true;
                for (let s = 0; s < 100 && !rS1.settled; s++) { nowMs += 16; rS1.step({still: true}); }
            } else {
                for (let s = 0; s < 2000 && !rS1.settled; s++) { nowMs += 16; rS1.step({still: true}); }
            }
            const res = {
                settled: rS1.settled,
                scratchWhileFrontHeld,
                faceWhileFrontHeld,
                totalScratchDraws: cardScratchDraws,
                totalFaceDraws: cardFaceDraws,
            };
            fS1.dispose(); rS1.dispose(); card.geo.dispose(); card.mat.dispose(); ptex.dispose();
            return res;
        };

        const both = await runVariantCase({timeOutFront: false});
        assert.equal(both.scratchWhileFrontHeld, 0, `back linked + front held must do ZERO scratch draws, got ${both.scratchWhileFrontHeld}`);
        assert.equal(both.faceWhileFrontHeld, 0, 'card must not draw in any face while front is held');
        assert.equal(both.settled, true);
        assert.equal(both.totalScratchDraws, 1, `both linked must do ONE scratch draw, got ${both.totalScratchDraws}`);
        assert.ok(both.totalFaceDraws >= 1, 'card draws in capture faces once both variants linked and scratch-drawn');

        const timedOut = await runVariantCase({timeOutFront: true});
        assert.equal(timedOut.scratchWhileFrontHeld, 0, 'no scratch draw while held');
        assert.equal(timedOut.settled, true);
        assert.equal(timedOut.totalScratchDraws, 0, `front timed out must do ZERO scratch draws, got ${timedOut.totalScratchDraws}`);
        assert.equal(timedOut.totalFaceDraws, 0, `front timed out card must NOT be in any face, got ${timedOut.totalFaceDraws}`);

        // Sub-case: material changes between submission and scratch draw -> old draw skipped, new material queued!
        {
            const planSwap = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
                rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
            const sc = new THREE.Scene();
            const wallGeo = new THREE.PlaneGeometry(1, 1);
            wallGeo.setAttribute('uv3', wallGeo.attributes.uv.clone());
            wallGeo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(wallGeo.attributes.position.count).fill(0), 1));
            const metal = new THREE.Mesh(wallGeo, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
            metal.position.set(5 * 0.3048, 1, -5 * 0.3048);
            sc.add(metal);
            const ptex = makeDataTexture(2, 2, () => [0, 180, 0]);
            const card = makeR4PlantCard(5, 5, 'swap_card_1', ptex);
            sc.add(card.mesh);

            let cardReady = false;
            const scratchDrawnNames = [];
            const mockSw = makeSimpleMockRenderer();
            mockSw.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
                for (const mesh of meshes) {
                    const mat = opts.materials?.get(mesh) || mesh.material;
                    const k = mat.name;
                    opts.onProgramKey?.(mesh, mat, k);
                    if (!opts.programKeys?.has(k)) {
                        opts.programKeys?.add(k);
                        const isCard1 = k.includes('swap_card_1');
                        yield {usedTimes: 1, program: {}, isReady: () => isCard1 ? cardReady : true, getUniforms() {}};
                    }
                }
            };
            const origR = mockSw.render.bind(mockSw);
            mockSw.render = (sceneArg, camArg) => {
                if (sceneArg?.name === 'baked-refl-warm') {
                    for (const c of sceneArg.children) {
                        if (c.material?.userData?.bakedPlant) scratchDrawnNames.push(c.material.name);
                    }
                }
                origR(sceneArg, camArg);
            };
            const rSw = createReflections({renderer: mockSw, scene: sc, plan: planSwap, sum: {settled: true}, size: 64});
            const fSw = createBakedFrame({renderer: {}, scene: sc, plan: planSwap, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: rSw});
            rSw.apply(fSw);
            await fSw.apply();
            // Advance until swap_card_1 is submitted and linking
            for (let s = 0; s < 15; s++) rSw.step({still: true});
            assert.equal(scratchDrawnNames.length, 0, 'swap_card_1 not scratch-drawn while linking');

            // Swap card material to swap_card_2 BEFORE swap_card_1's scratch draw runs!
            const pmat2 = new THREE.MeshStandardMaterial({name: 'swap_card_2', map: ptex, alphaTest: 0.5});
            pmat2.userData.seasonFoliage = 'card';
            card.mesh.material = pmat2;
            fSw.refreshPlants();
            cardReady = true;
            for (let s = 0; s < 100 && !rSw.settled; s++) rSw.step({still: true});
            assert.equal(rSw.settled, true);
            assert.ok(scratchDrawnNames.every(n => !n.includes('swap_card_1')), `stale swap_card_1 must NOT be scratch-drawn, got ${scratchDrawnNames}`);
            assert.ok(scratchDrawnNames.some(n => n.includes('swap_card_2')), `replacement swap_card_2 must be scratch-drawn, got ${scratchDrawnNames}`);
            fSw.dispose(); rSw.dispose(); card.geo.dispose(); card.mat.dispose(); pmat2.dispose(); ptex.dispose();
        }
    });

    // Round 5: replacing every card that uses a timed-out shader must not start its 20 s wait again.
    await r4Check('Round 5 timed-out key survives replacing all its users', async () => {
        const plan5 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
        const sc = new THREE.Scene();
        const wallGeo = new THREE.PlaneGeometry(1, 1);
        wallGeo.setAttribute('uv3', wallGeo.attributes.uv.clone());
        wallGeo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(wallGeo.attributes.position.count).fill(0), 1));
        const metal = new THREE.Mesh(wallGeo, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
        metal.position.set(5 * 0.3048, 1, -5 * 0.3048);
        sc.add(metal);
        const ptex = makeDataTexture(2, 2, () => [0, 180, 0]);
        let cards = [makeR4PlantCard(4, 5, 'old_a', ptex), makeR4PlantCard(6, 5, 'old_b', ptex)];
        for (const c of cards) sc.add(c.mesh);

        let nowMs = 1000, plantSubmits = 0, plantReady = false, plantFaceDraws = 0;
        const mock5 = makeSimpleMockRenderer();
        mock5.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
            for (const mesh of meshes) {
                const mat = opts.materials?.get(mesh) || mesh.material;
                const plant = Boolean(mat.userData?.bakedPlant);
                const k = plant ? 'stuck-plant-key' : mat.name;
                opts.onProgramKey?.(mesh, mat, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                if (plant) plantSubmits++;
                yield {usedTimes: 1, program: {}, isReady: () => plant ? plantReady : true, getUniforms() {}};
            }
        };
        const origR = mock5.render.bind(mock5);
        mock5.render = (sceneArg, camArg) => {
            if (sceneArg?.name === 'baked-refl-capture') {
                plantFaceDraws += sceneArg.children.filter(c => c.material?.userData?.bakedPlant).length;
            }
            origR(sceneArg, camArg);
        };
        const r5 = createReflections({renderer: mock5, scene: sc, plan: plan5, sum: {settled: true}, size: 64, clock: () => nowMs});
        const f5 = createBakedFrame({renderer: {}, scene: sc, plan: plan5, manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: r5});
        r5.apply(f5);
        await f5.apply();
        for (let s = 0; s < 2000 && !r5.settled; s++) { nowMs += 16; r5.step({still: true}); }
        assert.equal(r5.settled, true, 'captures finish after the link deadline');
        assert.equal(r5.stats().timedOutPrograms, 1);
        assert.equal(plantSubmits, 1);

        for (let round = 1; round <= 3; round++) {
            for (const c of cards) { sc.remove(c.mesh); c.geo.dispose(); c.mat.dispose(); }
            cards = [makeR4PlantCard(4, 5, `new_a_${round}`, ptex), makeR4PlantCard(6, 5, `new_b_${round}`, ptex)];
            for (const c of cards) sc.add(c.mesh);
            f5.refreshPlants();
            const before = r5.stats().captures;
            r5.request('immediate');
            const started = nowMs;
            for (let s = 0; s < 200 && !r5.settled; s++) { nowMs += 16; r5.step({still: true}); }
            assert.equal(r5.settled, true, `round ${round}: a plain request captures without a second wait`);
            assert.ok(r5.stats().captures > before, `round ${round}: capture ran`);
            assert.ok(nowMs - started < 5000, `round ${round}: took ${nowMs - started} ms`);
            assert.equal(plantSubmits, 1, `round ${round}: stuck shader not submitted again`);
        }
        assert.equal(plantFaceDraws, 0, 'cards with the stuck shader stay out of every face');

        // A new frame table tries the shader once more, and the cards come back.
        plantReady = true;
        r5.commitTable(r5.draftTable());
        r5.request('immediate');
        for (let s = 0; s < 200 && !r5.settled; s++) { nowMs += 16; r5.step({still: true}); }
        assert.equal(plantSubmits, 2, 'new frame retries the timed-out shader once');
        assert.ok(plantFaceDraws > 0, 'cards are drawn after the retry links');
        f5.dispose(); r5.dispose(); ptex.dispose();
        for (const c of cards) { c.geo.dispose(); c.mat.dispose(); }
    });

    if (r4Failures.length) throw new AggregateError(r4Failures);
}

console.log('Node reflection tests passed');
"""


GC_NODE_SCRIPT = r"""
const {createReflections} = await baked('reflections');
const {createBakedFrame} = await baked('frame');

assert.equal(typeof globalThis.gc, 'function', 'GC test requires node --expose-gc');

const makeTex = (r, g, b) => {
    const tex = new THREE.DataTexture(new Uint8Array([r, g, b, 255]), 1, 1, THREE.RGBAFormat);
    tex.needsUpdate = true;
    return tex;
};

const makePlant = (name, tex) => {
    const pg = new THREE.PlaneGeometry(1, 2);
    const vc = pg.attributes.position.count;
    const cr = new Float32Array(vc * 9);
    for (let i = 0; i < vc; i++) { cr[i * 9] = 0.5; cr[i * 9 + 4] = 0.5; cr[i * 9 + 8] = 1; }
    pg.setAttribute('plantCardCrown', new THREE.BufferAttribute(cr, 9));
    const pmat = new THREE.MeshStandardMaterial({name, map: tex, alphaTest: 0.5});
    pmat.userData.seasonFoliage = 'card';
    const mesh = new THREE.Mesh(pg, pmat);
    mesh.position.set(5 * 0.3048, 1.0, -5 * 0.3048);
    return mesh;
};

const mockR = {
    domElement: new EventTarget(),
    autoClear: true, localClippingEnabled: true, clippingPlanes: [],
    toneMapping: THREE.ACESFilmicToneMapping, xr: {enabled: false},
    shadowMap: {enabled: false, autoUpdate: true, needsUpdate: false},
    info: {autoReset: true, render: {frame: 1, calls: 0, triangles: 0, points: 0, lines: 0}},
    viewport: new THREE.Vector4(0, 0, 64, 64), scissor: new THREE.Vector4(0, 0, 64, 64),
    clearColor: new THREE.Color(), target: null, face: 0, mip: 0,
    state: {viewport() {}, scissor() {}, setScissorTest() {}, buffers: {color: {setMask() {}}}},
    gl: {
        FRAMEBUFFER: 1, FRAMEBUFFER_COMPLETE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
        MAX_ARRAY_TEXTURE_LAYERS: 5, MAX_TEXTURE_SIZE: 6, NO_ERROR: 0,
        getExtension: () => ({}), isContextLost: () => false,
        getParameter: k => k === 5 ? 256 : k === 6 ? 4096 : [0, 0, 64, 64],
        isEnabled: () => false, checkFramebufferStatus: () => 2, getError: () => 0,
    },
    getContext() { return this.gl; },
    getRenderTarget() { return this.target; },
    getActiveCubeFace() { return this.face; }, getActiveMipmapLevel() { return this.mip; },
    setRenderTarget(t, face = 0, mip = 0) { this.target = t; this.face = face; this.mip = mip; },
    getViewport(o) { return o.copy(this.viewport); }, getCurrentViewport(o) { return o.copy(this.viewport); },
    getScissor(o) { return o.copy(this.scissor); }, getScissorTest: () => false,
    setViewport() {}, setScissor() {}, setScissorTest() {},
    getClearColor(o) { return o.copy(this.clearColor); }, getClearAlpha: () => 1,
    setClearColor() {}, clear() {}, render() {},
    readRenderTargetPixels(_rt, _x, _y, _w, _h, out) { out.set([0.4, 0.4, 0.4, 1.0]); },
    createProgramWarmup: function* (meshes, _cam, _sc, opts) {
        if (opts.background) {
            for (const tex of opts.background) {
                const k = `bg:${tex.id}`;
                opts.onProgramKey?.({}, {}, k);
                if (opts.programKeys?.has(k)) continue;
                opts.programKeys?.add(k);
                yield {usedTimes: 1, program: {}, isReady: () => true, getUniforms() {}};
            }
        }
        for (const m of meshes) {
            const mat = opts.materials?.get(m) || m.material;
            const k = mat.customProgramCacheKey?.() || mat.name;
            opts.onProgramKey?.(m, mat, k);
            if (opts.programKeys?.has(k)) continue;
            opts.programKeys?.add(k);
            yield {usedTimes: 1, program: {}, isReady: () => true, getUniforms() {}};
        }
    },
};

const plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
    rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
const scene = new THREE.Scene();
const wg = new THREE.PlaneGeometry(1, 1);
wg.setAttribute('uv3', wg.attributes.uv.clone());
wg.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(wg.attributes.position.count).fill(0), 1));
const metal = new THREE.Mesh(wg, new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
metal.position.set(5 * 0.3048, 1, -5 * 0.3048);
scene.add(metal);

let currentSky = makeTex(80, 120, 220);
const refl = createReflections({renderer: mockR, scene, plan, sum: {settled: true}, size: 32, sky: () => currentSky});
const frame = createBakedFrame({renderer: {}, scene, plan, manifest: {page: 32, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: refl});
refl.apply(frame);
await frame.apply();

let weakProxy = null;
let weakMat = null;
let weakBg = new WeakRef(currentSky);

// Install card 1 in an inner scope so no local binding retains it after removal.
(() => {
    const tex1 = makeTex(0, 180, 0);
    const card1 = makePlant('retire_me', tex1);
    scene.add(card1);
    frame.refreshPlants();
    refl.request('immediate');
    for (let s = 0; s < 100 && !refl.settled; s++) refl.step({still: true});
    const proxy1 = frame.captureWarmupTargets().meshes.find(m => m.material?.userData?.bakedPlant);
    assert.ok(proxy1, 'found warmed plant proxy');
    weakProxy = new WeakRef(proxy1);
    weakMat = new WeakRef(proxy1.material);

    // Replace plant card AND replace background texture while store & frame stay alive!
    scene.remove(card1);
    card1.geometry.dispose();
    const tex2 = makeTex(0, 200, 0);
    const card2 = makePlant('replacement', tex2);
    scene.add(card2);
    currentSky = makeTex(200, 140, 80);
    frame.refreshPlants();
    refl.request('immediate');
    for (let s = 0; s < 100 && !refl.settled; s++) refl.step({still: true});
})();

for (let i = 0; i < 6; i++) {
    globalThis.gc();
    await new Promise(r => setTimeout(r, 10));
}

assert.equal(weakProxy.deref(), undefined, 'retired plant proxy MUST be garbage-collected while store lives');
assert.equal(weakMat.deref(), undefined, 'retired plant material MUST be garbage-collected while store lives');
assert.equal(weakBg.deref(), undefined, 'replaced background texture MUST be garbage-collected while store lives');

frame.dispose();
refl.dispose();

// A utility pass that times out turns captures off; the store must not keep the scene of that moment alive.
{
    for (const child of [...scene.children]) if (child !== metal) scene.remove(child);   // the first case's card
    let nowMs = 1000;
    const abortR = Object.create(mockR);
    abortR.domElement = new EventTarget();
    abortR.createProgramWarmup = function* (meshes, _cam, _sc, opts) {
        for (const tex of opts.background || []) {
            const k = `bg:${tex.id}`;
            opts.onProgramKey?.({}, {}, k);
            if (opts.programKeys?.has(k)) continue;
            yield {usedTimes: 1, program: {}, isReady: () => true, getUniforms() {}};
        }
        for (const m of meshes) {
            const mat = opts.materials?.get(m) || m.material;
            const k = mat.customProgramCacheKey?.() || mat.name;
            opts.onProgramKey?.(m, mat, k);
            if (opts.programKeys?.has(k)) continue;
            const linked = mat.name !== 'baked-refl-fold';   // the closure must not hold the material
            yield {usedTimes: 1, program: {}, isReady: () => linked, getUniforms() {}};
        }
    };
    currentSky = makeTex(10, 20, 30);
    const refl2 = createReflections({renderer: abortR, scene, plan, sum: {settled: true}, size: 32, sky: () => currentSky, clock: () => nowMs});
    const frame2 = createBakedFrame({renderer: {}, scene, plan, manifest: {page: 32, pages: 1}, sum: {texture: new THREE.DataArrayTexture(), settled: true}, reflections: refl2});
    refl2.apply(frame2);
    let proxyRef = null, matRef = null;
    const skyRef = new WeakRef(currentSky);
    const card = makePlant('abort_card', makeTex(0, 90, 0));
    await (async () => {
        scene.add(card);
        await frame2.apply();
        refl2.request('immediate');
        for (let s = 0; s < 2000; s++) { nowMs += 16; if (!refl2.step({still: true})) break; }
        assert.equal(refl2.stats().utilityTimedOut, true, 'utility pass timed out');
        const proxy = frame2.captureWarmupTargets().meshes.find(m => m.material?.userData?.bakedPlant);
        proxyRef = new WeakRef(proxy);
        matRef = new WeakRef(proxy.material);
    })();
    (() => {
        scene.remove(card);
        scene.add(makePlant('abort_replacement', makeTex(0, 91, 0)));
        currentSky = makeTex(11, 21, 31);
        frame2.refreshPlants();
        refl2.request('immediate');
        assert.equal(refl2.step({still: true}), false, 'captures stay off');
    })();
    for (let i = 0; i < 6; i++) {
        globalThis.gc();
        await new Promise(r => setTimeout(r, 10));
    }
    assert.equal(proxyRef.deref(), undefined, 'after an abort the retired plant proxy MUST be collected');
    assert.equal(matRef.deref(), undefined, 'after an abort the retired plant material MUST be collected');
    assert.equal(skyRef.deref(), undefined, 'after an abort the replaced sky MUST be collected');
    frame2.dispose();
    refl2.dispose();
}
console.log('Node GC weak-ref reflection tests passed');
"""


def run_node_gc():
    node = shutil.which('node')
    assert node, 'node is required for GC weak-ref test'
    paths = []
    try:
        for suffix, content in (('.mjs', PREFIX + GC_NODE_SCRIPT), ('.json', json.dumps({'root': ROOT.as_posix()}))):
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix=suffix,
                                             prefix='chauffeur_refl_gc_', delete=False) as f:
                paths.append(Path(f.name))
                f.write(content)
        result = subprocess.run([node, '--expose-gc', str(paths[0]), str(paths[1])],
                                capture_output=True, text=True, encoding='utf-8', timeout=55)
        print(result.stdout + result.stderr, end='')
        assert result.returncode == 0
    finally:
        for path in paths:
            path.unlink(missing_ok=True)


GPU_HTML = r"""<!doctype html>
<html><head><meta charset="utf-8"><script type="importmap">
{"imports":{"three":"/static/vendor/three-r187/three.module.js","three/addons/":"/static/vendor/three-r187/addons/"}}
</script></head><body><canvas id="c" width="256" height="256"></canvas>
<script type="module">
import * as THREE from 'three';
import {bakedMaterial, richKind} from '/static/twin/baked/frame_material.js';
import {createReflections} from '/static/twin/baked/reflections.js';
import {createBakedFrame} from '/static/twin/baked/frame.js';
import {installWeatherSurface} from '/static/twin/sky/weather_surface.js';
import {installStageHaze} from '/static/twin/sky/stage_haze.js';
import {buildGarageDoor} from '/static/twin/garage_door.js';
import {modelCopies, placePoints} from '/static/twin/baked/model_points.js';
import {packPoints, compressPoints} from '/static/twin/baked/point_map.js';
import {readPoints} from '/static/twin/baked/point_reader.js';

function makeSumTexture(r, g, b, size = 16, pages = 1) {
    const data = new Float32Array(size * size * pages * 4);
    for (let i = 0; i < data.length; i += 4) {
        data[i] = r; data[i + 1] = g; data[i + 2] = b; data[i + 3] = 1;
    }
    const tex = new THREE.DataArrayTexture(data, size, size, pages);
    tex.format = THREE.RGBAFormat;
    tex.type = THREE.FloatType;
    tex.minFilter = THREE.LinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.generateMipmaps = false;
    tex.needsUpdate = true;
    return tex;
}

function chartBox(geo, page = 0) {
    geo.setAttribute('uv3', geo.attributes.uv.clone());
    geo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(
        new Array(geo.attributes.position.count).fill(page), 1));
    return geo;
}

function readRegion(renderer, target, x0, y0, w, h) {
    const buf = new Float32Array(w * h * 4);
    renderer.readRenderTargetPixels(target, x0, y0, w, h, buf);
    let r = 0, g = 0, b = 0, n = w * h;
    for (let i = 0; i < buf.length; i += 4) { r += buf[i]; g += buf[i + 1]; b += buf[i + 2]; }
    return [r / n, g / n, b / n];
}

// Step a reflection store to settled while yielding to the browser event loop so
// Chromium's WebGL2 GPU process can signal real non-blocking PBO fences cleanly.
async function settleRefl(refl, limit = 400) {
    // A busy graphics card signals late: the step limit only counts once ten seconds have passed.
    const end = performance.now() + 10000;
    for (let i = 0; (i < limit || performance.now() < end) && !refl.settled; i++) {
        refl.step({still: true});
        if (!refl.settled && (i % 4 === 3 || refl.stats().activeCapture)) {
            await new Promise(r => setTimeout(r, 0));
        }
    }
}

function makeRoomScene(sumTex, {wallColors, sphereRoughness = 0.02, sphereMetal = 1.0, sphereColor = 0xffffff, spherePos = [0, 1.5, 0], sphereRadius = 0.5} = {}) {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0, 0, 0);
    const W = 6, H = 3, D = 6; // metres: x in [-3,3], y in [0,3], z in [-3,3]
    const FT = 0.3048;
    const plan = {
        buildings: [{
            id: 'b1', position: [0, 0], rotation: 0,
            levels: [{id: 'L1', elevation: 0, wall_height: H / FT}],
            rooms: [{
                id: 'r1', level: 'L1',
                polygon: [[-3 / FT, -3 / FT], [3 / FT, -3 / FT], [3 / FT, 3 / FT], [-3 / FT, 3 / FT]],
            }],
        }],
        site: {lot: [[-10 / FT, -10 / FT], [10 / FT, -10 / FT], [10 / FT, 10 / FT], [-10 / FT, 10 / FT]]},
    };
    const sum = {texture: sumTex, settled: true};
    const manifest = {page: 16, pages: 1};

    const addWall = (w, h, pos, rot, color, name = 'interior_wall') => {
        const g = chartBox(new THREE.PlaneGeometry(w, h));
        const src = new THREE.MeshStandardMaterial({name, color, roughness: 0.9, metalness: 0});
        const m = new THREE.Mesh(g, src);
        m.position.set(...pos);
        m.rotation.set(...rot);
        scene.add(m);
        return m;
    };
    // Walls facing inward
    addWall(D, H, [3, 1.5, 0], [0, -Math.PI / 2, 0], wallColors.px);   // +X
    addWall(D, H, [-3, 1.5, 0], [0, Math.PI / 2, 0], wallColors.nx);   // -X
    addWall(W, H, [0, 1.5, 3], [0, Math.PI, 0], wallColors.pz);        // +Z
    addWall(W, H, [0, 1.5, -3], [0, 0, 0], wallColors.nz);             // -Z
    addWall(W, D, [0, 0, 0], [-Math.PI / 2, 0, 0], wallColors.ny);     // floor (plain)
    addWall(W, D, [0, 3, 0], [Math.PI / 2, 0, 0], wallColors.py);      // ceiling

    const sphereGeo = chartBox(new THREE.SphereGeometry(sphereRadius, 32, 24));
    const sphereSrc = new THREE.MeshStandardMaterial({
        name: 'chrome', color: sphereColor, roughness: sphereRoughness, metalness: sphereMetal,
    });
    const sphere = new THREE.Mesh(sphereGeo, sphereSrc);
    sphere.position.set(...spherePos);
    scene.add(sphere);

    return {scene, plan, sum, manifest, sphere};
}

window.runGpuTests = async () => {
    const canvas = document.getElementById('c');
    const renderer = new THREE.WebGLRenderer({canvas, antialias: false});
    renderer.setSize(256, 256, false);
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    const rt = new THREE.WebGLRenderTarget(128, 128, {
        type: THREE.FloatType, format: THREE.RGBAFormat,
        minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter,
    });

    const results = {};

    // =====================================================================
    // TEST 3: Chrome plate/ball in red (+X) and blue (-X) room, box correction,
    //         blur monotonicity with roughness, and ZERO seam across all edges
    // =====================================================================
    {
        const sumTex = makeSumTexture(1, 1, 1);
        const {scene, plan, sum, manifest} = makeRoomScene(sumTex, {
            wallColors: {px: 0xff0000, nx: 0x0000ff, pz: 0x00ff00, nz: 0xffff00, py: 0x808080, ny: 0x404040},
            sphereRoughness: 0.02, sphereMetal: 1.0,
        });
        // Add a large chrome plate facing -Z at (0, 1.5, 0) and another off-center at (+2.0, 1.5, 0)
        // Remove default sphere and use flat chrome plates + sphere for clean pixel reads
        const cam = new THREE.PerspectiveCamera(60, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.2);
        cam.lookAt(0, 1.5, 0);
        cam.updateMatrixWorld(true);

        const refl = createReflections({renderer, scene, plan, sum, camera: cam, size: 128});
        const frame = createBakedFrame({renderer, scene, plan, manifest, sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();

        // Capture reflections to settled
        await settleRefl(refl);
        results.format = refl.stats().format;
        results.fallbackUsed = refl.stats().fallbackUsed;
        results.places = refl.places.length;

        // Render chrome ball at center from +Z looking toward -Z:
        // Right side of ball (+X normal) reflects +X (RED); left side (-X normal) reflects -X (BLUE)!
        renderer.setRenderTarget(rt);
        renderer.render(scene, cam);
        // Sample right (+X=RED), left (-X=BLUE), center (+Z=GREEN), top (+Y=GREY 0.5), bottom (-Y=DARK 0.25)
        const rightPx = readRegion(renderer, rt, 76, 62, 4, 4);
        const leftPx = readRegion(renderer, rt, 48, 62, 4, 4);
        const centerPx = readRegion(renderer, rt, 62, 62, 4, 4);
        const topPx = readRegion(renderer, rt, 62, 76, 4, 4);
        const bottomPx = readRegion(renderer, rt, 62, 48, 4, 4);
        results.chromeBall = {rightPx, leftPx, centerPx, topPx, bottomPx};

        // Box correction check: place a flat chrome mirror at x=+2.2 facing +Z, viewed from (0, 1.5, 2.5):
        // View ray goes from (0,1.5,2.5) to (2.2,1.5,0) -> dir=(+0.66, 0, -0.75).
        // Reflected off +Z normal -> R = (+0.66, 0, +0.75) pointing toward +X/+Z corner!
        // Without box correction, R=(+0.66, 0, +0.75) from room centre (0,1.5,0) hits +Z wall (GREEN)!
        // WITH box correction from (2.2, 1.5, 0), distance to +X wall (x=3) is (3-2.2)/0.66 = 1.21 m,
        // while distance to +Z wall (z=3) is 3/0.75 = 4.0 m -> hits +X wall (RED)!!
        const plateGeo = chartBox(new THREE.PlaneGeometry(0.8, 0.8));
        const vc = plateGeo.attributes.position.count;
        plateGeo.setAttribute('color', new THREE.Float32BufferAttribute(new Array(vc * 3).fill(1), 3));
        plateGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(vc).fill(1), 1));
        const plateSrc = new THREE.MeshStandardMaterial({name: 'chrome-plate', color: 0xffffff, roughness: 0.01, metalness: 1.0});
        const plateMat = bakedMaterial(plateSrc, {sum, detail: null, manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: refl});
        const plate = new THREE.Mesh(plateGeo, plateMat);
        plate.position.set(2.2, 1.5, 0);
        const testScene = new THREE.Scene();
        testScene.add(plate);
        const boxCam = new THREE.PerspectiveCamera(35, 1, 0.05, 50);
        boxCam.position.set(0, 1.5, 2.5);
        boxCam.lookAt(2.2, 1.5, 0);
        boxCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt);
        renderer.clear();
        renderer.render(testScene, boxCam);
        results.boxCorrectedPlate = readRegion(renderer, rt, 60, 60, 8, 8);
        plateMat.dispose();
        plateGeo.dispose();

        // Roughness blur growth + seam check:
        // Probe the octahedral texture directly along a ring crossing the seam at z < 0, x = 0 and y = 0 and corner (0,0,-1)
        const probeMat = new THREE.ShaderMaterial({
            uniforms: {
                bakedRefl: refl.uniforms.bakedRefl,
                bakedReflMaxLod: refl.uniforms.bakedReflMaxLod,
                bakedReflSize: refl.uniforms.bakedReflSize,
                uRoughness: {value: 0.0},
                uLayer: {value: refl.places[1].layer},
                uMode: {value: 0}, // 0 = horizontal sweep across +X/-X boundary (red/blue), 1 = seam sweep across z=-1
            },
            vertexShader: `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
            fragmentShader: `
                precision highp float;
                precision highp sampler2DArray;
                uniform sampler2DArray bakedRefl;
                uniform float bakedReflMaxLod;
                uniform float bakedReflSize;
                uniform float uRoughness;
                uniform float uLayer;
                uniform int uMode;
                varying vec2 vUv;
                vec2 octEncode(vec3 n) {
                    n /= (abs(n.x) + abs(n.y) + abs(n.z));
                    if (n.z < 0.0) {
                        vec2 s = vec2(n.x >= 0.0 ? 1.0 : -1.0, n.y >= 0.0 ? 1.0 : -1.0);
                        n.xy = (1.0 - abs(n.yx)) * s;
                    }
                    return n.xy * 0.5 + 0.5;
                }
                vec3 sampleOct(vec3 dir, float rough) {
                    vec2 oct = octEncode(normalize(dir));
                    float r = clamp(rough, 0.0, 1.0);
                    float lod = bakedReflMaxLod * r * (2.0 - r);
                    float lod0 = floor(lod);
                    float lod1 = min(lod0 + 1.0, bakedReflMaxLod);
                    float f = lod - lod0;
                    float m0 = bakedReflSize * exp2(-lod0);
                    float m1 = max(4.0, m0 * 0.5);
                    vec2 uv0 = oct * ((m0 - 2.0) / m0) + (1.0 / m0);
                    vec2 uv1 = oct * ((m1 - 2.0) / m1) + (1.0 / m1);
                    return mix(textureLod(bakedRefl, vec3(uv0, uLayer), lod0).rgb,
                               textureLod(bakedRefl, vec3(uv1, uLayer), lod1).rgb, f);
                }
                void main() {
                    vec3 dir;
                    if (uMode == 0) {
                        // Sweep azimuth around the equator (y=0) from -X (blue) across +Z (green) to +X (red)
                        float ang = (vUv.x - 0.5) * 3.14159265;
                        dir = vec3(sin(ang), 0.0, cos(ang));
                    } else if (uMode == 1) {
                        // Cross the octahedral outer seam along z < 0, x = -0.6, y sweeping [-0.25, +0.25]
                        float y = (vUv.x - 0.5) * 0.5;
                        dir = normalize(vec3(-0.6, y, -0.8));
                    } else {
                        // Cross the octahedral corner (0, 0, -1) diagonally
                        float t = (vUv.x - 0.5) * 0.4;
                        dir = normalize(vec3(t, t * 0.7, -1.0));
                    }
                    gl_FragColor = vec4(sampleOct(dir, uRoughness), 1.0);
                }
            `,
        });
        const quadScene = new THREE.Scene();
        quadScene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), probeMat));
        const quadCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

        // Measure max red-channel edge gradient across roughness levels -> must strictly decrease as blur grows!
        const blurGradients = [];
        for (const r of [0.0, 0.25, 0.5, 0.85]) {
            probeMat.uniforms.uMode.value = 0;
            probeMat.uniforms.uRoughness.value = r;
            renderer.setRenderTarget(rt);
            renderer.render(quadScene, quadCam);
            const row = new Float32Array(128 * 4);
            renderer.readRenderTargetPixels(rt, 0, 64, 128, 1, row);
            let maxGrad = 0;
            for (let x = 1; x < 128; x++) {
                const diff = Math.abs(row[x * 4] - row[(x - 1) * 4]);
                if (diff > maxGrad) maxGrad = diff;
            }
            blurGradients.push(maxGrad);
        }
        results.blurGradients = blurGradients;

        // Seam check across BOTH edge seam (mode 1) and corner seam (mode 2) at multiple roughnesses!
        // Measure max step across the exact seam pixel (x=63 -> x=64) compared to neighbours
        const seamJumps = [];
        for (const mode of [1, 2]) {
            for (const r of [0.0, 0.2, 0.4, 0.6, 0.85]) {
                probeMat.uniforms.uMode.value = mode;
                probeMat.uniforms.uRoughness.value = r;
                renderer.setRenderTarget(rt);
                renderer.render(quadScene, quadCam);
                const row = new Float32Array(128 * 4);
                renderer.readRenderTargetPixels(rt, 0, 64, 128, 1, row);
                // Measure step right at center crossing (x=62..65)
                let maxStep = 0;
                for (let x = 60; x <= 67; x++) {
                    const d = Math.hypot(
                        row[x * 4] - row[(x - 1) * 4],
                        row[x * 4 + 1] - row[(x - 1) * 4 + 1],
                        row[x * 4 + 2] - row[(x - 1) * 4 + 2],
                    );
                    if (d > maxStep) maxStep = d;
                }
                seamJumps.push({mode, r, maxStep});
            }
        }
        results.seamJumps = seamJumps;

        probeMat.dispose();
        frame.dispose();
        refl.dispose();
        sumTex.dispose();
    }

    // =====================================================================
    // TEST 4: Metal has zero diffuse light; white non-metal within 2%;
    //         shaded corner attenuation; normal-map bumps perturb reflection
    // =====================================================================
    {
        // 4a. Pure metal with bright baked light (2,2,2) in a pitch-black room -> 0!
        const brightSum = makeSumTexture(2, 2, 2);
        const blackRoom = makeRoomScene(brightSum, {
            wallColors: {px: 0x000000, nx: 0x000000, pz: 0x000000, nz: 0x000000, py: 0x000000, ny: 0x000000},
            sphereRoughness: 0.3, sphereMetal: 1.0, sphereColor: 0xffffff,
        });
        const cam = new THREE.PerspectiveCamera(50, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.0);
        cam.lookAt(0, 1.5, 0);
        cam.updateMatrixWorld(true);
        const refl = createReflections({renderer, scene: blackRoom.scene, plan: blackRoom.plan, sum: blackRoom.sum, camera: cam, size: 64});
        const frame = createBakedFrame({renderer, scene: blackRoom.scene, plan: blackRoom.plan, manifest: blackRoom.manifest, sum: blackRoom.sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();
        await settleRefl(refl);
        renderer.setRenderTarget(rt);
        renderer.clear();
        renderer.render(blackRoom.scene, cam);
        results.metalInBlackRoom = readRegion(renderer, rt, 60, 60, 8, 8);
        frame.dispose();
        refl.dispose();
        brightSum.dispose();

        // 4b. White non-metal in a uniform white room (bakedLight = 0.5):
        //     both matte (plain) and glossy (rich, roughness 0.25) stay within 2% of 0.5!
        const halfSum = makeSumTexture(0.5, 0.5, 0.5);
        for (const [label, rough] of [['whitePlain', 0.85], ['whiteRich', 0.25]]) {
            const whiteRoom = makeRoomScene(halfSum, {
                wallColors: {px: 0xffffff, nx: 0xffffff, pz: 0xffffff, nz: 0xffffff, py: 0xffffff, ny: 0xffffff},
                sphereRoughness: rough, sphereMetal: 0.0, sphereColor: 0xffffff,
            });
            const r2 = createReflections({renderer, scene: whiteRoom.scene, plan: whiteRoom.plan, sum: whiteRoom.sum, camera: cam, size: 64});
            const f2 = createBakedFrame({renderer, scene: whiteRoom.scene, plan: whiteRoom.plan, manifest: whiteRoom.manifest, sum: whiteRoom.sum, reflections: r2, camera: cam, depthFirst: false});
            r2.apply(f2);
            await f2.apply();
            f2.beforeRender();
            await settleRefl(r2);
            renderer.setRenderTarget(rt);
            renderer.clear();
            renderer.render(whiteRoom.scene, cam);
            results[label] = readRegion(renderer, rt, 60, 60, 8, 8);
            f2.dispose();
            r2.dispose();
        }
        halfSum.dispose();
    }

    // =====================================================================
    // TEST 6 & 7 (GPU): 10 consecutive captures drift <= 1%, and real
    //                   WebGLRenderer state + frame.stats() untouched!
    // =====================================================================
    {
        const sumTex = makeSumTexture(1, 1, 1);
        const room = makeRoomScene(sumTex, {
            wallColors: {px: 0xcc6644, nx: 0x4488cc, pz: 0x88aa66, nz: 0xddcc88, py: 0xeeeeee, ny: 0x776655},
            sphereRoughness: 0.15, sphereMetal: 1.0,
        });
        // Also make the floor shiny wood (rich) so the room has big rich surfaces visible during capture!
        const floorMesh = room.scene.children.find(m => m.position.y === 0);
        floorMesh.material.name = 'floor';
        floorMesh.material.roughness = 0.25;

        const cam = new THREE.PerspectiveCamera(60, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.2);
        cam.lookAt(0, 1.2, 0);
        cam.updateMatrixWorld(true);

        const refl = createReflections({renderer, scene: room.scene, plan: room.plan, sum: room.sum, camera: cam, size: 64});
        const frame = createBakedFrame({renderer, scene: room.scene, plan: room.plan, manifest: room.manifest, sum: room.sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();

        const captureBrightness = [];
        for (let iter = 0; iter < 10; iter++) {
            if (iter > 0) refl.request('immediate');
            const statsBefore = JSON.stringify(frame.stats());
            const callsBefore = renderer.info.render.calls;
            const trisBefore = renderer.info.render.triangles;
            await settleRefl(refl);
            if (iter === 0) {
                results.gpuStatsUnchanged = (JSON.stringify(frame.stats()) === statsBefore);
                results.gpuRenderCallsUnchanged = (renderer.info.render.calls === callsBefore);
                results.gpuRenderTrisUnchanged = (renderer.info.render.triangles === trisBefore);
            }
            renderer.setRenderTarget(rt);
            renderer.render(room.scene, cam);
            const px = readRegion(renderer, rt, 56, 56, 16, 16);
            captureBrightness.push((px[0] + px[1] + px[2]) / 3);
        }
        results.tenCaptures = captureBrightness;
        frame.dispose();
        refl.dispose();
        sumTex.dispose();
    }

    // =====================================================================
    // TEST 8 (GPU): Shaded corner attenuation, normal-map bumps on reflection,
    //               glass paneFresnel/paneCover, and moving water waves
    // =====================================================================
    {
        const litSum = makeSumTexture(1.0, 1.0, 1.0);
        const darkSum = makeSumTexture(0.05, 0.05, 0.05);
        const room = makeRoomScene(litSum, {
            wallColors: {px: 0xff2200, nx: 0x0044ff, pz: 0x11cc22, nz: 0xddcc22, py: 0xdddddd, ny: 0x555555},
            sphereRoughness: 0.2, sphereMetal: 0.0, sphereColor: 0x111111,
        });
        const cam = new THREE.PerspectiveCamera(50, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.2);
        cam.lookAt(0, 1.5, 0);
        cam.updateMatrixWorld(true);
        const refl = createReflections({renderer, scene: room.scene, plan: room.plan, sum: room.sum, camera: cam, size: 64});
        const frame = createBakedFrame({renderer, scene: room.scene, plan: room.plan, manifest: room.manifest, sum: room.sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();
        await settleRefl(refl);

        // 8a. Lit vs dark-corner glossy dark plate (tests reflection attenuation!)
        const testPlate = (sumObj, normalMap = null, metal = 0.0, rough = 0.15) => {
            const geo = chartBox(new THREE.PlaneGeometry(1.2, 1.2));
            const vc = geo.attributes.position.count;
            geo.setAttribute('color', new THREE.Float32BufferAttribute(new Array(vc * 3).fill(metal ? 1 : 0.05), 3));
            geo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(vc).fill(1), 1));
            const src = new THREE.MeshStandardMaterial({name: 'glossy', color: 0xffffff, roughness: rough, metalness: metal, normalMap});
            const mat = bakedMaterial(src, {sum: sumObj, detail: null, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: refl});
            const s = new THREE.Scene();
            const m = new THREE.Mesh(geo, mat);
            m.position.set(0, 1.5, 0);
            s.add(m);
            renderer.setRenderTarget(rt);
            renderer.clear();
            renderer.render(s, cam);
            const px = readRegion(renderer, rt, 56, 56, 16, 16);
            mat.dispose();
            geo.dispose();
            return px;
        };
        const litCornerPx = testPlate({texture: litSum});
        const darkCornerPx = testPlate({texture: darkSum});
        results.shadedCorner = {lit: litCornerPx, dark: darkCornerPx};

        // 8b. Normal map tilted strongly toward +X shifts flat +Z chrome plate from green (+Z) toward red (+X)!
        const flatNorPx = testPlate({texture: litSum}, null, 1.0, 0.05);
        const tiltData = new Uint8Array(4 * 4 * 4);
        for (let i = 0; i < tiltData.length; i += 4) {
            // Tangent-space normal tilted +X: (0.707, 0, 0.707) -> encoded (218, 128, 218)
            tiltData[i] = 220; tiltData[i + 1] = 128; tiltData[i + 2] = 216; tiltData[i + 3] = 255;
        }
        const tiltMap = new THREE.DataTexture(tiltData, 4, 4, THREE.RGBAFormat);
        tiltMap.needsUpdate = true;
        const bumpNorPx = testPlate({texture: litSum}, tiltMap, 1.0, 0.05);
        tiltMap.dispose();
        results.normalBump = {flat: flatNorPx, bumped: bumpNorPx};

        // 8c. Glass paneFresnel: grazing view reflects much more strongly than head-on view
        const glassGeo = new THREE.PlaneGeometry(2.0, 2.0);
        glassGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(glassGeo.attributes.position.count).fill(1), 1));
        const glassSrc = new THREE.MeshStandardMaterial({name: 'glass', color: 0x80a0a8, transparent: true, opacity: 0.2, roughness: 0.08, depthWrite: false});
        const glassMat = bakedMaterial(glassSrc, {sum: room.sum, detail: null, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'glass', reflections: refl});
        const glassScene = new THREE.Scene();
        glassScene.background = new THREE.Color(0, 0, 0);
        const glassMesh = new THREE.Mesh(glassGeo, glassMat);
        glassMesh.position.set(0, 1.5, 0);
        glassScene.add(glassMesh);
        const headCam = new THREE.PerspectiveCamera(45, 1, 0.05, 50);
        headCam.position.set(0, 1.5, 2.0); headCam.lookAt(0, 1.5, 0); headCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(glassScene, headCam);
        const glassHead = readRegion(renderer, rt, 60, 60, 8, 8);
        const grazeCam = new THREE.PerspectiveCamera(45, 1, 0.05, 50);
        grazeCam.position.set(2.4, 1.5, 0.35); grazeCam.lookAt(0, 1.5, 0); grazeCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(glassScene, grazeCam);
        const glassGraze = readRegion(renderer, rt, 60, 60, 8, 8);
        results.glassFresnel = {head: glassHead, graze: glassGraze};
        glassMat.dispose(); glassGeo.dispose();

        // 8d. Water moving surface: advancing waterTime changes reflected pixels on yard water
        const waterGeo = new THREE.PlaneGeometry(4, 4);
        waterGeo.rotateX(-Math.PI / 2);
        waterGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(waterGeo.attributes.position.count).fill(0), 1));
        const waterU = {
            waterTime: {value: 0}, waterMotion: {value: new THREE.Vector3(0.5, 0, 0)},
            waterBaseOpacity: {value: 0.65}, waterLookWave: {value: new THREE.Vector4(2.5, 1, 0, 0)},
            waterMotionTime: {get value() { return new THREE.Vector4(0.5, 0, 0, waterU.waterTime.value); }},
        };
        const waterSrc = new THREE.MeshStandardMaterial({name: 'water', color: 0x7fd0e6, transparent: true, opacity: 0.65, roughness: 0.1, depthWrite: false});
        waterSrc.userData.waterSurface = waterU;
        // Put colored yard background so waves visibly modulate reflection
        const waterScene = new THREE.Scene();
        waterScene.background = new THREE.Color(0.2, 0.4, 0.8);
        const waterMat = bakedMaterial(waterSrc, {sum: room.sum, detail: null, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'water', reflections: refl});
        const waterMesh = new THREE.Mesh(waterGeo, waterMat);
        waterScene.add(waterMesh);
        // Capture yard place 0 with a gradient sky/wall scene
        const skyScene = new THREE.Scene();
        skyScene.background = new THREE.Color(0.05, 0.15, 0.75);
        const wallBlock = new THREE.Mesh(new THREE.BoxGeometry(10, 4, 1), new THREE.MeshBasicMaterial({color: 0xffdd55}));
        wallBlock.position.set(0, 2, -4);
        skyScene.add(wallBlock);
        const yardRefl = createReflections({renderer, scene: skyScene, plan: {buildings: []}, sum: {settled: true}, camera: cam, size: 64});
        yardRefl.apply();
        await settleRefl(yardRefl);
        const wMat2 = bakedMaterial(waterSrc, {sum: room.sum, detail: null, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'water', reflections: yardRefl});
        waterMesh.material = wMat2;
        const wCam = new THREE.PerspectiveCamera(50, 1, 0.05, 50);
        wCam.position.set(0, 0.7, 3.0); wCam.lookAt(0, 0, -1); wCam.updateMatrixWorld(true);
        waterU.waterTime.value = 0.0;
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(waterScene, wCam);
        const wBuf0 = new Float32Array(64 * 64 * 4);
        renderer.readRenderTargetPixels(rt, 32, 32, 64, 64, wBuf0);
        waterU.waterTime.value = 2.5;
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(waterScene, wCam);
        const wBuf1 = new Float32Array(64 * 64 * 4);
        renderer.readRenderTargetPixels(rt, 32, 32, 64, 64, wBuf1);
        let maxWaveDiff = 0;
        for (let i = 0; i < wBuf0.length; i += 4) {
            const d = Math.abs(wBuf0[i] - wBuf1[i]) + Math.abs(wBuf0[i + 1] - wBuf1[i + 1]) + Math.abs(wBuf0[i + 2] - wBuf1[i + 2]);
            if (d > maxWaveDiff) maxWaveDiff = d;
        }
        results.waterWaveDiff = maxWaveDiff;
        waterMat.dispose(); wMat2.dispose(); waterGeo.dispose(); yardRefl.dispose();

        frame.dispose();
        refl.dispose();
        litSum.dispose();
        darkSum.dispose();
    }

    // =====================================================================
    // TEST 9 (GPU): Skinned rich compile, non-uniform scale inverse-transpose
    //               normal, box miss direction, true spherical placeAvg,
    //               current-only sun mask, and 80-room table compile
    // =====================================================================
    {
        const litSum = makeSumTexture(1.0, 1.0, 1.0);
        const room = makeRoomScene(litSum, {
            wallColors: {px: 0xff0000, nx: 0x0000ff, pz: 0x000000, nz: 0x000000, py: 0x00ff00, ny: 0x000000},
            sphereRoughness: 0.02, sphereMetal: 1.0,
        });
        const cam = new THREE.PerspectiveCamera(50, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.2); cam.lookAt(0, 1.5, 0); cam.updateMatrixWorld(true);
        const refl = createReflections({renderer, scene: room.scene, plan: room.plan, sum: room.sum, camera: cam, size: 64});
        const frame = createBakedFrame({renderer, scene: room.scene, plan: room.plan, manifest: room.manifest, sum: room.sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();
        await settleRefl(refl);

        // B4: Room has +Z = BLACK, +X = RED, -X = BLUE, +Y = GREEN -> true spherical avg MUST be non-zero
        // and rotation-invariant!
        const avg1 = refl.places[1].avg ? [refl.places[1].avg.x, refl.places[1].avg.y, refl.places[1].avg.z] : [0, 0, 0];
        const roomRot = makeRoomScene(litSum, {
            wallColors: {px: 0x000000, nx: 0x000000, pz: 0xff0000, nz: 0x0000ff, py: 0x00ff00, ny: 0x000000},
            sphereRoughness: 0.02, sphereMetal: 1.0,
        });
        const reflRot = createReflections({renderer, scene: roomRot.scene, plan: roomRot.plan, sum: roomRot.sum, camera: cam, size: 64});
        const frameRot = createBakedFrame({renderer, scene: roomRot.scene, plan: roomRot.plan, manifest: roomRot.manifest, sum: roomRot.sum, reflections: reflRot, camera: cam, depthFirst: false});
        reflRot.apply(frameRot);
        await frameRot.apply();
        frameRot.beforeRender();
        await settleRefl(reflRot);
        const avg2 = reflRot.places[1].avg ? [reflRot.places[1].avg.x, reflRot.places[1].avg.y, reflRot.places[1].avg.z] : [0, 0, 0];
        results.placeAvg = {avg1, avg2};
        frameRot.dispose(); reflRot.dispose();

        // A3 (Must 2a): Skinned rich model compiles cleanly in WebGL2 (no undeclared skinnedNormal!)
        const skinGeo = new THREE.PlaneGeometry(1, 1);
        const svc = skinGeo.attributes.position.count;
        skinGeo.setAttribute('color', new THREE.Float32BufferAttribute(new Array(svc * 3).fill(1), 3));
        const bp = new THREE.Int32BufferAttribute(new Int32Array(svc).fill(0), 1);
        bp.gpuType = THREE.IntType;
        skinGeo.setAttribute('bakedPoint', bp);
        skinGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(svc).fill(1), 1));
        skinGeo.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(new Uint16Array(svc * 4), 4));
        const sw = new Float32Array(svc * 4); for (let i = 0; i < svc; i++) sw[i * 4] = 1;
        skinGeo.setAttribute('skinWeight', new THREE.Float32BufferAttribute(sw, 4));
        const skinSrc = new THREE.MeshStandardMaterial({name: 'chrome', color: 0xffffff, roughness: 0.05, metalness: 1.0});
        const skinMat = bakedMaterial(skinSrc, {sum: room.sum, manifest: {page: 16, pages: 0}, kind: 'model', vertexGlow: false, rich: 'rich', reflections: refl});
        const skinMesh = new THREE.SkinnedMesh(skinGeo, skinMat);
        const bone = new THREE.Bone();
        skinMesh.add(bone);
        skinMesh.bind(new THREE.Skeleton([bone]));
        const skinScene = new THREE.Scene();
        skinScene.add(skinMesh);
        skinMesh.position.set(0, 1.5, 0);
        const gl = renderer.getContext();
        while (gl.getError() !== gl.NO_ERROR) {}
        let shaderErrMsg = '';
        const origErr = console.error;
        console.error = (...args) => { shaderErrMsg += args.map(String).join(' ') + '\n'; origErr(...args); };
        renderer.setRenderTarget(rt);
        renderer.clear();
        renderer.render(skinScene, cam);
        console.error = origErr;
        const glErr = gl.getError();
        results.skinnedRichCompileOk = !shaderErrMsg && glErr === gl.NO_ERROR;
        results.skinnedRichDebug = {shaderErrMsg, glErr};
        skinMat.dispose(); skinGeo.dispose();

        // A3 (Must 2b): Non-uniformly scaled parent (2, 1, 1) with slanted normal (1, 1, 0)/sqrt(2)
        // Viewed from (+0.2, 1.5, +2) -> V = normalize(0.1, 0, 1) -> mostly +Z; wait: view straight from +X/+Y:
        // Better: camera at (0, 2.5, 0) looking DOWN at plane at (0, 1.5, 0) (V = (0, 1, 0)).
        // Slanted normal n_local = normalize(1, 1, 0) (45 deg):
        //   Inverse-transpose under scale(2, 1, 1): n_world = normalize(0.5, 1, 0) -> angle 26.6 deg from +Y!
        //   Reflected R = reflect((0,-1,0), (0.447, 0.894, 0)) = (0.8, 0.6, 0) -> hits +Y GREEN ceiling (y=3 before x=3: dy=1.5/0.6=2.5 < dx=3/0.8=3.75)!
        //   WRONG mat3(modelMatrix) normal: n_wrong = normalize(2, 1, 0) -> angle 63.4 deg from +Y!
        //   Reflected R_wrong = reflect((0,-1,0), (0.894, 0.447, 0)) = (0.8, -0.6, 0) -> goes DOWN into BLACK floor / +X RED wall!
        const scaleParent = new THREE.Group();
        scaleParent.position.set(0, 1.5, 0);
        scaleParent.scale.set(2, 1, 1);
        const slantGeo = chartBox(new THREE.PlaneGeometry(1, 1));
        slantGeo.rotateX(-Math.PI / 2); // horizontal plane so visible from top camera
        const slCount = slantGeo.attributes.position.count;
        const slNor = new Float32Array(slCount * 3);
        const invS2 = Math.SQRT1_2;
        for (let i = 0; i < slCount; i++) { slNor[i * 3] = invS2; slNor[i * 3 + 1] = invS2; slNor[i * 3 + 2] = 0; }
        slantGeo.setAttribute('normal', new THREE.BufferAttribute(slNor, 3));
        slantGeo.setAttribute('color', new THREE.Float32BufferAttribute(new Array(slCount * 3).fill(1), 3));
        slantGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(slCount).fill(1), 1));
        const slantMat = bakedMaterial(skinSrc, {sum: room.sum, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: refl});
        const slantMesh = new THREE.Mesh(slantGeo, slantMat);
        scaleParent.add(slantMesh);
        const slantScene = new THREE.Scene();
        slantScene.add(scaleParent);
        const topCam = new THREE.PerspectiveCamera(40, 1, 0.05, 50);
        topCam.position.set(0, 2.8, 0.001); topCam.lookAt(0, 1.5, 0); topCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(slantScene, topCam);
        results.nonUniformScalePx = readRegion(renderer, rt, 60, 60, 8, 8);
        slantMat.dispose(); slantGeo.dispose();

        // A6 (Should 3): Box miss -> fragment outside box [-3,3]x[0,3]x[-3,3] at (5, 1.5, 0),
        // ray heading diagonally (+0.3, +0.95, 0) -> MISSES box, must reflect +Y GREEN (unprojected dir), NOT +X RED!
        const missGeo = chartBox(new THREE.PlaneGeometry(1.5, 1.5));
        missGeo.rotateX(-Math.PI / 2);
        const mvc = missGeo.attributes.position.count;
        missGeo.setAttribute('color', new THREE.Float32BufferAttribute(new Array(mvc * 3).fill(1), 3));
        missGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(mvc).fill(1), 1));
        const missMat = bakedMaterial(skinSrc, {sum: room.sum, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: refl});
        const missMesh = new THREE.Mesh(missGeo, missMat);
        missMesh.position.set(5.0, 1.5, 0);
        const missScene = new THREE.Scene();
        missScene.add(missMesh);
        const missCam = new THREE.PerspectiveCamera(35, 1, 0.05, 50);
        // Camera at (4.5, 3.0, 0) looking at (5.0, 1.5, 0) -> incident (0.316, -0.949, 0) -> reflected (+0.316, +0.949, 0) -> mostly +Y GREEN!
        missCam.position.set(4.5, 3.0, 0.001); missCam.lookAt(5.0, 1.5, 0); missCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(missScene, missCam);
        results.boxMissPx = readRegion(renderer, rt, 60, 60, 8, 8);
        missMat.dispose(); missGeo.dispose();

        // A7 (Should 4): Mixed light sun mask does not fire in shadow when old yard capture was dark night
        const darkYardScene = new THREE.Scene();
        darkYardScene.background = new THREE.Color(0.005, 0.005, 0.01);
        const yardRefl = createReflections({renderer, scene: darkYardScene, plan: {buildings: []}, sum: {settled: true}, camera: cam, size: 64});
        yardRefl.apply();
        await settleRefl(yardRefl);
        // Now switch light to bright daytime sun + sky fill WITHOUT refreshing yardRefl!
        // Surface bakedLight = skyFill (0.35, 0.35, 0.35) -> strictly in SHADOW (no direct sun!).
        yardRefl.setLight({
            sun: {direction: [0, 1, 0], rgb: [3.0, 3.0, 3.0]},
            fill: {top: [0.4, 0.4, 0.4], side: [0.3, 0.3, 0.3], bottom: [0.2, 0.2, 0.2], share: 1},
            sky: [0, 0, 0],
        });
        const shadowSum = makeSumTexture(0.35, 0.35, 0.35);
        const sunTestGeo = chartBox(new THREE.PlaneGeometry(2, 2));
        sunTestGeo.rotateX(-Math.PI / 2);
        const stc = sunTestGeo.attributes.position.count;
        sunTestGeo.setAttribute('color', new THREE.Float32BufferAttribute(new Array(stc * 3).fill(0.02), 3));
        sunTestGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(stc).fill(0), 1));
        const sunSrc = new THREE.MeshStandardMaterial({name: 'roof', color: 0x050505, roughness: 0.15, metalness: 0.8});
        const sunMat = bakedMaterial(sunSrc, {sum: {texture: shadowSum}, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: yardRefl});
        const sunScene = new THREE.Scene();
        sunScene.add(new THREE.Mesh(sunTestGeo, sunMat));
        const sunCam = new THREE.PerspectiveCamera(45, 1, 0.05, 50);
        sunCam.position.set(0, 2.0, 0.001); sunCam.lookAt(0, 0, 0); sunCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(sunScene, sunCam);
        results.mixedLightShadowPx = readRegion(renderer, rt, 60, 60, 8, 8);
        sunMat.dispose(); sunTestGeo.dispose(); shadowSum.dispose(); yardRefl.dispose();

        // B7: Glass-front cabinet (#b9d7db, roughness 0.1, opacity 0.26) in kitchen by day:
        // uses kitchen's picture (NOT yard 0!), renders pale blue (B > R), and matches High within 20%!
        const kSum = makeSumTexture(0.95, 0.93, 0.90);
        const kRoom = makeRoomScene(kSum, {
            wallColors: {px: 0xe6e0d4, nx: 0xe4ddd0, pz: 0xe8e2d6, nz: 0xeee8dc, py: 0xf7f5f0, ny: 0x9b724c},
            sphereRoughness: 0.9, sphereMetal: 0.0, spherePos: [10, 1.5, 0], sphereRadius: 0.05,
        });
        const cabBackGeo = chartBox(new THREE.BoxGeometry(1.4, 0.9, 0.3));
        const cabBack = new THREE.Mesh(cabBackGeo, new THREE.MeshStandardMaterial({name: 'cabinet', color: 0x3a3734, roughness: 0.85, metalness: 0}));
        cabBack.position.set(0, 1.6, -2.75);
        const cabPaneGeo = new THREE.PlaneGeometry(1.2, 0.75);
        const cabPaneMat = new THREE.MeshStandardMaterial({name: 'glass', color: 0xb9d7db, transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false});
        const cabPane = new THREE.Mesh(cabPaneGeo, cabPaneMat);
        cabPane.position.set(0, 1.6, -2.55);
        cabPane.userData = {kind: 'run', pieceId: 'cab-glass-1'};
        kRoom.scene.add(cabBack, cabPane);
        const kCam = new THREE.PerspectiveCamera(45, 1, 0.05, 50);
        kCam.position.set(0, 1.6, 0.5); kCam.lookAt(0, 1.6, -2.55); kCam.updateMatrixWorld(true);
        const kRefl = createReflections({renderer, scene: kRoom.scene, plan: kRoom.plan, sum: kRoom.sum, camera: kCam, size: 64});
        const kFrame = createBakedFrame({renderer, scene: kRoom.scene, plan: kRoom.plan, manifest: kRoom.manifest, sum: kRoom.sum, reflections: kRefl, camera: kCam, depthFirst: false});
        kRefl.apply(kFrame);
        await kFrame.apply();
        kFrame.beforeRender();
        const kBakedGlass = kRoom.scene.children.find(n => n.material?.userData?.bakedRich === 'glass');
        const cabAssignedPlace = kBakedGlass ? kBakedGlass.geometry.attributes.bakedPlace.getX(0) : -1;
        await settleRefl(kRefl);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(kRoom.scene, kCam);
        const cabBakedPx = readRegion(renderer, rt, 56, 56, 16, 16);
        // Matched High render of the exact same cabinet glass over the same dark cabinet back
        // (HemisphereLight uses 1/PI in Three r187 PBR, matching SCALE_FACTORS.hemisphere = 1/PI in daylight.js)
        const hiScene = new THREE.Scene();
        const pmrem = new THREE.PMREMGenerator(renderer);
        const envS = new THREE.Scene();
        envS.background = new THREE.Color(0.55, 0.54, 0.50);
        const hiEnv = pmrem.fromScene(envS, 0.04);
        pmrem.dispose();
        hiScene.environment = hiEnv.texture;
        hiScene.environmentIntensity = 0.7;
        const hiHemi = new THREE.HemisphereLight(0xf2f0eb, 0xb8a894, 0.95 * Math.PI * 0.65);
        hiScene.add(hiHemi);
        const hiBack = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.9, 0.3), new THREE.MeshStandardMaterial({color: 0x3a3734, roughness: 0.85, metalness: 0}));
        hiBack.position.set(0, 1.6, -2.75);
        const hiPane = new THREE.Mesh(new THREE.PlaneGeometry(1.2, 0.75), new THREE.MeshStandardMaterial({color: 0xb9d7db, transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false}));
        hiPane.position.set(0, 1.6, -2.55);
        hiScene.add(hiBack, hiPane);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(hiScene, kCam);
        const cabHighPx = readRegion(renderer, rt, 56, 56, 16, 16);
        results.glassCabinet = {assignedPlace: cabAssignedPlace, baked: cabBakedPx, high: cabHighPx};
        hiEnv.dispose(); kFrame.dispose(); kRefl.dispose(); kSum.dispose();

        frame.dispose();
        refl.dispose();
        litSum.dispose();
    }

    // =====================================================================
    // TEST 10 (GPU — Round 2): A1 skinned weather + general program guard,
    //   A2 zero sync GL queries during warm capture, Must 3 exact 6-face RGB,
    //   Must 4 81-place UBO draw + <224 uniform vectors with 96 places,
    //   Should 2 zero VAO growth over 200 faces, Should 4 growth preserves pixels
    // =====================================================================
    {
        const gl = renderer.getContext();
        const litSum = makeSumTexture(1.0, 1.0, 1.0);
        const sumObj = {texture: litSum, settled: true};
        const manifestObj = {page: 16, pages: 1};

        // --- A1: Skinned Baked surface & model with solid, lawn, roof weather + stage-haze ---
        // Compile & link for display (null) and capture target (cubeTarget), opaque and clipped!
        const a1Scene = new THREE.Scene();
        const a1Weather = installWeatherSurface(a1Scene);
        const a1Haze = installStageHaze(a1Scene);
        a1Haze.set({radius: 80, enabled: true});
        const a1Cam = new THREE.PerspectiveCamera(50, 1, 0.1, 50);
        a1Cam.position.set(0, 0, 2.5); a1Cam.lookAt(0, 0, 0); a1Cam.updateMatrixWorld(true);
        const a1Refl = createReflections({renderer, scene: a1Scene, plan: {buildings: []}, sum: sumObj, camera: a1Cam, size: 64});
        const a1CubeTarget = new THREE.WebGLCubeRenderTarget(32, {
            format: THREE.RGBFormat, type: THREE.UnsignedInt101111Type, internalFormat: 'R11F_G11F_B10F',
            depthBuffer: true, generateMipmaps: false,
        });
        const a1Failures = [];
        let a1DrawnPixels = null;
        const makeSkinnedGeo = (kind) => {
            const g = chartBox(new THREE.PlaneGeometry(1.6, 1.6));
            const vc = g.attributes.position.count;
            g.setAttribute('color', new THREE.Float32BufferAttribute(new Array(vc * 3).fill(0.8), 3));
            g.setAttribute('weatherOpen', new THREE.Float32BufferAttribute(new Array(vc).fill(1), 1));
            g.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(vc).fill(0), 1));
            g.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(new Uint16Array(vc * 4), 4));
            const sw = new Float32Array(vc * 4); for (let i = 0; i < vc; i++) sw[i * 4] = 1;
            g.setAttribute('skinWeight', new THREE.Float32BufferAttribute(sw, 4));
            if (kind === 'model') {
                const bp = new THREE.Int32BufferAttribute(new Int32Array(vc).fill(0), 1);
                bp.gpuType = THREE.IntType;
                g.setAttribute('bakedPoint', bp);
            }
            return g;
        };
        const clipPlane = [new THREE.Plane(new THREE.Vector3(0, -1, 0), 5)];
        const prevLocalClip = renderer.localClippingEnabled;
        renderer.localClippingEnabled = true;
        while (gl.getError() !== gl.NO_ERROR) {}
        for (const kind of ['surface', 'model']) {
            for (const mode of ['solid', 'lawn', 'roof']) {
                for (const rich of [null, 'rich']) {
                    const srcMat = new THREE.MeshStandardMaterial({
                        name: mode === 'lawn' ? 'lawn' : mode === 'roof' ? 'roof' : 'door',
                        color: 0xcc8844,
                        roughness: rich ? 0.25 : 0.85,
                        metalness: rich ? 0.8 : 0.0,
                    });
                    if (mode === 'lawn') srcMat.userData.materialRole = 'lawn';
                    if (mode === 'roof') srcMat.userData.materialRole = 'roof';
                    const tmpS = new THREE.Scene();
                    const tmpG = makeSkinnedGeo(kind);
                    const tmpM = new THREE.SkinnedMesh(tmpG, srcMat);
                    const bone = new THREE.Bone();
                    tmpM.add(bone);
                    tmpM.bind(new THREE.Skeleton([bone]));
                    tmpS.add(tmpM);
                    a1Weather.prepare(tmpS);
                    a1Haze.prepare(tmpS);
                    for (const clipped of [false, true]) {
                        const mat = bakedMaterial(srcMat, {
                            sum: sumObj, detail: null,
                            manifest: kind === 'model' ? {page: 16, pages: 0} : manifestObj,
                            kind, vertexGlow: false, rich, reflections: rich ? a1Refl : null,
                        });
                        if (clipped) { mat.transparent = true; mat.opacity = 0.8; mat.clippingPlanes = clipPlane; }
                        tmpM.material = mat;
                        for (const target of [null, a1CubeTarget]) {
                            const prevProgs = new Set(renderer.info.programs || []);
                            renderer.setRenderTarget(target, target ? 0 : undefined, 0);
                            renderer.setClearColor(0x000000, 1);
                            renderer.clear(true, true, false);
                            renderer.render(tmpS, a1Cam);
                            const err = gl.getError();
                            for (const p of renderer.info.programs || []) {
                                if (!prevProgs.has(p) && p?.program && !gl.getProgramParameter(p.program, gl.LINK_STATUS)) {
                                    a1Failures.push(`${kind}:${mode}:${rich}:${clipped}:${Boolean(target)}:${gl.getProgramInfoLog(p.program)}`);
                                }
                            }
                            if (err !== gl.NO_ERROR) a1Failures.push(`glError ${err} on ${kind}:${mode}:${rich}:${clipped}:${Boolean(target)}`);
                            if (kind === 'model' && mode === 'solid' && !rich && !clipped && target === null) {
                                // Draw into float rt and verify non-zero pixels!
                                renderer.setRenderTarget(rt);
                                renderer.setClearColor(0x000000, 1);
                                renderer.clear(true, true, false);
                                renderer.render(tmpS, a1Cam);
                                a1DrawnPixels = readRegion(renderer, rt, 60, 60, 8, 8);
                            }
                        }
                        mat.dispose();
                    }
                    tmpG.dispose();
                    srcMat.dispose();
                }
            }
        }
        renderer.localClippingEnabled = prevLocalClip;
        a1CubeTarget.dispose();
        a1Refl.dispose();
        results.a1SkinnedWeatherFailures = a1Failures;
        results.a1SkinnedDrawnPixels = a1DrawnPixels;

        // --- A1 general guard: real buildGarageDoor SkinnedMesh in invented house, applied + captured ---
        const houseScene = new THREE.Scene();
        houseScene.background = new THREE.Color(0.3, 0.5, 0.7);
        const hWeather = installWeatherSurface(houseScene);
        const hHaze = installStageHaze(houseScene);
        hHaze.set({radius: 80, enabled: true});
        const FT = 0.3048;
        const housePlan = {
            buildings: [{
                id: 'b1', position: [0, 0], rotation: 0,
                levels: [{id: 'L1', elevation: 0, wall_height: 9}],
                rooms: [{id: 'gar', level: 'L1', polygon: [[0, 0], [20, 0], [20, 20], [0, 20]]}],
                openings: [{id: 'gd1', kind: 'garage_door', width: 16, head: 7, sill: 0}],
            }],
            site: {lot: [[-20, -20], [40, -20], [40, 40], [-20, 40]]},
        };
        const hWall = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(4, 3)),
            new THREE.MeshStandardMaterial({name: 'interior_wall', color: 0xe0d8cc, roughness: 0.9}));
        hWall.position.set(10 * FT, 1.5, -10 * FT);
        const hMetal = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(1.5, 1.5)),
            new THREE.MeshStandardMaterial({name: 'stainless', color: 0xd0d4d8, roughness: 0.2, metalness: 0.9}));
        hMetal.position.set(12 * FT, 1.5, -10 * FT);
        const gDoor = buildGarageDoor({id: 'gd1', width: 16, sill: 0, head: 7, style: 'raised'}, {
            material: part => new THREE.MeshStandardMaterial({
                name: part === 'pane' ? 'glass' : 'door', color: 0xd8d0c4, roughness: 0.75, metalness: 0,
            }),
        });
        gDoor.userData.garageOpening.building = 'b1';
        for (const c of gDoor.children) Object.assign(c.userData, {kind: 'opening', buildingId: 'b1', pieceId: 'gd1'});
        const gdHolder = new THREE.Group();
        gdHolder.scale.setScalar(FT);
        gdHolder.position.set(10 * FT, 0, 0);
        gdHolder.add(gDoor);
        houseScene.add(hWall, hMetal, gdHolder);
        houseScene.updateMatrixWorld(true);
        gDoor.userData.garageOpening.skeleton.calculateInverses();
        for (const c of gDoor.children) if (c.isSkinnedMesh) c.bind(gDoor.userData.garageOpening.skeleton, c.matrixWorld);
        hWeather.prepare(houseScene);
        hHaze.prepare(houseScene);
        const gdCopies = await modelCopies(houseScene, housePlan);
        const gdManifest = {page: 16, pages: 1, ...placePoints(gdCopies, {page: 16})};
        const gdRaw = packPoints(gdCopies, gdManifest);
        const gdPoints = await readPoints(await compressPoints(gdRaw), gdRaw.length);
        const gdSumTex = makeSumTexture(0.9, 0.9, 0.9, 16, 1 + (gdManifest.vertexPages || 1));
        const gdSum = {texture: gdSumTex, settled: true};
        const gdCam = new THREE.PerspectiveCamera(55, 1, 0.1, 60);
        gdCam.position.set(10 * FT, 1.2, 4); gdCam.lookAt(10 * FT, 1.0, 0); gdCam.updateMatrixWorld(true);
        const gdRefl = createReflections({renderer, scene: houseScene, plan: housePlan, sum: gdSum, camera: gdCam, size: 64});
        const gdFrame = createBakedFrame({
            renderer, scene: houseScene, plan: housePlan, manifest: gdManifest, points: gdPoints,
            sum: gdSum, reflections: gdRefl, camera: gdCam, depthFirst: false,
        });
        gdRefl.apply(gdFrame);
        await gdFrame.apply();
        gdFrame.beforeRender();
        await settleRefl(gdRefl);
        renderer.setRenderTarget(rt);
        renderer.setClearColor(0x000000, 1);
        renderer.clear(true, true, false);
        renderer.render(houseScene, gdCam);
        const gdPixels = readRegion(renderer, rt, 56, 56, 16, 16);
        const brokenAfterHouse = [];
        for (const p of renderer.info.programs || []) {
            if (p?.program && !gl.getProgramParameter(p.program, gl.LINK_STATUS)) {
                brokenAfterHouse.push(p.name || 'unnamed');
            }
        }
        const houseGlErr = gl.getError();
        results.houseGuard = {brokenAfterHouse, houseGlErr, gdPixels};

        // --- A2: Zero synchronous GL queries over a whole warm capture ---
        const warmQueries = {getParameter: 0, isEnabled: 0, checkFramebufferStatus: 0, getError: 0, readPixelsMem: 0};
        let trackQueries = false, pboActive = false;
        const origBind = gl.bindBuffer.bind(gl);
        const origGetP = gl.getParameter.bind(gl);
        const origIsEn = gl.isEnabled.bind(gl);
        const origChkFb = gl.checkFramebufferStatus.bind(gl);
        const origGetErr = gl.getError.bind(gl);
        const origReadPx = gl.readPixels.bind(gl);
        gl.bindBuffer = (t, b) => { if (t === gl.PIXEL_PACK_BUFFER) pboActive = Boolean(b); return origBind(t, b); };
        gl.getParameter = (...a) => { if (trackQueries) warmQueries.getParameter++; return origGetP(...a); };
        gl.isEnabled = (...a) => { if (trackQueries) warmQueries.isEnabled++; return origIsEn(...a); };
        gl.checkFramebufferStatus = (...a) => { if (trackQueries) warmQueries.checkFramebufferStatus++; return origChkFb(...a); };
        gl.getError = (...a) => { if (trackQueries) warmQueries.getError++; return origGetErr(...a); };
        gl.readPixels = (...a) => { if (trackQueries && !pboActive) warmQueries.readPixelsMem++; return origReadPx(...a); };
        try {
            gdRefl.request('immediate');
            trackQueries = true;
            await settleRefl(gdRefl);
            trackQueries = false;
        } finally {
            gl.bindBuffer = origBind;
            gl.getParameter = origGetP;
            gl.isEnabled = origIsEn;
            gl.checkFramebufferStatus = origChkFb;
            gl.getError = origGetErr;
            gl.readPixels = origReadPx;
        }
        results.warmGlQueries = warmQueries;
        gdFrame.dispose(); gdRefl.dispose(); gdSumTex.dispose();

        // --- Must 3 GPU: Known 6x6x6 cube room with 6 distinct face colors -> avg RGB within 3%! ---
        {
            const cubeFaces = [
                {pos: [3, 3, 0], rot: [0, -Math.PI / 2, 0], rgb: [1.0, 0.1, 0.2]},
                {pos: [-3, 3, 0], rot: [0, Math.PI / 2, 0], rgb: [0.1, 0.2, 0.9]},
                {pos: [0, 3, 3], rot: [0, Math.PI, 0], rgb: [0.2, 0.8, 0.1]},
                {pos: [0, 3, -3], rot: [0, 0, 0], rgb: [0.9, 0.7, 0.1]},
                {pos: [0, 6, 0], rot: [Math.PI / 2, 0, 0], rgb: [0.7, 0.3, 0.8]},
                {pos: [0, 0, 0], rot: [-Math.PI / 2, 0, 0], rgb: [0.3, 0.6, 0.5]},
            ];
            const cScene = new THREE.Scene();
            for (const f of cubeFaces) {
                const col = new THREE.Color().setRGB(f.rgb[0], f.rgb[1], f.rgb[2], THREE.LinearSRGBColorSpace);
                const m = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(6, 6)),
                    new THREE.MeshStandardMaterial({name: 'interior_wall', color: col, roughness: 0.9}));
                m.position.set(...f.pos); m.rotation.set(...f.rot);
                cScene.add(m);
            }
            const cMetal = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(0.1, 0.1)),
                new THREE.MeshStandardMaterial({name: 'chrome', color: 0xffffff, roughness: 0.1, metalness: 1.0}));
            cMetal.position.set(0, 3, 0);
            cScene.add(cMetal);
            // Height = 6 m, floor = 0, ceiling = 6 -> put centre at (0, 3, 0) by setting floor_offset so eyeY=3m
            // Note: buildPlaces sets centre.y = min(max.y - 0.2, max(min.y + 0.2, (floor + 5) * FT)).
            // Make a 3.048 m cube centered at (0, 1.524, 0) so eyeY = 5 ft = 1.524 m is the EXACT cube center!
            const S = 10 * FT; // 3.048 m cube: [-S/2, S/2] x [0, S] x [-S/2, S/2], center (0, S/2, 0) = 5 ft!
            const cSceneExact = new THREE.Scene();
            const half = S / 2;
            const exactSpecs = [
                {pos: [half, half, 0], rot: [0, -Math.PI / 2, 0], rgb: cubeFaces[0].rgb},
                {pos: [-half, half, 0], rot: [0, Math.PI / 2, 0], rgb: cubeFaces[1].rgb},
                {pos: [0, half, half], rot: [0, Math.PI, 0], rgb: cubeFaces[2].rgb},
                {pos: [0, half, -half], rot: [0, 0, 0], rgb: cubeFaces[3].rgb},
                {pos: [0, S, 0], rot: [Math.PI / 2, 0, 0], rgb: cubeFaces[4].rgb},
                {pos: [0, 0, 0], rot: [-Math.PI / 2, 0, 0], rgb: cubeFaces[5].rgb},
            ];
            for (const f of exactSpecs) {
                const col = new THREE.Color().setRGB(f.rgb[0], f.rgb[1], f.rgb[2], THREE.LinearSRGBColorSpace);
                const m = new THREE.Mesh(new THREE.PlaneGeometry(S, S),
                    new THREE.MeshBasicMaterial({color: col}));
                m.position.set(...f.pos); m.rotation.set(...f.rot);
                cSceneExact.add(m);
            }
            const cPlan = {
                buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 10}],
                    rooms: [{id: 'cube', level: 'L1', polygon: [[-5, -5], [5, -5], [5, 5], [-5, 5]]}]}],
            };
            const cRefl = createReflections({renderer, scene: cSceneExact, plan: cPlan, sum: sumObj, size: 64});
            cRefl.apply();
            await settleRefl(cRefl);
            const expectedRgb = [0, 1, 2].map(ch => cubeFaces.reduce((s, f) => s + f.rgb[ch], 0) / 6);
            const actualRgb = cRefl.places[1].avg.toArray();
            results.knownCubeAvg = {expected: expectedRgb, actual: actualRgb};
            cRefl.dispose();
        }

        // --- Must 4 GPU: 81 places (tableCapacity = 96), real draw of place 40 (RED) & place 80 (BLUE),
        //     inter-frame table publish, shared UBO disposal, AND active non-block uniform vectors < 224! ---
        {
            const rooms80 = Array.from({length: 80}, (_, i) => {
                const x = (i % 10) * 14, y = Math.floor(i / 10) * 14;
                return {id: `rm${i}`, level: 'L1', polygon: [[x, y], [x + 10, y], [x + 10, y + 10], [x, y + 10]]};
            });
            const p81 = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 10}], rooms: rooms80}]};
            const s81 = new THREE.Scene();
            s81.background = new THREE.Color(0, 0, 0);
            const w81 = installWeatherSurface(s81);
            const h81 = installStageHaze(s81);
            h81.set({radius: 200, enabled: true});
            const addBoxRoom = (rmIdx, hexColor) => {
                const x0 = (rmIdx % 10) * 14, y0 = Math.floor(rmIdx / 10) * 14;
                const cx = (x0 + 5) * FT, cz = -(y0 + 5) * FT, S = 10 * FT, H = 10 * FT;
                const col = new THREE.Color(hexColor);
                const mat = new THREE.MeshStandardMaterial({name: 'interior_wall', color: col, roughness: 0.9, side: THREE.BackSide});
                const m = new THREE.Mesh(chartBox(new THREE.BoxGeometry(S, H, S)), mat);
                m.position.set(cx, H / 2, cz);
                s81.add(m);
                const plate = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(1.5, 1.5)),
                    new THREE.MeshStandardMaterial({name: 'chrome', color: 0xffffff, roughness: 0.02, metalness: 1.0}));
                plate.position.set(cx, 5 * FT, cz);
                s81.add(plate);
                return {cx, cz, plate};
            };
            // Place index 40 is rooms80[39], place index 80 is rooms80[79]; add a small chrome marker
            // to every other room too so all 80 rooms genuinely need table slots (81 places -> 96-slot UBO).
            const sharedChromeMat = new THREE.MeshStandardMaterial({name: 'chrome', color: 0xffffff, roughness: 0.02, metalness: 1.0});
            const smallPlateGeo = chartBox(new THREE.PlaneGeometry(0.4, 0.4));
            for (let i = 0; i < 80; i++) {
                if (i === 39 || i === 79) continue;
                const x0 = (i % 10) * 14, y0 = Math.floor(i / 10) * 14;
                const marker = new THREE.Mesh(smallPlateGeo, sharedChromeMat);
                marker.position.set((x0 + 5) * FT, 5 * FT, -(y0 + 5) * FT);
                s81.add(marker);
            }
            const r40 = addBoxRoom(39, 0xff0000);
            const r80 = addBoxRoom(79, 0x0000ff);
            w81.prepare(s81); h81.prepare(s81);
            const cam40 = new THREE.PerspectiveCamera(45, 1, 0.1, 50);
            cam40.position.set(r40.cx, 5 * FT, r40.cz + 1.4); cam40.lookAt(r40.cx, 5 * FT, r40.cz); cam40.updateMatrixWorld(true);
            const refl81 = createReflections({renderer, scene: s81, plan: p81, sum: sumObj, camera: cam40, size: 64});
            const frame81 = createBakedFrame({renderer, scene: s81, plan: p81, manifest: manifestObj, sum: sumObj, reflections: refl81, depthFirst: false});
            refl81.apply(frame81);
            await frame81.apply();
            frame81.beforeRender();

            // Draw place 40 BEFORE capture (table not ready -> black), then capture, then draw NEXT frame!
            renderer.setRenderTarget(rt); renderer.setClearColor(0x000000, 1); renderer.clear();
            renderer.render(s81, cam40);
            const p40Before = readRegion(renderer, rt, 60, 60, 8, 8);

            // Capture in-view place 40 -> publishes into UBO between frames!
            for (let i = 0; i < 200; i++) {
                if (!refl81.step({still: true})) break;
                if (i % 4 === 3 || refl81.stats().activeCapture) await new Promise(r => setTimeout(r, 0));
            }

            renderer.setRenderTarget(rt); renderer.clear();
            renderer.render(s81, cam40);
            const p40After = readRegion(renderer, rt, 60, 60, 8, 8);

            // Move camera to place 80 and capture place 80!
            cam40.position.set(r80.cx, 5 * FT, r80.cz + 1.4); cam40.lookAt(r80.cx, 5 * FT, r80.cz); cam40.updateMatrixWorld(true);
            for (let i = 0; i < 200; i++) {
                if (!refl81.step({still: true})) break;
                if (i % 4 === 3 || refl81.stats().activeCapture) await new Promise(r => setTimeout(r, 0));
            }
            renderer.setRenderTarget(rt); renderer.clear();
            renderer.render(s81, cam40);
            const p80After = readRegion(renderer, rt, 60, 60, 8, 8);

            // Count active default-block (non-UBO) uniform vectors in the 96-place rich program!
            let rich96UniformVectors = 9999;
            let rich96UboSize = 0;
            const richMesh81 = s81.children.find(n => n.material?.userData?.bakedRich);
            const richProg = renderer.properties.get(richMesh81.material)?.currentProgram;
            if (richProg?.program) {
                const p = richProg.program;
                const nActive = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
                const indices = Array.from({length: nActive}, (_, i) => i);
                const blockIndices = gl.getActiveUniforms(p, indices, gl.UNIFORM_BLOCK_INDEX);
                let vecs = 0;
                for (let i = 0; i < nActive; i++) {
                    if (blockIndices[i] !== -1) continue; // in UBO, not default uniform block!
                    const info = gl.getActiveUniform(p, i);
                    const isSampler = info.type === gl.SAMPLER_2D || info.type === gl.SAMPLER_CUBE || info.type === gl.SAMPLER_2D_ARRAY;
                    if (isSampler) continue;
                    const mult = (info.type === gl.FLOAT_MAT4) ? 4 : (info.type === gl.FLOAT_MAT3) ? 3 : 1;
                    vecs += info.size * mult;
                }
                rich96UniformVectors = vecs;
                const bIdx = gl.getUniformBlockIndex(p, 'BakedPlaces');
                if (bIdx !== gl.INVALID_INDEX) {
                    rich96UboSize = gl.getActiveUniformBlockParameter(p, bIdx, gl.UNIFORM_BLOCK_DATA_SIZE);
                }
            }
            const sharedGroupOk = Boolean(refl81.placeGroup && richMesh81.material.uniformsGroups?.includes(refl81.placeGroup));
            results.ubo81 = {
                places: refl81.places.length,
                tableCap: refl81.tableCapacity,
                p40Before, p40After, p80After,
                rich96UniformVectors, rich96UboSize, sharedGroupOk,
            };
            frame81.dispose(); refl81.dispose();
        }

        // --- Should 2 GPU: 200+ captured faces with instanced baked plant -> 0 new VAOs after warmup! ---
        {
            const pScene = new THREE.Scene();
            pScene.background = new THREE.Color(0.2, 0.3, 0.4);
            const pGeo = new THREE.PlaneGeometry(1, 2);
            const vc = pGeo.attributes.position.count;
            const cr = new Float32Array(vc * 9);
            for (let i = 0; i < vc; i++) { cr[i * 9] = 0.5; cr[i * 9 + 4] = 0.5; cr[i * 9 + 8] = 1; }
            pGeo.setAttribute('plantCardCrown', new THREE.BufferAttribute(cr, 9));
            const pTex = new THREE.DataTexture(new Uint8Array([40, 180, 40, 255]), 1, 1, THREE.RGBAFormat);
            pTex.needsUpdate = true;
            const pMat = new THREE.MeshStandardMaterial({name: 'foliage', map: pTex, alphaTest: 0.5});
            pMat.userData.seasonFoliage = 'card';
            const inst = new THREE.InstancedMesh(pGeo, pMat, 2);
            inst.setMatrixAt(0, new THREE.Matrix4().makeTranslation(0, 1.5, -3));
            inst.setMatrixAt(1, new THREE.Matrix4().makeTranslation(3, 1.5, 0));
            inst.instanceMatrix.needsUpdate = true;
            const pYardMetal = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(1, 1)),
                new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
            pYardMetal.position.set(-10 * FT, 1.5, 10 * FT);
            pScene.add(inst, pYardMetal);
            const pRefl = createReflections({renderer, scene: pScene, plan: {buildings: []}, sum: sumObj, size: 32});
            const pFrame = createBakedFrame({renderer, scene: pScene, plan: {buildings: []}, manifest: manifestObj, sum: sumObj, reflections: pRefl, depthFirst: false});
            pRefl.apply(pFrame);
            await pFrame.apply();
            pFrame.beforeRender();
            // First capture warms everything
            await settleRefl(pRefl);
            let vaoCreated = 0;
            const origCreateVao = gl.createVertexArray.bind(gl);
            gl.createVertexArray = () => { vaoCreated++; return origCreateVao(); };
            try {
                // Capture 35 * 6 = 210 faces!
                for (let cap = 0; cap < 35; cap++) {
                    pRefl.request('immediate');
                    await settleRefl(pRefl, 100);
                }
            } finally {
                gl.createVertexArray = origCreateVao;
            }
            results.plant200FacesNewVaos = vaoCreated;
            pFrame.dispose(); pRefl.dispose(); pGeo.dispose(); pMat.dispose(); pTex.dispose();
        }

        // --- Should 4 GPU: Kept picture has identical pixels after growing the array! ---
        {
            const gPlan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 10}],
                rooms: [{id: 'keep', level: 'L1', polygon: [[-5, -5], [5, -5], [5, 5], [-5, 5]]}]}]};
            const gScene = new THREE.Scene();
            const S = 10 * FT;
            const boxW = new THREE.Mesh(new THREE.BoxGeometry(S, S, S),
                new THREE.MeshBasicMaterial({color: 0xcc4488, side: THREE.BackSide}));
            boxW.position.set(0, S / 2, 0);
            gScene.add(boxW);
            const gRefl = createReflections({renderer, scene: gScene, plan: gPlan, sum: sumObj, size: 64});
            gRefl.apply();
            await settleRefl(gRefl);
            const sampleLayer = (layer, lod = 0.0) => {
                const mat = new THREE.ShaderMaterial({
                    uniforms: {tex: gRefl.uniforms.bakedRefl, layer: {value: layer}, lod: {value: lod}},
                    vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
                    fragmentShader: `precision highp float; precision highp sampler2DArray;
                        uniform sampler2DArray tex; uniform float layer; uniform float lod; varying vec2 vUv;
                        void main(){ gl_FragColor = vec4(textureLod(tex, vec3(vUv, layer), lod).rgb, 1.0); }`,
                });
                const qs = new THREE.Scene();
                qs.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), mat));
                const qc = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
                renderer.setRenderTarget(rt); renderer.clear(); renderer.render(qs, qc);
                const px = readRegion(renderer, rt, 16, 16, 96, 96);
                mat.dispose();
                return px;
            };
            const keepBefore = sampleLayer(gRefl.places[1].layer, 0.0);
            const keepMip2Before = sampleLayer(gRefl.places[1].layer, 2.0);
            const depthBefore = gRefl.stats().allocatedLayers;
            // Grow from 1 room (depth 3) to 8 rooms (depth 10)!
            for (let k = 1; k < 8; k++) {
                gPlan.buildings[0].rooms.push({
                    id: `extra${k}`, level: 'L1',
                    polygon: [[k * 15, 0], [k * 15 + 10, 0], [k * 15 + 10, 10], [k * 15, 10]],
                });
            }
            let growthLinkPrograms = 0;
            const origLinkProg = gl.linkProgram.bind(gl);
            gl.linkProgram = (...a) => { growthLinkPrograms++; return origLinkProg(...a); };
            gRefl.apply();
            // Step ONLY the growth copy steps first and verify 0 programs linked during growth!
            let growthSteps = 0;
            while (gRefl.stats().allocatedLayers === depthBefore && growthSteps++ < 50) {
                gRefl.step({still: true});
            }
            gl.linkProgram = origLinkProg;
            await settleRefl(gRefl, 600);
            const depthAfter = gRefl.stats().allocatedLayers;
            const keepAfter = sampleLayer(gRefl.places[1].layer, 0.0);
            const keepMip2After = sampleLayer(gRefl.places[1].layer, 2.0);
            results.growPreservesPixels = {depthBefore, depthAfter, keepBefore, keepAfter, keepMip2Before, keepMip2After, growthLinkPrograms};
            gRefl.dispose();
        }

        // --- Round-3 Should 4 GPU: 256 and 257 needed places at 16 KiB limit link and draw cleanly ---
        {
            const testBlockCap = async (roomCount) => {
                const rooms = Array.from({length: roomCount}, (_, i) => {
                    const x = (i % 20) * 14, y = Math.floor(i / 20) * 14;
                    return {id: `rm${i}`, level: 'L1', polygon: [[x, y], [x + 10, y], [x + 10, y + 10], [x, y + 10]]};
                });
                const pl = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}], rooms}]};
                const sc = new THREE.Scene();
                sc.background = new THREE.Color(0.2, 0.6, 0.3);
                const rMat = new THREE.MeshStandardMaterial({name: 'chrome', color: 0xffffff, roughness: 0.05, metalness: 1.0});
                // Yard exterior plate so yard is needed too (1 + roomCount needed total!)
                const extP = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(1.5, 1.5)), rMat);
                extP.position.set(-20 * FT, 1.5, 20 * FT);
                sc.add(extP);
                for (let i = 0; i < roomCount; i++) {
                    const s = i === 3 ? 0.2 : 1.0;
                    const p = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(s, s)), rMat);
                    const x = (i % 20) * 14 + 5, y = Math.floor(i / 20) * 14 + 5;
                    p.position.set(x * FT, 1.5, -y * FT);
                    sc.add(p);
                }
                const c = new THREE.PerspectiveCamera(45, 1, 0.1, 50);
                c.position.set(-20 * FT, 1.5, 20 * FT + 2.0); c.lookAt(-20 * FT, 1.5, 20 * FT); c.updateMatrixWorld(true);
                const origGetP = gl.getParameter.bind(gl);
                gl.getParameter = k => k === gl.MAX_UNIFORM_BLOCK_SIZE ? 16384 : origGetP(k);
                let rf;
                try {
                    rf = createReflections({renderer, scene: sc, plan: pl, sum: sumObj, camera: c, size: 32});
                } finally {
                    gl.getParameter = origGetP;
                }
                const fr = createBakedFrame({renderer, scene: sc, plan: pl, manifest: manifestObj, sum: sumObj, reflections: rf, depthFirst: false});
                rf.apply(fr);
                await fr.apply();
                fr.beforeRender();
                while (gl.getError() !== gl.NO_ERROR) {}
                renderer.setRenderTarget(rt); renderer.clear(); renderer.render(sc, c);
                const err = gl.getError();
                const richM = sc.children.find(n => n.material?.userData?.bakedRich);
                const prog = renderer.properties.get(richM.material)?.currentProgram;
                const linked = Boolean(prog?.program && gl.getProgramParameter(prog.program, gl.LINK_STATUS));
                let uboSize = 0;
                if (linked) {
                    const bIdx = gl.getUniformBlockIndex(prog.program, 'BakedPlaces');
                    if (bIdx !== gl.INVALID_INDEX) uboSize = gl.getActiveUniformBlockParameter(prog.program, bIdx, gl.UNIFORM_BLOCK_DATA_SIZE);
                }
                const st = rf.stats();
                fr.dispose(); rf.dispose(); rMat.dispose();
                return {tableCapacity: st.tableCapacity, overflowPlaces: st.overflowPlaces, uboSize, linked, err};
            };
            results.r3Should4Gpu = {
                n256: await testBlockCap(255),
                n257: await testBlockCap(256),
            };
        }

        // --- Round-3 Must 1 GPU: real Three.js createProgramWarmup reports exact key via onProgramKey before skip ---
        {
            const kMat1 = new THREE.MeshBasicMaterial({color: 0xff0000});
            const kMat2 = new THREE.MeshBasicMaterial({color: 0x00ff00});
            const kGeo = new THREE.PlaneGeometry(1, 1);
            const kMesh1 = new THREE.Mesh(kGeo, kMat1);
            const kMesh2 = new THREE.Mesh(kGeo, kMat2);
            const kScene = new THREE.Scene();
            kScene.add(kMesh1, kMesh2);
            const kCam = new THREE.PerspectiveCamera(45, 1, 0.1, 50);
            const seenKeys = [];
            const dedupSet = new Set();
            let yieldedProgs = 0;
            const warm = renderer.createProgramWarmup([kMesh1, kMesh2], kCam, kScene, {
                programKeys: dedupSet,
                destination: null,
                shadows: false,
                prepare() {},
                onProgramKey(obj, _mat, key) { seenKeys.push({id: obj.id, key}); },
            });
            for (const p of warm) if (p) yieldedProgs++;
            results.r3Must1OnProgramKey = {
                seenCount: seenKeys.length,
                sameKey: seenKeys.length === 2 && seenKeys[0].key === seenKeys[1].key,
                distinctObjs: seenKeys.length === 2 && seenKeys[0].id !== seenKeys[1].id,
                yieldedProgs,
            };
            kGeo.dispose(); kMat1.dispose(); kMat2.dispose();
        }

        // --- Round-3 Must 2 GPU: 50 rebuilds with instanced plant kept + 50 remove/add cycles -> flat live VAOs! ---
        {
            const r2Plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
                rooms: [{id: 'rm0', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
            const r2Scene = new THREE.Scene();
            r2Scene.background = new THREE.Color(0.2, 0.3, 0.4);
            const pGeo = new THREE.PlaneGeometry(1, 2);
            const vc = pGeo.attributes.position.count;
            const cr = new Float32Array(vc * 9);
            for (let i = 0; i < vc; i++) { cr[i * 9] = 0.5; cr[i * 9 + 4] = 0.5; cr[i * 9 + 8] = 1; }
            pGeo.setAttribute('plantCardCrown', new THREE.BufferAttribute(cr, 9));
            const pTex = new THREE.DataTexture(new Uint8Array([40, 180, 40, 255]), 1, 1, THREE.RGBAFormat);
            pTex.needsUpdate = true;
            const pMat = new THREE.MeshStandardMaterial({name: 'foliage', map: pTex, alphaTest: 0.5});
            pMat.userData.seasonFoliage = 'card';
            const inst = new THREE.InstancedMesh(pGeo, pMat, 2);
            inst.setMatrixAt(0, new THREE.Matrix4().makeTranslation(0, 1.5, -3));
            inst.setMatrixAt(1, new THREE.Matrix4().makeTranslation(3, 1.5, 0));
            inst.instanceMatrix.needsUpdate = true;
            // Exterior metal so yard is needed
            const extM = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(1, 1)),
                new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9}));
            extM.position.set(-10 * FT, 1.5, 10 * FT);
            r2Scene.add(inst, extM);

            const r2Refl = createReflections({renderer, scene: r2Scene, plan: r2Plan, sum: sumObj, size: 32});
            const r2Frame = createBakedFrame({renderer, scene: r2Scene, plan: r2Plan, manifest: manifestObj, sum: sumObj, reflections: r2Refl, depthFirst: false});
            r2Refl.apply(r2Frame);
            await r2Frame.apply();
            r2Frame.beforeRender();
            await settleRefl(r2Refl);
            const baseProxyId = r2Frame.captureWarmupTargets().meshes.find(m => m.isInstancedMesh).id;

            let liveVaos = 0;
            const origCreateVao = gl.createVertexArray.bind(gl);
            const origDeleteVao = gl.deleteVertexArray.bind(gl);
            gl.createVertexArray = () => { liveVaos++; return origCreateVao(); };
            gl.deleteVertexArray = (v) => { if (v) liveVaos--; return origDeleteVao(v); };
            let maxLiveVaosKeep = 0, proxyIdsAllMatch = true;
            let maxLiveVaosChurn = 0;
            try {
                // 50 rebuilds with changing place table, inst kept, yard captured each time
                for (let i = 0; i < 50; i++) {
                    r2Plan.buildings[0].rooms[0].polygon = [[i * 0.2, 0], [10 + i * 0.2, 0], [10 + i * 0.2, 10], [i * 0.2, 10]];
                    r2Refl.apply(r2Frame);
                    await r2Frame.apply();
                    const pid = r2Frame.captureWarmupTargets().meshes.find(m => m.isInstancedMesh).id;
                    if (pid !== baseProxyId) proxyIdsAllMatch = false;
                    r2Refl.request('immediate');
                    await settleRefl(r2Refl, 100);
                    if (liveVaos > maxLiveVaosKeep) maxLiveVaosKeep = liveVaos;
                }
                const liveVaosAfter50Rebuilds = liveVaos;

                // Plant removed and added again 50 times (rebuilt + yard captured each time)
                for (let i = 0; i < 50; i++) {
                    r2Scene.remove(inst);
                    r2Plan.buildings[0].rooms[0].polygon = [[20 + i * 0.2, 0], [30 + i * 0.2, 0], [30 + i * 0.2, 10], [20 + i * 0.2, 10]];
                    r2Refl.apply(r2Frame);
                    await r2Frame.apply();
                    r2Scene.add(inst);
                    r2Plan.buildings[0].rooms[0].polygon = [[40 + i * 0.2, 0], [50 + i * 0.2, 0], [50 + i * 0.2, 10], [40 + i * 0.2, 10]];
                    r2Refl.apply(r2Frame);
                    await r2Frame.apply();
                    r2Refl.request('immediate');
                    await settleRefl(r2Refl, 100);
                    if (liveVaos > maxLiveVaosChurn) maxLiveVaosChurn = liveVaos;
                }
                results.r3Must2Vaos = {proxyIdsAllMatch, liveVaosAfter50Rebuilds, maxLiveVaosKeep, liveVaosAfter50Churn: liveVaos, maxLiveVaosChurn};
            } finally {
                gl.createVertexArray = origCreateVao;
                gl.deleteVertexArray = origDeleteVao;
            }
            r2Frame.dispose(); r2Refl.dispose(); pGeo.dispose(); pMat.dispose(); pTex.dispose();
        }

        // --- Round-3 Should 3 GPU: Dispose store -> draw -> apply -> draw -> GL uniform buffer count returns to start! ---
        {
            const s3Plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
                rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}]}]};
            const s3Scene = new THREE.Scene();
            const m3 = new THREE.Mesh(chartBox(new THREE.PlaneGeometry(2, 2)),
                new THREE.MeshStandardMaterial({name: 'stainless', color: 0xd0d4d8, roughness: 0.2, metalness: 0.9}));
            m3.position.set(5 * FT, 1.5, -5 * FT);
            s3Scene.add(m3);
            const cam3 = new THREE.PerspectiveCamera(45, 1, 0.1, 50);
            cam3.position.set(5 * FT, 1.5, -2 * FT); cam3.lookAt(5 * FT, 1.5, -5 * FT); cam3.updateMatrixWorld(true);

            const uboBufs = new Set();
            const origBindBase = gl.bindBufferBase.bind(gl);
            const origBindBuf = gl.bindBuffer.bind(gl);
            const origDelBuf = gl.deleteBuffer.bind(gl);
            gl.bindBufferBase = (target, idx, buf) => {
                if (target === gl.UNIFORM_BUFFER && buf) uboBufs.add(buf);
                return origBindBase(target, idx, buf);
            };
            gl.bindBuffer = (target, buf) => {
                if (target === gl.UNIFORM_BUFFER && buf) uboBufs.add(buf);
                return origBindBuf(target, buf);
            };
            gl.deleteBuffer = (buf) => {
                if (buf) uboBufs.delete(buf);
                return origDelBuf(buf);
            };
            try {
                const startUbos = uboBufs.size;
                const s3Refl = createReflections({renderer, scene: s3Scene, plan: s3Plan, sum: sumObj, size: 32});
                const s3Frame = createBakedFrame({renderer, scene: s3Scene, plan: s3Plan, manifest: manifestObj, sum: sumObj, reflections: s3Refl, depthFirst: false});
                s3Refl.apply(s3Frame);
                await s3Frame.apply();
                s3Frame.beforeRender();
                renderer.setRenderTarget(rt); renderer.clear(); renderer.render(s3Scene, cam3);
                const ubosAfterFirstDraw = uboBufs.size;
                s3Refl.dispose();
                const ubosAfterStoreDispose = uboBufs.size;
                renderer.setRenderTarget(rt); renderer.clear(); renderer.render(s3Scene, cam3);
                const ubosAfterDrawWithDisposedStore = uboBufs.size;
                await s3Frame.apply();
                s3Frame.beforeRender();
                const ubosAfterRebuild = uboBufs.size;
                renderer.setRenderTarget(rt); renderer.clear(); renderer.render(s3Scene, cam3);
                const ubosAfterFinalDraw = uboBufs.size;
                results.r3Should3Ubos = {
                    startUbos, ubosAfterFirstDraw, ubosAfterStoreDispose,
                    ubosAfterDrawWithDisposedStore, ubosAfterRebuild, ubosAfterFinalDraw,
                };
                s3Frame.dispose();
            } finally {
                gl.bindBufferBase = origBindBase;
                gl.bindBuffer = origBindBuf;
                gl.deleteBuffer = origDelBuf;
            }
        }

        litSum.dispose();
    }

    rt.dispose();
    renderer.dispose();
    return results;
};
</script></body></html>
"""


def run_gpu():
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT), **kwargs)

        def do_GET(self):
            if self.path == '/test_reflections.html':
                body = GPU_HTML.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def log_message(self, *args):
            pass

    with socketserver.TCPServer(('127.0.0.1', 0), Handler) as httpd:
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(args=['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'])
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{port}/test_reflections.html')
                res = page.evaluate('window.runGpuTests()')
                browser.close()
                if errors:
                    raise AssertionError(f'Browser errors: {errors}')
        finally:
            httpd.shutdown()

    # Check Test 3: chrome ball reflects red (+X) on right, blue (-X) on left, green (+Z) in center, brighter ceiling (+Y) than floor (-Y)
    cb = res['chromeBall']
    assert cb['rightPx'][0] > 0.6 and cb['rightPx'][2] < 0.15, f'Right side of chrome ball should reflect red wall: {cb}'
    assert cb['leftPx'][2] > 0.6 and cb['leftPx'][0] < 0.15, f'Left side of chrome ball should reflect blue wall: {cb}'
    assert cb['centerPx'][1] > 0.6 and cb['centerPx'][0] < 0.15, f'Center of chrome ball should reflect green wall: {cb}'
    assert cb['topPx'][0] > cb['bottomPx'][0] * 1.4, f'Top (+Y ceiling) should reflect brighter than bottom (-Y floor): {cb}'

    # Box-corrected off-center chrome plate must reflect RED (+X wall), NOT green (+Z wall)!
    bcp = res['boxCorrectedPlate']
    assert bcp[0] > 0.6 and bcp[1] < 0.2, f'Box-corrected plate should reflect red +X wall, got {bcp}'

    # Blur grows monotonically with roughness
    bg = res['blurGradients']
    assert bg[0] > bg[1] > bg[2] > bg[3], f'Blur gradient did not decrease monotonically with roughness: {bg}'

    # Seam check: no discontinuity across octahedral edge or corner seams at any roughness!
    for entry in res['seamJumps']:
        assert entry['maxStep'] < 0.08, f'Visible octahedral seam detected: {entry}'

    # Check Test 4: metal zero diffuse, white non-metal within 2%
    mb = res['metalInBlackRoom']
    assert max(mb) < 0.005, f'Metal in black room with bright baked light should have 0 diffuse, got {mb}'
    for key in ('whitePlain', 'whiteRich'):
        px = res[key]
        for c in range(3):
            assert abs(px[c] - 0.5) / 0.5 <= 0.02, f'{key} drifted >2% from baked colour 0.5: {px}'

    # Check Test 6: 10 consecutive captures drift <= 1%
    tc = res['tenCaptures']
    assert tc[0] > 0.1, f'Expected non-zero reflection brightness, got {tc}'
    for i, val in enumerate(tc):
        drift = abs(val - tc[0]) / tc[0]
        assert drift <= 0.01, f'Capture {i} drifted {drift:.4f} > 1% from capture 0: {tc}'

    # Check Test 7 (GPU): real WebGLRenderer stats & frame stats unchanged
    assert res['gpuStatsUnchanged'] is True, 'frame.stats() changed during capture'
    assert res['gpuRenderCallsUnchanged'] is True, 'renderer.info.render.calls changed during capture'
    assert res['gpuRenderTrisUnchanged'] is True, 'renderer.info.render.triangles changed during capture'

    # Check Test 8 (GPU): shaded corner, normal bump, glass fresnel, moving water
    sc = res['shadedCorner']
    lit_lum = sum(sc['lit']) / 3
    dark_lum = sum(sc['dark']) / 3
    assert lit_lum > dark_lum * 3.0, f'Shaded corner reflection did not attenuate: {sc}'
    nb = res['normalBump']
    assert nb['flat'][1] > nb['flat'][0] * 2.0, f'Flat chrome plate should reflect green +Z wall: {nb}'
    assert nb['bumped'][0] > nb['bumped'][1] * 1.5, f'Tilted normal map should bend reflection toward red +X wall: {nb}'
    gf = res['glassFresnel']
    assert sum(gf['graze']) > sum(gf['head']) * 2.0, f'Glass grazing reflection should exceed head-on: {gf}'
    assert res['waterWaveDiff'] > 0.02, f'Water surface waves did not animate over waterTime: {res["waterWaveDiff"]}'

    # Check Test 9 (GPU): round-1 fixes
    pa = res['placeAvg']
    assert sum(pa['avg1']) / 3 > 0.08, f'True spherical placeAvg should be non-zero even when +Z is black: {pa}'
    for c in range(3):
        assert abs(pa['avg1'][c] - pa['avg2'][c]) < 0.04, f'placeAvg must be rotation-invariant: {pa}'
    assert res['skinnedRichCompileOk'] is True, f'Skinned rich material failed to compile in WebGL2: {res.get("skinnedRichDebug")}'
    nus = res['nonUniformScalePx']
    assert nus[1] > 0.5 and nus[1] > nus[0] * 2.0, f'Non-uniform scale (2,1,1) should reflect green +Y ceiling via inverse-transpose, got {nus}'
    bmp = res['boxMissPx']
    assert bmp[1] > 0.5 and bmp[1] > bmp[0] * 2.0, f'Box miss should sample unprojected +Y green direction, got {bmp}'
    mls = res['mixedLightShadowPx']
    assert max(mls) < 0.25, f'Shadowed rich surface with dark old yard capture got false sun highlight: {mls}'
    gc = res['glassCabinet']
    assert gc['assignedPlace'] == 1, f'Glass-front cabinet must use kitchen place 1, not yard 0: {gc}'
    assert gc['baked'][2] > gc['baked'][0], f'Kitchen glass-front cabinet must keep pale blue tint (B > R): {gc}'
    baked_lum = 0.2126 * gc['baked'][0] + 0.7152 * gc['baked'][1] + 0.0722 * gc['baked'][2]
    high_lum = 0.2126 * gc['high'][0] + 0.7152 * gc['high'][1] + 0.0722 * gc['high'][2]
    assert abs(baked_lum - high_lum) / max(high_lum, 1e-4) <= 0.20, f'Glass-front cabinet luminance missed High by >20%: baked={baked_lum:.4f}, high={high_lum:.4f}, raw={gc}'

    # Check Test 10 (GPU — Round 2)
    assert res['a1SkinnedWeatherFailures'] == [], f'A1 skinned Baked weather compile/link failures: {res["a1SkinnedWeatherFailures"]}'
    assert max(res['a1SkinnedDrawnPixels']) > 0.1, f'A1 skinned Baked weather draw did not change pixels: {res["a1SkinnedDrawnPixels"]}'
    hg = res['houseGuard']
    assert hg['brokenAfterHouse'] == [], f'A1 general guard found unlinked programs: {hg}'
    assert hg['houseGlErr'] == 0, f'A1 general guard found GL error: {hg}'
    assert max(hg['gdPixels']) > 0.05, f'A1 garage door did not draw visible pixels: {hg}'

    wq = res['warmGlQueries']
    assert all(v == 0 for v in wq.values()), f'A2 warm capture made synchronous GL queries: {wq}'

    kca = res['knownCubeAvg']
    for c in range(3):
        err = abs(kca['actual'][c] - kca['expected'][c]) / max(kca['expected'][c], 1e-4)
        assert err <= 0.03, f'Must 3 known cubemap avg channel {c} off by {err:.4f} > 3%: {kca}'

    u81 = res['ubo81']
    assert u81['places'] == 81 and u81['tableCap'] == 96, f'Must 4 expected 81 places / 96 cap: {u81}'
    assert u81['sharedGroupOk'] is True, f'Must 4 rich materials must share store UniformsGroup: {u81}'
    assert max(u81['p40Before']) < 0.01, f'Must 4 place 40 should be black before capture: {u81}'
    assert u81['p40After'][0] > 0.6 and u81['p40After'][2] < 0.15, f'Must 4 place 40 must reflect RED after inter-frame publish: {u81}'
    assert u81['p80After'][2] > 0.6 and u81['p80After'][0] < 0.15, f'Must 4 place 80 must reflect BLUE: {u81}'
    assert u81['rich96UniformVectors'] < 224, f'Must 4 96-place rich shader used {u81["rich96UniformVectors"]} >= 224 uniform vectors: {u81}'
    assert u81['rich96UboSize'] >= 96 * 4 * 16, f'Must 4 BakedPlaces UBO size too small: {u81}'

    assert res['plant200FacesNewVaos'] == 0, f'Should 2 created {res["plant200FacesNewVaos"]} VAOs over 210 captured faces'

    gp = res['growPreservesPixels']
    assert gp['depthAfter'] > gp['depthBefore'], f'Should 4 array did not grow: {gp}'
    assert gp['growthLinkPrograms'] == 0, f'Should 5 linked {gp["growthLinkPrograms"]} programs during growth step: {gp}'
    for c in range(3):
        assert abs(gp['keepAfter'][c] - gp['keepBefore'][c]) < 1e-3, f'Should 4 kept picture changed mip 0 pixels after grow: {gp}'
        assert abs(gp['keepMip2After'][c] - gp['keepMip2Before'][c]) < 1e-3, f'Should 5 kept picture changed mip 2 pixels after grow: {gp}'

    s4g = res['r3Should4Gpu']
    assert s4g['n256']['linked'] is True and s4g['n256']['err'] == 0, f'Should 4 256 needed failed to link: {s4g}'
    assert s4g['n256']['tableCapacity'] == 256 and s4g['n256']['overflowPlaces'] == 0 and s4g['n256']['uboSize'] <= 16384, f'Should 4 256 needed mismatch: {s4g}'
    assert s4g['n257']['linked'] is True and s4g['n257']['err'] == 0, f'Should 4 257 needed failed to link: {s4g}'
    assert s4g['n257']['tableCapacity'] == 256 and s4g['n257']['overflowPlaces'] == 1 and s4g['n257']['uboSize'] <= 16384, f'Should 4 257 needed mismatch: {s4g}'

    m1k = res['r3Must1OnProgramKey']
    assert m1k['seenCount'] == 2 and m1k['sameKey'] is True and m1k['distinctObjs'] is True and m1k['yieldedProgs'] == 1, f'Must 1 onProgramKey real Three check failed: {m1k}'

    m2 = res['r3Must2Vaos']
    assert m2['proxyIdsAllMatch'] is True, f'Must 2 proxy id changed across 50 rebuilds: {m2}'
    assert m2['liveVaosAfter50Rebuilds'] <= 1 and m2['maxLiveVaosKeep'] <= 1, f'Must 2 VAOs leaked across 50 rebuilds: {m2}'
    assert m2['liveVaosAfter50Churn'] <= 2 and m2['maxLiveVaosChurn'] <= 3, f'Must 2 VAOs leaked across 50 remove/add cycles: {m2}'

    s3 = res['r3Should3Ubos']
    assert s3['ubosAfterFirstDraw'] == s3['startUbos'] + 1, f'Should 3 expected 1 live UBO: {s3}'
    assert s3['ubosAfterStoreDispose'] == s3['startUbos'] + 1, f'Should 3 UBO must stay live until frame detaches: {s3}'
    assert s3['ubosAfterDrawWithDisposedStore'] == s3['startUbos'] + 1, f'Should 3 draw must not allocate extra UBO: {s3}'
    assert s3['ubosAfterRebuild'] == s3['startUbos'], f'Should 3 UBO must free on frame rebuild: {s3}'
    assert s3['ubosAfterFinalDraw'] == s3['startUbos'], f'Should 3 UBO count must return to start after final draw: {s3}'

    print('WebGL2 GPU reflection tests passed:', json.dumps({
        'format': res['format'],
        'fallbackUsed': res['fallbackUsed'],
        'blurGradients': [round(v, 4) for v in bg],
        'maxSeamStep': round(max(e['maxStep'] for e in res['seamJumps']), 4),
        'whitePlain': [round(v, 4) for v in res['whitePlain']],
        'whiteRich': [round(v, 4) for v in res['whiteRich']],
        'captureDriftPct': round(max(abs(v - tc[0]) / tc[0] * 100 for v in tc), 4),
        'rich96UniformVectors': u81['rich96UniformVectors'],
        'warmGlQueries': wq,
        'plant200FacesNewVaos': res['plant200FacesNewVaos'],
    }))


if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    run(NODE_SCRIPT)
    run_node_gc()
    run_gpu()
