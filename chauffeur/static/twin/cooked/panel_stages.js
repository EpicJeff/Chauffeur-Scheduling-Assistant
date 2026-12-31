import * as THREE from 'three';

export const COOKED_STAGES = ['rest','orbit','orbit-half','no-plants','no-models',
    'no-reflections','no-textures','empty','room','room-look','lamp','rest-again'];

export function withoutReflectionLookups(material) {
    const compile=material.onBeforeCompile, key=material.customProgramCacheKey();
    material.customProgramCacheKey=()=>key+':panel-no-reflections';
    material.onBeforeCompile=function(shader,...args) {
        compile.call(this,shader,...args);
        shader.fragmentShader=shader.fragmentShader.replace(
            /vec3 richSampleOct\([^)]*\)\s*\{[^}]*\}/,
            'vec3 richSampleOct(vec3 dir, float roughness, int idx) { return vec3(0.0); }');
    };
}

// Saved positions are in the same world metres as the saved camera target.
export function kitchenLamp(view) {
    const target=view.saved.views.find(v=>v.name==='kitchen')?.camera.target;
    if (!target) return null;
    const strengths=new Map();
    for (const item of view.saved.light.glow.items) {
        const lamp=view.lamps.find(l=>l.id===item.lamp || l.members.includes(item.lamp));
        if (!lamp) continue;
        const distance=item.position.reduce((n,v,i)=>n+(v-target[i])**2,0);
        const strength=lamp.onRgb.reduce((n,v)=>n+v,0)/Math.max(.01,distance);
        if (strength<=0) continue;
        strengths.set(lamp,Math.max(strengths.get(lamp) ?? 0,strength));
    }
    return [...strengths].sort((a,b)=>b[1]-a[1])[0]?.[0] ?? null;
}

export function createCookedStages(view, now=()=>performance.now()) {
    return async (name,scope) => {
        const {camera,controls,renderer,draws}=view;
        const original={view:view.view, position:camera.position.clone(), target:controls.target.clone(),
            enabled:controls.enabled, auto:controls.autoRotate, ratio:renderer.getPixelRatio()};
        scope.defer(()=>{
            view.go(original.view); camera.position.copy(original.position); controls.target.copy(original.target);
            controls.enabled=original.enabled; controls.autoRotate=original.auto;
            renderer.setPixelRatio(original.ratio); camera.lookAt(controls.target); view.render();
        });
        controls.enabled=false; controls.autoRotate=false;
        const room=['room','room-look','lamp'].includes(name);
        if (room && !view.views.includes('kitchen')) return {skipped:'no-room'};
        view.go(room?'kitchen':'overview');
        if (name==='orbit-half') renderer.setPixelRatio(original.ratio*.5);
        const offset=camera.position.clone().sub(controls.target), eye=camera.position.clone(), look=controls.target.clone().sub(eye);
        const metrics={mixed_hidden_triangles:0,mixed_kept_triangles:0};
        const hidden=[];
        for (const row of draws.rows) {
            if (!row.mesh.visible) continue;
            const index=view.views.indexOf(view.view), kinds=row.kinds?.[index];
            const material=view.saved.materials[view.saved.draws[draws.rows.indexOf(row)].show[index]?.material];
            const total=(row.mesh.geometry.index?.count ?? row.mesh.geometry.attributes.position.count)/3;
            const target=name==='no-plants' ? (kinds ? (kinds.plant ?? 0) : (row.pass==='plant' || material?.options.data.seasonLawn || material?.options.data.grassField ? total:0))
                : name==='no-models' ? (kinds ? (kinds.model ?? 0) : (material?.options.kind==='model'?total:0)) : 0;
            const other=total-target, copies=row.mesh.isInstancedMesh?row.mesh.count:1;
            const hide=name==='empty' || target>0 && target>=other;
            if (target && other) metrics[hide?'mixed_hidden_triangles':'mixed_kept_triangles']+= (hide?other:target)*copies;
            if (hide) {hidden.push(row.mesh); row.mesh.visible=false;}
        }
        if (name==='empty') view.scene.traverse(mesh=>{
            if (!(mesh.isMesh || mesh.isPoints || mesh.isLine || mesh.isSprite) || !mesh.visible || hidden.includes(mesh)) return;
            for (let p=mesh;p;p=p.parent) if (p===view.skyObject) return;
            hidden.push(mesh); mesh.visible=false;
        });
        scope.defer(()=>{for (const mesh of hidden) mesh.visible=true;});
        if (['no-reflections','no-textures'].includes(name)) {
            const replacements=new Map(), allocated=[], pixels=[], pixelByIndex=new Map(), textures=[...view.textures];
            const pixelFor=(i, bytes)=>{
                let idx=pixelByIndex.get(i);
                if (idx===undefined) {
                    const pixel=new THREE.DataTexture(new Uint8Array(bytes),1,1);
                    pixel.colorSpace=view.textures[i].colorSpace; pixel.channel=view.textures[i].channel; pixel.needsUpdate=true;
                    pixels.push(pixel); idx=textures.push(pixel)-1; pixelByIndex.set(i,idx);
                }
                return idx;
            };
            const originals=draws.rows.map(r=>[r.mesh,r.mesh.material]);
            scope.defer(()=>{for(const [mesh,material] of originals) mesh.material=material;
                allocated.forEach(m=>m.dispose()); pixels.forEach(t=>t.dispose());});
            for (const row of draws.rows) {
                const old=row.mesh.material;
                if (!replacements.has(old)) {
                    const id=view.saved.draws[draws.rows.indexOf(row)].show[view.views.indexOf(view.view)]?.material;
                    if (id===undefined) continue;
                    const data=structuredClone(view.saved.materials[id]);
                    if (name==='no-textures') for (const slot of ['map','normalMap','roughnessMap','metalnessMap']) {
                        const i=data.maps[slot]; if (i===undefined) continue;
                        // alpha, stored light, detail irradiance and the reflection
                        // store retain their original textures and dimensions.
                        data.maps[slot]=pixelFor(i, slot==='normalMap'?[128,128,255,255]:[255,255,255,255]);
                    }
                    const surface=data.options.data.plantSurfaceMap;
                    if (name==='no-textures' && surface?.type==='Texture') {
                        surface.value=pixelFor(surface.value, [128,128,255,255]);
                    }
                    const material=view.buildMaterial(data,textures); allocated.push(material);
                    if (name==='no-reflections') withoutReflectionLookups(material);
                    replacements.set(old,material);
                }
                row.mesh.material=replacements.get(old) ?? old;
            }
            await view.compile();
        }
        let elapsed=0, measuring=false, switched=null, lamp=null, revision=0;
        if (name==='lamp') {
            lamp=kitchenLamp(view);
            if (!lamp) return {skipped:'no-baked-lamp',metrics};
            const on=lamp.on;
            scope.defer(()=>view.setLamps([{id:lamp.id,on}]));
            // Warm both switch directions before the measuring clock starts,
            // including an initially dark lamp's lazily created glow program.
            view.setLamps([{id:lamp.id,on:!on}]); await view.waitForLight?.();
            await view.compile();
            view.setLamps([{id:lamp.id,on}]); await view.waitForLight?.();
            metrics.first_change_ms=null; metrics.settled_light_ms=null;
        }
        if (!view.settled()) await view.waitForLight?.();
        return {metrics, resetBaseline:true, ready:()=>view.settled(), settled:()=>view.settled(), measure(){measuring=true;}, frame(ms){elapsed=ms;},
            beforeDraw() {
                if (lamp && measuring && switched===null) {
                    switched=now(); revision=view.lightRevision; view.setLamps([{id:lamp.id,on:!lamp.on}]);
                }
                const orbit=!['rest','room','room-look','lamp','rest-again'].includes(name);
                const angle=name==='room-look'?Math.sin(elapsed*.0006)*.35:orbit?elapsed*.0001:0;
                const c=Math.cos(angle),s=Math.sin(angle),target=controls.target;
                if (name==='room-look') {
                    camera.position.copy(eye); camera.lookAt(new THREE.Vector3(eye.x+look.x*c-look.z*s,eye.y+look.y,eye.z+look.x*s+look.z*c));
                } else {camera.position.set(target.x+offset.x*c-offset.z*s,target.y+offset.y,target.z+offset.x*s+offset.z*c);camera.lookAt(target);}
            }, afterDraw() {
                if (switched===null) return;
                if (metrics.first_change_ms===null && view.lightRevision>revision) metrics.first_change_ms=now()-switched;
                if (metrics.settled_light_ms===null && view.settled()) metrics.settled_light_ms=now()-switched;
            }};
    };
}
