import * as THREE from 'three';
import {bakedMaterial} from '../baked/frame_material.js';
import {isViewingWallTop} from '../baked/scene_membership.js';
import {environmentBindings, ownEnvironmentBindings, bindEnvironmentMaterial} from '../sky/stage_haze.js';

export const trueOpacity = m => m.userData?.paneBaseOpacity ?? m.userData?.baseOpacity ?? m.opacity;
export function lowPieceReason(mesh, material) {
    if (!material?.isMeshStandardMaterial) return 'lit by Low: material shader';
    const {base} = environmentBindings(material), key = material.customProgramCacheKey();
    // The solar pulse is live only; the panel under it is a plain material.
    if (base !== THREE.Material.prototype.onBeforeCompile && !material.userData.ownGlow
        && !['underwater-6','granite-neutral-light-1','|solarWave'].some(hook => key.includes(hook))) return 'lit by Low: unknown material shader hook';
    if (material.displacementMap) return 'lit by Low: displacement map';
    return null;
}
const array = value => value?.toArray ? value.toArray() : value;
const lum = v => v[0]*.2126+v[1]*.7152+v[2]*.0722;
// A capture contains reflected radiance, including the room's surface albedos.
// Undo the neutral 50% room reflectance before using it as diffuse illumination.
export function frozenLight(source, place, normal) {
    const avg = source.reflections?.places?.find(p => p.index === place)?.avg;
    if (place > 0 && avg) return array(avg).slice(0,3).map(v => Math.max(0,v)*2);
    const look = source.look, u = source.reflections?.uniforms;
    const direction = array(u?.bakedSunDir?.value) ?? look?.sun?.direction ?? [0,1,0];
    const sun = array(u?.bakedSunRgb?.value) ?? look?.sun?.rgb ?? [0,0,0];
    const facing = Math.max(0, normal.dot(new THREE.Vector3(...direction).normalize()));
    const fill = look?.fill;
    const side = fill?.side ?? [0,0,0], edge = normal.y >= 0 ? fill?.top ?? side : fill?.bottom ?? side;
    const sky = look?.sky ?? [0,0,0];
    return sun.map((v,c) => v*facing + side[c] + (edge[c]-side[c])*Math.abs(normal.y) + sky[c]);
}
export function underwaterColour(rgb, position, camera, uniforms) {
    const depth = Math.max(0, uniforms.waterLevel.value-position.y);
    if (!depth) return rgb;
    const ray = camera.clone().sub(position).normalize();
    const cosine = Math.sqrt(Math.max(0,1-(1-ray.y*ray.y)/(1.33*1.33)));
    const look = uniforms.waterLookA.value, clarity = look.x <= 1 ? Math.max(.04,look.x) : look.x**1.6;
    const path = depth*(1+1/Math.max(.35,cosine))/clarity;
    const tint = uniforms.waterTint.value.toArray(), lit = Math.min(1,(rgb[0]*.3+rgb[1]*.6+rgb[2]*.1)*1.5);
    const haze = 1-Math.exp(-.11*path), murk=1-Math.exp(-Math.min(1,Math.max(0,look.y))*1.35*depth);
    return rgb.map((v,c) => (v*Math.exp(-[1.1,.28,.14][c]*path)+tint[c]*[.3,.72,.9][c]*haze*lit)*(1-murk)+tint[c]*lit*.85*murk);
}
const fields = ['opacity','transparent','side','depthWrite','depthTest','depthFunc','colorWrite','alphaTest','alphaHash','alphaToCoverage','premultipliedAlpha','blending','blendSrc','blendDst','blendEquation','polygonOffset','polygonOffsetFactor','polygonOffsetUnits','forceSinglePass','fog','clippingPlanes','clipIntersection','toneMapped','dithering','flatShading','blendSrcAlpha','blendDstAlpha','blendEquationAlpha','blendColor','blendAlpha','stencilWrite','stencilWriteMask','stencilFunc','stencilRef','stencilFuncMask','stencilFail','stencilZFail','stencilZPass','clipShadows','wireframe','wireframeLinewidth'];
// A stock material has one picture. A screen shows its emissive picture alone;
// where both pictures are the same one, light and glow share it exactly.
const glowPicture = m => m.emissiveMap && m.emissiveMap !== m.map && (m.userData.objectLight || !m.map) ? m.emissiveMap : null;
function replacement(material, clear, source) {
    const copy = new THREE.MeshStandardMaterial();
    for (const key of [...fields,'map','alphaMap','normalMap','normalScale','roughness','metalness']) copy[key]=material[key];
    copy.color.copy(material.color); copy.userData={...material.userData};
    const haze = [...environmentBindings(material).bindings].filter(([name]) => name === 'stage-haze-1');
    ownEnvironmentBindings(copy,haze);
    if (clear) {
        const result = bakedMaterial(copy,{kind:'model',rich:'glass',vertexGlow:false,reflections:source.reflections});
        // Keep the source's actual draw state, including pane fade and sorting.
        for (const key of fields) result[key]=material[key];
        result.alphaMap = material.alphaMap;
        result.userData.cookedGlass = true;
        return result;
    }
    const result = new THREE.MeshBasicMaterial({color:0xffffff,vertexColors:true});
    for (const key of fields) result[key]=material[key];
    result.toneMapped=true; result.map=glowPicture(material) ?? material.map; result.alphaMap=material.alphaMap;
    // The live viewer marks opaque pieces transparent so it can fade them.
    if (trueOpacity(material) >= .999 && !material.alphaMap) Object.assign(result,{transparent:false,opacity:1,depthWrite:true,forceSinglePass:false});
    for (const [name,{uniforms,patch}] of haze) bindEnvironmentMaterial(result,name,uniforms,patch);
    return result;
}

// A lamp's small glowing shape: world space, its colour in the corners, so that
// all shapes of one lamp share a draw the reader can hide with the lamp.
export function cookBulb({node, rgb}) {
    const source=node.geometry, old=node.material, geometry=new THREE.BufferGeometry();
    const position=source.attributes.position.clone().applyMatrix4(node.matrixWorld), count=position.count;
    const tint=node.visible && old.vertexColors ? source.attributes.color : null;
    const colour=node.visible ? old.color.toArray() : rgb, colours=new Float32Array(count*3);
    for(let i=0;i<count;i++) for(let c=0;c<3;c++) colours[i*3+c]=colour[c]*(tint?tint.getComponent(i,c):1);
    geometry.setAttribute('position',position).setAttribute('color',new THREE.BufferAttribute(colours,3));
    geometry.setIndex(source.index ? [...source.index.array] : Array.from({length:count},(_,i)=>i));
    const material=new THREE.MeshBasicMaterial({color:0xffffff,vertexColors:true});
    for(const key of fields) material[key]=old[key];
    for(const [name,{uniforms,patch}] of environmentBindings(old).bindings) bindEnvironmentMaterial(material,name,uniforms,patch);
    const result=new THREE.Mesh(geometry,material);result.renderOrder=node.renderOrder;result.layers.mask=node.layers.mask;
    return result;
}

// Detached, world-space triangle soup. Splitting every corner also separates
// room boundaries and posed normals without changing the source attributes.
export async function cookLowPiece(mesh, group, source, camera, pause) {
    const material=group.material, opacity=trueOpacity(material);
    const glow=material.userData.fixtureModelGlow || material.userData.fixtureModelGlowIds?.length || material.userData.ownGlow
        || material.userData.objectLight || mesh.userData.fixtureModelGlow || mesh.userData.objectLight;
    const clear=!glow && (opacity < .999 || material.transmission > 0 || (!!material.alphaMap && !material.alphaTest));
    const geometry=new THREE.BufferGeometry(), values={position:[],normal:[],uv:[],color:[],bakedPlace:[]};
    const resultMaterial=replacement(material,clear,source);
    let matrix=mesh.matrixWorld, normals=new THREE.Matrix3().getNormalMatrix(matrix), instanceColour=new THREE.Vector3(1,1,1);
    const attrs=mesh.geometry.attributes;
    const underwater=material.userData?.underwater;
    const ids=material.userData?.ownGlow ? [] : material.userData?.fixtureModelGlowIds ?? [material.userData?.fixtureModelGlow ?? mesh.userData?.fixtureModelGlow];
    // A bulb's key may add a prefix to the fixture's id and, for a fixture with
    // several lights, the light's own id after '#'. A model can have its own id.
    const bulbOf = (bulb,id) => [id,`fixture:${id}`].some(name => bulb.key===name || bulb.key.startsWith(name+'#'))
        || source.fixtures?.[bulb.key]?.includes(id);
    const matches = (lamp,id) => id && (lamp.id===id || lamp.members.includes(id)
        || source.glowState?.bulbs?.some(b=>bulbOf(b,id) && b.layer===lamp.id));
    const defaultLamps=(source.lamps??[]).filter(l => ids.some(id=>matches(l,id)));
    // An attic's box reaches past its sloping roof: what lies on a roof is outside.
    let onRoof=false;
    for(let node=mesh;node;node=node.parent) if(node.name==='roof' || node.name?.endsWith(':roof')) onRoof=true;
    const picture=glowPicture(material), unlitPicture=material.emissiveMap && material.emissiveMap!==material.map && !picture;
    const emissive=material.emissive.clone().multiplyScalar(unlitPicture ? 0 : material.emissiveIntensity);
    const boundBulbs = source.glowState?.bulbs?.filter(b=>ids.some(id=>id && bulbOf(b,id))) ?? [];
    const lastOn = boundBulbs.filter(b=>b.level>0).at(-1);
    const emitterGain = lastOn ? material.emissiveIntensity/lastOn.level : 1;
    const rangeGain = fixture => {
        const bulb=boundBulbs.find(b=>fixture && bulbOf(b,fixture)) ?? boundBulbs[0];
        return bulb ? bulb.onLevel*emitterGain : Math.max(material.emissiveIntensity,1);
    };
    const bases=[], ranges=[];
    for(const name of ['uv1','uv2','uv3']) values[name]=[];
    const read = i => {
        const p=mesh.isSkinnedMesh ? mesh.getVertexPosition(i,new THREE.Vector3()) : new THREE.Vector3().fromBufferAttribute(attrs.position,i);
        let n=attrs.normal ? new THREE.Vector3().fromBufferAttribute(attrs.normal,i) : new THREE.Vector3(0,1,0);
        if(mesh.isSkinnedMesh) {const v=mesh.applyBoneTransform(i,new THREE.Vector4(n.x,n.y,n.z,0)); n.set(v.x,v.y,v.z);}
        return {extraUV:Object.fromEntries(['uv1','uv2','uv3'].map(name=>[name,attrs[name] ? new THREE.Vector2().fromBufferAttribute(attrs[name],i) : new THREE.Vector2()])),p:p.applyMatrix4(matrix),n:n.applyMatrix3(normals).normalize(),uv:attrs.uv ? new THREE.Vector2().fromBufferAttribute(attrs.uv,i) : new THREE.Vector2(),colour:material.vertexColors&&attrs.color ? new THREE.Vector3().fromBufferAttribute(attrs.color,i).multiply(instanceColour) : instanceColour.clone()};
    };
    const midpoint=(a,b)=>({extraUV:Object.fromEntries(['uv1','uv2','uv3'].map(name=>[name,a.extraUV[name].clone().lerp(b.extraUV[name],.5)])),p:a.p.clone().lerp(b.p,.5),n:a.n.clone().lerp(b.n,.5).normalize(),uv:a.uv.clone().lerp(b.uv,.5),colour:a.colour.clone().lerp(b.colour,.5)});
    function triangle(vertices, lamps, level=0) {
        if(underwater && level<6 && Math.max(...vertices.map(v=>v.p.y))-Math.min(...vertices.map(v=>v.p.y))>.15) {
            const [a,b,c]=vertices,ab=midpoint(a,b),bc=midpoint(b,c),ca=midpoint(c,a);
            for(const tri of [[a,ab,ca],[ab,b,bc],[ca,bc,c],[ab,bc,ca]]) triangle(tri,lamps,level+1);
            return;
        }
        const centre=vertices.reduce((p,v)=>p.add(v.p),new THREE.Vector3()).multiplyScalar(1/3);
        const normal=vertices[0].n.clone().add(vertices[1].n).add(vertices[2].n).normalize();
        let place=onRoof ? 0 : source.reflections?.placeForPoint?.(centre,normal) ?? 0;
        if(clear && !onRoof && source.reflections?.placeForPoint) {
            const reverse=source.reflections.placeForPoint(centre,normal.clone().negate());
            if(material.userData.reflection?.kind==='exterior') place=0;
            else if(mesh.userData.kind==='run') place=place || reverse || source.reflections.placeForPoint(new THREE.Box3().setFromBufferAttribute(attrs.position).applyMatrix4(matrix).getCenter(new THREE.Vector3()));
            else if(place===0 || reverse===0) place=0;
        }
        const slot=source.reflections?.places?.find(p=>p.index===place)?.slot ?? place;
        const shaderPlace=slot>=0 ? slot : 0;
        for(const v of vertices) {
            values.position.push(...v.p.toArray()); values.normal.push(...v.n.toArray());values.uv.push(...v.uv.toArray());values.bakedPlace.push(shaderPlace);
            for(const name of ['uv1','uv2','uv3']) values[name].push(...v.extraUV[name].toArray());
            let rgb=(picture ? [0,0,0] : frozenLight(source,place,material.flatShading ? new THREE.Vector3().crossVectors(vertices[1].p.clone().sub(vertices[0].p),vertices[2].p.clone().sub(vertices[0].p)).normalize() : v.n)).map((x,c)=>x*material.color.toArray()[c]*v.colour.getComponent(c)+(lamps.length?0:emissive.toArray()[c]*(material.userData.ownGlow ? material.color.toArray()[c]*v.colour.getComponent(c) : 1)));
            if(isViewingWallTop(material)) {const neutral=lum(frozenLight(source,0,new THREE.Vector3(0,1,0)));rgb=material.color.toArray().map(x=>x*neutral);}
            if(material.customProgramCacheKey().includes('granite-neutral-light-1')) {const tint=material.color.toArray(), grey=lum(rgb)/Math.max(.001,lum(tint));rgb=rgb.map((x,c)=>x*.05+grey*tint[c]*.95);}
            if(underwater) rgb=underwaterColour(rgb,v.p,new THREE.Vector3(...array(camera.position)),underwater);
            bases.push(...rgb);values.color.push(...rgb.map((x,c)=>x+(lamps.length?emissive.toArray()[c]:0)));
        }
    }
    for(let instance=0;instance<(mesh.isInstancedMesh?mesh.count:1);instance++) {
      if(mesh.isInstancedMesh) {
        matrix=mesh.matrixWorld.clone().multiply(new THREE.Matrix4().fromArray(mesh.instanceMatrix.array,instance*16));
        normals=new THREE.Matrix3().getNormalMatrix(matrix);
        instanceColour=mesh.instanceColor ? new THREE.Vector3().fromBufferAttribute(mesh.instanceColor,instance) : new THREE.Vector3(1,1,1);
      }
      for(let i=group.start;i<group.end;i+=3) {
        const vertex=mesh.geometry.index?.getX(i)??i;
        const range=mesh.userData.snapRanges?.find(r=>vertex>=r.start && vertex<r.start+r.count);
        // Other parts of a lamp model carry the fixture's id too; only its shade glows.
        const lamps=range?.fixtureId && ids.some(Boolean)
            ? (source.lamps??[]).filter(l=>matches(l,range.fixtureId)) : defaultLamps;
        const start=values.position.length/3;
        triangle((matrix.determinant()<0?[0,2,1]:[0,1,2]).map(k=>read(mesh.geometry.index?.getX(i+k)??i+k)), lamps);
        if(lamps.length) {
            const lampGain=rangeGain(range?.fixtureId ?? ids[0]);
            const lampIds=lamps.map(l=>l.id), count=values.position.length/3-start, previous=ranges.at(-1);
            if(previous && JSON.stringify(previous.lamps)===JSON.stringify(lampIds) && previous.start+previous.count===start && previous.gain===lampGain) previous.count+=count;
            else ranges.push({lamps:lampIds,start,count,gain:lampGain});
        }
        if(i%3072===0) await pause();
    }
    }
    for(const [name,data] of Object.entries(values)) if(clear ? name!=='color' : name!=='bakedPlace') geometry.setAttribute(name,new THREE.Float32BufferAttribute(data,name.startsWith('uv')?2:name==='bakedPlace'?1:3));
    const result=new THREE.Mesh(geometry,resultMaterial);result.name=mesh.name;result.renderOrder=mesh.renderOrder;result.layers.mask=mesh.layers.mask;
    result.userData.cookedDiffusers=ranges.map(row=>({...row,base:bases.slice(row.start*3,(row.start+row.count)*3)}));
    return result;
}
