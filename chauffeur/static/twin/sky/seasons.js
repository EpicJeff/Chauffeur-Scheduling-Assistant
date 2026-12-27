import * as THREE from 'three';
import { bindEnvironmentMaterial, environmentSnapshot, environmentMaterials } from './stage_haze.js';
import { PLANT_ALPHA_GLSL } from './plant_alpha.js';

const finite = v => typeof v === 'number' && Number.isFinite(v);
const clamp = v => finite(v) ? Math.max(0, Math.min(1, v)) : 0;
const smooth = v => { v = clamp(v); return v*v*(3-2*v); };
const latitude = v => finite(v) && Math.abs(v)<=90 ? v : 40;

// Day numbers in a non-leap northern-equivalent year. In the south the
// starting dates shift six months; the transitions still last 21/14 days.
export function phenologyDates(lat=40) {
  const offset=(Math.abs(latitude(lat))-30)*1.5;
  const spring=Math.round(Math.max(60,Math.min(140,80+offset)));
  const autumn=Math.round(Math.max(240,Math.min(320,300-offset)));
  return {spring,autumn,drop:autumn+21,bare:autumn+35};
}
function phenologyCalendar(date,lat,dates) {
  const year=date.getUTCFullYear(),day=Date.UTC(year,date.getUTCMonth(),date.getUTCDate())/86400000;
  const anchor=(day,year)=>{
    const start=new Date(Date.UTC(2001,0,day));
    return Date.UTC(year,(start.getUTCMonth()+(lat<0?6:0))%12,start.getUTCDate())/86400000;
  };
  let spring=anchor(dates.spring,year),autumn=anchor(dates.autumn,year);
  // The leafy southern summer crosses New Year. Absolute civil day numbers
  // keep transitions exactly 21/14 days, including one spanning February 29.
  if(autumn<spring){
    if(day<spring)spring=anchor(dates.spring,year-1);
    else autumn=anchor(dates.autumn,year+1);
  }
  return {day,spring,autumn,drop:autumn+21,bare:autumn+35};
}
export function calendarDormancy(date,lat=40,grassType='cool') {
  lat=latitude(lat);
  if(Math.abs(lat)<23.5)return 0;
  const month=(date.getUTCMonth()+(lat<0?6:0))%12;
  if(grassType!=='warm')return month===0?.3:0;
  const start=Math.abs(lat)<35?10:Math.abs(lat)<50?9:8;
  const end=Math.abs(lat)<35?1:Math.abs(lat)<50?3:4;
  return month>=start||month<=end?1:0;
}
export function seasonState(date=new Date(),lat=40,ground={}, {neutral=false,preview=null}={}) {
  lat=latitude(lat);if(!Number.isFinite(+date))date=new Date();
  const dates=phenologyDates(lat),calendar=phenologyCalendar(date,lat,dates),{day}=calendar;
  const grassType=ground.lawn?.grass_type==='warm'?'warm':'cool';
  let presence=day<calendar.spring||day>=calendar.bare?0:day<calendar.spring+21?smooth((day-calendar.spring)/21)
    :day<calendar.drop?1:1-smooth((day-calendar.drop)/14);
  let autumn=smooth((day-calendar.autumn)/21),spring=presence>0&&day<calendar.spring+21?1-presence:0;
  const history=ground.lawn?.source==='history'&&!ground.source?.stale;
  let dormancy=finite(ground.lawn?.dormancy)&&(ground.lawn.source==='calendar'||!ground.source?.stale)?clamp(ground.lawn.dormancy):calendarDormancy(date,lat,grassType);
  if(neutral){presence=1;autumn=0;spring=0;dormancy=0;}
  if(preview==='spring'){presence=.5;autumn=0;spring=.5;dormancy=0;}
  if(preview==='summer'){presence=1;autumn=0;spring=0;dormancy=0;}
  if(preview==='autumn'){presence=1;autumn=.85;spring=0;dormancy=0;}
  if(preview==='winter'){presence=0;autumn=1;spring=0;dormancy=grassType==='warm'?1:.3;}
  return {presence,autumn,spring,dormancy,grassType,source:history?'history':'calendar',
    avgTempC:finite(ground.season?.avg_temp_c)?ground.season.avg_temp_c:null,
    historyDays:finite(ground.season?.history_days)?Math.max(0,ground.season.history_days):0,
    latitude:lat,dates,preview,neutral:neutral&&!preview};
}

const previewNames=['spring','summer','autumn','winter'];
export function createSeasonPreview(onChange,{setTimer=setTimeout,clearTimer=clearTimeout}={}) {
  let value=null,timer=null,deadline=null;
  const clear=()=>{clearTimer(timer);timer=null;deadline=null;};
  const set=name=>{
    if(name!==null&&!previewNames.includes(name))return;
    clear();value=name;
    if(value){deadline=Date.now()+120000;timer=setTimer(()=>set(null),120000);}
    onChange();
  };
  return {set,get:()=>value,get deadline(){return deadline;},stop(){clear();value=null;}};
}

export { PRESET_SEASONS, plantSeason } from '../plant_season.js';
export function seasonHash(value) {
  let n=2166136261;
  for(const c of String(value))n=Math.imul(n^c.charCodeAt(0),16777619);
  n=Math.imul(n^n>>>16,0x21f0aaad);n=Math.imul(n^n>>>15,0x735a2d97);
  return ((n^n>>>15)>>>0)/4294967296;
}

// Only explicit vegetation materials bind these snippets. No shared chunks,
// samplers, defines, or season-dependent program keys.
export const LAWN_GLSL=`
uniform float seasonDormancy;
varying vec2 vSeasonWorld;
float seasonPatch(vec2 world, int firstCorner) {
  vec2 point=world/1.8,cell=floor(point),blend=fract(point);
  blend=blend*blend*(3.0-2.0*blend);
  // The caller guarantees firstCorner == 0, through its dormancy range gates.
  // Give FXC a runtime loop start instead of four explicit sine hashes.
  vec4 noise=vec4(0.0);
  for(int corner=firstCorner;corner<4;corner++) {
    vec2 offset=vec2(float(corner-(corner/2)*2),float(corner/2));
    float value=fract(sin(dot(cell+offset,vec2(12.9898,78.233)))*43758.5453);
    noise+=vec4(equal(ivec4(0,1,2,3),ivec4(corner)))*value;
  }
  return mix(mix(noise.x,noise.y,blend.x),mix(noise.z,noise.w,blend.x),blend.y);
}
float seasonDry(float dormancy, float threshold) {
  return smoothstep(threshold*.84,threshold*.84+.16,clamp(dormancy,0.0,1.0));
}
vec3 seasonLawn(vec3 green) {
  if(seasonDormancy<=0.0) return green;
  float luminance=max(dot(green,vec3(.2126,.7152,.0722)),0.0);
  vec3 straw=vec3(.42,.34,.2)*(luminance/.3469);
  if(seasonDormancy>=1.0) return straw;
  return mix(green,straw,seasonDry(seasonDormancy,seasonPatch(vSeasonWorld,int(seasonDormancy))));
}
`;
const foliagePatch=shader=>{
  shader.vertexShader='attribute vec2 seasonLeaf; varying vec2 vSeasonLeaf;\n#ifdef USE_INSTANCING\nattribute vec3 plantSeason;\n#endif\n'+shader.vertexShader;
  shader.vertexShader=shader.vertexShader.replace('#include <begin_vertex>',`#include <begin_vertex>
vSeasonLeaf=seasonLeaf;
#ifdef USE_INSTANCING
vSeasonLeaf.y=plantSeason.x;
#ifdef PLANT_CARD_INSTANCING
vSeasonLeaf.x=mix(plantSeason.y,plantSeason.z,seasonLeaf.x);
#endif
#endif`);
  shader.fragmentShader='uniform vec3 seasonFoliage; varying vec2 vSeasonLeaf;\n'+shader.fragmentShader;
  shader.fragmentShader=shader.fragmentShader.replace('#include <alphatest_fragment>',`#include <alphatest_fragment>
if(vSeasonLeaf.x>=seasonFoliage.x)discard;`);
  shader.fragmentShader=shader.fragmentShader.replace('#include <color_fragment>',`#include <color_fragment>
float leafLuminance=max(dot(diffuseColor.rgb,vec3(.2126,.7152,.0722)),0.0);
vec3 leafAutumn=vSeasonLeaf.y<.5?mix(vec3(.9,.62,.045),vec3(.9,.24,.025),vSeasonLeaf.y*2.0)
 :mix(vec3(.9,.24,.025),vec3(.65,.045,.018),(vSeasonLeaf.y-.5)*2.0);
leafAutumn*=leafLuminance/max(dot(leafAutumn,vec3(.2126,.7152,.0722)),.0001);
diffuseColor.rgb=mix(diffuseColor.rgb,leafAutumn,seasonFoliage.y);
diffuseColor.rgb*=mix(vec3(1.0),vec3(1.12,1.18,.85),seasonFoliage.z);`);
};
// Neighbourhood tree atlas: tile width and height, then the step to the bare tile, in UV.
export const woodTileSize = new THREE.Vector3(256/2304, 512/1088, 288/2304);
export const cardFoliagePatch = (shader, surface = false, tiled = false) => {
  foliagePatch(shader);
  shader.fragmentShader = 'uniform float seasonCardAtlas;\n' + shader.fragmentShader;
  shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', `
bool seasonCardBare = seasonCardAtlas > 1.0 && vSeasonLeaf.x >= seasonFoliage.x;
#ifdef USE_MAP
${surface ? `vec2 cardTexelSize = vec2(textureSize(map, 0));
if (seasonCardAtlas > 0.0) cardTexelSize.x *= 0.5;
float plantCardLod = plantMipLod(vMapUv, cardTexelSize);
if (seasonCardAtlas > 0.0) plantCardLod = min(plantCardLod, 8.0);` : ''}
if (seasonCardAtlas > 0.0) {
  // The 256x512 images stay separate down to mip 8. Inset to the
  // coarser mip's texel centers to keep trilinear filtering inside each half.
  ${surface ? `float lod = plantCardLod;` : `vec2 pixelUv = vMapUv * vec2(256.0, 512.0);
  vec2 dx = dFdx(pixelUv), dy = dFdy(pixelUv);
  float lod = clamp(0.5 * log2(max(max(dot(dx,dx), dot(dy,dy)), 1.0)), 0.0, 8.0);`}
  float inset = exp2(ceil(lod)) / 1024.0;
  float u = clamp(vMapUv.x * 0.5, inset, 0.5 - inset) + (seasonCardBare ? 0.5 : 0.0);
  diffuseColor *= textureLod(map, vec2(u, vMapUv.y), lod);
} else {
  #include <map_fragment>
}
#endif`);
  if (tiled) {
    // woodTile: tile corner, tint, spare. Every tile has one size, so the size is a
    // uniform: WebGL 2 guarantees only 16 vertex attributes and this program is near it.
    shader.vertexShader = 'attribute vec4 woodTile; varying vec4 vWoodTile;\n' + shader.vertexShader;
    shader.vertexShader = shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvWoodTile=woodTile;');
    shader.fragmentShader = 'uniform vec3 woodTileSize; varying vec4 vWoodTile;\n' + shader.fragmentShader;
    const start = shader.fragmentShader.indexOf('if (seasonCardAtlas > 0.0) {');
    const end = shader.fragmentShader.indexOf('\n#endif', start);
    shader.fragmentShader = shader.fragmentShader.slice(0, start) + `
    // Padding is sixteen texels on each side: cap the footprint at mip four
    // and inset by that mip's half texel before choosing the seasonal image.
    plantCardLod = min(plantMipLod(vMapUv, vec2(256.0,512.0)), 4.0);
    vec2 inset = vec2(exp2(ceil(plantCardLod)) * 0.5) / vec2(textureSize(map,0));
    vec2 atlasUv = vWoodTile.xy + clamp(vMapUv*woodTileSize.xy,inset,woodTileSize.xy-inset);
    if (seasonCardBare) atlasUv.x += woodTileSize.z;
    diffuseColor *= textureLod(map,atlasUv,plantCardLod);
    diffuseColor.rgb *= vWoodTile.z;` + shader.fragmentShader.slice(end);
  }
  shader.fragmentShader = shader.fragmentShader
    .replace('#include <alphatest_fragment>', `if (seasonCardBare) {
  // Keep sparse branch coverage from disappearing as the card shrinks.
  if (diffuseColor.a < 0.20) discard;
} else {
  #include <alphatest_fragment>
}`)
    .replace('if(vSeasonLeaf.x>=seasonFoliage.x)discard;', 'if(seasonCardAtlas<2.0 && vSeasonLeaf.x>=seasonFoliage.x)discard;')
    .replace('float leafLuminance=', 'if (!seasonCardBare) {\nfloat leafLuminance=')
    .replace('vec3(1.12,1.18,.85),seasonFoliage.z);', 'vec3(1.12,1.18,.85),seasonFoliage.z);\n}');
  // Autumn and spring tint only leaves: never evergreens, and not a pale trunk, which has no
  // more green than red. Last: the replacements above match these lines.
  if (tiled)
    shader.fragmentShader = shader.fragmentShader.replace('float leafLuminance=', 'float woodLeaf=step(0.0,vSeasonLeaf.x)*smoothstep(.02,.12,(diffuseColor.g-diffuseColor.r)/max(diffuseColor.g,.001));\nfloat leafLuminance=')
      .replace('seasonFoliage.y);', 'seasonFoliage.y * woodLeaf);').replace('seasonFoliage.z);', 'seasonFoliage.z * woodLeaf);');
};
export const PLANT_CARD_EXIT_GLSL = `
float plantCardExitDistance(vec2 p, float radiusSquared, float y, float halfHeight, vec2 d, float dy) {
  // Choose the supporting plane with the shorter worst-case exit. The choice
  // is constant over the card, so the plane distance interpolates exactly.
  float radius = sqrt(radiusSquared);
  float across = sqrt(dot(d, d));
  float vertical = abs(dy);
  float exitDistance = 0.0;
  if (vertical > 0.0 && (across == 0.0 || halfHeight * across < radius * vertical)) {
    exitDistance = (halfHeight - sign(dy) * y) / vertical;
  } else if (across > 0.0) {
    exitDistance = (radius - dot(p, d) / across) / across;
  }
  return exitDistance + 0.05; // Five centimetres in world space.
}

float plantCardRadiusSquared(vec2 up, vec2 edge) {
  // Maximum squared radius of the two corners up + edge and up - edge.
  return dot(up, up) + dot(edge, edge) + 2.0 * abs(dot(up, edge));
}
`;
const CARD_SHADOW_GLSL = `
#if defined( USE_SHADOWMAP ) && NUM_DIR_LIGHT_SHADOWS > 0
attribute mat3 plantCardCrown;
struct DirectionalLight {
  vec3 direction;
  vec3 color;
};
uniform DirectionalLight directionalLights[ NUM_DIR_LIGHTS ];
${PLANT_CARD_EXIT_GLSL}#endif
`;
const CARD_SHADOW_FRAME = `
#if defined( USE_SHADOWMAP ) && NUM_DIR_LIGHT_SHADOWS > 0
  mat3 cardWorldFrame = plantCardCrown;
  #ifdef USE_INSTANCING
    cardWorldFrame = mat3(instanceMatrix) * cardWorldFrame;
  #endif
  cardWorldFrame = mat3(modelMatrix) * cardWorldFrame;
  vec3 cardEdge = cardWorldFrame[0], cardCross = cardWorldFrame[1], cardUp = cardWorldFrame[2];
  vec3 cardVertex = cardEdge * (2.0 * uv.x - 1.0) + cardUp * (2.0 * uv.y - 1.0);
  float cardRadiusSquared = max(plantCardRadiusSquared(cardUp.xz, cardEdge.xz),
                                plantCardRadiusSquared(cardUp.xz, cardCross.xz));
  float cardHalfHeight = abs(cardUp.y) + max(abs(cardEdge.y), abs(cardCross.y));
#endif
`;
const CARD_DIRECTIONAL_COORD = `
{
  vec3 cardSunDirection = directionalLights[ i ].direction * mat3(viewMatrix);
  float cardExit = plantCardExitDistance(cardVertex.xz, cardRadiusSquared, cardVertex.y,
                                         cardHalfHeight, cardSunDirection.xz, cardSunDirection.y);
  // The exit distance replaces the directional normal bias on cards, keeping
  // the receiver on the same ray through any other shadow casters.
  vDirectionalShadowCoord[ i ] = directionalShadowMatrix[ i ] * vec4( worldPosition.xyz + cardSunDirection * cardExit, 1.0 );
}`;
const CARD_SUN_GLSL = `
const float PLANT_CARD_LEAF_SUN = 0.55;
const float PLANT_CARD_BARE_SUN = 0.8;
`;

export const cardSurfacePatch = (shader, tiled = false) => {
  cardFoliagePatch(shader, true, tiled);
  shader.vertexShader = 'attribute vec3 plantCardNormal; varying vec3 vPlantCardNormal;\n' + shader.vertexShader;
  shader.vertexShader = shader.vertexShader.replace('#include <defaultnormal_vertex>', `
{
  vec3 objectNormal = plantCardNormal;
  #include <defaultnormal_vertex>
  vPlantCardNormal = normalize(transformedNormal);
}
#include <defaultnormal_vertex>`);
  const shadowInclude = '#include <shadowmap_vertex>';
  if (shader.vertexShader.includes(shadowInclude)) {
    const anchor = /shadowWorldPosition = worldPosition \+ vec4\( shadowWorldNormal \* directionalLightShadows\[ i \]\.shadowNormalBias, 0 \);\s+vDirectionalShadowCoord\[ i \] = directionalShadowMatrix\[ i \] \* shadowWorldPosition;/;
    const chunk = THREE.ShaderChunk.shadowmap_vertex;
    if (!anchor.test(chunk)) throw new Error('Plant card shader missing directional shadow coordinate');
    shader.vertexShader = CARD_SHADOW_GLSL + shader.vertexShader.replace(shadowInclude,
      CARD_SHADOW_FRAME + chunk.replace(anchor, CARD_DIRECTIONAL_COORD));
  }
  const lightsInclude = '#include <lights_fragment_begin>';
  if (shader.fragmentShader.includes(lightsInclude)) {
    const anchor = 'getDirectionalLightInfo( directionalLight, directLight );';
    const chunk = THREE.ShaderChunk.lights_fragment_begin;
    if (!chunk.includes(anchor)) throw new Error('Plant card shader missing directional light');
    shader.fragmentShader = CARD_SUN_GLSL + shader.fragmentShader.replace(lightsInclude, chunk.replace(anchor,
      anchor + '\n  directLight.color *= seasonCardBare ? PLANT_CARD_BARE_SUN : PLANT_CARD_LEAF_SUN;'));
  }
  shader.fragmentShader = PLANT_ALPHA_GLSL +
    'uniform vec2 seasonCardSurface; varying vec3 vPlantCardNormal;\n' + shader.fragmentShader;
  shader.fragmentShader = shader.fragmentShader
    .replace('#include <normal_fragment_begin>', `#include <normal_fragment_begin>
normal = normalize(vPlantCardNormal);
nonPerturbedNormal = normal;`)
    .replace('if (!seasonCardBare) {', 'if (seasonCardSurface.x > 0.0 && !seasonCardBare) {')
    .replace('if(seasonCardAtlas<2.0 &&', 'if(seasonCardSurface.x > 0.0 && seasonCardAtlas<2.0 &&')
    .replace('#include <color_fragment>', `
// Resolved render targets average covered colour with transparent black.
float plantCardCoverage = clamp(diffuseColor.a / max(opacity, 0.0001), 0.0, 1.0);
if (seasonCardSurface.y > 0.0) diffuseColor.rgb /= max(plantCardCoverage, 0.0001);
#include <color_fragment>`)
    .replace('#include <alphatest_fragment>', `
#if defined(USE_MAP) && defined(USE_ALPHATEST)
  float leafCoverage = plantMipAlpha(plantCardCoverage, plantCardLod);
  if (leafCoverage <= alphaTest) discard;
  diffuseColor.a = leafCoverage * opacity;
#else
  #include <alphatest_fragment>
#endif`);
};
// Distant canopy cards keep twig mass rather than dropping whole crowns.
// seasonLeaf.x marks stable evergreens; y retains the existing autumn hue.
const bareFoliagePatch=shader=>{
  foliagePatch(shader);
  shader.fragmentShader=shader.fragmentShader
    .replace('float leafLuminance=',`float seasonEvergreen=step(.5,vSeasonLeaf.x);
float seasonLeafy=mix(seasonFoliage.x,1.0,seasonEvergreen);
vec3 seasonSummer=diffuseColor.rgb;
float leafLuminance=`)
    .replace('leafAutumn,seasonFoliage.y)', 'leafAutumn,seasonFoliage.y*(1.0-seasonEvergreen))')
    .replace('vec3(1.12,1.18,.85),seasonFoliage.z)', 'vec3(1.12,1.18,.85),seasonFoliage.z*(1.0-seasonEvergreen))')
    .replace('if(vSeasonLeaf.x>=seasonFoliage.x)discard;',`if(diffuseColor.a<mix(0.72,0.5,seasonLeafy))discard;
diffuseColor.rgb=mix(vec3(.16,.13,.10),diffuseColor.rgb,seasonLeafy);
diffuseColor.rgb=mix(diffuseColor.rgb,seasonSummer*vec3(.65,.82,.95),seasonEvergreen);`);
};
const lawnPatch=blades=>shader=>{
  shader.vertexShader='varying vec2 vSeasonWorld;\n'+shader.vertexShader;
  // Root coordinates for blades keep every clump on the same patch as its
  // supporting lawn and the grass in paver joints, in metres on every tier.
  shader.vertexShader=shader.vertexShader.replace('#include <project_vertex>',`${blades?'vSeasonWorld=grassWorld.xz;':`vec4 seasonWorld=vec4(transformed,1.0);
#ifdef USE_INSTANCING
seasonWorld=instanceMatrix*seasonWorld;
#endif
vSeasonWorld=(modelMatrix*seasonWorld).xz;`}
#include <project_vertex>`);
  shader.fragmentShader=LAWN_GLSL+shader.fragmentShader;
  shader.fragmentShader=shader.fragmentShader.replace('#include <alphamap_fragment>','#include <alphamap_fragment>\ndiffuseColor.rgb=seasonLawn(diffuseColor.rgb);');
};

export function installSeasons(scene) {
  const uniforms={seasonFoliage:{value:new THREE.Vector3(1,0,0)},seasonDormancy:{value:0}};
  const foliage={seasonFoliage:uniforms.seasonFoliage},lawn={seasonDormancy:uniforms.seasonDormancy};
  const cards = [0, 1, 2].map(value =>
    ['season-foliage-card-1', {...foliage, seasonCardAtlas:{value}}, cardFoliagePatch]);
  const cardSurfaces = [0, 1, 2].map(value => [0, 1, 2, 3].map(options =>
    ['plant-card-surface-1', {...foliage, seasonCardAtlas:{value},
      seasonCardSurface:{value:new THREE.Vector2(options & 1, options >> 1)}}, cardSurfacePatch]));
  const woodCards = ['plant-card-wood-atlas-1', {...foliage, seasonCardAtlas:{value:2},
    seasonCardSurface:{value:new THREE.Vector2(1,0)},woodTileSize:{value:woodTileSize}}, shader=>cardSurfacePatch(shader,true)];
  const leaves = ['season-foliage-2', foliage, foliagePatch];
  const bareCards = ['season-foliage-bare-2', foliage, bareFoliagePatch];
  const lawnSurface=lawnPatch(false),lawnBlades=lawnPatch(true);
  const foliageBindings = material => {
    switch (material.userData.seasonFoliage) {
      case 'card': return cards[material.userData.seasonCardAtlas] || cards[0];
      case 'bare': return bareCards;
      default: return leaves;
    }
  };
  function prepareShadow(object, material, bindings, bound) {
    // Three builds shadow programs from independent materials. Install
    // their leaf test once too, so they follow the current season.
    if(object.castShadow&&!object.customDepthMaterial){
      const options={map:material.map,alphaMap:material.alphaMap,alphaTest:material.alphaTest,side:material.side};
      const depth=new THREE.MeshDepthMaterial({...options,depthPacking:THREE.RGBADepthPacking});
      const distance=new THREE.MeshDistanceMaterial(options);
      for (const shadow of [depth, distance]) shadow.defines = {...shadow.defines, ...material.defines};
      object.customDepthMaterial = depth;
      object.customDistanceMaterial = distance;
      // Shared foliage can outlive the geometry that owns this shadow pair.
      const geometry = object.geometry;
      const release = () => {
        material.removeEventListener('dispose', release);
        geometry.removeEventListener('dispose', release);
        geometry.removeEventListener('retire', release);
        depth.dispose();
        distance.dispose();
      };
      material.addEventListener('dispose', release);
      geometry.addEventListener('dispose', release);
      geometry.addEventListener('retire', release);
    }
    for (const shadow of [object.customDepthMaterial, object.customDistanceMaterial]) {
      if (!shadow) continue;
      if (bound?.has(shadow)) continue;
      bound?.add(shadow);
      bindEnvironmentMaterial(shadow, ...bindings);
    }
  }
  function prepare(root) {
    const snapshot = environmentSnapshot(scene, root);
    for (const [material, object] of environmentMaterials(scene, root)) {
      if (material.userData.bakedPlant) {
        if (material.userData.bakedPlantUniforms?.seasonFoliage) {
          material.userData.bakedPlantUniforms.seasonFoliage.value = uniforms.seasonFoliage.value;
        }
        continue;
      }
      const cardAtlas = material.userData.seasonCardAtlas;
      if (cardAtlas !== undefined || material.userData.seasonFoliage === 'card') {
        const options = Number(material.userData.seasonFoliage === 'card') + 2 * Number(!!material.map?.isRenderTargetTexture);
        bindEnvironmentMaterial(material, ...(material.userData.woodAtlas ? woodCards : (cardSurfaces[cardAtlas] || cardSurfaces[0])[options]));
      }
      if (material.userData.seasonFoliage) {
        const bindings = foliageBindings(material);
        if (material.userData.seasonFoliage !== 'card') bindEnvironmentMaterial(material, ...bindings);
        if (!snapshot) prepareShadow(object, material, bindings);
      }
      if (material.userData.seasonLawn) bindEnvironmentMaterial(material,'season-lawn-1',lawn,material.userData.grassUniforms?lawnBlades:lawnSurface);
    }
    if (!snapshot?.foliage.length) return;
    const bound = new Set();
    for (const [material, object] of snapshot.foliage) {
      prepareShadow(object, material, foliageBindings(material), bound);
    }
  }
  return {uniforms,prepare,update(state){
    uniforms.seasonFoliage.value.set(clamp(state.presence),clamp(state.autumn),clamp(state.spring));
    uniforms.seasonDormancy.value=clamp(state.dormancy);prepare();
  },dispose(){}};
}
