import { buildFireplaceBody, fireplaceEnds, fireplaceRoles } from './fireplace_body.js';
import { buildKitchenRuns, buildKitchenRunSteps } from './kitchen_run_geometry.js';
import { TIERS } from './twin_tiers.js';
import { floorPiece, runError, runFrame, islandFrame } from './kitchen_runs.js';
import { twinDanger } from './palette.js';
import { porchFireplaceObstacles } from './porch_fireplace_obstacles.js';
import { roomFireplace, roomFireplaceBodyFrame, roomFireplaceError } from './room_fireplaces.js';
import { roomFireplaceObstacles, clipRoomFireplacePoly } from './room_fireplace_obstacles.js';
import { markEditorOverlay } from './view_modes.js';
import { chimneyGeometry, lowerCladding, splitCladdingFace, shutterParts } from './house_pieces.js';
import { padHeightRange, padMaxBlend } from './pad_surface.js';
import { gradeMarkBounds } from './grade_marks.js';
import { span as editSpan } from './edit_timing.js';
import { createSkyCover, writeWeatherOpen, weatherOpenSteps } from './sky/sky_cover.js';
import { transformPlantCardCrown } from './plant_card_geometry.js';
import { resolvePart } from './model_parts.js';
import { reflectionMaterial } from './reflection_probes.js';
import { applyObject, applyObjectMaterials, bakeMatrix, fitOpening, normaliseModel, objectShown, objectMaterialKey, lampRecord, draftedLamp, placementFrame, expandKeepMaterials } from './objects.js';
import { LampRecords, bindLampRecords, seatedFor } from './lamp_records.js';
// Plan -> geometry. Plan x/y map to world X/-Z; heights are world Y.
// All geometry is in plan feet; only the returned root converts to metres.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { applyPartMaterials, modelMaterialKit, modelMaterialInputs, kitMaterial, materialSlot, materialSlotAsset, materialKey, loadModel, disposeObject, cacheModelMaterials, currentMaterial, manifest, modelAssetKey, offsetSurfaceUvs, offsetSurfaceUvParts, alphaModeOf, copyMaterialParams, cachedModelRecord } from './twin_library.js';
import { postRef } from './porch_posts.js';
import { porchRoofEdges, porchRoofFrame, rakeSides, alignedEndWall, framingLineAt, framingCornerAt, BEAM_WIDTH, BEAM_DEPTH } from './porch_beams.js';
import { porchStairFrame, roomSide, stairRef } from './porch_stairs.js';
import { PORCH_SIDES, porchSides, sideRuns, skipEdge } from './porch_sides.js';
import { PORCH_DOOR, doorRef, porchDoor, porchDoorFrame } from './porch_doors.js';
import { PORCH_FIREPLACE, fireplaceRef, porchFireplace, porchFireplaceFrame, bumpOutShedPitch } from './porch_fireplaces.js';
import { buildRailing } from './fence_geometry.js';
import { stairFlight } from './pad_edge_geometry.js';
import { resolveSurfaceMaterial } from './surface_material.js';
import { buildingMaterialRefs, materialKitWithRefs } from './material_slot.js';
import { supportMaterialSurface } from './support_material.js';
import { undersideMaterialSurface } from './underside_material.js';
import { withoutSurfaceMaterials, fingerprint } from './bake/geometry_key.js';
import { withAuthoredMaterials, captureBakeMaterials, registerBakeSource, defaultBuildingFinishes, cloneBakeGeometry, BAKE_SOURCE_TIER } from './bake/source.js';
import { registerCanonicalRunAlpha } from './bake/alpha_source.js';
import { KINDS, BUILTIN_LOOKS, builtinAlphaMode, builtinMaterial, kindRow, resolveSlot } from './surface_kinds.js';
import { hostPoint, parkingPoint, freeObjectPoint } from './twin_hosts.js';
import { pieceFrame, pieceVector } from './piece_frames.js';
import { reseatPiecePoint, faceSeat, pieceRenderMeshIndex, pieceHostKey } from './piece_host_reseat.js';
import { createPieceOwnerKey } from './piece_owner.js';
import { clearPieceHostChecks, setPieceHostCheck, copyPieceHostChecks } from './piece_host_checks.js';
import { joinedSections, mitredSections, tuckedSections, dormerParentsMap, dormerOpeningPolygons, createSectionClipper, clipTrianglesAboveSections, roofInStorey, roofClippedAt, roofTuckPolygons, roofEnvelope, roofSolids, roofInteriors, roofValleyEdge, roofRemovedPolygons, roofCeilingMitreCuts, roofTrianglePieces, roofBounds, heightAt, createRoofHeightQuery, gableEnds, supportedRoofAbove, supportedRoofCutters, stepFaces, endKind, planes, sectionFaces, shedRakeHighCuts, authoredRoofShape } from './twin_roof.js';
import { isSupported, supportPoints, supportGeometry, supportFrame, roofPoint } from './roof_supports.js';
import { prepareUnderside, undersideGeometry } from './roof_underside.js';
import { GUTTER, gutterPlacement, buildingHasGutters, _gutterPlacementStats } from './gutters.js';
import { allPorches } from './gutter_presence.js';
export { allPorches } from './gutter_presence.js';
import { solarZones, solarPoint, solarRect } from './twin_solar.js';
import { groundAt, buildingBase, foundationShape } from './twin_ground.js';
import { PORCH_SLAB_FT, POST_SLAB_FT, PORCH_BEAM_FT, porchFoundation, porchOnGrade, porchSupportGeometry, porchPlinthGeometry, panelPrism, contains, matchingPorchRoom, porchRestsOnRoof } from './twin_porch_foundation.js';
import { stairGeometry, doorwaySteps } from './twin_stairs.js';
import { roomFloor, roomAt, openingFloor, wallFloorProfile, foundationPieces, cutHeight } from './twin_floors.js';
import { flatCeilingOn, vaultedCeilingSlot, roomCeilingZ, roofLowersCeiling } from './ceiling_slots.js';
import { FLOOR_SLAB_FT, ceilingPatches, flatCeilingPatches, prepareCeilingCaps, lowestSupportHeight, polygonsOverlap, trimHole, clipBoundarySegment, stairOpening, stairHoleEdges, stairwellSoffit, verticalFaces, withoutCeilingFaces } from './twin_ceilings.js';
import { clipHalf, cutPolygons } from './pool_features.js';
import { buildGarageDoor } from './garage_door.js';
import { buildDoorLeaf, leafHinges } from './door_leaf.js';
import { buildWindowUnit, windowGrilleColumns } from './window_unit.js';
import { buildEffects, effectsKey } from './effects/index.js';
import { fireplaceModelPlacement, fireplaceOpeningBase } from './effects/fireplace_fixtures.js';
import { buildFixtureModels } from './fixture_models.js';
import { hostedGlowParts, hostedGlowPartsByHost } from './own_glow.js';
import { hostedLampTransform } from './model_anchors.js';
import { runModelPlacement, runModelRecordPlacement } from './run_model_fit.js';
import { viewerLooks } from './look_set.js';
import { LUCIDE } from '../vendor/lucide/icons.js';

import { FT } from './twin_light_math.js';
import { ROOF_THICKNESS, FASCIA } from './trim_dims.js';
import { clipTrianglesOutsideSlabs, lowestRoofAbove, sectionHeight, visibleRoofAt, roofsOver, gableRakeClipFaces, gableRakeInteriorFaces, gableRakeCaps } from './twin_roof.js';
export { FT } from './twin_light_math.js';
export { ROOF_THICKNESS, FASCIA } from './trim_dims.js';
// Yard bodies need only a flat top and the common geometry/material helpers.
// Keeping this adapter separate leaves both existing fireplace callers intact.
export function createYardFireplaceContext({group,plan,kit,tier,materials,mat:yardMat,surfaceMesh}) {
  const plain=(name,color,extra={})=>{
    const key=name+color;
    if(!materials.has(key))materials.set(key,new THREE.MeshStandardMaterial({name,color,roughness:.8,...extra}));
    return materials.get(key);
  };
  const mat=(role,level=null,ref=null)=>{
    if(yardMat)return yardMat(role,ref);
    if(ref)return materialSlot(ref,role,kit,tier,materials,r=>mat(r));
    const key=materialKey(kit.materials?.[role]||{},role,tier,manifest(kit));
    if(!materials.has(key))materials.set(key,kitMaterial(role,kit,tier));return materials.get(key);
  };
  const ctx={THREE,boxGeometry,clipPolyHalfPlane:clipRoomFireplacePoly,polyArea2D:poly=>Math.abs(poly.reduce((s,p,i)=>{const q=poly[(i+1)%poly.length];return s+p[0]*q[1]-q[0]*p[1];},0))/2,
    ROOF_THICKNESS,FASCIA,contains,PORCH_FIREPLACE,fireplaceOpeningBase,material:fn=>fn(),materialSlot,materialSlotAsset,
    mat,plain,surfaceRef:(role,level=null,ref=null)=>resolveSurfaceMaterial(plan,{role,ref,kit}).ref,materialKit:kit,tier,materials,
    mergeParts:parts=>{
      if(!parts.length)return null;
      const flat=parts.map(g=>g.index?g.toNonIndexed():g),out=mergeGeometries(flat);
      for(const g of new Set([...parts,...flat]))g.dispose();return out;
    },
    tagPart:o=>o,
    mesh:(target,geometry,finish,unused,seed,ref,part)=>{
      const owner={kind:'fireplaces',pieceId:ctx.owner.id};
      const o=surfaceMesh?surfaceMesh(target,geometry,finish,seed,owner,ref,part):addMesh(target,geometry,finish);
      Object.assign(o.userData,owner,{bakePart:part});return o;
    }};
  return ctx;
}

export const PICK_LAYER = 31;

// Split a flush perimeter edge where a sloped cover clears the fascia band.
// Clear runs keep their original tessellation and use the later slab clip.
export function fasciaEdgeRuns(section, a, c, axis, sign, covers, rakeFaces = []) {
  // A rake junction needs the entire board before its sloped plane cut.
  // Shortening the top edge first produces a square step through the board.
  if (axis===(section.ridge==='y'?1:0) && rakeFaces.some(f=>f.axis===axis&&f.sign===sign)) return [[a,c]];
  const outsidePoint = p => {
    const q = section.roof_frame ? roofPoint(section, p, true) : p.slice();
    q[axis] += sign * 1e-4;
    return section.roof_frame ? roofPoint(section, q) : q;
  };
  const flushAt = p => covers.some(other => {
    const z = heightAt([other], ...outsidePoint(p));
    return z !== null && z >= p[2] - 1e-3 && z <= p[2] + FASCIA.depthFt + 1e-3;
  });
  const at = u => a.map((v, k) => v + u * (c[k] - v));
  if (!flushAt(at(.5))) return [[a, c]];
  // Roof partitions already split at surface intersections, but not at the
  // board's clearance height. Never let a midpoint skip erase the clear end.
  const cuts = [0, 1], pa = outsidePoint(a), pc = outsidePoint(c);
  for (const other of covers) for (const plane of planes(other)) {
    const da = plane[0]*pa[0]+plane[1]*pa[1]+plane[2]-a[2];
    const dc = plane[0]*pc[0]+plane[1]*pc[1]+plane[2]-c[2];
    for (const limit of [-1e-3, FASCIA.depthFt + 1e-3]) {
      const u = (limit - da) / (dc - da);
      if (u > 1e-6 && u < 1 - 1e-6) cuts.push(u);
    }
  }
  cuts.sort((p, q) => p - q);
  const runs = [];
  for (let k = 0; k + 1 < cuts.length; k++) {
    if (cuts[k + 1] - cuts[k] >= 1e-6 && !flushAt(at((cuts[k] + cuts[k + 1]) / 2)))
      runs.push([at(cuts[k]), at(cuts[k + 1])]);
  }
  return runs;
}

// Selection sees the slab and one bounded box per support, never the model's
// triangle soup. At count 40 this adds at most 480 triangles to EdgesGeometry.
export function roofOutlinePositions(slab, parts) {
  const positions = [...slab], boxes = new Map();
  for (const object of parts) {
    const id = object.userData.part;
    if (!/^support:\d+$/.test(id) || Number(id.slice(8)) >= 40) continue;
    object.geometry.computeBoundingBox();
    if (!boxes.has(id)) boxes.set(id, new THREE.Box3());
    boxes.get(id).union(object.geometry.boundingBox);
  }
  for (const box of boxes.values()) {
    if (box.isEmpty()) continue;
    const size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
    const indexed = new THREE.BoxGeometry(size.x, size.y, size.z).translate(...centre.toArray());
    const geometry = indexed.toNonIndexed();
    positions.push(...geometry.attributes.position.array); geometry.dispose(); indexed.dispose();
  }
  return new Float32Array(positions);
}
export function mergeStatic(...args) {for(const _ of mergeStaticSteps(...args)) {}}
function* mergeStaticSteps(group, { perPiece = false } = {}) {
  group.updateMatrixWorld(true);
  const inverse = group.matrixWorld.clone().invert(), buckets = new Map(), empty = [];
  const temporary=new Set(),old=new Set();
  const drop=g=>{if(g){temporary.delete(g);g.dispose();}};
  try {
  const objects=[];group.traverse(o=>objects.push(o));
  objectsLoop: for(const o of objects) {
    yield 'batch-mesh';
    // Independently faded viewing domains must never merge into their parent.
    for (let p = o.parent; p && p !== group; p = p.parent)
      if (p.userData.twinRobot || p.userData.twinMower || p.userData.viewingWalls || p.userData.viewingTree || p.userData.supportedRoof || p.userData.fixtureModel || p.userData.fixtureModelBatch || p.userData.kitchenBatch) continue objectsLoop;
    if (o.userData.twinRobot || o.userData.twinMower) continue objectsLoop;
    if (o.userData.part === 'ceiling' && o.userData.proposal) continue objectsLoop;
    if (!o.isMesh || o.userData.fixtureModel || o.userData.fixtureModelBatch || o.userData.effectFixture || o.userData.garageDoor || o.userData.fireFlame || o.userData.fireSmoke || o.userData.modelLod || o.userData.pendingImport || o.userData.ghost || o.layers.isEnabled(PICK_LAYER) || o.isInstancedMesh || o.isSkinnedMesh || Array.isArray(o.material) || o.material?.vertexColors ||
        !o.geometry?.attributes.position || Object.keys(o.geometry.morphAttributes || {}).length) continue objectsLoop;
    let g;
    try {
      g = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone();temporary.add(g);
      const count = g.attributes.position.count;
      if (!count) { empty.push(o); drop(g); continue objectsLoop; }
      if (g.attributes.position.itemSize !== 3 || count % 3) { drop(g); continue objectsLoop; }
      // Every mesh on fire logs / fire log ends / fire embers materials must carry emberData.
      for (const key of Object.keys(g.attributes)) if (!['position', 'normal', 'uv', 'reflectionBodyCentre', 'seasonLeaf', 'plantBranch', 'plantCardNormal', 'plantCardCrown', 'weatherOpen', 'emberData'].includes(key)) g.deleteAttribute(key);
      if (!g.attributes.weatherOpen) g.setAttribute('weatherOpen', new THREE.Float32BufferAttribute(new Float32Array(count).fill(1), 1));
      if (g.attributes.normal?.count !== count || g.attributes.normal.itemSize !== 3) {
        g.deleteAttribute('normal'); g.computeVertexNormals();
      }
      if (g.attributes.uv?.count !== count || g.attributes.uv.itemSize !== 2) {
        g.setAttribute('uv', new THREE.Float32BufferAttribute(new Float32Array(count * 2), 2));
      }
      // glTF may supply interleaved, quantized or normalized attributes. Merge
      // a common float layout, including normals on position-only primitives.
      for (const key of ['position', 'normal', 'uv']) {
        const attr = g.attributes[key];
        // g is already a private clone/non-indexed copy. Procedural float
        // attributes have the common layout; decoding and copying them again
        // cannot change a component and dominates large cold patch batches.
        if (!attr.isInterleavedBufferAttribute && !attr.normalized && !attr.isFloat16BufferAttribute
            && attr.array instanceof Float32Array) continue;
        const data = new Float32Array(count * attr.itemSize);
        for (let i = 0; i < count; i++) for (let c = 0; c < attr.itemSize; c++) data[i * attr.itemSize + c] = attr.getComponent(i, c);
        g.setAttribute(key, new THREE.Float32BufferAttribute(data, attr.itemSize));
      }
      g.morphTargetsRelative = false;
      g.clearGroups();
      const matrix = new THREE.Matrix4().multiplyMatrices(inverse, o.matrixWorld);
      bakeMatrix(g, matrix);
      g.attributes.plantCardNormal?.applyNormalMatrix(new THREE.Matrix3().getNormalMatrix(matrix));
      if (g.attributes.plantCardCrown) transformPlantCardCrown(g.attributes.plantCardCrown, matrix);
      // Models can use stand-ins/LODs: never fold their render-only geometry
      // into the same receiver as a house surface with a shared material.
      const owner = ['porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run'].includes(o.userData.kind) ? o.userData.parentPieceId : o.userData.pieceId;
      // Ceilings keep their own bucket and viewing domain even when a wall or
      // slab shares their finish. Tagged source parts retain exact room picks;
      // snapRanges handle per-room hiding, including on the editable floor.
      const ceiling = o.userData.part === 'ceiling';
      const key = `${o.layers.mask}:${ceiling ? 'ceiling:' : ''}${o.material.uuid}:${!!o.geometry.userData.bakeExcluded}:${perPiece && !ceiling ? owner || '' : ''}`;
      if (!buckets.has(key)) buckets.set(key, []);
      let panelModel = false;
      for (let parent = o; parent; parent = parent.parent) {
        const d = parent.userData;
        if (d.modelLod || d.modelRecord || d.modelMaterialKey || d.fixtureModel || d.fixtureModelBatch) { panelModel = true; break; }
      }
      buckets.get(key).push({ geometry: g, mesh: o, panelModel });
    } catch { drop(g); } // An odd optional model stays independently drawn.
  }
  // A solid clip can consume a complete trim/panel. Keep its recorded domain
  // bounds, but do not retain an empty scene mesh or material batch receiver.
  for (const object of empty) {
    object.removeFromParent();old.add(object.geometry);
    for (const list of [object.userData.pieceObjects,...object.userData.pieceObjectLists || []]) {
      const i=list?.indexOf(object) ?? -1;if(i>=0)list.splice(i,1);
    }
  }
  for (const entries of buckets.values()) {
    yield 'batch-material';
    // A lone ceiling already costs one draw. Keep its geometry (including
    // signed zero and bake metadata) so batching cannot churn its atlas key.
    const single = entries.length === 1 && entries[0].mesh;
    if (single && single.userData.part === 'ceiling' && !single.geometry.index) {
      drop(entries[0].geometry);
      // Same static receiver contract as a ceiling batch, without replacing geometry.
      single.userData.snapRanges ||= [{ ...single.userData, start: 0, count: single.geometry.attributes.position.count }];
      single.userData.merged = true;
      single.geometry.userData.snapRanges = single.userData.snapRanges;
      continue;
    }
    const mat = entries[0].mesh.material;
    let geometry;
    try { geometry = mergeGeometries(entries.map(e => e.geometry)); }
    catch { /* Keep the originals if a model cannot be merged. */ }
    finally { entries.forEach(e => drop(e.geometry)); }
    if (!geometry) continue;
    entries.forEach(e => { e.mesh.removeFromParent(); old.add(e.mesh.geometry); });
    const mesh = new THREE.Mesh(geometry, mat);
    mesh.layers.mask = entries[0].mesh.layers.mask;
    geometry.userData.bakeExcluded = !!entries[0].mesh.geometry.userData.bakeExcluded;
    mesh.userData.merged = true;
    if (entries[0].mesh.userData.part === 'ceiling') {
      const data = entries[0].mesh.userData;
      mesh.userData.part = 'ceiling';
      mesh.userData.buildingId = data.buildingId;
      if (entries.every(e => e.mesh.userData.pieceId === data.pieceId)) {
        mesh.userData.pieceId = data.pieceId;
        mesh.userData.kind = data.kind;
      }
    }
    if (entries.every(e => e.mesh.userData.surfaceKind === 'gutter')) mesh.userData.surfaceKind = 'gutter';
    // Preserve ownership through material batching, without splitting draw calls.
    // Ranges refer to the merged non-indexed position buffer.
    let start = 0;
    mesh.userData.snapRanges = entries.flatMap(e => {
      const d = e.mesh.userData, count = e.geometry.attributes.position.count;
      const ranges = d.snapRanges?.map(r => ({...r, ...(e.panelModel ? {panelModel:true} : {}), start: r.start + start}))
        || [{start, count, ...(e.panelModel ? {panelModel:true} : {}), kind: d.kind, visibilityKind: d.visibilityKind, pieceId: d.pieceId, parentPieceId: d.parentPieceId, buildingId: d.buildingId, segment:d.segment, levelId:d.levelId, levelKey:d.levelKey, part: d.part, partKey: d.partKey, bakePart:d.bakePart, ghost: d.ghost, terrain: d.terrain, ...(d.surfaceKind ? { surfaceKind: d.surfaceKind } : {}), ...(d.surfaceRef ? { surfaceRef: d.surfaceRef } : {})}];
      start += count; return ranges;
    });
    geometry.userData.snapRanges = mesh.userData.snapRanges;
    // Keep the piece registry pointing at live render objects after batching.
    const pieceObjectLists = new Set();
    entries.forEach(e => {
      const lists = e.mesh.userData.pieceObjectLists || (e.mesh.userData.pieceObjects ? [e.mesh.userData.pieceObjects] : []);
      for (const objects of lists) {
        pieceObjectLists.add(objects);
        const index = objects.indexOf(e.mesh);
        if (index >= 0) objects.splice(index, 1);
        if (!objects.includes(mesh)) objects.push(mesh);
      }
    });
    // Imported openings can batch the level again after the initial build.
    // Retain every owner list so that rebatching never leaves detached meshes
    // in the registry used by the next opening edit.
    Object.defineProperty(mesh.userData, 'pieceObjectLists', {value: pieceObjectLists});
    mesh.castShadow = (mat.userData?.castsShadow ?? true) && !mat.transparent;
    mesh.receiveShadow = true;
    group.add(mesh);
  }
  } finally {
    const retained = new Set(); group.traverse(o => { if (o.geometry) retained.add(o.geometry); });
    old.forEach(g => { if (!retained.has(g) && !g.userData.bedVariant) drop(g); });
    temporary.forEach(g=>g.dispose());
  }
}

// BoxGeometry's face UVs span 0..1; the kit repeats every 4 (or 8) feet.
// Scale before rotating so each face has the same physical texture density.
export function boxGeometry(width, height, depth, widthSegments = 1) {
  const g = new THREE.BoxGeometry(width, height, depth, widthSegments), uv = g.attributes.uv, normal = g.attributes.normal;
  for (let i = 0; i < uv.count; i++) {
    const xFace = Math.abs(normal.getX(i)) > 0.5, yFace = Math.abs(normal.getY(i)) > 0.5;
    uv.setXY(i, uv.getX(i) * (xFace ? depth : width), uv.getY(i) * (yFace ? depth : height));
  }
  return g;
}

export function boxRect(x0, y0, x1, y1, z0, z1) {
  const g = boxGeometry(Math.abs(x1 - x0), Math.abs(z1 - z0), Math.abs(y1 - y0));
  return g.translate((x0 + x1) / 2, (z0 + z1) / 2, -(y0 + y1) / 2);
}
// A structural slab tops out this far under the floor finish laid on it.
const FLOOR_GAP_FT = 0.02;
export { FLOOR_SLAB_FT };
export function polygon(poly, z0, z1 = z0, holes = []) {
  const s = new THREE.Shape(poly.map(p => new THREE.Vector2(...p)));
  holes.filter(h => h.length >= 3).forEach(h => s.holes.push(new THREE.Path(h.map(p => new THREE.Vector2(...p)))));
  const g = z1 === z0 ? new THREE.ShapeGeometry(s) : new THREE.ExtrudeGeometry(s, { depth: z1 - z0, bevelEnabled: false, steps: 1 });
  return g.rotateX(-Math.PI / 2).translate(0, z0, 0);
}

// Shared by settled slabs and both room previews. Contained holes retain the
// original Shape/ExtrudeGeometry path, including every attribute byte.
export function stairFloorGeometry(poly, z0, z1 = z0, holes = []) {
  const inside = [], crossing = [], crossingHoles = [];
  for (const hole of holes) {
    const parts = trimHole(hole, poly);
    if (parts.length === 1 && parts[0] === hole) inside.push(hole);
    else if (parts.length) { crossing.push(...parts); crossingHoles.push(hole); }
  }
  if (!crossing.length) return polygon(poly, z0, z1, inside);
  const boundaries = [poly, ...inside, ...crossingHoles];
  const geometries = [];
  for (const part of cutPolygons(poly, crossing, inside)) {
    for (const z of z0 === z1 ? [z0] : [z0, z1]) {
      const source = polygon(part, z), cap = source.toNonIndexed();
      source.dispose();
      if (z0 !== z1 && z === z0) {
        // Bottom cap: reverse winding and normals, retaining the flat UVs.
        for (const attr of Object.values(cap.attributes)) for (let i = 0; i < attr.count; i += 3)
          for (let k = 0; k < attr.itemSize; k++) {
            const v = attr.getComponent(i, k);
            attr.setComponent(i, k, attr.getComponent(i + 2, k));
            attr.setComponent(i + 2, k, v);
          }
        const n = cap.attributes.normal;
        for (let i = 0; i < n.array.length; i++) n.array[i] *= -1;
      }
      geometries.push(cap);
    }
  }
  if (z0 !== z1) {
    const positions = [], uvs = [];
    for (const [index, boundary] of boundaries.entries()) {
      const forward = (THREE.ShapeUtils.area(boundary.map(p => new THREE.Vector2(...p))) > 0) === (index === 0);
      for (let i = 0; i < boundary.length; i++) {
        const a = boundary[i], b = boundary[(i + 1) % boundary.length];
        const segments = index === 0 ? clipBoundarySegment(a, b, boundaries.slice(1), false)
          : clipBoundarySegment(a, b, [poly]).flatMap(([p, q]) =>
            clipBoundarySegment(p, q, boundaries.slice(1).filter(h => h !== boundary), false));
        for (const [p, q] of segments) {
          const length = Math.hypot(q[0] - p[0], q[1] - p[1]);
          const vertices = [[p[0], z0, -p[1]], [q[0], z0, -q[1]], [q[0], z1, -q[1]], [p[0], z1, -p[1]]];
          const uv = [[0, 0], [length, 0], [length, z1 - z0], [0, z1 - z0]];
          for (const ids of [[0, 1, 2], [0, 2, 3]]) for (const j of forward ? ids : ids.slice().reverse()) {
            positions.push(...vertices[j]); uvs.push(...uv[j]);
          }
        }
      }
    }
    if (positions.length) {
      const sides = new THREE.BufferGeometry()
        .setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
        .setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
      sides.computeVertexNormals();
      geometries.push(sides);
    }
  }
  if (!geometries.length) return new THREE.BufferGeometry()
    .setAttribute('position', new THREE.Float32BufferAttribute([], 3))
    .setAttribute('normal', new THREE.Float32BufferAttribute([], 3))
    .setAttribute('uv', new THREE.Float32BufferAttribute([], 2));
  const result = mergeGeometries(geometries);
  geometries.forEach(g => g.dispose());
  return result;
}
export function addMesh(group, geometry, material) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.castShadow = [].concat(material).some(m => (m.userData?.castsShadow ?? true) && !m.transparent); mesh.receiveShadow = true;
  group.add(mesh); return mesh;
}

function wallBasis(from, to, elevation) {
  const dx = to[0] - from[0], dy = to[1] - from[1], length = Math.hypot(dx, dy);
  const x = new THREE.Vector3(dx / length, 0, -dy / length), y = new THREE.Vector3(0, 1, 0);
  const z = new THREE.Vector3().crossVectors(x, y);
  const matrix = new THREE.Matrix4().makeBasis(x, y, z).setPosition(from[0], elevation, -from[1]);
  return { matrix, length, z };
}

function outerWallEdge(wall, outward) {
  return wall.footprint.filter(p => Math.abs((p[0] - wall.from[0]) * outward[0] +
    (p[1] - wall.from[1]) * outward[1] - wall.thickness / 2) < 1e-5);
}

// Join exterior walls rather than assuming the spike's 31 x 22 rectangle.
function footprints(walls) {
  const remaining = walls.filter(w => w.exterior && w.kind !== 'separator').map(w => [w.from, w.to]), out = [];
  const near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.001;
  while (remaining.length) {
    const chain = remaining.shift().slice();
    while (!near(chain[0], chain.at(-1))) {
      const i = remaining.findIndex(([a, b]) => near(a, chain.at(-1)) || near(b, chain.at(-1)));
      if (i < 0) break;
      const [a, b] = remaining.splice(i, 1)[0];
      chain.push(near(a, chain.at(-1)) ? b : a);
    }
    if (chain.length > 3 && near(chain[0], chain.at(-1))) out.push(chain.slice(0, -1));
  }
  return out;
}

/** Convex occupied floor outlines, shared with plan-only roof consumers. */
export function roofFloorCutters(building, outlines = null) {
  return new Map((building.levels || []).map(level => [level.id,
    (outlines?.get(level.id) || (level.outline?.length >= 3 ? [level.outline]
      : footprints((building.walls || []).filter(w => w.level === level.id && w.from && w.to))))
      .flatMap(poly => THREE.ShapeUtils.triangulateShape(poly.map(p => new THREE.Vector2(...p)), []).map(indices => {
        const triangle = indices.map(i => poly[i]);
        if (THREE.ShapeUtils.isClockWise(triangle.map(p => new THREE.Vector2(...p)))) triangle.reverse();
        return triangle;
      }))]));
}

// Preserve every authored surface attribute while clipping box undersides and
// ends to the slab's removed footprint. Replaces geometry within its existing
// material batch; no extra scene mesh or material is created.
function trimRoofPart(geometry, cutters, sections) {
  if (!cutters.length) return geometry;
  const p = geometry.attributes.position;
  let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity;
  for (let i=0;i<p.count;i++) {
    x0=Math.min(x0,p.getX(i));x1=Math.max(x1,p.getX(i));
    y0=Math.min(y0,-p.getZ(i));y1=Math.max(y1,-p.getZ(i));
  }
  // Keep untouched parts' original indices and attributes, including fascia
  // just proud of the slab. The nearest-perimeter query below moves at most
  // three proudFt, so include that margin in this conservative prefilter.
  const margin=FASCIA.proudFt*3;
  cutters=cutters.filter(poly=>Math.min(...poly.map(p=>p[0]))<=x1+margin
    &&Math.max(...poly.map(p=>p[0]))>=x0-margin&&Math.min(...poly.map(p=>p[1]))<=y1+margin
    &&Math.max(...poly.map(p=>p[1]))>=y0-margin);
  if (!cutters.length) return geometry;
  const attributes = Object.entries(geometry.attributes), output = Object.fromEntries(attributes.map(([name])=>[name,[]]));
  const indices = geometry.index?.array || Array.from({length:p.count},(_,i)=>i);
  for (let t=0;t<indices.length;t+=3) {
    const ids = Array.from(indices.slice(t,t+3));
    const triangle = ids.map(i=>{
      const point=[p.getX(i),-p.getZ(i),p.getY(i)];
      // Fascia mitres sit 0.01 ft proud of the slab. Query their nearest slab
      // perimeter while retaining the authored position in the output.
      if (heightAt(sections,point[0],point[1]) === null) {
        let distance=FASCIA.proudFt*3, nearest=null;
        for (const section of sections) {
          const local=roofPoint(section,point,true),r=roofBounds({...section,roof_frame:null});
          const q=roofPoint(section,[Math.max(r[0],Math.min(r[2],local[0])),Math.max(r[1],Math.min(r[3],local[1]))]);
          const d=Math.hypot(q[0]-point[0],q[1]-point[1]);
          if (d<distance) { distance=d;nearest=q; }
        }
        if (nearest) return [...nearest,point[2]];
      }
      return point;
    });
    for (const piece of roofTrianglePieces(triangle,cutters)) for (let i=1;i+1<piece.length;i++) {
      for (const [u,v] of [piece[0],piece[i],piece[i+1]]) for (const [name,attribute] of attributes)
        for (let k=0;k<attribute.itemSize;k++) output[name].push(
          (1-u-v)*attribute.array[ids[0]*attribute.itemSize+k]
          +u*attribute.array[ids[1]*attribute.itemSize+k]+v*attribute.array[ids[2]*attribute.itemSize+k]);
    }
  }
  geometry.setIndex(null);
  for (const [name,attribute] of attributes)
    geometry.setAttribute(name,new THREE.Float32BufferAttribute(output[name],attribute.itemSize,attribute.normalized));
  return geometry;
}

// Use the roof module's face walk and interpolate every existing attribute.
// Geometry stays in its current batch; untouched geometry keeps its indices.
function clipRoofGeometry(geometry, covers, options) {
  const clipper = createSectionClipper(covers, options);
  if (!clipper) return geometry;
  const attrs = Object.entries(geometry.attributes), p = geometry.attributes.position;
  const indices = geometry.index?.array, count = indices?.length ?? p.count;
  if (!count || count % 3) return geometry;
  const cuts = new Array(count / 3), tri = [new Float64Array(3), new Float64Array(3), new Float64Array(3)];
  let changed = false, vertexCount = 0;
  for (let t = 0; t < count; t += 3) {
    for (let k = 0; k < 3; k++) {
      const i = indices ? indices[t+k] : t+k, v = tri[k];
      v[0] = p.getX(i); v[1] = -p.getZ(i); v[2] = p.getY(i);
    }
    const cut = clipper(tri[0], tri[1], tri[2]);
    if (cut === null) { vertexCount += 3; continue; }
    changed = true;
    const vertices = [];
    for (const poly of cut) for (let j = 1; j + 1 < poly.length; j++) {
      const a = poly[0], b = poly[j], c = poly[j+1];
      if (Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])) < 2e-10) continue;
      vertices.push(a, b, c);
    }
    cuts[t/3] = vertices; vertexCount += vertices.length;
  }
  if (!changed) return geometry;
  // The output size is known. Write attributes once into their final buffers.
  for (const [name, attr] of attrs) {
    const size = attr.itemSize, output = new Float32Array(vertexCount * size);
    const read = attr.normalized ? (i,k) => attr.getComponent(i,k) : (i,k) => attr.array[i*size+k];
    let cursor = 0;
    for (let t = 0; t < count; t += 3) {
      const a = indices ? indices[t] : t, b = indices ? indices[t+1] : t+1, c = indices ? indices[t+2] : t+2;
      const cut = cuts[t/3];
      if (cut === undefined) {
        for (let j = 0; j < 3; j++) for (let k = 0; k < size; k++) output[cursor++] = read(j===0?a:j===1?b:c,k);
      } else for (const [u,v] of cut) for (let k = 0; k < size; k++)
        output[cursor++] = (1-u-v)*read(a,k)+u*read(b,k)+v*read(c,k);
    }
    geometry.setAttribute(name,new THREE.Float32BufferAttribute(output,size));
  }
  geometry.setIndex(null);
  geometry.clearGroups();
  geometry.boundingBox=null;geometry.boundingSphere=null;
  return geometry;
}

// Remove tessellation diagonals from the clipping index, without bridging a
// cut or a concave boundary. The shared roof face walk still owns all clipping.
function mergeRoofClipFaces(faces) {
  const near=(a,b)=>Math.abs(a[0]-b[0])<1e-6&&Math.abs(a[1]-b[1])<1e-6;
  const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0]);
  for(let i=0;i<faces.length;i++)for(let j=i+1;j<faces.length;j++) {
    if(faces[i].plane!==faces[j].plane)continue;
    const a=faces[i].polygon,b=faces[j].polygon;let merged=null;
    for(let u=0;u<a.length&&!merged;u++)for(let v=0;v<b.length&&!merged;v++) {
      if(!near(a[u],b[(v+1)%b.length])||!near(a[(u+1)%a.length],b[v]))continue;
      const poly=Array.from({length:a.length},(_,k)=>a[(u+1+k)%a.length]);
      for(let k=1;k<b.length-1;k++)poly.push(b[(v+1+k)%b.length]);
      let positive=false,negative=false;
      for(let k=0;k<poly.length;k++){
        const z=cross(poly[k],poly[(k+1)%poly.length],poly[(k+2)%poly.length]);
        positive ||= z>1e-7;negative ||= z< -1e-7;
      }
      if(positive&&negative)continue;
      merged=poly.filter((p,k)=>Math.abs(cross(poly[(k+poly.length-1)%poly.length],p,poly[(k+1)%poly.length]))>1e-8);
    }
    if(merged?.length>=3){faces[i]={...faces[i],polygon:merged};faces.splice(j,1);j=i;}
  }
  return faces;
}

// Only joined sections need T-junction repair. Query nearby plan-space cells
// along each edge; unrelated vertices never enter the collinearity test.
function splitRoofEdges(edges, edgeKey) {
  const boundary = [...edges.values()], vertices = new Map();
  for (const [a,c] of boundary) for (const p of [a,c]) vertices.set(edgeKey(p,p), p);
  const points = [...vertices.values()];
  if (!points.length) return;
  const x0 = Math.min(...points.map(p=>p[0])), y0 = Math.min(...points.map(p=>p[1]));
  const span = Math.max(...points.map(p=>Math.max(p[0]-x0,p[1]-y0)));
  const size = Math.max(1e-4, span/Math.max(1,Math.sqrt(points.length))), cells = new Map();
  const cell = p => [Math.floor((p[0]-x0)/size),Math.floor((p[1]-y0)/size)];
  for (const p of points) {
    const key = cell(p).join(',');
    if (!cells.has(key)) cells.set(key, []);
    cells.get(key).push(p);
  }
  edges.clear();
  for (const [a,c,finish,triangle] of boundary) {
    const d = c.map((v,i)=>v-a[i]), length2 = d.reduce((n,v)=>n+v*v,0);
    if (length2 < 1e-12) continue;
    const cuts = [{t:0,p:a},{t:1,p:c}], nearby = new Set(), visited = new Set();
    const steps = Math.max(1,Math.ceil(Math.max(Math.abs(d[0]),Math.abs(d[1]))/size));
    for (let i=0;i<=steps;i++) {
      const [x,y] = cell([a[0]+d[0]*i/steps,a[1]+d[1]*i/steps]);
      for (let dx=-1;dx<=1;dx++) for (let dy=-1;dy<=1;dy++) {
        const key = `${x+dx},${y+dy}`;
        if (visited.has(key)) continue;
        visited.add(key);
        for (const p of cells.get(key) || []) nearby.add(p);
      }
    }
    for (const p of nearby) {
      const t = d.reduce((n,v,i)=>n+(p[i]-a[i])*v,0)/length2;
      if (t > 1e-6 && t < 1-1e-6 && Math.hypot(...p.map((v,i)=>v-a[i]-t*d[i])) < 1e-5) cuts.push({t,p});
    }
    cuts.sort((p,q)=>p.t-q.t);
    const split = cuts.filter((p,i)=>!i || p.t-cuts[i-1].t > 1e-6);
    for (let i=0;i+1<split.length;i++) {
      const p=split[i].p,q=split[i+1].p,key=edgeKey(p,q);
      if (edges.has(key)) edges.delete(key); else edges.set(key,[p,q,finish,triangle]);
    }
  }
}

export { contains } from './twin_porch_foundation.js';

// Porch gutters inherit a roof material/owner by midpoint, across storeys.
// Scope validation shares these candidates with the cold generator.
export function porchGutterSections(porch, sections) {
  return porch.polygon?.length >= 3 ? sections.filter(s => contains(porch.polygon,
    [(s.rect[0] + s.rect[2]) / 2, (s.rect[1] + s.rect[3]) / 2])) : [];
}

// The same stair cutouts serve authoritative floors and drag previews.
export function stairHoles(building, level) {
  return (building.stairs || []).filter(s => !['ghost', 'proposal'].includes(s.state) && s.rise_to >= level.elevation
    && level.elevation > (building.levels.find(l => l.id === s.level)?.elevation ?? Infinity))
    .map(s => stairOpening(s, 0, { start: building.levels.find(l => l.id === s.level).elevation, elevation: level.elevation })).filter(h => h.length >= 3);
}

// One render mesh and one dashed line per ghost, even when wall openings or
// roof seams split it into many primitives. Domain index ranges retain floor
// and full/cut gable visibility without splitting the ghost into more draws.
function batchGhost(root, objects, material, edgeMaterial) {
  const sources = objects.slice(), geometries = [], edges = [], domains = new Map();
  let vertex = 0, edgeVertex = 0;
  for (const source of sources) {
    const geometry = source.geometry.index ? source.geometry.toNonIndexed() : source.geometry.clone();
    geometry.clearGroups();
    const edge = new THREE.EdgesGeometry(source.geometry);
    geometries.push(geometry); edges.push(edge);
    if (!domains.has(source.parent)) domains.set(source.parent, { faces: [], edges: [] });
    const domain = domains.get(source.parent);
    for (let i = 0; i < geometry.attributes.position.count; i++) domain.faces.push(vertex++);
    for (let i = 0; i < edge.attributes.position.count; i++) domain.edges.push(edgeVertex++);
  }
  const geometry = mergeGeometries(geometries), edgeGeometry = mergeGeometries(edges);
  geometries.forEach(g => g.dispose()); edges.forEach(g => g.dispose());
  const group = new THREE.Group(), parent = sources[0].parent;
  group.position.copy(parent.position); group.quaternion.copy(parent.quaternion); root.add(group);
  const mesh = addMesh(group, geometry, material), line = new THREE.LineSegments(edgeGeometry, edgeMaterial);
  Object.assign(mesh.userData, sources[0].userData); Object.assign(line.userData, mesh.userData);
  line.computeLineDistances(); group.add(line); markEditorOverlay(group);
  // Retain the GPU index buffers when changing floors or gable cutaways.
  geometry.setIndex(new THREE.Uint32BufferAttribute(new Uint32Array(vertex), 1));
  edgeGeometry.setIndex(new THREE.Uint32BufferAttribute(new Uint32Array(edgeVertex), 1));
  sources.forEach(o => { o.removeFromParent(); o.geometry.dispose(); });
  objects.splice(0, objects.length, mesh, line);
  let previous = null;
  return () => {
    const shown = [...domains].filter(([domain]) => {
      for (let o = domain; o; o = o.parent) if (!o.visible) return false;
      return true;
    });
    const signature = shown.map(([domain]) => domain.uuid).join(':');
    if (signature === previous) return;
    previous = signature; group.visible = shown.length > 0;
    for (const [target, key] of [[geometry, 'faces'], [edgeGeometry, 'edges']]) {
      let count = 0;
      for (const [, ranges] of shown) { target.index.array.set(ranges[key], count); count += ranges[key].length; }
      target.index.needsUpdate = true; target.setDrawRange(0, count);
    }
  };
}

// A panel keeps the wall's mitred cross-section, clipped at opening edges.
// Its top is linear between roof samples, just like the legacy extrusion.
function footprintPanelRings(footprint, a, c, lo, ta, tc, roofCaps) {
  const height = ([x]) => ta + (tc - ta) * (x - a) / (c - a);
  let poly = footprint;
  for (const distance of [p => p[0] - a, p => c - p[0], p => height(p) - lo]) {
    const clipped = [];
    for (let i = 0; i < poly.length; i++) {
      const p = poly[i], q = poly[(i + 1) % poly.length], dp = distance(p), dq = distance(q);
      if (dp >= 0) clipped.push(p);
      if ((dp < 0) !== (dq < 0)) {
        const t = dp / (dp - dq);
        clipped.push(p.map((v, j) => v + t * (q[j] - v)));
      }
    }
    poly = clipped;
  }
  return poly.length < 3 ? [] : roofCaps?.(poly, height) ?? [{ring:poly, ceiling:height}];
}

function footprintPanel(footprint, a, c, lo, ta, tc, roofCaps = null, ends = null, rings = null) {
  const parts = { body: [], left: [], right: [] };
  const emit = (part, ...points) => parts[part].push(...points.flat());
  const bottom = p => [p[0], lo, p[1]];
  // The footprint runs counter-clockwise in local x/depth.
  const onEdge = (p, edge) => {
    const q = footprint[edge], r = footprint[(edge + 1) % 4];
    return Math.abs((p[0] - q[0]) * (r[1] - q[1]) - (p[1] - q[1]) * (r[0] - q[0])) < 1e-6;
  };
  for (const {ring, ceiling} of rings ?? footprintPanelRings(footprint, a, c, lo, ta, tc, roofCaps)) {
    const top = p => [p[0], Math.max(lo, ceiling(p)), p[1]];
    for (let i = 0; i < ring.length; i++) {
      const p = ring[i], q = ring[(i + 1) % ring.length];
      const side = onEdge(p, 0) && onEdge(q, 0) ? 'left' : onEdge(p, 2) && onEdge(q, 2) ? 'right' : 'body';
      // Only a newly cut cross-section is shared with the next panel.
      // The authored mitres (edges 1 and 3) remain closed.
      const at = Math.abs(p[0] - q[0]) < 1e-8 &&
        ![1, 3].some(edge => onEdge(p, edge) && onEdge(q, edge))
        ? (Math.abs(p[0] - a) < 1e-8 ? 0 : Math.abs(p[0] - c) < 1e-8 ? 1 : null) : null;
      if (ends && at !== null) {
        for (const poly of exposedPanelEnd([bottom(q), bottom(p), top(p), top(q)], ends[at]))
          for (let j = 1; j + 1 < poly.length; j++) emit(side, poly[0], poly[j], poly[j + 1]);
      } else emit(side, bottom(q), bottom(p), top(p), bottom(q), top(p), top(q));
    }
    for (const indices of THREE.ShapeUtils.triangulateShape(ring.map(p => new THREE.Vector2(...p)), [])) {
      const [p, q, r] = indices.map(i => ring[i]);
      // triangulateShape returns CCW triangles in x/depth: their normal is down.
      emit('body', bottom(p), bottom(q), bottom(r), top(p), top(r), top(q));
    }
  }
  return Object.entries(parts).filter(([, positions]) => positions.length).map(([side, positions]) => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geometry.computeVertexNormals();
    const uv = [], normal = geometry.attributes.normal;
    for (let i = 0; i < positions.length; i += 3)
      uv.push(positions[i], Math.abs(normal.getY(i / 3)) > 0.5 ? positions[i + 2] : positions[i + 1]);
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    return [side, geometry];
  });
}

// Subtract a neighbour's fitted vertical intervals before making any end
// triangles. All polygons are in the same local x/depth frame. Clipping at
// ceiling crossings also preserves a partly exposed step or opening jamb.
function exposedPanelEnd(quad, bands = []) {
  let pieces = [quad];
  const half = (poly, distance, sign) => {
    const out = [];
    for (let i = 0; i < poly.length; i++) {
      const p = poly[i], q = poly[(i + 1) % poly.length], dp = sign * distance(p), dq = sign * distance(q);
      if (dp >= -1e-9) out.push(p);
      if ((dp < -1e-9) !== (dq < -1e-9)) {
        const t = dp / (dp - dq); out.push(p.map((v, k) => v + t * (q[k] - v)));
      }
    }
    return out;
  };
  for (const {lo, z0, z1, top} of bands) {
    pieces = pieces.flatMap(poly => {
      let rest = poly; const outside = [];
      for (const distance of [p => p[2] - z0, p => z1 - p[2], p => p[1] - lo, p => top(p[2]) - p[1]]) {
        // A coincident edge has no exposed area; do not duplicate it.
        if (rest.every(p => distance(p) >= -1e-9)) continue;
        if (rest.every(p => distance(p) <= 1e-9)) { outside.push(rest); rest = []; break; }
        const part = half(rest, distance, -1);
        if (part.length >= 3) outside.push(part);
        rest = half(rest, distance, 1);
        if (rest.length < 3) break;
      }
      return outside;
    });
    if (!pieces.length) break;
  }
  return pieces;
}

// Cross-section of the actual roof-fitted rings, evaluated from that panel's
// side of the cut (not the height function's default side at a discontinuity).
function panelEndBands(panel, u) {
  return panel.intervals.flatMap(({lo, rings}) => rings.flatMap(({ring, ceiling}) => {
    const depths = [];
    for (let i = 0; i < ring.length; i++) {
      const p = ring[i], q = ring[(i + 1) % ring.length];
      if (Math.abs(p[0] - u) < 1e-7) depths.push(p[1]);
      if ((p[0] < u) !== (q[0] < u)) depths.push(p[1] + (q[1] - p[1]) * (u - p[0]) / (q[0] - p[0]));
    }
    if (depths.length < 2) return [];
    const z0 = Math.min(...depths), z1 = Math.max(...depths);
    return z1 - z0 < 1e-8 ? [] : [{lo, z0, z1, top:z => Math.max(lo, ceiling([u, z]))}];
  }));
}

// The un-bevelled legacy extrusion, with its original lid triangulation and
// UV projection. Interior end quads are emitted only for their exposed area.
function streetPanelExtrusion(a, c, lo, ta, tc, thickness, ends) {
  const contour = [[a,lo],[c,lo],[c,Math.max(lo,tc)],[a,Math.max(lo,ta)]].map(p => new THREE.Vector2(...p));
  if (!THREE.ShapeUtils.isClockWise(contour)) contour.reverse();
  const positions = [], uv = [];
  const emit = (points, getUV) => { for (const p of points) { positions.push(...p); uv.push(...getUV(p)); } };
  const at = (i, z) => [contour[i].x, contour[i].y, z];
  const faces = THREE.ShapeUtils.triangulateShape(contour, []);
  for (const face of faces) emit([...face].reverse().map(i => at(i,0)), p => [p[0],p[1]]);
  for (const face of faces) emit(face.map(i => at(i,thickness)), p => [p[0],p[1]]);
  for (let i = contour.length - 1; i >= 0; i--) {
    const j = (i + contour.length - 1) % contour.length;
    const quad = [at(i,0),at(j,0),at(j,thickness),at(i,thickness)];
    const end = Math.abs(contour[i].x - contour[j].x) < 1e-8 ? (Math.abs(contour[i].x-a)<1e-8?0:1) : null;
    const getUV = Math.abs(contour[i].y - contour[j].y) < Math.abs(contour[i].x - contour[j].x)
      ? p => [p[0],1-p[2]] : p => [p[1],1-p[2]];
    if (end !== null && ends[end]?.length) {
      for (const poly of exposedPanelEnd(quad,ends[end]))
        for(let k=1;k+1<poly.length;k++) emit([poly[0],poly[k],poly[k+1]],getUV);
    } else emit([quad[0],quad[1],quad[3],quad[1],quad[2],quad[3]],getUV);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  geometry.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));
  geometry.computeVertexNormals(); return geometry;
}

// Building inputs: the complete building record (including levels, walls/joints,
// rooms/floor offsets, openings, roof/roofs/solar zones, both porch forms, stairs,
// foundation, placement/base, fixtures/lights, anchors, items and their appearance).
// Finishes resolve plan -> building -> level/face/room/porch slot, against the
// kit's named roles/asset aliases and page_manifest (kit.manifest or the page's
// twinManifest), including household revisions. Only building roles participate;
// overridden plan refs and unrelated yard finishes/models do not invalidate it,
// except the supplementary plan-floor material explicitly built below.
// Ordered terrain pads within groundAt's reach of the building/porches/parking
// contribute polygon, height, blend and edge sharpness (never wall finishes).
// Imported opening/item metadata/LODs, tier, viewing, showAnchors, the building's
// editableLevel and global edit-mode object visibility also participate.
// Keep the mutation guard alongside these inputs.
function buildingKeyParts(plan, b, kit, tier, { viewing = false, showAnchors = false, editableLevel = null, gutters = null, modelTier = tier, glowPartsByHost = hostedGlowPartsByHost(plan), looks, bakeSource, modelSource, hostFaces, bakedHouse = false, streetHouse = false } = {}) {
  const known = manifest(kit), refs = { ...plan.materials, ...b.materials };
  const materialKit = materialKitWithRefs(kit, refs, known);
  const roles = new Set(['floor', 'patio_concrete', 'base']);
  if (b.levels?.length > 1) roles.add('interior_wall');
  if (b.walls?.length) { roles.add('siding'); roles.add('interior_wall'); }
  if (b.roof?.sections?.length) for (const r of ['roof', 'siding', 'trim', 'porch_ceiling']) roles.add(r);
  if (b.openings?.length) for (const r of ['window_frame', 'trim', 'door']) roles.add(r);
  if ((bakedHouse || tier !== 'low') && b.openings?.some(o => o.kind === 'door' && !o.model)) roles.add('door_hardware');
  if (b.chimneys?.length) roles.add('porch_brick');
  if (b.stairs?.length) roles.add('porch_ceiling');
  if (b.stairs?.some(s => s.style === 'closed')) { roles.add('trim'); roles.add('ceiling'); }
  if (b.stairs?.some(s => s.railing)) { roles.add('trim'); roles.add('interior_wall'); }
  const porches = allPorches(b);
  const porchStairs = porches.flatMap(p => p.stairs || []);
  if (porches.length) for (const r of ['base', 'trim', 'lattice', 'patio_concrete', 'porch_ceiling']) roles.add(r);
  if ((b.rooms || []).some(r => r.kind === 'porch' && flatCeilingOn(r))) roles.add('porch_ceiling');
  const levelMap = Object.fromEntries((b.levels || []).map(l => [l.id, l]));
  if ((b.rooms || []).some(r => r.kind !== 'porch' && levelMap[r.level] && r.polygon?.length >= 3 && flatCeilingOn(r)
      && !r.ceiling_material && !resolveSlot('ceiling', { building: b, level: levelMap[r.level] }) && !plan.materials?.ceiling))
    roles.add('ceiling');
  if (porchStairs.some(s => s.rail)) roles.add('black_metal');
  for (const p of porches) {
    const s = porchSides(p);
    if (s.type === 'open') continue;
    if (s.type === 'railing' || ['pickets', 'cable', 'panel'].includes(s.lower)) roles.add('black_metal');
    if (s.type === 'screened' && s.lower === 'knee_wall') roles.add('siding');
  }
  for (const f of b.fixtures || []) {
    if (['counter', 'vanity'].includes(f.kind) && !f.top) roles.add('counter');
    if (['fridge', 'grill'].includes(f.kind)) roles.add('stainless');
  }
  const resolved = (role, override = null) => {
    const ref = override || refs[role], source = kit.materials?.[ref?.id] || kit.materials?.[role];
    const effective = override ? materialKitWithRefs(kit, { ...refs, [role]: override }, known).materials[role] : materialKit.materials[role];
    return [role, ref, source, effective, known[effective?.id || effective?.asset]];
  };
  const finishes = [...roles].sort().map(role => resolved(role));
  const planFloor = materialKitWithRefs(kit, plan.materials, known).materials.floor;
  finishes.push(['supplementary-floor', planFloor, known[planFloor?.id || planFloor?.asset]]);
  for (const l of b.levels || []) for (const [role, ref] of Object.entries(l.materials || {})) if (roles.has(role)) finishes.push(resolved(role, ref));
  for (const w of b.walls || []) for (const ref of Object.values(w.faces || {})) finishes.push(resolved('siding', ref), resolved('interior_wall', ref));
  for (const r of b.rooms || []) {
    if (r.ceiling_material) finishes.push(resolved('ceiling', r.ceiling_material));
    if (r.wall_material) finishes.push(resolved('interior_wall', r.wall_material));
    if (r.floor_material) {
      finishes.push(resolved('floor', r.floor_material)); // also used by derived doorway steps
      if (r.kind === 'porch') finishes.push(resolved('patio_concrete', r.floor_material));
    }
  }
  // Flat sections include dormers and every part of a split model roof.
  // Their Library revisions must invalidate retained materials as room slots do.
  for (const s of b.roof?.sections || []) if (s.material) finishes.push(resolved('roof', s.material));
  for (const s of b.roof?.sections || []) for (const [edge, ref] of Object.entries(s.plane_materials || {}))
    finishes.push(['roof-plane', s.id, edge, resolved('roof', resolveSurfaceMaterial(plan,
      {role:'roof', building:b, level:(b.levels || []).find(l => l.id === s.level), ref, parents:[s.material], kit}).ref)]);
  for (const s of b.roof?.sections || []) if (s.materials?.gutter)
    finishes.push(['roof-section-surface', s.id, 'gutter', resolved('gutter', s.materials.gutter)]);
  for (const s of b.roof?.sections || []) if (s.materials?.siding)
    finishes.push(['roof-section-surface', s.id, 'siding', resolved('siding', s.materials.siding)]);
  for (const item of [...(b.openings || []), ...porches, ...(b.stairs || []), ...(b.fixtures || []), ...(b.items || []).filter(i => i.rect)])
    for (const [kind, slot] of Object.entries(item.materials || {}))
      if (slot && kindRow(kind)) finishes.push(['item-surface', item.id, kind, resolved(kind, slot)]);
  for (const item of [...(b.items || []), ...(b.openings || [])]) {
    const id = (item.asset || item.model || '').replace(/^polyhaven:/, '');
    const inputs = id && modelMaterialInputs(id, item.model_materials, kit);
    if (inputs?.length) finishes.push(['model-parts', item.id, inputs]);
  }
  for(const run of b.runs||[]){
    for(const [slot,ref] of Object.entries(run.materials||{}))if(ref){
      const role={box:'cabinet',doors:'cabinet',hood:'cabinet',counter:'counter',backsplash:'shower_tile',tile:'shower_tile',hardware:'stainless',appliance:'stainless',sink:'stainless',top:'cabinet',back:'cabinet',seat:'stair_tread',fixture:'counter',mirror:'stainless'}[slot];
      if(role)finishes.push(['kitchen-run',run.id,slot,resolved(role,ref)]);
    }
    for(const [index,e] of (run.elements||[]).entries())for(const [part,id] of [['model',e.model],['faucet',e.faucet_model],['upper',e.upper?.model],...(e.fixtures||[]).map((v,i)=>['fixture:'+i,v.model])])if(id){
      const inputs=modelMaterialInputs(id,null,kit);
      if(inputs?.length)finishes.push(['model-parts',run.id,index,part,inputs]);
    }
  }
  const slab = b.foundation?.materials?.slab;
  for (const c of b.chimneys || []) finishes.push(['chimney', c.id, resolved('porch_brick', c.material)]);
  for (const w of b.walls || []) if(w.cladding_split)finishes.push(['cladding',w.id,resolved('siding',w.cladding_split.material)]);
  for (const l of b.levels || []) if(l.materials?.cladding_split)finishes.push(['cladding',l.id,resolved('siding',l.materials.cladding_split.material)]);
  if (slab) finishes.push(['slab', slab, resolved('patio_concrete', slab), known[slab.id]]);
  for (const p of porches) for (const [slot, ref] of Object.entries(porchFoundation(p.foundation).materials)) if (ref) {
    const role = materialKit.materials[ref.id] ? ref.id : Object.keys(materialKit.materials).find(r => materialKit.materials[r].asset === ref.id);
    finishes.push([slot, ref, role, resolved(role || ref.id), known[ref.id]]);
  }
  for (const stair of porchStairs) {
    for (const part of ['riser', 'tread']) if (stair.materials?.[part])
      finishes.push(['porch-stair', part, resolved('patio_concrete', stair.materials[part])]);
    if (stair.rail?.materials?.rail) finishes.push(['porch-stair', 'rail', resolved('black_metal', stair.rail.materials.rail)]);
  }
  const {stone:fpSurroundRole, mantel:fpMantelRole} = fireplaceRoles(materialKit);
  for (const rawFp of b.fireplaces || []) {
    const fp = roomFireplace(rawFp);
    for (const [slot, role] of [['surround',fpSurroundRole],['upper','interior_wall'],['outside','siding'],['mantel',fpMantelRole],['hearth',fpSurroundRole]])
      if (fp.materials[slot]) finishes.push(['room-fireplace',fp.id,slot,resolved(role,fp.materials[slot])]);
    if (fp.model) {
      const inputs = modelMaterialInputs(fp.model.replace(/^polyhaven:/, ''), rawFp.model_materials, kit);
      if (inputs?.length) finishes.push(['model-parts',fp.id,inputs]);
    }
  }
  for (const p of porches) {
    const s = porchSides(p);
    if (s.type !== 'open') {
      for (const [slot, role] of [['frame', 'trim'], ['screen', 'screen'], ['lower', 'black_metal'], ['knee', 'siding']])
        if (s.materials[slot]) finishes.push(['porch-sides', p.id, slot, resolved(role, s.materials[slot])]);
    }
    for (const [di, door] of (p.doors || []).entries()) {
      const d = porchDoor(door);
      if (d.materials.frame) finishes.push(['porch-door', p.id, doorRef(p, di), 'frame', resolved('trim', d.materials.frame)]);
      if (d.materials.screen) finishes.push(['porch-door', p.id, doorRef(p, di), 'screen', resolved('screen', d.materials.screen)]);
      if (door.model) {
        const id = door.model.replace(/^polyhaven:/, '');
        const inputs = id && modelMaterialInputs(id, door.model_materials, kit);
        if (inputs?.length) finishes.push(['model-parts', doorRef(p, di), inputs]);
      }
    }
    for (const [fi, rawFp] of (p.fireplaces || []).entries()) {
      const fp = porchFireplace(rawFp);
      const ref = fireplaceRef(p, fi);
      if (fp.materials.surround) finishes.push(['porch-fireplace', p.id, ref, 'surround', resolved(fpSurroundRole, fp.materials.surround)]);
      if (fp.materials.upper) finishes.push(['porch-fireplace', p.id, ref, 'upper', resolved('siding', fp.materials.upper)]);
      if (fp.materials.outside) finishes.push(['porch-fireplace', p.id, ref, 'outside', resolved('siding', fp.materials.outside)]);
      if (fp.materials.mantel) finishes.push(['porch-fireplace', p.id, ref, 'mantel', resolved(fpMantelRole, fp.materials.mantel)]);
      if (fp.materials.hearth) finishes.push(['porch-fireplace', p.id, ref, 'hearth', resolved(fpSurroundRole, fp.materials.hearth)]);
      if (fp.model) {
        const id = fp.model.replace(/^polyhaven:/, '');
        const inputs = id && modelMaterialInputs(id, rawFp.model_materials, kit);
        if (inputs?.length) finishes.push(['model-parts', ref, inputs]);
      }
    }
  }
  // Existing kit roles already participate above. Append only authored new
  // kinds, including level defaults, to preserve every legacy key when unset.
  for (const row of KINDS) if (row.scope === 'building' && !roles.has(row.kind)) {
    const slot = resolveSlot(row.kind, { building: b });
    if (slot) finishes.push(['surface-kind', row.kind, resolved(row.kind, slot)]);
    for (const level of b.levels || []) if (level.materials?.[row.kind])
      finishes.push(['surface-kind', level.id, row.kind, resolved(row.kind, level.materials[row.kind])]);
  }
  const local = [...(b.walls || []).flatMap(w => [w.from, w.to]), ...(b.levels || []).flatMap(l => l.outline || []),
    ...(b.rooms || []).flatMap(r => r.polygon || []), ...porches.flatMap(p => p.polygon || []),
    ...(b.anchors || []).filter(a => a.host?.ground).map(a => a.host.at),
    ...(b.roof?.sections || []).filter(isSupported).flatMap(s => {
      const record = b.roofs?.find(r => r.id === (s.roof || s.id)) || s;
      return [...supportPoints(record).map(p => p.at),
        ...(s.area || [[s.rect[0],s.rect[1]],[s.rect[2],s.rect[1]],[s.rect[2],s.rect[3]],[s.rect[0],s.rect[3]]]).map(p => roofPoint(s,p))];
    })].filter(Boolean);
  const angle = (b.rotation || 0) * Math.PI / 180, pos = b.position || [0, 0];
  const points = (local.length ? local : [[0, 0]]).map(([x, y]) => [pos[0] + x * Math.cos(angle) - y * Math.sin(angle), pos[1] + x * Math.sin(angle) + y * Math.cos(angle)]);
  const bounds = [0, 1].map(i => [Math.min(...points.map(p => p[i])), Math.max(...points.map(p => p[i]))]);
  // Flights reach beyond the porch bounds and sample their entire run for
  // buried footings. Include terrain there too; retain legacy keys when absent.
  const terraces = plan.site?.terraces || [];
  const flightBounds = [];
  if (porchStairs.length) {
    const lowest = Math.min(0, ...terraces.map(p => padHeightRange(p)[0]), ...(plan.site?.grade_marks || []).flatMap(m => m.heights));
    const lotPoint = ([x,y]) => [pos[0]+x*Math.cos(angle)-y*Math.sin(angle), pos[1]+x*Math.sin(angle)+y*Math.cos(angle)];
    for (const porch of porches) {
      const room = b.rooms?.find(r => r.id === porch.id) || {...porch,kind:'porch'};
      const floor = (porch.floor ?? b.levels?.find(l => l.id === room.level)?.elevation ?? 0) + (room.floor_offset_ft || 0);
      const run = Math.ceil(Math.max(0, buildingBase(plan,b)+floor-lowest)/(4/12))*(24/12);
      for (const stair of porch.stairs || []) {
        const frame = porchStairFrame(b,room,stair);
        if (!frame) continue;
        const corners = [frame.a, frame.a.map((v,i) => v+frame.axis[i]*frame.length)];
        corners.push(...corners.map(p => p.map((v,i) => v+frame.out[i]*run)));
        const lot = corners.map(lotPoint);
        flightBounds.push([0,1].map(i => [Math.min(...lot.map(p=>p[i])),Math.max(...lot.map(p=>p[i]))]));
      }
    }
  }
  const porchFireplacesList = [...porches.flatMap(p => p.fireplaces || []), ...(b.fireplaces || [])];
  const grade = terraces.filter(p => {
    const reach = padMaxBlend(p);
    return [bounds,...flightBounds].some(rect => [0, 1].every(i =>
      Math.max(...p.polygon.map(q => q[i])) + reach >= rect[i][0] &&
      Math.min(...p.polygon.map(q => q[i])) - reach <= rect[i][1]));
  })
    .map(p => [p.polygon, p.height, p.blend, p.edges?.map(e => e.edge),
      ...(p.rise_ft || p.blends ? [p.rise_ft, p.blends] : [])]);
  const marks = (plan.site?.grade_marks || []).filter(m => {
    const box = gradeMarkBounds(m);
    return [bounds, ...flightBounds].some(r => box.x1 >= r[0][0] && box.x0 <= r[0][1] && box.y1 >= r[1][0] && box.y0 <= r[1][1]);
  });
  if (marks.length) grade.push(['grade_marks', marks.map(m => [m.kind, m.points, m.heights, m.blends])]);
  const porchDoorsList = porches.flatMap(p => p.doors || []);
  const models = [...(b.items || []).filter(i => i.asset).map(i => i.asset.replace(/^polyhaven:/, '')),
    ...(b.openings || []).filter(o => o.model).map(o => o.model),
    ...porchDoorsList.filter(d => d.model).map(d => d.model),
    ...porchFireplacesList.filter(f => f.model).map(f => f.model),
    ...(b.runs||[]).flatMap(r=>(r.elements||[]).flatMap(e=>[e.model,e.faucet_model,e.upper?.model,...(e.fixtures||[]).map(v=>v.model)].filter(Boolean)))].map(id => [id, modelAssetKey(id, kit)]);
  const editorObjects = !!(b.items?.length || b.fixtures?.length)
    || [...(b.lights || []), ...(b.anchors || [])].some(o => !o.device)
    || (b.openings || []).some(o => o.model)
    || porchDoorsList.some(d => d.model)
    || porchFireplacesList.some(f => f.model);
  const fixedParts = [b, finishes, grade, tier, viewing, showAnchors,
    editableLevel?.startsWith(b.id + ':') ? editableLevel : null, editorObjects && !!editableLevel];
  if (bakedHouse) fixedParts.push('baked-house-openings');
  if (plan.neighbourhoodType) fixedParts.push('neighbour-roof-contact');
  if (streetHouse) fixedParts.push('street-house-roofs');
  if (plan.neighbourhoodType?.volume) fixedParts.push('neighbour-volume');
  const glowParts = [...(b.items || []).map(i => [i.id, hostedGlowParts(plan,{kind:'item',id:i.id,building:b.id},glowPartsByHost)])].filter(([,g])=>g.length);
  for (const opening of b.openings || []) {
    const glow = hostedGlowParts(plan,{kind:'opening',id:opening.id,building:b.id},glowPartsByHost);
    if (glow.length) glowParts.push(['opening',opening.id,glow]);
  }
  if (glowParts.length) fixedParts.push(glowParts);
  if (buildingHasGutters(b, b.roof?.sections || [])) {
    const slice = gutters || sliceForBuilding(resolveGutterPlacement(plan), b.id);
    fixedParts.push(gutterSliceHash(slice));
  }
  const lookSet = modelTier === 'low' ? viewerLooks(looks, kit, tier, {viewing,bakeSource,modelSource,hostFaces}) : null;
  const lookKeys = lookSet && [...lookSet.byCopy].filter(([id]) => id.startsWith(`${b.id}:`));
  const modelInputs = modelTier === tier ? models : [...models, ['modelTier', modelTier]];
  return {
    fixed: JSON.stringify(fixedParts, function(key,value) {
      return key === 'columns' && Array.isArray(value) ? value.map((c,i) => {
        if (c.id !== `post:${this.id}:${i}`) return c;
        const {id,...post} = c; return post;
      }) : value;
    }),
    finishes: JSON.stringify([finishes, tier]),
    models: JSON.stringify(lookKeys?.length ? [...modelInputs, ['looks', lookKeys]] : modelInputs),
  };
}
const keyFromParts = parts => JSON.stringify([parts.fixed, parts.models]);
export const buildingKey = (plan, building, kit, tier, opts) => keyFromParts(buildingKeyParts(plan, building, kit, tier, opts));

// A late import must publish into the currently adopted twin, even after its
// building has survived several rebuilds. The owner changes only at adoption.
class BuildingRegistry extends Map {
  revision = 0;
  touch() { ++this.revision; this.owner?.touch?.(); }
  set(key, value) { super.set(key, value); ++this.revision; this.owner?.set(key, value); return this; }
  delete(key) { this.owner?.delete(key); const removed = super.delete(key); if (removed) ++this.revision; return removed; }
}
const registries = ['pieces', 'pieceBounds', 'pickObjects', 'roofSurfaces'];

export function buildTwin(...args) {
  const steps = buildTwinSteps(...args);
  let step; do { step = steps.next(); } while (!step.done);
  return step.value;
}

export function* buildTwinSteps(plan, kit, tier, { previous = null, weatherSampleSource = null, ...opts } = {}) {
  opts.glowPartsByHost = hostedGlowPartsByHost(plan);
  const root = new THREE.Group(); root.scale.setScalar(FT);
  const groups = { site: new THREE.Group(), roof: new THREE.Group(), gableFull: new THREE.Group(), gableCut: new THREE.Group(), lights: new THREE.Group(), cleaners: new THREE.Group(), levels: {} };
  for (const [name, group] of Object.entries(groups)) if (group.isGroup) { group.name = name; root.add(group); }
  groups.gableCut.visible = false;
  const fireplaceModelFrames = new Map(), fireplaceErrors = new Map(), fireplaceShedChecks = new Map();
  let completed = false;
  try {
  yield 'twin-start';
  const effects = buildEffects(plan, {tier, editor: !opts.viewing, kit, modelFrames: fireplaceModelFrames});
  if (effects) root.add(effects.group);
  const next = { root, groups, buildings: new Map(), materials: new Map(), roomLights: [], levelElevations: {}, notes: [], effects, effectsKey: effectsKey(plan, { kit, modelFrames: fireplaceModelFrames }), fireplaceModelFrames, fireplaceErrors, fireplaceShedChecks };
  Object.defineProperty(root.userData, 'pendingOpeningModels', {get: () =>
    [...next.buildings.values()].some(e => e.model.root.userData.pendingOpeningModels)});
  const refreshEffects = (currentPlan = plan) => {
    if (root.userData.disposed) return;
    const key = effectsKey(currentPlan, { kit, modelFrames: next.fireplaceModelFrames });
    if (key === next.effectsKey) return;
    const fresh = buildEffects(currentPlan, { tier, editor: !opts.viewing, kit, modelFrames: next.fireplaceModelFrames });
    if (next.effects) {
      next.effects.group.removeFromParent();
      disposeObject(next.effects.group);
    }
    if (fresh) {
      root.add(fresh.group);
      if (next.skyCover) writeWeatherOpen(fresh.group, next.skyCover);
    }
    next.effects = fresh;
    next.effectsKey = key;
  };
  yield 'effects';
  next.refreshFireplaceEffects = refreshEffects;
  next.fixtureModels = buildFixtureModels(plan, kit, tier, {...opts, previous: previous?.fixtureModels, materials: next.materials});
  groups.site.add(next.fixtureModels.group);
  yield 'fixture-models';
  for (const name of registries) next[name] = new BuildingRegistry();
  if (!opts.bakeSource) { _gutterPlacementStats.lastPlacementMs = 0; _gutterPlacementStats.lastGeometryMs = 0; }
  const placement = opts.gutters ?? resolveGutterPlacement(plan, opts.timing);
  next.gutters = placement;
  const reused = [], rebuilt = [];
  const fitRecords = (b, modelKit = kit) => JSON.stringify((b.runs || []).flatMap(r => (r.elements || [])
    .flatMap(e => [
      ...(['rangetop', 'oven_tower', 'wine_column', 'fridge', 'dishwasher', 'beverage_fridge'].includes(e.type) && e.model ? [e.model] : []),
      ...(e.upper?.type === 'microwave' && e.upper.model ? [e.upper.model] : []),
    ]).map(id => {
      const r = cachedModelRecord(id, modelKit);
      return [id, r?.size ?? null, r?.fix ?? null, r?.anchors ?? null];
    })));
  const bakeSignature = () => JSON.stringify([plan,{...kit,manifest:{}},[...(plan.buildings || [])].map(b=>fitRecords(b,{...kit,manifest:{}}))]);
  let bakeOwned, makeBakeSource, makeCanonical, makeSteps, makeCanonicalSteps;
  const copy = (entry, source = entry.model) => {
    for (const name of registries) for (const [key, value] of source[name])
      if (name === 'roofSurfaces' ? key === entry.id : key.startsWith(entry.id + ':')) next[name].set(key, value);
    for (const [key, value] of entry.model.fireplaceModelFrames || []) next.fireplaceModelFrames.set(key, value);
    for (const [key, value] of entry.model.fireplaceErrors || []) next.fireplaceErrors.set(key, value);
    for (const [key, value] of entry.model.fireplaceShedChecks || []) next.fireplaceShedChecks.set(key, value);
    for (const [key, value] of entry.model.materials) {
      // Preserve the public single-building role cache (reuseMaterials callers
      // feed it back verbatim); namespace only genuinely different instances.
      next.materials.set(next.materials.has(key) && next.materials.get(key) !== value ? `${entry.id}:${key}` : key, value);
    }
  };
  const attach = entry => {
    const model = entry.model;
    model.root.scale.setScalar(1); root.add(model.root); // ghost batches + late import lifetime
    for (const [name, domains] of Object.entries(entry.domains)) for (const group of domains) groups[name].add(group);
    for (const [key, group] of Object.entries(model.groups.levels)) { groups.levels[key] = group; root.add(group); }
    for (const name of registries) model[name].owner = next[name];
    for (const pending of model.pendingFireplaceModels?.values() || []) {
      pending.setOnLoaded((k, v) => { next.fireplaceModelFrames.set(k, v); refreshEffects(); opts.onFireplaceModelLoaded?.(k, v); });
    }
  };
  for (const b of plan.buildings || []) {
    const bOpts = { ...opts, gutters: sliceForBuilding(placement, b.id),
      onFireplaceModelLoaded: (k, v) => { next.fireplaceModelFrames.set(k, v); refreshEffects(); opts.onFireplaceModelLoaded?.(k, v); } };
    const inputs = buildingKeyParts(plan, b, kit, tier, bOpts), key = keyFromParts(inputs), old = previous?.buildings?.get(b.id);
    const reuse = old?.key === key && !old.model.stale && !old.model.degraded;
    const reuseMaterials = old && !old.model.degraded && old.finishes === inputs.finishes ? old.model.materials : opts.reuseMaterials;
    const entry = { id: b.id, key, inputs: inputs.fixed, finishes: inputs.finishes,
      pieceHostBuilding: b,
      fitRecords: fitRecords(b),
      model: reuse ? old.model : yield* generateModelSteps({ ...plan, buildings: [b] }, kit, tier, { ...bOpts, reuseMaterials }) };
    entry.domains = reuse ? old.domains : Object.fromEntries(['roof', 'gableFull', 'gableCut', 'lights', 'cleaners'].map(name => [name, [...entry.model.groups[name].children]]));
    next.buildings.set(b.id, entry); (reuse ? reused : rebuilt).push(b.id);
    if(reuse)copyPieceHostChecks(old.pieceHostBuilding,b);
    // References are safe to copy now; scene ownership stays untouched until
    // twin_view's asynchronous work and revision check have both completed.
    copy(entry, reuse ? previous : entry.model);
    if (!reuse) attach(entry);
    else {
      for (const [key, group] of Object.entries(entry.model.groups.levels)) groups.levels[key] = group;
      if (opts.timing) {
        opts.timing.buildings.push({ id: b.id, generate: 0, levels: [] });
        ++opts.timing.counts.buildings; opts.timing.counts.levels += b.levels.length;
      }
    }
    next.roomLights.push(...entry.model.roomLights); Object.assign(next.levelElevations, entry.model.levelElevations); next.notes.push(...entry.model.notes);
  }
  let adopted = false;
  next.skyCover = createSkyCover(plan, next.roofSurfaces);
  yield 'sky-cover';
  yield* weatherOpenSteps(root, next.skyCover, 1, previous?.root, {sampleSource: weatherSampleSource});
  // Call after ready and the view's revision check, like yard.adoptParts.
  next.adoptBuildings = () => {
    if (adopted) return;
    for (const id of reused) { const entry = next.buildings.get(id); copy(entry, previous); attach(entry); }
    next.fixtureModels.adopt();
    writeWeatherOpen(root, next.skyCover);
    adopted = true;
    previous = null; // Do not retain a chain of disposed twins across edits.
  };
  next.ready = Promise.all([next.fixtureModels.ready, ...[...next.buildings.values()].map(e => e.model.ready)]).then(async () => {
    // Fitted appliance cabinets read cached model bounds synchronously. The mesh
    // load can discover those bounds later; rebuild before exposing this twin
    // rather than certifying the fallback cabinet under the resolved asset key.
    let rebuiltAfterLoad = false;
    for (const b of plan.buildings || []) {
      const entry = next.buildings.get(b.id);
      if (reused.includes(b.id) || entry.fitRecords === fitRecords(b) || root.userData.disposed) continue;
      const old = entry.model;
      const { timing, ...rebuildOpts } = opts;
      const fresh = generateTwin({...plan, buildings:[b]}, kit, tier, {...rebuildOpts,
        gutters:sliceForBuilding(placement,b.id), reuseMaterials:old.materials,
        onFireplaceModelLoaded:(k,v) => {next.fireplaceModelFrames.set(k,v);refreshEffects();opts.onFireplaceModelLoaded?.(k,v);} });
      await fresh.ready;
      if (root.userData.disposed) {
        fresh.discard?.();
        continue;
      }
      for (const pending of old.pendingFireplaceModels?.values() || []) pending.cancel?.();
      for (const name of registries) {
        old[name].owner = null;
        for (const key of [...next[name].keys()]) if (name === 'roofSurfaces' ? key === b.id : key.startsWith(b.id + ':')) next[name].delete(key);
      }
      const keepMaterials = expandKeepMaterials(fresh.materials.values());
      for (const group of new Set([old.root, ...Object.values(old.groups.levels), ...Object.values(entry.domains).flat()])) {
        group.removeFromParent(); disposeObject(group,{keepMaterials});
      }
      entry.model = fresh; entry.fitRecords = fitRecords(b);
      entry.domains = Object.fromEntries(['roof','gableFull','gableCut','lights','cleaners'].map(name => [name,[...fresh.groups[name].children]]));
      attach(entry);
      rebuiltAfterLoad = true;
    }
    if (rebuiltAfterLoad) {
      next.roomLights = [...next.buildings.values()].flatMap(e => e.model.roomLights);
      next.notes = [...next.buildings.values()].flatMap(e => e.model.notes);
    }
    if (!adopted) for (const entry of next.buildings.values()) copy(entry, reused.includes(entry.id) ? previous : entry.model);
    else for (const entry of next.buildings.values()) for (const [k, v] of entry.model.fireplaceModelFrames || []) next.fireplaceModelFrames.set(k, v);
    if (rebuiltAfterLoad) next.skyCover = createSkyCover(plan, next.roofSurfaces, next.skyCover);
    refreshEffects();
    // Import discovery may fill in model metadata during the asset wait. Never
    // certify a changed manifest/plan as the input that generated these buffers.
    for (const b of plan.buildings || []) {
      const entry = next.buildings.get(b.id), resolved = buildingKeyParts(plan, b, kit, tier, { ...opts, gutters: sliceForBuilding(placement, b.id) });
      if (resolved.fixed === entry.inputs) entry.key = keyFromParts(resolved);
    }
    if (!opts.bakeSource || rebuiltAfterLoad) writeWeatherOpen(root, next.skyCover);
    if (!opts.bakeSource) captureBakeMaterials(root);
    if (rebuiltAfterLoad && !opts.bakeSource) {
      bakeOwned.splice(0,bakeOwned.length,...root.children,...[...next.buildings.values()].map(e=>e.model.root),...Object.values(groups.levels));
      // Registration snapshots owned children; replace it after adopting fresh
      // groups so the bake does not clone those groups again as scene extras.
      registerBakeSource(root, makeBakeSource, {children:bakeOwned, makeCanonical, makeSteps, makeCanonicalSteps, signature: bakeSignature});
    }
  });
  next.updateGhosts = () => { for (const entry of next.buildings.values()) entry.model.updateGhosts(); };
  next.buildingsReused = reused; next.buildingsRebuilt = rebuilt;
  if (opts.timing) { opts.timing.buildings_reused = reused; opts.timing.buildings_rebuilt = rebuilt; }
  if (!opts.bakeSource) captureBakeMaterials(root);
  if (!opts.bakeSource) {
    const owned=bakeOwned=[...root.children,...[...next.buildings.values()].map(entry=>entry.model.root),...Object.values(groups.levels)];
    // Keep the neutral source and clone eligibility independent of display
    // detail so one atlas serves the editor, runner and every viewer.
    const generateNeutralSteps = function* () { return (yield* buildTwinSteps(withoutSurfaceMaterials(plan), {...kit,manifest:{}}, BAKE_SOURCE_TIER,
        {viewing: !!opts.viewing, bakeSource: true, sourceModels: tier === 'high' || tier === 'max', gutters: placement, weatherSampleSource: root, streetHouse: !!opts.streetHouse})).root; };
    const generateNeutral = () => { const steps=generateNeutralSteps(); let s; do { s=steps.next(); } while(!s.done); return s.value; };
    if ((tier === 'high' || tier === 'max') && !opts.editableLevel) makeCanonical = generateNeutral;
    makeBakeSource = () => makeCanonical && defaultBuildingFinishes(plan,kit) ? cloneBakeGeometry(root,owned) : generateNeutral();
    makeCanonicalSteps = makeCanonical ? generateNeutralSteps : null;
    makeSteps = function* () { return makeCanonical && defaultBuildingFinishes(plan,kit) ? withAuthoredMaterials(root,()=>cloneBakeGeometry(root,owned)) : yield* generateNeutralSteps(); };
    registerBakeSource(root, makeBakeSource, {children:owned, makeCanonical, makeSteps, makeCanonicalSteps, signature: bakeSignature});
  }
  completed = true;
  return next;
  } finally {
    if (!completed) {
      // A partial replacement borrows finishes and fixture resources from the
      // shown twin. Cancelling it must leave that twin usable.
      const keepMaterials=expandKeepMaterials([...(previous?.materials?.values() || []),...(opts.reuseMaterials?.values() || [])]);
      const keepGeometries=new Set();
      previous?.root.traverse(o=>{
        if(o.geometry)keepGeometries.add(o.geometry);
        for(const m of [].concat(o.material || []))keepMaterials.add(m);
      });
      disposeObject(root,{keepMaterials,keepGeometries});
    }
  }
}

const GUTTER_U0 = FASCIA.proudFt + 0.002;
// Lazily built so importing gutters.js before twin_generator.js never hits TDZ on GUTTER.
let _gutterProfileCache = null;
function gutterProfile() {
  if (_gutterProfileCache) return _gutterProfileCache;
  const depth = GUTTER.profileIn / 12;
  // 5 in K-style profile (7 vertices, open top, back flush against fascia face, bottom matching gutters.js gutterBottom).
  const profile = [
    [GUTTER_U0, 0],
    [GUTTER_U0, -depth],
    [GUTTER_U0 + 3.5 / 12, -depth],
    [GUTTER_U0 + 3.75 / 12, -3.4 / 12],
    [GUTTER_U0 + 4.45 / 12, -1.8 / 12],
    [GUTTER_U0 + 4.70 / 12, -0.7 / 12],
    [GUTTER_U0 + GUTTER.profileIn / 12, 0],
  ];
  const v = profile.reduce((acc, p, i) => {
    acc.push(i ? acc[i - 1] + Math.hypot(p[0] - profile[i - 1][0], p[1] - profile[i - 1][1]) : 0);
    return acc;
  }, []);
  _gutterProfileCache = { profile, v };
  return _gutterProfileCache;
}

export { _gutterPlacementStats } from './gutters.js';
function resolveGutterPlacement(plan, timing = null) { return gutterPlacement(plan, timing); }

function sliceForBuilding(placement, buildingId) {
  if (!placement || (!placement.runs?.length && !placement.spouts?.length)) return { runs: [], spouts: [] };
  const runs = (placement.runs || []).filter(r => r.building === buildingId);
  const runIds = new Set(runs.map(r => r.id));
  const spouts = (placement.spouts || []).filter(s => runIds.has(s.run));
  return { runs, spouts };
}

function gutterSliceHash(slice) {
  const h = fingerprint();
  h.add(JSON.stringify(slice));
  return h.key();
}

function buildGutterGeometry(b, base, runs, spouts, resolveFinish) {
  const { profile: GUTTER_PROFILE, v: GUTTER_PROFILE_V } = gutterProfile();
  const angle = (b.rotation || 0) * Math.PI / 180, cosA = Math.cos(angle), sinA = Math.sin(angle);
  const bx = b.position?.[0] || 0, by = b.position?.[1] || 0;
  const toLocal = ([wx, wy, wz]) => {
    const u = wx / FT - bx, v = -wz / FT - by;
    return [cosA * u + sinA * v, wy / FT - base, sinA * u - cosA * v];
  };
  const dirLocal = ([dx, dy, dz]) => {
    const u = dx, v = -dz;
    return [cosA * u + sinA * v, dy, sinA * u - cosA * v];
  };
  const unitXZ = ([x, , z]) => { const l = Math.hypot(x, z) || 1; return [x / l, 0, z / l]; };
  const touchJoint = (p, q) => Math.hypot(p[0] - q[0], p[2] - q[2]) <= GUTTER.runJoinFt + 0.02
    && Math.abs(p[1] - q[1]) <= 3 / 12 + 0.02;

  const buckets = new Map();
  let cur = null, gutterOwner = null, curClipper = null, clipperCache = null;
  const selectBucket = info => {
    let bucket = buckets.get(info.key);
    if (!bucket) {
      bucket = { mat: info.mat, ref: info.ref, seed: info.seed, positions: [], uvs: [] };
      if (info.supportedRoof) bucket.supportedRoof = info.supportedRoof;
      if (info.supportedLevel) { bucket.supportedLevel = info.supportedLevel; bucket.ranges = []; }
      buckets.set(info.key, bucket);
    }
    cur = bucket;
    gutterOwner = info.owner || info.supportedRoof || null;
    if (gutterOwner) bucket.ranges ||= [];
    curClipper = null;
    if (info.dormerParents) {
      clipperCache ||= new Map();
      if (!clipperCache.has(info.dormerParents)) clipperCache.set(info.dormerParents, createSectionClipper(info.dormerParents));
      curClipper = clipperCache.get(info.dormerParents);
    }
  };
  const emitTri = (a, bPt, c, ua, ub, uc) => {
    if (gutterOwner) {
      const start = cur.positions.length / 3, previous = cur.ranges.at(-1);
      if (previous?.pieceId === gutterOwner && previous.start + previous.count === start) previous.count += 3;
      else cur.ranges.push({ start, count: 3, pieceId: gutterOwner, kind: 'roof', buildingId: b.id,
        part: 'gutter', bakePart: 'gutter', surfaceKind: 'gutter' });
    }
    cur.positions.push(a[0], a[1], a[2], bPt[0], bPt[1], bPt[2], c[0], c[1], c[2]);
    cur.uvs.push(ua[0], ua[1], ub[0], ub[1], uc[0], uc[1]);
  };
  const pushTri = (a, bPt, c, ua, ub, uc) => {
    if (!curClipper) { emitTri(a, bPt, c, ua, ub, uc); return; }
    // Gutter positions are Three.js building-local [x, z, -y]; clip in plan [x, y, z].
    const pieces = curClipper([a[0], -a[2], a[1]], [bPt[0], -bPt[2], bPt[1]], [c[0], -c[2], c[1]]);
    if (pieces === null) { emitTri(a, bPt, c, ua, ub, uc); return; }
    const posAt = ([u, v]) => [
      a[0] + u * (bPt[0] - a[0]) + v * (c[0] - a[0]),
      a[1] + u * (bPt[1] - a[1]) + v * (c[1] - a[1]),
      a[2] + u * (bPt[2] - a[2]) + v * (c[2] - a[2]),
    ];
    const uvAt = ([u, v]) => [
      ua[0] + u * (ub[0] - ua[0]) + v * (uc[0] - ua[0]),
      ua[1] + u * (ub[1] - ua[1]) + v * (uc[1] - ua[1]),
    ];
    for (const poly of pieces) for (let j = 1; j + 1 < poly.length; j++) {
      const p0 = poly[0], p1 = poly[j], p2 = poly[j + 1];
      if (Math.abs((p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])) <= 2e-10) continue;
      emitTri(posAt(p0), posAt(p1), posAt(p2), uvAt(p0), uvAt(p1), uvAt(p2));
    }
  };
  const pushQuad = (a, bPt, c, d, ua, ub, uc, ud) => {
    pushTri(a, bPt, c, ua, ub, uc);
    pushTri(a, c, d, ua, uc, ud);
  };
  const ringPoint = (pt, mitre, p) => [pt[0] + mitre[0] * p[0], pt[1] + p[1], pt[2] + mitre[2] * p[0]];

  const runMap = new Map(), runSegs = new Map();
  for (const run of runs) {
    if (run.building !== b.id || !run.segments?.length) continue;
    runMap.set(run.id, run);
    const segs = run.segments.map(s => {
      const a = toLocal(s.a), bPt = toLocal(s.b), n = unitXZ([s.outward[0], 0, -s.outward[1]]);
      return { raw: s, a, b: bPt, n, startPt: [...a], endPt: [...bPt], startM: [...n], endM: [...n], hasStart: false, hasEnd: false };
    });
    const joinPair = (prev, next) => {
      if (!touchJoint(prev.b, next.a)) return;
      prev.hasEnd = true; next.hasStart = true;
      const sx = prev.n[0] + next.n[0], sz = prev.n[2] + next.n[2];
      const denom = prev.n[0] * sx + prev.n[2] * sz;
      if (denom > 0.25) {
        let mx = sx / denom, mz = sz / denom;
        const ml = Math.hypot(mx, mz);
        if (ml > 2.5) { mx *= 2.5 / ml; mz *= 2.5 / ml; }
        prev.endM = [mx, 0, mz]; next.startM = [mx, 0, mz];
      }
      const jx = (prev.b[0] + next.a[0]) / 2, jz = (prev.b[2] + next.a[2]) / 2;
      prev.endPt[0] = jx; prev.endPt[2] = jz;
      next.startPt[0] = jx; next.startPt[2] = jz;
      if (Math.abs(prev.b[1] - next.a[1]) <= 0.02) {
        const jy = (prev.b[1] + next.a[1]) / 2;
        prev.endPt[1] = jy; next.startPt[1] = jy;
      }
    };
    for (let i = 0; i + 1 < segs.length; i++) joinPair(segs[i], segs[i + 1]);
    if (segs.length >= 3) joinPair(segs[segs.length - 1], segs[0]);
    runSegs.set(run.id, segs);

    let runU = 0;
    for (let i = 0; i < segs.length; i++) {
      const s = segs[i];
      const dx = s.endPt[0] - s.startPt[0], dz = s.endPt[2] - s.startPt[2], len = Math.hypot(dx, dz);
      if (len < 1e-4) continue;
      selectBucket(resolveFinish(s.raw));
      const tx = dx / len, tz = dz / len;
      const flip = (tz * s.n[0] - tx * s.n[2]) > 0;
      const ringA = GUTTER_PROFILE.map(p => ringPoint(s.startPt, s.startM, p));
      const ringB = GUTTER_PROFILE.map(p => ringPoint(s.endPt, s.endM, p));
      for (let k = 0; k + 1 < GUTTER_PROFILE.length; k++) {
        const a0 = ringA[k], a1 = ringA[k + 1], b0 = ringB[k], b1 = ringB[k + 1];
        const v0 = GUTTER_PROFILE_V[k], v1 = GUTTER_PROFILE_V[k + 1];
        const u0 = runU, u1 = runU + len;
        if (!flip) {
          pushQuad(a0, b0, b1, a1, [u0, v0], [u1, v0], [u1, v1], [u0, v1]);
          pushQuad(a0, a1, b1, b0, [u0, v0], [u0, v1], [u1, v1], [u1, v0]);
        } else {
          pushQuad(a0, a1, b1, b0, [u0, v0], [u0, v1], [u1, v1], [u1, v0]);
          pushQuad(a0, b0, b1, a1, [u0, v0], [u1, v0], [u1, v1], [u0, v1]);
        }
      }
      const emitCap = (ring, outwardEnd) => {
        const outOrder = outwardEnd ? flip : !flip;
        for (let k = 1; k + 1 < GUTTER_PROFILE.length; k++) {
          const p0 = ring[0], p1 = ring[k], p2 = ring[k + 1];
          const u0 = GUTTER_PROFILE[0], u1 = GUTTER_PROFILE[k], u2 = GUTTER_PROFILE[k + 1];
          if (outOrder) {
            pushTri(p0, p1, p2, u0, u1, u2);
            pushTri(p0, p2, p1, u0, u2, u1);
          } else {
            pushTri(p0, p2, p1, u0, u2, u1);
            pushTri(p0, p1, p2, u0, u1, u2);
          }
        }
      };
      if (!s.hasStart) emitCap(ringA, false);
      if (!s.hasEnd) emitCap(ringB, true);
      // Close any small vertical step (2-3 in) at a joined pitched hip wrap.
      const next = i + 1 < segs.length ? segs[i + 1] : (segs.length >= 3 && s.hasEnd ? segs[0] : null);
      if (next && s.hasEnd && Math.abs(s.endPt[1] - next.startPt[1]) > 0.02) {
        const nextRing = GUTTER_PROFILE.map(p => ringPoint(next.startPt, next.startM, p));
        for (let k = 0; k + 1 < GUTTER_PROFILE.length; k++) {
          const v0 = GUTTER_PROFILE_V[k], v1 = GUTTER_PROFILE_V[k + 1];
          pushQuad(ringB[k], nextRing[k], nextRing[k + 1], ringB[k + 1], [0, v0], [0.2, v0], [0.2, v1], [0, v1]);
          pushQuad(ringB[k], ringB[k + 1], nextRing[k + 1], nextRing[k], [0, v0], [0, v1], [0.2, v1], [0.2, v0]);
        }
      }
      runU += len;
    }
  }

  // Downspouts: 2 x 3 in rectangular section (3 in side faces along the wall).
  const halfW = (GUTTER.spoutIn[1] / 2) / 12; // 1.5 in -> 3 in along wall
  const halfD = (GUTTER.spoutIn[0] / 2) / 12; // 1.0 in -> 2 in deep
  const CORNERS = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
  const emitBoxTube = (pTop, pBot, uVec, vVec, capTop = true) => {
    const h = pTop[1] - pBot[1];
    if (h < 1e-4) return;
    // Right-handed check with T = (0,-1,0): T x U = (u.z, 0, -u.x). Ensure V matches T x U.
    const tVec = new THREE.Vector3(0, -1, 0);
    const U = uVec.clone().normalize();
    const V = new THREE.Vector3().crossVectors(tVec, U).normalize();
    const ring = y => CORNERS.map(([cu, cv]) => [
      pTop[0] + cu * halfW * U.x + cv * halfD * V.x,
      y,
      pTop[2] + cu * halfW * U.z + cv * halfD * V.z,
    ]);
    const r0 = ring(pTop[1]), r1 = ring(pBot[1]);
    for (let k = 0; k < 4; k++) {
      const n = (k + 1) % 4, w = k % 2 === 0 ? halfW * 2 : halfD * 2;
      pushQuad(r0[k], r0[n], r1[n], r1[k], [0, 0], [w, 0], [w, h], [0, h]);
    }
    if (capTop) {
      pushQuad(r0[0], r0[3], r0[2], r0[1], [0, 0], [0, halfD * 2], [halfW * 2, halfD * 2], [halfW * 2, 0]);
    }
  };

  for (const spout of spouts) {
    const run = runMap.get(spout.run);
    if (!run) continue;
    const rawPts = (spout.path || []).map(toLocal);
    const owningSeg = run.segments.find(s => s.roof === spout.edge?.roof && s.edge === spout.edge?.edge && s.porch === spout.edge?.porch) || run.segments[0];
    selectBucket(resolveFinish(owningSeg));

    const isBlocked = (spout.flags || []).includes('outlet-blocked');
    if (isBlocked) {
      // Outlet jammed against a lower roof: emit only a flush 2 x 3 in outlet hole collar seated on the gutter floor.
      const outArr = owningSeg?.outward ? unitXZ([owningSeg.outward[0], 0, -owningSeg.outward[1]]) : unitXZ(dirLocal(spout.outlet?.dir || [0, 0, 1]));
      const V = new THREE.Vector3(outArr[0], 0, outArr[2]).normalize();
      // Match emitBoxTube handedness: T = (0, -1, 0) and T x U = V => U = (V.z, 0, -V.x).
      const U = new THREE.Vector3(V.z, 0, -V.x).normalize();
      const c = rawPts[0];
      if (c && c.every(Number.isFinite)) {
        const segA = owningSeg ? toLocal(owningSeg.a) : null;
        const segB = owningSeg ? toLocal(owningSeg.b) : null;
        const eaveY = segA && segB ? Math.min(segA[1], segB[1]) : c[1] + GUTTER.profileIn / 12;
        const gutterBotY = eaveY - GUTTER.profileIn / 12;
        const rimW = halfW + 0.03, rimD = halfD + 0.03, collarH = 0.018;
        // Keep the collar tucked cleanly inside open gutter end caps when blocked.top lies on an endpoint.
        let cx = c[0], cz = c[2];
        if (segA && segB) {
          const sdx = segB[0] - segA[0], sdz = segB[2] - segA[2], sLen = Math.hypot(sdx, sdz);
          const inset = rimW + 0.02;
          if (sLen > 2 * inset) {
            const tx = sdx / sLen, tz = sdz / sLen;
            const t = (cx - segA[0]) * tx + (cz - segA[2]) * tz;
            const tc = Math.max(inset, Math.min(sLen - inset, t));
            cx += (tc - t) * tx;
            cz += (tc - t) * tz;
          }
        }
        const pt = (u, v, y) => [cx + u * U.x + v * V.x, y, cz + u * U.z + v * V.z];
        const yBot = Math.min(c[1], gutterBotY), yTop = yBot + collarH;
        const outR = CORNERS.map(([cu, cv]) => [cu * rimW, cv * rimD]);
        const inR = CORNERS.map(([cu, cv]) => [cu * halfW, cv * halfD]);
        for (let k = 0; k < 4; k++) {
          const n = (k + 1) % 4;
          const aTop = pt(outR[k][0], outR[k][1], yTop), bTop = pt(outR[n][0], outR[n][1], yTop);
          const aBot = pt(outR[k][0], outR[k][1], yBot), bBot = pt(outR[n][0], outR[n][1], yBot);
          const aiTop = pt(inR[k][0], inR[k][1], yTop), biTop = pt(inR[n][0], inR[n][1], yTop);
          pushQuad(aTop, bTop, bBot, aBot, [0, 0], [0.2, 0], [0.2, collarH], [0, collarH]);
          pushQuad(aTop, aiTop, biTop, bTop, [0, 0], [0, 0.03], [0.2, 0.03], [0.2, 0]);
        }
      }
      continue;
    }

    const pts = [];
    for (const p of rawPts) {
      if (!p.every(Number.isFinite)) continue;
      const prev = pts.at(-1);
      if (!prev || Math.hypot(p[0] - prev[0], p[1] - prev[1], p[2] - prev[2]) > 1e-4) pts.push(p);
    }
    if (pts.length < 2) continue;

    // Keep downspout tops tucked inside open gutter end caps so nothing hangs
    // past the fascia corner (Rule 4); mitred corners stay centred on the joint.
    const segList = runSegs.get(spout.run) || [];
    const segInfo = segList.find(s => s.raw === owningSeg) || segList[0];
    if (segInfo) {
      const sdx = segInfo.endPt[0] - segInfo.startPt[0], sdz = segInfo.endPt[2] - segInfo.startPt[2];
      const sLen = Math.hypot(sdx, sdz);
      if (sLen > 1e-4) {
        const tx = sdx / sLen, tz = sdz / sLen;
        const t = (pts[0][0] - segInfo.startPt[0]) * tx + (pts[0][2] - segInfo.startPt[2]) * tz;
        const endInset = Math.hypot(halfW, halfD) + 0.005;
        const minT = segInfo.hasStart ? -Infinity : Math.min(endInset, sLen / 2);
        const maxT = segInfo.hasEnd ? Infinity : Math.max(sLen - endInset, sLen / 2);
        const tc = Math.max(minT, Math.min(maxT, t));
        if (Math.abs(tc - t) > 1e-6) {
          const shiftX = (tc - t) * tx, shiftZ = (tc - t) * tz;
          // Move the entire free pipe, or the upper approach before its first support contact.
          // Placement/corner claims and the supported wall drop keep their authored positions.
          let shiftEnd = pts.length;
          if (spout.mount === 'wall' || spout.mount === 'post') {
            for (let i = 1; i + 1 < pts.length; i++) {
              if (Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][2] - pts[i][2]) < 1e-4
                && pts[i][1] - pts[i + 1][1] > 1e-4) { shiftEnd = i; break; }
            }
          }
          for (let i = 0; i < shiftEnd; i++) pts[i] = [pts[i][0] + shiftX, pts[i][1], pts[i][2] + shiftZ];
        }
      }
    }

    // Pick wall-outward direction: prefer the kick-out start vector leaving the
    // LAST vertical segment (the wall/post drop, not the top 1 in vertical outlet drop).
    const P = pts.map(p => new THREE.Vector3(p[0], p[1], p[2]));
    const computeTangents = () => {
      const out = [];
      for (let i = 0; i + 1 < P.length; i++) out.push(P[i + 1].clone().sub(P[i]).normalize());
      return out;
    };
    let T = computeTangents();
    let anchor = -1;
    for (let i = T.length - 1; i >= 0; i--) {
      if (Math.abs(T[i].y) > 0.95) { anchor = i; break; }
    }
    let outArr = null;
    if (anchor >= 0 && anchor + 2 < P.length) {
      const kx = P[anchor + 2].x - P[anchor + 1].x, kz = P[anchor + 2].z - P[anchor + 1].z;
      if (Math.hypot(kx, kz) > 1e-4) outArr = unitXZ([kx, 0, kz]);
    }
    if (!outArr) outArr = owningSeg?.outward ? unitXZ([owningSeg.outward[0], 0, -owningSeg.outward[1]]) : unitXZ(dirLocal(spout.outlet?.dir || [0, 0, 1]));
    const wallOut = new THREE.Vector3(outArr[0], 0, outArr[2]).normalize();
    const wallAlong = new THREE.Vector3(-wallOut.z, 0, wallOut.x).normalize();

    // Freestanding exact drops use this same closed sweep and normal elbow.
    const isHang = spout.mount === 'hang' || (spout.flags || []).includes('hang') || (spout.flags || []).includes('stub');
    if (isHang) {
      // Short vertical stub only: no wall drop and no kick-out.
      emitBoxTube(pts[0], pts[1], wallAlong, wallOut, true);
      continue;
    }

    // Replace the bottom corner [wallBottom, outlet] with a smooth formed circular-arc elbow
    // (centreline radius 4 in, turning 75 deg from vertical to 15 deg below horizontal in 5 segments)
    // ending right at outlet.at (mouth centre ~4 in above surface, bottom lip ~3 in above surface).
    if (anchor >= 0 && anchor + 2 === P.length - 1) {
      const wallTopPt = P[anchor], wallBotPt = P[anchor + 1], outPt = P[anchor + 2];
      const ex = outPt.x - wallBotPt.x, ez = outPt.z - wallBotPt.z;
      const reach = Math.hypot(ex, ez);
      const availDrop = wallTopPt.y - outPt.y;
      if (reach > 0.05 && availDrop > 0.15) {
        const dirX = ex / reach, dirZ = ez / reach;
        const theta = (75 * Math.PI) / 180; // 75 deg from vertical -> outward & 15 deg below horizontal
        const sinT = Math.sin(theta), cosT = Math.cos(theta);
        const arcSegs = 5;
        let R = 4 / 12;
        const maxRReach = (reach * 0.85) / (1 - cosT);
        const maxRDrop = Math.max(0.08, (availDrop - 0.08) / (sinT + (1 - cosT) * (cosT / sinT)));
        R = Math.min(R, maxRReach, maxRDrop);
        const arcOut = R * (1 - cosT);
        const arcDrop = R * sinT;
        const cuffHoriz = Math.max(0, reach - arcOut);
        const cuffDrop = cuffHoriz * (cosT / sinT);
        let yStart = outPt.y + arcDrop + cuffDrop;
        if (yStart > wallTopPt.y - 0.04) yStart = wallTopPt.y - 0.04;
        const arcPts = [];
        for (let k = 0; k <= arcSegs; k++) {
          const a = (theta * k) / arcSegs;
          const rOut = R * (1 - Math.cos(a));
          const rDrop = R * Math.sin(a);
          arcPts.push(new THREE.Vector3(
            wallBotPt.x + dirX * rOut,
            yStart - rDrop,
            wallBotPt.z + dirZ * rOut,
          ));
        }
        if (cuffHoriz > 0.01) arcPts.push(outPt.clone());
        P.splice(anchor + 1, 2, ...arcPts);
        T = computeTangents();
      }
    }

    // Parallel-transport mitred sweep of 2 x 3 in section directly along path from path[0].
    // Anchor the frame at the vertical wall-drop segment so the 3 in face
    // always lies strictly along the wall, even when a corner overhang elbow runs diagonally.
    const U = new Array(P.length - 1), V = new Array(P.length - 1);
    if (anchor < 0) anchor = 0;
    let uAnchor = wallAlong.clone().addScaledVector(T[anchor], -wallAlong.dot(T[anchor]));
    if (uAnchor.lengthSq() < 1e-6) uAnchor = new THREE.Vector3(0, 1, 0).cross(T[anchor]);
    if (uAnchor.lengthSq() < 1e-6) uAnchor = new THREE.Vector3(1, 0, 0);
    uAnchor.normalize();
    U[anchor] = uAnchor;
    V[anchor] = new THREE.Vector3().crossVectors(T[anchor], uAnchor).normalize();
    const q = new THREE.Quaternion();
    for (let i = anchor + 1; i < T.length; i++) {
      q.setFromUnitVectors(T[i - 1], T[i]);
      U[i] = U[i - 1].clone().applyQuaternion(q).normalize();
      V[i] = new THREE.Vector3().crossVectors(T[i], U[i]).normalize();
    }
    for (let i = anchor - 1; i >= 0; i--) {
      q.setFromUnitVectors(T[i + 1], T[i]);
      U[i] = U[i + 1].clone().applyQuaternion(q).normalize();
      V[i] = new THREE.Vector3().crossVectors(T[i], U[i]).normalize();
    }
    const rings = [];
    const offsetOf = (u, v, cu, cv) => u.clone().multiplyScalar(cu * halfW).addScaledVector(v, cv * halfD);
    rings.push(CORNERS.map(([cu, cv]) => {
      const off = offsetOf(U[0], V[0], cu, cv);
      const tHit = T[0].y < -0.1 ? Math.max(-0.5, Math.min(0.5, -off.y / T[0].y)) : 0;
      return P[0].clone().add(off).addScaledVector(T[0], tHit).toArray();
    }));
    for (let i = 1; i < P.length - 1; i++) {
      const prevLen = P[i].distanceTo(P[i - 1]);
      const nextLen = P[i + 1].distanceTo(P[i]);
      const minT = -Math.min(0.5, prevLen * 0.92);
      const maxT = Math.min(0.5, nextLen * 0.92);
      const mVec = T[i - 1].clone().add(T[i]);
      const mLen = mVec.length();
      if (mLen > 1e-4) {
        mVec.divideScalar(mLen);
        const denom = T[i - 1].dot(mVec);
        if (Math.abs(denom) > 0.2) {
          rings.push(CORNERS.map(([cu, cv]) => {
            const off = offsetOf(U[i - 1], V[i - 1], cu, cv);
            const tHit = Math.max(minT, Math.min(maxT, -off.dot(mVec) / denom));
            return P[i].clone().add(off).addScaledVector(T[i - 1], tHit).toArray();
          }));
          continue;
        }
      }
      rings.push(CORNERS.map(([cu, cv]) => P[i].clone().add(offsetOf(U[i - 1], V[i - 1], cu, cv)).toArray()));
    }
    const last = T.length - 1;
    rings.push(CORNERS.map(([cu, cv]) => P[P.length - 1].clone().add(offsetOf(U[last], V[last], cu, cv)).toArray()));

    // Clean top cap at path[0] so the outlet joint closes cleanly against the gutter bottom.
    pushQuad(rings[0][0], rings[0][3], rings[0][2], rings[0][1], [0, 0], [0, halfD * 2], [halfW * 2, halfD * 2], [halfW * 2, 0]);
    let distAlong = 0;
    for (let i = 0; i < T.length; i++) {
      const segLen = P[i + 1].distanceTo(P[i]);
      const r0 = rings[i], r1 = rings[i + 1];
      for (let k = 0; k < 4; k++) {
        const n = (k + 1) % 4, w = k % 2 === 0 ? halfW * 2 : halfD * 2;
        pushQuad(r0[k], r0[n], r1[n], r1[k], [0, distAlong], [w, distAlong], [w, distAlong + segLen], [0, distAlong + segLen]);
      }
      distAlong += segLen;
    }
    if (spout.mount === 'free') {
      const mouth = rings.at(-1);
      pushQuad(mouth[0], mouth[1], mouth[2], mouth[3], [0, 0], [halfW * 2, 0], [halfW * 2, halfD * 2], [0, halfD * 2]);
    }
  }

  const parts = [];
  for (const bucket of buckets.values()) {
    if (!bucket.positions.length) continue;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(bucket.positions, 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(bucket.uvs, 2));
    geometry.computeVertexNormals();
    if (bucket.supportedRoof) geometry.userData.supportedRoof = bucket.supportedRoof;
    if (bucket.supportedLevel) {
      geometry.userData.supportedLevel = bucket.supportedLevel;
    }
    if (bucket.ranges) geometry.userData.snapRanges = bucket.ranges;
    parts.push({ geometry, mat: bucket.mat, ref: bucket.ref, seed: bucket.seed });
  }
  return parts;
}

// Use the cold wall builder and the touched levels' kitchens, including their
// imported model jobs, without generating roofs, rooms or unrelated walls.
export function buildOpeningPatch(plan, building, walls, kit, tier, options = {}) {
  return generateTwin({ ...plan, buildings: [building] }, kit, tier, { ...options, openingWalls: new Set(walls) });
}

// A structural patch uses the cold wall, floor, ceiling and scoped roof builders.
// Complete read context remains available for mitres, roof joins and supports.
export function buildStructurePatch(plan, building, patch, kit, tier, options = {}) {
  // Chimneys read wall/level heights. Stair dependencies and their ceiling
  // context are collected together by structurePatch.
  // Children-only patches must preserve these dependent structural owners.
  // Keep the caller's scope intact and return the expanded replacement owners.
  patch = {...patch, owners: new Set([...patch.owners,
    ...(patch.owners.size && !patch.childrenOnly ? (building.chimneys || []).map(chimney => chimney.id) : [])])};
  const args = [{...plan, buildings: [building]}, kit, tier,
    {...options, gutters: options.gutters ?? sliceForBuilding(resolveGutterPlacement(plan, options.timing), building.id),
      patch, openingWalls: patch.walls, openingChildren: patch.children}];
  if (!options.slices) return Object.assign(generateTwin(...args), {structureOwners: patch.owners});
  const {budget = 8, now = () => performance.now(),
    yieldFrame = () => new Promise(resolve => setTimeout(resolve, 0)),
    isCurrent = () => true, onSlice = null} = options.slices;
  const steps = generateTwinSteps(...args), model = steps.next().value;
  model.structureOwners = patch.owners;
  // All generated objects stay detached. Discard releases owned resources and
  // preserves borrowed materials on rejection or cancellation.
  model.ready = (async () => {
    try {
      await yieldFrame(); // paint the pointer preview before any cold generation
      while (isCurrent()) {
        const start = now(); let step, count = 0;
        do { step = steps.next(); ++count; }
        while (!step.done && isCurrent() && now() - start < budget);
        onSlice?.({phase: step.done ? 'complete' : step.value, ms: now() - start, steps: count});
        if (step.done) {
          // Asset-ready microtasks alone do not let input or paint run. Always
          // yield between the last generation work and the atomic installation.
          await yieldFrame();
          await step.value.ready;
          if (!isCurrent()) { model.cancelled = true; return; }
          const built = Object.getOwnPropertyDescriptors(step.value);
          delete built.ready;
          Object.defineProperties(model, built);
          return;
        }
        await yieldFrame();
      }
      model.cancelled = true;
    } catch (error) { model.discard(); throw error; }
    finally { steps.return(); if (model.cancelled) model.discard(); }
  })();
  return model;
}

// The faces lamps hang on, as a cold High build draws them: the runner bakes on that geometry, so a seat
// measured here is the same number on every tier and after any patch. Only the hosts are generated, on
// a detached root the caller discards: no models, gutters, picks or items, and only shared materials.
function* hostFaceSteps(plan, b, refs, kit, tier, options) {
  const porches = new Set(refs.map(ref => ref.kind === 'porch' ? ref.id : ref.porch).filter(Boolean));
  const patch = {owners: new Set([...refs.map(ref => ref.id), ...porches]), porches, rooms: porches,
    walls: new Set(), floors: new Set(), roofs: new Set(), children: new Set(), foundation: false};
  const steps = generateTwinSteps({...plan, buildings: [b]}, kit, tier, {...options, patch,
    openingWalls: patch.walls, openingChildren: patch.children,
    // Cabinets and indoor flights take their heights from the plan: the roof envelope is not needed.
    hostFaces: refs.every(ref => ref.kind === 'run' || ref.kind === 'stair') ? 'indoors' : 'all'});
  const model = steps.next().value; let complete = false;
  try {
    while (!steps.next().done) yield 'host-faces';
    complete = true; return model;
  } finally { if (!complete) { steps.return(); model.discard(); } }
}
// Tier changes only the shape of cabinets; every other host is drawn alike on Low and High.
const tieredHost = ref => ref.kind === 'run';

function generateTwin(...args) {
  const steps = generateModelSteps(...args);
  let step; do { step = steps.next(); } while (!step.done);
  return step.value;
}
function* generateModelSteps(...args) {
  const steps = generateTwinSteps(...args), partial = steps.next().value;
  let completed = false;
  try {
    yield 'model-start';
    let step;
    while (!(step = steps.next()).done) yield step.value;
    Object.defineProperty(step.value, 'discard', {value: partial.discard});
    completed = true;
    return step.value;
  } finally { if (!completed) { steps.return(); partial.discard(); } }
}

function* generateTwinSteps(plan, kit, tier, { showAnchors = false, editableLevel = null, viewing = false, reuseMaterials = null, timing = null, gutters = null, modelTier = tier, openingWalls = null, openingChildren = null, gableSections = null, openingRoofContext = null, patch = null, onFireplaceModelLoaded = null, glowPartsByHost = hostedGlowPartsByHost(plan), pieceHostMeshes = null, exteriorBake = false, bakeSource = false, hostFaces = null, modelSource = false, looks = null, bakedHouse = false, sourceModels = true, streetHouse = false } = {}) {
  const openingTier = bakedHouse && tier === 'low' ? 'medium' : tier;
  const lookSet = modelTier === 'low' ? viewerLooks(looks, kit, tier, {viewing,bakeSource,modelSource,hostFaces}) : null;
  const tracedStreet = exteriorBake && plan.neighbourhoodType && !plan.neighbourhoodType.volume;
  const heightAt = createRoofHeightQuery();
  let failedModel = false;
  const onAssetFailure = () => { failedModel = true; };
  const detail = timing?.detail;
  const generationStart = timing ? performance.now() : 0;
  const materialBefore = detail?.materials || 0, batchBefore = detail?.batch || 0;
  let materialDepth = 0;
  const material = fn => {
    if (materialDepth) return fn();
    const stop = editSpan(detail, 'materials');
    ++materialDepth;
    try { return fn(); } finally { --materialDepth; stop(); }
  };
  const batchSteps = function* (...args) {
    const steps=mergeStaticSteps(...args);
    try {
      while(true){
        const stop=editSpan(detail,'batch');let step;
        try {step=steps.next();} finally {stop();}
        if(step.done)return step.value;
        yield step.value;
      }
    } finally {steps.return();}
  };
  const batch = (...args) => {
    const stop = editSpan(detail, 'batch');
    try { return mergeStatic(...args); } finally { stop(); }
  };
  const root = new THREE.Group(); root.scale.setScalar(FT);
  const pieces = new BuildingRegistry(), pieceBounds = new BuildingRegistry(), pickObjects = new BuildingRegistry(), roofSurfaces = new BuildingRegistry(), mergeGroups = [], ghostBatches = [];
  // No lights are read from the bake's own copies, and releaseBakeSource disposes no groups: they keep no records.
  const lamps = bakeSource ? null : new LampRecords();
  Object.defineProperty(root.userData, 'onDispose', {value: () => {
    lamps?.dispose();
    for (const pending of pendingOpenings.values()) pending.cancel();
    pendingOpenings.clear(); pendingOpenings.changed = null;
    for(const pending of pendingFireplaceModels.values())pending.cancel?.();
  }});
  const ghostRoofCover = new Map(), postGeometry = new Map(), openingRoofContexts = new Map(), fireplaceModelFrames = new Map(), pendingFireplaceModels = new Map(), pendingItems = new Map(), fireplaceErrors = new Map(), fireplaceShedChecks = new Map(), porchesWithSides = new Set();
  const pendingOpenings = new Map();
  // Values hold no model copies: the cache supplies the ordinary rebuild.
  Object.defineProperty(root.userData, 'pendingOpeningModels', {get: () => [...pendingOpenings.values()].some(p => !p.recordWatching)});
  const groups = { site: new THREE.Group(), roof: new THREE.Group(), gableFull: new THREE.Group(), gableCut: new THREE.Group(), lights: new THREE.Group(), cleaners: new THREE.Group(), levels: {} };
  for (const [id, group] of Object.entries(groups)) if (group.isGroup) { group.name = id; root.add(group); }
  const materialKitFor = refs => materialKitWithRefs(kit, refs, manifest(kit));
  const materials = material(() => new Map([...(reuseMaterials || [])].filter(([, m]) => currentMaterial(m, manifest(kit)))));
  let parkingIcon = materials.get('parking_icon#ffffff') || null;
  const plain = (name, color, extra = {}) => material(() => {
    const key = name + color;
    if (!materials.has(key)) materials.set(key, new THREE.MeshStandardMaterial({ name, color, roughness: 0.8, ...extra }));
    return materials.get(key);
  });
  const glass = plain('glass', '#b9d7db', { transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false });
  const screen = plain('screen', '#59615d', { transparent: true, opacity: 0.3, depthWrite: false, side: THREE.DoubleSide });
  const fixture = plain('fixture', '#fff4e0', { emissive: '#ffd59a', emissiveIntensity: 0 });
  const ghost = plain('ghost', '#38bdf8', { fog: false, opacity: 0.35, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 });
  const ghostEdges = material(() => materials.get('ghostEdges') || new THREE.LineDashedMaterial({ fog: false, color: '#38bdf8', dashSize: 0.4, gapSize: 0.25, transparent: true, opacity: 0.8, depthWrite: false }));
  const pickMaterial = material(() => materials.get('pick') || new THREE.MeshBasicMaterial({ fog: false, side: THREE.DoubleSide }));
  const roomLights = [], levelElevations = {}, notes = [], pendingModels = [];
  // First checkpoint exposes the owned resources before generation can yield.
  const partial = {root, groups, pieces, pieceBounds, pickObjects, lamps, roofSurfaces, roomLights, levelElevations, materials, notes, postGeometry, openingRoofContexts, fireplaceModelFrames, pendingFireplaceModels, pendingItems, pendingOpenings, fireplaceErrors, fireplaceShedChecks};
  Object.defineProperty(partial, 'discard', {value() {
    if (root.userData.disposed) return;
    const keep = expandKeepMaterials(reuseMaterials?.values() || []), attached = new Set();
    root.traverse(o => { for (const m of [].concat(o.material || [])) attached.add(m); });
    disposeObject(root, {keepMaterials: keep});
    // Cancellation can happen before these materials acquire their first mesh.
    for (const m of new Set([...materials.values(), ghostEdges, pickMaterial]))
      if (!keep.has(m) && !attached.has(m)) m.dispose();
  }});
  yield partial;
  const directMaterialSlot = materialSlot;
  for (const b of plan.buildings || []) {
    const buildingStart = timing ? performance.now() : 0;
    const buildingMaterials = detail?.materials || 0, buildingBatch = detail?.batch || 0;
    const materialKit = material(() => materialKitFor(buildingMaterialRefs(plan,b,kit)));
    const resolveFinish = options => resolveSurfaceMaterial(plan, { building: b, kit, preserveAccent: tracedStreet, ...options });
    const surfaceRef = (role, level = null, ref = null, extra = {}) =>
      resolveFinish({ role, level, ref, ...extra }).ref;
    const materialSlot = (ref, role, ...args) => {
      const finish = directMaterialSlot(ref, role, ...args);
      // Direct feature slots share the traced street's accent path. Keep the
      // legacy receiving role (kit aliases may resolve to trim), so extraction
      // retains the same parts and slots. Household and unlisted refs stay on
      // the ordinary path, with the exact same material/cache ownership.
      return tracedStreet && (ref?.part || ref?.accent === true && typeof ref.color === 'string')
        ? mat(finish.userData.materialRole || finish.name || role, null, ref) : finish;
    };
    const mat = (role, level = null, override = null, extra = {}) => material(() => {
      const ref = surfaceRef(role, level, override, extra);
      // UVs belong to the geometry; neither the cache nor a shared material
      // records the slot that happened to request it.
      const look = { id: ref.id, ...(ref.color !== undefined ? { color: ref.color } : {}) };
      const builtin = Object.hasOwn(BUILTIN_LOOKS, look.id);
      if (builtin && !ref.accent && !(tracedStreet && ref.part))
        return materialSlot(look, role, materialKit, tier, materials, mat);
      const resolvedKit = materialKitFor({ [role]: look });
      const baseKey = materialKey(resolvedKit.materials[role] || {}, role, tier, manifest(kit));
      // A palette colour can coincide with an authored finish. Keep their
      // material metadata separate during street extraction.
      const colourKey = ref.accent ? JSON.stringify(['neighbour-accent', baseKey, look.id, look.color]) : baseKey;
      const key = tracedStreet && ref.part ? JSON.stringify(['neighbour-part', colourKey, ref.part]) : colourKey;
      // Retain the public role aliases used by view/reuseMaterials callers.
      // They point into the resolved cache; a slot's authorship is never an
      // instance key and cannot create another batch.
      const defaultRequest = !ref.accent && !(tracedStreet && ref.part) && !override && !level?.materials?.[role] && !extra.parents;
      const alias = Object.hasOwn(b.materials || {}, role) ? JSON.stringify([b.id, role]) : role;
      if (!materials.has(key) && defaultRequest && materials.has(alias)) materials.set(key, materials.get(alias));
      if (!materials.has(key)) {
        const finish = builtin ? builtinMaterial(look.id, role) : kitMaterial(role, resolvedKit, tier, undefined, bakedHouse);
        if (tracedStreet && ref.part) finish.userData.neighbourPart = ref.part;
        if (ref.accent) {
          if (builtin) finish.color.set(look.color);
          finish.userData.neighbourAccent = look.color;
        }
        materials.set(key, finish);
      }
      if (defaultRequest) materials.set(alias, materials.get(key));
      return materials.get(key);
    });
    const modelKit = modelMaterialKit(materialKit, tier, materials, mat);
    const kindResolution = (kind, item = null) => {
      const fallback = kindRow(kind).fallback;
      const level = b.levels.find(l => l.id === (item?.level || b.walls?.find(w => w.id === item?.wall)?.level));
      return resolveFinish({role:kind, level,
          ref:kind === 'ceiling' ? item?.ceiling_material : item?.materials?.[kind],
          fallback: fallback.role ? resolveFinish({role:fallback.role,
          level:kind === 'garage_door' ? level : null}) : null,
          defaultRef:{ id: fallback.builtin || fallback.look || 'ceramic' } });
    };
    const kindRef = (kind, item = null) => kindResolution(kind, item).ref;
    const resolveKindMat = (kind, item = null) => material(() => {
      const row = kindRow(kind), fallback = row.fallback;
      const levelId = item?.level || b.walls?.find(w => w.id === item?.wall)?.level;
      const level = b.levels.find(l => l.id === levelId);
      // A person's existing per-fixture colour wins over a house default.
      const own = item?.materials?.[kind];
      if (!own?.id && kind === 'cabinet' && item?.body) return plain('cabinet', own?.color || item.body);
      if (!own?.id && kind === 'counter' && item?.top) return plain('counter', own?.color || item.top);
      // Existing role defaults already resolve through mat. Keep their shared
      // instances (notably roof covering and standing seams) and legacy tint.
      if (!own && (fallback.role === kind || kind === 'counter')) return mat(kind, level);
      const chosen = (kind === 'ceiling' && item?.ceiling_material) || resolveSlot(kind, { item, building: b, level }) || plan.materials?.[kind];
      const resolution = chosen ? kindResolution(kind, item) : null, slot = resolution?.ref;
      if (slot && resolution.source.kind === 'kit' && !fallback.role && fallback.look && !kit.materials?.[slot.id] && !manifest(kit)[slot.id]
          && slot.id === fallback.look) {
        if (kind === 'counter') return mat('counter', level, slot);
        if (kind === 'ceiling') return plain('ceiling', slot.color || '#f4f4f2');
        return plain(kind === 'cabinet' ? 'cabinet' : 'ceramic', slot.color || (kind === 'cabinet' ? '#3a4a52' : '#f4f4f2'));
      }
      if (!slot) {
        if (fallback.role) return mat(fallback.role, kind === 'garage_door' ? level : null);
        if (fallback.builtin) return fallback.builtin === 'screen' ? screen
          : fallback.builtin === 'glass' ? glass
          : plain(kind, BUILTIN_LOOKS[fallback.builtin].color, BUILTIN_LOOKS[fallback.builtin]);
        if (kind === 'ceiling') return kit.materials?.ceiling ? mat('ceiling', level) : plain('ceiling', '#f4f4f2');
        if (kind === 'cabinet') return plain('cabinet', '#3a4a52');
        return plain('ceramic', '#f4f4f2');
      }
      const ref = materialKit.materials?.[slot.id], known = manifest(kit);
      const mode = Object.hasOwn(BUILTIN_LOOKS, slot.id) ? builtinAlphaMode(slot.id) : alphaModeOf(known[slot.id] || known[ref?.id || ref?.asset], ref);
      const name = kind === 'pane' || kind === 'shower_glass' ? (mode === 'opaque' ? 'pane' : 'glass')
        : fallback.role || (kind === 'shower_tile' ? 'ceramic' : kind);
      if (fallback.role || kind === 'counter') return mat(name, level, slot);
      // materialSlot's legacy alias cache keeps its original role. Namespace
      // this receiving role so a kit alias in a pane cannot rename a wall.
      const prefix = 'surface-kind:' + name + ':';
      const cache = { has: key => materials.has(prefix + key), get: key => materials.get(prefix + key),
        set: (key, value) => materials.set(prefix + key, value) };
      const result = materialSlot(slot, name, materialKit, tier, cache, role => {
        if (role === name) return mat(role);
        const result = kitMaterial(role, materialKit, tier); result.name = name; return result;
      });
      // Tinted kit aliases are built inside materialSlot instead of calling
      // roleMaterial. This isolated cache still owns their receiving name.
      result.name = name;
      return result;
    });
    const kindMat = (kind, item = null) => {
      const source = resolveKindMat(kind, item);
      const wall = b.walls?.find(w => w.id === item?.wall);
      if (tier === 'low' || kind !== 'pane' || wall?.exterior === false || !source.transparent || source.alphaTest > 0) return source;
      const key = 'reflection-pane:' + b.id + ':' + source.uuid;
      if (!materials.has(key)) {
        const target = source.clone();
        target.onBeforeCompile = source.onBeforeCompile; target.customProgramCacheKey = source.customProgramCacheKey;
        reflectionMaterial(target, 'exterior', b.id);
        // Library textures arrive after geometry is batched. Keep the original
        // slot as their owner and propagate late maps into every viewing clone.
        const sync = () => { for (const m of target.userData.reflection.materials) copyMaterialParams(source, m); };
        source.addEventListener('materialparamschange', sync);
        target.addEventListener('dispose', () => source.removeEventListener('materialparamschange', sync));
        target.userData.ready = Promise.resolve(source.userData.ready).then(sync);
        materials.set(key, target);
      }
      return materials.get(key);
    };
    // Walls/openings (including CSG) and floor slabs are attributable by level;
    // roof, foundation and shared preparation stay at building granularity.
    const levelTiming = timing ? b.levels.map(l => ({ id: l.id, walls: 0, floors: 0 })) : [];
    const levelSpan = (id, phase) => editSpan(levelTiming.find(l => l.id === id), phase);
    const levels = Object.fromEntries(b.levels.map(l => [l.id, l]));
    const ordered = [...b.levels].sort((a, c) => a.elevation - c.elevation), first = ordered[0];
    if (!first) continue;
    const local = {};
    const position = b.position || [0, 0];
    const base = buildingBase(plan, b);
    const levelKey = id => `${b.id}:${id}`;
    // Every independently switchable domain gets the same rigid placement.
    for (const id of ['roof', 'gableFull', 'gableCut', 'lights', 'cleaners', ...b.levels.map(l => l.id)]) {
      const key = levelKey(id);
      if (levels[id] && !groups.levels[key]) {
        groups.levels[key] = new THREE.Group(); groups.levels[key].name = key; root.add(groups.levels[key]);
        groups.levels[key].userData.buildingId = b.id;
        groups.levels[key].userData.levelId = id;
      }
      const g = local[id] = new THREE.Group(); g.position.set(position[0], base, -position[1]);
      g.name = key;
      g.rotation.y = (b.rotation || 0) * Math.PI / 180;
      g.userData.buildingId = b.id; g.userData.levelKey = levels[id] ? key : null;
      (groups[id] || groups.levels[key]).add(g);
      if (!['lights', 'cleaners'].includes(id)) mergeGroups.push(g);
      if (lamps) bindLampRecords(g, lamps);
    }
    const drafted = piece => {
      const id = `${b.id}:${piece.id}`;
      if (lamps && piece.object_kind === 'lamp' && !lamps.has(id)) lamps.set(id, { ...draftedLamp(piece), seatedFor: seatedFor(piece, b) });
    };
    ordered.forEach(l => { levelElevations[levelKey(l.id)] = base + l.elevation; });
    const wallFull = {}, wallCut = {};
    if (viewing) for (const l of ordered) {
      for (const [kind, collection] of [['full', wallFull], ['cut', wallCut]]) {
        const group = collection[l.id] = new THREE.Group();
        group.name = `${levelKey(l.id)}:walls:${kind}`; group.userData.viewingWalls = kind;
        local[l.id].add(group); mergeGroups.push(group);
      }
    }
    const authoredSections = b.roof?.sections || [], mitredJoined = mitredSections(joinedSections(authoredSections)),
      allSections = tuckedSections(mitredJoined, ordered, authoredSections),
      dormerParentsBySection = dormerParentsMap(allSections);
    // Supported ceilings/ends retain authored bounds and the slab's pair decisions.
    // Authored cuts are clipped to both legs' authored footprints after uphill growth.
    const supportedAuthored = mitredSections(authoredSections, { source: mitredJoined });
    const wallRoofBounds = new Map(allSections.map((s, i) => [s, {
      authored: authoredSections[i].rect, coverage: roofBounds({ ...s, roof_frame: null }),
    }]));
    const sections = [], supportedSections = [], sectionIndices = [], supportedIndices = [];
    allSections.forEach((section, index) => {
      if (isSupported(section)) { supportedSections.push(supportedAuthored[index]); supportedIndices.push(index); }
      else { sections.push(section); sectionIndices.push(index); }
    });
    const roofSidePlanes = sections.map(planes);
    const flatRoomClippers = new Map();
    // Trim the physical slab too: leaving its underside below a newly flat
    // ceiling exposes a narrow soffit sliver from inside the room. Exterior
    // eaves, knee walls and vaulted rooms retain their existing shell.
    const outsideFlatRooms = (positions, section) => {
      if (!positions.length) return positions;
      if (!flatRoomClippers.has(section)) {
        const rooms=(b.rooms||[]).filter(r=>r.kind!=='porch' && !['ghost','proposal'].includes(r.state)
          && r.polygon?.length>=3 && levels[r.level] && flatCeilingOn(r) && !roofLowersCeiling(section,r,levels[r.level]));
        const faces=rooms.flatMap(r=>THREE.ShapeUtils.triangulateShape(r.polygon.map(p=>new THREE.Vector2(...p)),[])
          .map(t=>({section:r,polygon:t.map(i=>r.polygon[i]),plane:[0,0,roomCeilingZ(r,levels[r.level])]})));
        flatRoomClippers.set(section,createSectionClipper(rooms,{faces,tuck:0}));
      }
      const clip=flatRoomClippers.get(section);
      if (!clip) return positions;
      const output=[];
      for(let i=0;i<positions.length;i+=9){
        const tri=[0,3,6].map(k=>positions.slice(i+k,i+k+3)),polys=clip(...tri);
        if(polys===null){output.push(...positions.slice(i,i+9));continue;}
        for(const poly of polys)for(let j=1;j+1<poly.length;j++)for(const [u,v] of [poly[0],poly[j],poly[j+1]])
          output.push(...tri[0].map((x,k)=>x+u*(tri[1][k]-x)+v*(tri[2][k]-x)));
      }
      return output;
    };
    const roofLevel = section => levels[section.level] || (isSupported(section) ? first
      : [...ordered].reverse().find(l => l.elevation + .5 < section.plate));
    const roofRef = (section, edge = null) => surfaceRef('roof', roofLevel(section),
      edge === null || edge < 0 ? null : section.plane_materials?.[String(edge)],
      { parents: [section.material, section.materials?.roof] });
    const roofIdentities = new Map();
    const roofIdentity = face => {
      const key = `${face.section}:${face.edge}`;
      if (roofIdentities.has(key)) return roofIdentities.get(key);
      const section = sections[face.section], ref = roofRef(section, face.edge);
      const identity = JSON.stringify([mat('roof', roofLevel(section), ref).uuid, ref.uv || null]);
      roofIdentities.set(key, identity); return identity;
    };
    const outlines = new Map(ordered.map(l => [l.id, l.outline?.length >= 3 ? [l.outline] : footprints(b.walls.filter(w => w.level === l.id))]));
    const uvParts = [];
    const childrenOnly = !!patch?.childrenOnly;
    const openingOnly = !!(openingWalls && !patch);
    // This belongs to the lowest floor domain, including its viewing fade and
    // peel. Its finish never inherits siding or room wall materials.
    const foundation = childrenOnly || openingOnly ? { polygon: [], top: 0, bottom: 0 } : foundationShape(plan, b);
    const lowered = childrenOnly || openingOnly ? [] : (b.rooms || []).filter(r => r.level === first.id && r.state !== 'ghost' && r.floor_offset_ft);
    const supportedGroups = new Map(), supportedLevels = new Map(), supportCuts = new Map();
    const storeyRoofs = new Map();
    // A half-storey gambrel starts at its floor, rather than above it. Its
    // owning walls follow that roof; a neighbouring lower gambrel does not.
    const wallRoofInStorey = (s, l) => roofInStorey(s, l)
      || (plan.neighbourhoodType?.volume && s.gambrel && s.level === l.id && Math.abs(s.plate - l.elevation) < .001);
    let floorCutters = null, interior = null, envelope = { gables: [], positions: new Float32Array(0) };
    let exclude = [], roofLayers = envelope, visibleRoof = envelope, roofGroups = [];
    let allEnvelope = envelope, allRoofLayers = envelope;
    // Wall station splits describe the bearing roof, not its new hole edges.
    // Keep those splits stable away from the dormer; the surviving slab face
    // clip below still fits walls to the actual opening at the contact.
    let wallEnvelope=null;
    const wallEnvelopePositions=()=>dormerParentsBySection
      ? (wallEnvelope ||= roofEnvelope(sections,{materialKey:roofIdentity,interior,openDormers:false}).walled).positions
      : envelope.positions;
    const roofContextKey = () => JSON.stringify([
      b.roof?.sections || [], b.roofs || [], b.materials || null,
      ordered.map(l => [l.id, l.elevation, l.ceiling, l.outline, l.materials || null]),
      (b.walls || []).map(w => [w.id, w.level, w.from, w.to]),
    ]);
    if (openingOnly) {
      const ctxKey = roofContextKey();
      const neededLevels = ordered.filter(l => (b.walls || []).some(w => openingWalls.has(w.id) && w.level === l.id)
        || (gableSections?.size && (b.walls || []).some(w => w.level === l.id && w.state !== 'ghost' && w.kind !== 'separator')
          && sections.some(s => gableSections.has(s.id) && (l.id === ordered.at(-1).id || (roofLevel(s) || first).id === l.id))));
      const storeyPositions = new Map();
      const cachedContext = openingRoofContext?.key === ctxKey ? openingRoofContext : null;
      if (cachedContext) {
        envelope = openingRoofContext.envelope;
        roofLayers = openingRoofContext.roofLayers;
        for (const [lid, pos] of openingRoofContext.storeyPositions) storeyPositions.set(lid, pos);
      } else {
        floorCutters = roofFloorCutters(b);
        interior = roofInteriors(ordered, floorCutters);
        yield 'roof-envelope';
        envelope = roofEnvelope(sections, { materialKey: roofIdentity, interior }).walled;
        roofLayers = null;
      }
      // Wall-only contexts are useful cache hits even before a gable needs layers.
      if (!roofLayers) {
        floorCutters ||= roofFloorCutters(b);
        interior ||= roofInteriors(ordered, floorCutters);
        const cuts = sections.map(s => ordered.filter(l => l.elevation >= s.plate)
          .flatMap(l => floorCutters.get(l.id)));
        yield 'roof-layers';
        roofLayers = roofEnvelope(sections, { retainLower: true, exclude: cuts, materialKey: roofIdentity, interior }).walled;
        if (cachedContext) cachedContext.roofLayers = roofLayers;
      }
      allRoofLayers = cachedContext?.allRoofLayers;
      if (!allRoofLayers) {
        const rows = [{mesh:roofLayers,indices:sectionIndices}];
        // Opening patches use exactly the surviving supported slabs of a full
        // build, including authored floor cuts and joined section indices.
        for (let i=0;i<supportedSections.length;i++) {
          const section=supportedSections[i], key=section.roof || section.id || supportedIndices[i];
          if (!supportedGroups.has(key)) supportedGroups.set(key,{sections:[],indices:[]});
          const entry=supportedGroups.get(key);entry.sections.push(section);entry.indices.push(supportedIndices[i]);
        }
        for (const entry of supportedGroups.values()) {
          const cuts=entry.sections.map(s=>supportedRoofCutters(s,ordered,floorCutters ||= roofFloorCutters(b),s.thickness_ft ?? ROOF_THICKNESS));
          interior ||= roofInteriors(ordered,floorCutters);
          const identity=face=>{
            const section=entry.sections[face.section],ref=roofRef(section,face.edge);
            return JSON.stringify([mat('roof',roofLevel(section),ref).uuid,ref.uv || null]);
          };
          rows.push({mesh:roofSolids(entry.indices.map(i=>allSections[i]),{cutters:allSections,interior,
            exclude:cuts,cutAll:true,materialKey:identity}),indices:entry.indices});
        }
        allRoofLayers = supportedSections.length ? {
          positions:new Float32Array(rows.flatMap(r=>Array.from(r.mesh.positions))),
          section:new Int32Array(rows.flatMap(r=>Array.from(r.mesh.section,i=>r.indices[i]))),
        } : roofLayers;
        if (cachedContext) cachedContext.allRoofLayers = allRoofLayers;
      }
      for (const l of neededLevels) {
        const own = sections.filter(s => wallRoofInStorey(s, l));
        let positions = storeyPositions.get(l.id);
        if (!positions) {
          yield 'storey-roof';
          interior ||= roofInteriors(ordered, floorCutters ||= roofFloorCutters(b));
          positions = new Float32Array([...roofEnvelope(own, { interior,openDormers:false }).walled.positions, ...wallEnvelopePositions()]);
          storeyPositions.set(l.id, positions);
        }
        storeyRoofs.set(l.id, { sections: own,
          ceilingSections: sections.filter(s => s.plate > l.elevation + .5),
          positions, sectionPositions: new Map() });
      }
      openingRoofContexts.set(b.id, { key: ctxKey, envelope, roofLayers, allRoofLayers, storeyPositions });
    } else if (!childrenOnly && hostFaces !== 'indoors') {
    // Triangulate concave floor outlines into convex roof cutters. A floor at
    // the roof's plate also occupies the space above that roof (e.g. L2).
    floorCutters = roofFloorCutters(b);
    interior = roofInteriors(ordered, floorCutters);
    yield 'roof-envelope';
    envelope = roofEnvelope(sections, { materialKey: roofIdentity, interior }).walled;
    exclude = sections.map(s => ordered.filter(l => l.elevation >= s.plate)
      .flatMap(l => floorCutters.get(l.id)));
    // Lower slabs survive below upper eaves outside occupied walls; all shell
    // surfaces follow these solid-clipped triangles.
    yield 'roof-layers';
    roofLayers = roofEnvelope(sections, { retainLower: true, exclude, materialKey: roofIdentity, interior }).walled;
    visibleRoof = envelope;
    // Supported groups keep their own batching and floor visibility, with
    // walled and other supported slabs supplied as cutters.
    roofGroups = [{ sections, indices: sectionIndices, roofLayers, visibleRoof, exclude,
      roofSidePlanes, roofIdentity, supported: false, group: local.roof }];
    supportedSections.forEach((section, index) => {
      const key = section.roof || section.id || supportedIndices[index];
      if (!supportedGroups.has(key)) supportedGroups.set(key, { sections: [], indices: [] });
      const entry = supportedGroups.get(key); entry.sections.push(section); entry.indices.push(supportedIndices[index]);
    });
    for (const entry of supportedGroups.values()) {
      yield 'supported-roof';
      const level = levels[entry.sections[0].level] || first;
      if (!supportedLevels.has(level.id)) {
        const group = new THREE.Group();
        group.name = `${b.id}:supported:${level.id}`;
        group.userData.supportedRoof = true;
        local[level.id].add(group); mergeGroups.push(group);
        supportedLevels.set(level.id, group);
      }
      const group = supportedLevels.get(level.id);
      const identity = face => {
        const section = entry.sections[face.section], ref = roofRef(section, face.edge);
        return JSON.stringify([mat('roof', roofLevel(section), ref).uuid, ref.uv || null]);
      };
      const cuts = entry.sections.map(section => {
        const cutters = supportedRoofCutters(section, ordered, floorCutters, section.thickness_ft ?? ROOF_THICKNESS);
        supportCuts.set(section, cutters); return cutters;
      });
      const slabSections = entry.indices.map(i => allSections[i]);
      const extended = slabSections.some((s,i) => s.rect.some((v,k) => v !== entry.sections[i].rect[k]));
      const mesh = roofSolids(slabSections, { cutters: allSections, interior,
        exclude: cuts, cutAll: true, materialKey: identity });
      // The slab and its bottom grow; the ceiling, ends and supports stay authored.
      const assemblyCutters = extended ? allSections.map((s,i) => entry.indices.includes(i) ? supportedAuthored[i] : s) : allSections;
      const assembly = extended ? roofSolids(entry.sections, { cutters: assemblyCutters, interior,
        exclude: cuts, cutAll: true, materialKey: identity }) : mesh;
      roofGroups.push({ ...entry, roofLayers: mesh, visibleRoof: mesh, exclude: cuts,
        assembly, assemblyCutters,
        roofSidePlanes: entry.sections.map(planes), roofIdentity: identity, supported: true, group });
    }
    const combinedRoof = field => {
      if (!supportedSections.length) return field === 'roofLayers' ? roofLayers : envelope;
      const rows = roofGroups.map(g => ({ mesh: g[field], indices: g.indices }));
      return { positions: new Float32Array(rows.flatMap(r => Array.from(r.mesh.positions))),
        section: new Int32Array(rows.flatMap(r => Array.from(r.mesh.section, i => r.indices[i]))),
        side: rows.flatMap(r => r.mesh.side), edge: new Int32Array(rows.flatMap(r => Array.from(r.mesh.edge))) };
    };
    yield 'combined-roof';
    allEnvelope = combinedRoof('visibleRoof'); allRoofLayers = combinedRoof('roofLayers');
    for (const l of ordered) {
      yield 'storey-roof';
      const own = sections.filter(s => wallRoofInStorey(s, l));
      storeyRoofs.set(l.id, { sections: own,
        ceilingSections: sections.filter(s => s.plate > l.elevation + .5),
        positions: new Float32Array([...roofEnvelope(own, { interior,openDormers:false }).walled.positions, ...wallEnvelopePositions()]),
        sectionPositions: new Map() });
    }
    openingRoofContexts.set(b.id, { key: roofContextKey(), envelope, roofLayers, allRoofLayers,
      storeyPositions: new Map([...storeyRoofs].map(([lid, entry]) => [lid, entry.positions])) });
    }
    let activePiece = null, activeSurface = null, wallRoofContext = null;
    // These are the surviving slab faces after joins, tucks and occupied-floor
    // cuts. A removed lower roof must never cap a wall through an upper room.
    const roofFaceCells = new Map(), roofFaceSize = 16;
    let roofFaceMinZ=Infinity;
    const roofClipFaces = new Map(allSections.map(s=>[s,[]]));
    const sectionPlanes = new Map(allSections.map(s=>[s,planes(s)]));
    for (let t=0;t<(allRoofLayers.section?.length || 0);t++) {
      const section=allSections[allRoofLayers.section[t]], ps=sectionPlanes.get(section);
      const tri=[0,3,6].map(k=>Array.from(allRoofLayers.positions.slice(t*9+k,t*9+k+3)));
      const error=p=>Math.max(...tri.map(v=>Math.abs(p[0]*v[0]+p[1]*v[1]+p[2]-v[2])));
      const plane=ps.reduce((best,p)=>error(p)<error(best)?p:best);
      const bounds=[Math.min(...tri.map(p=>p[0])),Math.min(...tri.map(p=>p[1])),
        Math.max(...tri.map(p=>p[0])),Math.max(...tri.map(p=>p[1]))];
      const face={section,polygon:tri.map(v=>v.slice(0,2)),plane,bounds,
        minZ:Math.min(...tri.map(p=>p[2])),maxZ:Math.max(...tri.map(p=>p[2]))};
      roofFaceMinZ=Math.min(roofFaceMinZ,face.minZ);
      roofClipFaces.get(section).push(face);
    }
    for(const [section,raw] of roofClipFaces) {
      const faces=mergeRoofClipFaces(raw);roofClipFaces.set(section,faces);
      const localPoints=faces.flatMap(f=>f.polygon.map(p=>roofPoint(section,p,true)));
      const spanBounds=localPoints.length ? [Math.min(...localPoints.map(p=>p[0])),Math.min(...localPoints.map(p=>p[1])),
        Math.max(...localPoints.map(p=>p[0])),Math.max(...localPoints.map(p=>p[1]))] : null;
      for(const face of faces) {
        // A generated porch ends at the outside of the house. Its eave may
        // reach across the wall thickness, and the joined rectangle can grow
        // uphill. Only the authored footprint can bear on and cap the wall.
        face.spanBounds=plan.neighbourhoodType?.volume && section.porch && isSupported(section)
          ? wallRoofBounds.get(section).authored : spanBounds;
        const p=face.polygon;
        face.bounds=[Math.min(...p.map(v=>v[0])),Math.min(...p.map(v=>v[1])),Math.max(...p.map(v=>v[0])),Math.max(...p.map(v=>v[1]))];
        const z=p.map(v=>face.plane[0]*v[0]+face.plane[1]*v[1]+face.plane[2]);
        face.minZ=Math.min(...z);face.maxZ=Math.max(...z);
        face.edges=p.map((v,i)=>{const q=p[(i+1)%p.length],line=[v[1]-q[1],q[0]-v[0],q[1]*v[0]-q[0]*v[1]];return [line,Math.hypot(line[0],line[1])];});
        const bounds=face.bounds;
        for(let x=Math.floor(bounds[0]/roofFaceSize);x<=Math.floor(bounds[2]/roofFaceSize);x++)
        for(let y=Math.floor(bounds[1]/roofFaceSize);y<=Math.floor(bounds[3]/roofFaceSize);y++) {
          const key=x+','+y;
          if(!roofFaceCells.has(key))roofFaceCells.set(key,[]);
          roofFaceCells.get(key).push(face);
        }
      }
    }
    const clipToRoofs = (geometry,covers,options={}) => {
      if (!covers.length || !geometry.attributes.position.count) return geometry;
      if(options.keep!=='below'&&options.baseZ!=null&&!options.forceSupport?.size
        && options.baseZ+.05<roofFaceMinZ)return geometry;
      if(!geometry.boundingBox)geometry.computeBoundingBox();const {min,max}=geometry.boundingBox;
      const nearby=new Set(),selected=new Set(covers), faces=[];
      for(let x=Math.floor((min.x-1e-5)/roofFaceSize);x<=Math.floor((max.x+1e-5)/roofFaceSize);x++)
      for(let y=Math.floor((-max.z-1e-5)/roofFaceSize);y<=Math.floor((-min.z+1e-5)/roofFaceSize);y++)
        for(const f of roofFaceCells.get(x+','+y)||[])nearby.add(f);
      const below=options.keep==='below', depth=(options.thickness??ROOF_THICKNESS)-(options.tuck??.05);
      const p=geometry.attributes.position;
      for(const f of nearby) {
        if(!selected.has(f.section)||f.bounds[0]>max.x+1e-6||f.bounds[2]<min.x-1e-6
          ||f.bounds[1]>-min.z+1e-6||f.bounds[3]<-max.z-1e-6)continue;
        const forced=options.forceSupport?.has(f.section);
        if(options.baseZ!=null&&!forced&&(below?f.maxZ<=options.baseZ+.05:f.minZ>options.baseZ+.05))continue;
        if(below?max.y<=f.minZ-depth+1e-6:min.y>=f.maxZ-1e-6)continue;
        if(f.edges.some(([p,n])=>p[0]*(p[0]>=0?max.x:min.x)
          +p[1]*(p[1]>=0?-min.z:-max.z)+p[2]<-1e-6*n))continue;
        const pl=f.plane;
        const low=pl[0]*(pl[0]>=0?min.x:max.x)+pl[1]*(pl[1]>=0?-max.z:-min.z)+pl[2];
        const high=pl[0]*(pl[0]>=0?max.x:min.x)+pl[1]*(pl[1]>=0?-min.z:-max.z)+pl[2];
        if(below?max.y<=low-depth+1e-6:min.y>=high-1e-6)continue;
        // Existing wall fitting is often exact on a slope. Prove it against
        // the plane before constructing a clipper or allocating output buffers.
        let crosses=false;
        for(let i=0;i<p.count;i++) {
          const z=f.plane[0]*p.getX(i)-f.plane[1]*p.getZ(i)+f.plane[2];
          if(below?p.getY(i)>z-depth+1e-6:p.getY(i)<z-1e-6){crosses=true;break;}
        }
        if(crosses)faces.push(f);
      }
      return faces.length?clipRoofGeometry(geometry,covers,{...options,faces}):geometry;
    };
    // Recess only the part of an upward wall cap that shares a surviving
    // roof plane. Keep the wall skins at their fitted heights, including the
    // uphill side of thick walls and the edges outside the roof footprint.
    const recessWallCaps = geometry => {
      const {index,attributes:{position}}=geometry;
      const count=index?.count ?? position.count, cuts=new Map();
      for(let i=0;i<count;i+=3) {
        const points=[i,i+1,i+2].map(j=>{
          const id=index ? index.getX(j) : j;
          return [position.getX(id),-position.getZ(id),position.getY(id)];
        });
        const [a,c,d]=points;
        const ux=c[0]-a[0],uy=c[1]-a[1],uz=c[2]-a[2];
        const vx=d[0]-a[0],vy=d[1]-a[1],vz=d[2]-a[2];
        const nx=uy*vz-uz*vy,ny=uz*vx-ux*vz,nz=ux*vy-uy*vx;
        if(nz<1e-8)continue;
        const size=Math.hypot(nx,ny,nz);
        const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
        const nearby=new Set();
        for(let x=Math.floor(Math.min(...xs)/roofFaceSize);x<=Math.floor(Math.max(...xs)/roofFaceSize);x++)
          for(let y=Math.floor(Math.min(...ys)/roofFaceSize);y<=Math.floor(Math.max(...ys)/roofFaceSize);y++)
            for(const face of roofFaceCells.get(x+','+y)||[])nearby.add(face);
        const contacts=[...nearby].filter(({plane:[sx,sy,h]})=>{
          const length=Math.hypot(sx,sy,1);
          return (-sx*nx-sy*ny+nz)>=size*length*(1-1e-7) &&
            points.every(([x,y,z])=>Math.abs(sx*x+sy*y+h-z)<=.006*length);
        });
        if(!contacts.length)continue;
        const tucked=[];
        const outside=roofTrianglePieces(points,contacts.map(f=>f.polygon),false,tucked);
        if(!tucked.length)continue;
        const triangles=[];
        for(const [pieces,depth] of [[outside,0],[tucked,ROOF_THICKNESS/2]]) {
          for(const poly of pieces)for(let j=1;j+1<poly.length;j++) {
            const [a,c,d]=[poly[0],poly[j],poly[j+1]];
            const fraction=(c[0]-a[0])*(d[1]-a[1])-(c[1]-a[1])*(d[0]-a[0]);
            // Ignore clipping dust that would collapse when the street
            // meshes are rounded to Float32 and welded.
            if(fraction*nz>1e-10)triangles.push({points:[a,c,d],depth});
          }
        }
        cuts.set(i,triangles);
      }
      if(!cuts.size)return;
      for(const [name,attribute] of Object.entries(geometry.attributes)) {
        const values=[];
        for(let i=0;i<count;i+=3) {
          const ids=[i,i+1,i+2].map(j=>index ? index.getX(j) : j);
          const cut=cuts.get(i);
          if(!cut) {
            for(const id of ids)for(let k=0;k<attribute.itemSize;k++)values.push(attribute.getComponent(id,k));
            continue;
          }
          for(const {points,depth} of cut) {
            for(const [u,v] of points)for(let k=0;k<attribute.itemSize;k++)
              values.push((1-u-v)*attribute.getComponent(ids[0],k)+u*attribute.getComponent(ids[1],k)
                +v*attribute.getComponent(ids[2],k)-(name==='position'&&k===1 ? depth : 0));
          }
        }
        geometry.setAttribute(name,new THREE.Float32BufferAttribute(values,attribute.itemSize));
      }
      geometry.setIndex(null);
      geometry.clearGroups();
      geometry.boundingBox=null;
      geometry.boundingSphere=null;
    };
    const supportedCoverSections = allSections.filter(isSupported);
    const records = new Map(), wallProfiles = new Map(), porchColumnBounds = new Map(), roomCoverBounds = new Map();
    const ownerKey = createPieceOwnerKey(b);

    const setProxyCover = (proxy, cover, box) => {
      if (cover.equals(box)) { delete proxy.userData.coverPositions; return; }
      const size = cover.getSize(new THREE.Vector3()), centre = cover.getCenter(new THREE.Vector3());
      const geometry = boxGeometry(Math.max(.01, size.x), Math.max(.01, size.y), Math.max(.01, size.z)).translate(...centre.toArray());
      const expanded = geometry.toNonIndexed();
      Object.defineProperty(proxy.userData, 'coverPositions', { value: expanded.attributes.position.array, writable: true, configurable: true });
      geometry.dispose(); expanded.dispose();
    };
    const use = (piece, kind, fallback) => { activeSurface = piece; activePiece = { pieceId: piece.id || fallback, kind, visibilityKind: piece.device ? 'device' : piece.object_kind === 'lamp' ? 'fixture' : undefined, buildingId: b.id, ...(piece.level && kind !== 'roof' ? {levelId:piece.level,levelKey:levelKey(piece.level)} : {}), ghost: piece.state === 'ghost' }; };
    const roomFireplaces = (b.fireplaces || []).filter(fp => !['ghost','proposal'].includes(fp.state)
      && roomFireplaceError(b, fp) === null).map(fp => ({fp, parsed:roomFireplace(fp), frame:roomFireplaceBodyFrame(b,fp)}));
    const kitchenRuns=(b.runs||[]).filter(run=>!['ghost','proposal'].includes(run.state)&&runError(b,run)===null);
    const kitchenBatches=[];
    const fireplaceOpenings = roomFireplaces.filter(({frame}) => frame.placement === 'flush').map(({fp,parsed,frame}) => {
      const sill = fireplaceOpeningBase(frame.floor, parsed) - (frame.level?.elevation || 0);
      return {wall:frame.wall.id, at:fp.at, width:frame.firebox.width_ft, sill, virtualFireplace:true,
        head:Math.min(frame.floor + parsed.surround_ft - (frame.level?.elevation || 0), sill + frame.firebox.height_ft)};
    });
    const rakeClipFaces = new Map(allSections.map(s=>[s,gableRakeClipFaces(s,allSections,
      other=>roofClipFaces.get(other)||[])]));
    const rakeInteriorClipFaces = new Map(allSections.map(s=>[s,gableRakeInteriorFaces(s,rakeClipFaces.get(s))]));
    const wallRakeContacts=new Map();
    const atRakeWall=(w,p,section=null)=>{
      if (!w.exterior) return false;
      if (!wallRakeContacts.has(w)) wallRakeContacts.set(w,[...rakeClipFaces].flatMap(([s,faces])=>{
        const a=roofPoint(s,w.from,true),c=roofPoint(s,w.to,true);
        return faces.flatMap(face=>{
          const axis=face.axis,wall=s.rect[axis+(face.sign>0?2:0)];
          if (Math.abs(a[axis]-c[axis])>1e-5 || Math.abs(a[axis]-wall)>w.thickness/2+.01) return [];
          const span=face.polygon.map(p=>roofPoint(s,p,true)[1-axis]);
          return [{s,axis,lo:Math.min(...span),hi:Math.max(...span)}];
        });
      }));
      return wallRakeContacts.get(w).some(row=>{
        if (section && section!==row.s) return false;
        const u=roofPoint(row.s,p,true)[1-row.axis];
        return u>=row.lo-1e-6&&u<=row.hi+1e-6;
      });
    };
    // seed: a random-offset origin shared by several pieces (one per level for floors).
    const mesh = (group, geometry, material, retained = null, seed = null, ref = null, part = '', rakeClipped = false) => {
      const data = activePiece || { pieceId: 'structure', kind: 'building', buildingId: b.id };
      const key = ownerKey(data);
      // Fascia and soffit inherit the shared trim/porch-ceiling material names.
      if (!retained && !rakeClipped && data.kind==='roof' && ['roof','fascia','soffit','trim','porch_ceiling'].includes(material.name)) {
        const faces=(['soffit','porch_ceiling'].includes(material.name)?rakeInteriorClipFaces:rakeClipFaces).get(activeSurface);
        if (faces?.length) clipRoofGeometry(geometry,allSections,{faces,tuck:0});
      }
      if (!retained && geometry.attributes.position?.count) {
        const wall = wallRoofContext?.surface || (data.kind === 'wall' && activeSurface);
        const parents = ['dormer-wall','dormer-underside'].includes(part) ? null
          : wallRoofContext?.parents || dormerParentsBySection?.get(activeSurface);
        const porchFrame = part === 'porch-beam' || part.startsWith('porch-sides-');
        if (wall || parents || porchFrame) {
          const baseZ = wallRoofContext ? wallRoofContext.baseZ : wall ? (levels[wall.level]?.elevation ?? first.elevation)
            : parents ? (activeSurface?.plate ?? roofLevel(activeSurface)?.elevation ?? first.elevation)
            : (activeSurface?.floor ?? levels[activeSurface?.level]?.elevation ?? first.elevation);
          const candidates = parents ? allSections.filter(s=>s!==(wallRoofContext?.surface || activeSurface) && !dormerParentsBySection?.get(s)) : allSections;
          const forceSupport=parents ? new Set(parents) : null;
          clipToRoofs(geometry,candidates,{baseZ,forceSupport});
          // Ordinary walls already use the all-section envelope in limits(),
          // including gable carry/contact ownership. Keep those fitted buffers.
          // A shared windowed rake rises over any adjoining lower roof.
          // Capping its front face with that lower roof exposes the back face
          // in the gap. Only this gable's own rake caps the extrusion.
          const unfitted=wallRoofContext?.gableRake ? [wallRoofContext.gableRake] : wallRoofContext?.fitted
            ? (parents ? candidates.filter(isSupported) : supportedCoverSections) : candidates;
          if (!parents) clipToRoofs(geometry,unfitted,{keep:'below',baseZ,
            thickness:wall?.08:ROOF_THICKNESS,tuck:wall?0:.05,
            wallSpan:wallRoofContext?.span});
        }
        if(tracedStreet && (wall || data.kind==='roof') &&
          ['siding','interior_wall','cladding'].includes(material.name)) recessWallCaps(geometry);
      }
      // Windowed gable extrusions also contain a reverse siding face. An
      // open dormer gets its inward wall from the room, never that siding.
      if(!retained && material.name==='siding' && dormerParentsBySection?.has(activeSurface)) {
        const section=activeSurface,centre=roofPoint(section,[(section.rect[0]+section.rect[2])/2,(section.rect[1]+section.rect[3])/2]);
        const p=geometry.attributes.position,indices=geometry.index?.array || Array.from({length:p.count},(_,i)=>i),kept=[];
        for(let i=0;i<indices.length;i+=3){
          const [a,c,e]=Array.from(indices.slice(i,i+3),j=>new THREE.Vector3().fromBufferAttribute(p,j));
          const normal=c.clone().sub(a).cross(e.clone().sub(a)),mid=a.clone().add(c).add(e).multiplyScalar(1/3);
          if(normal.x*(centre[0]-mid.x)+normal.z*(-centre[1]-mid.z)<=1e-6)kept.push(...indices.slice(i,i+3));
        }
        if(kept.length!==indices.length)geometry.setIndex(kept);
      }
      // A random-offset material shifts this piece's base uv by its own seed, before batching.
      if ((!retained || ref?.uv) && !data.ghost && activePiece && !geometry.userData.modelPartOverride) {
        const uv = (ref || surfaceRef(material.name, levels[activeSurface?.level])).uv;
        if (uv) uvParts.push({geometry, material, seed: seed || key, offset: uv,
          key: JSON.stringify([part.startsWith('roof-plane:') ? b.id : ['porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run'].includes(data.kind) ? seed : key, part || material.name, uv])});
        else offsetSurfaceUvs(geometry, material, seed || key);
      }
      const object = retained || addMesh(group, geometry, data.ghost ? ghost : material);
      if (data.ghost) markEditorOverlay(object);
      if (retained && data.ghost) object.material = ghost;
      Object.assign(object.userData, data);
      if ((part === 'ceiling' || data.kind === 'run') && ref) object.userData.surfaceRef = ref;
      if (geometry.userData.partKey) object.userData.partKey = geometry.userData.partKey;
      if(part && !geometry.userData.bakePlaneSurface)object.userData.bakePart=part;
      if (!pieces.has(key)) pieces.set(key, []);
      const objects = pieces.get(key); objects.push(object);
      // Non-enumerable: this back-reference is used only while merging.
      Object.defineProperty(object.userData, 'pieceObjects', { value: objects });
      if (!records.has(key)) records.set(key, { data, group, box: new THREE.Box3() });
      geometry.computeBoundingBox(); const bounds = geometry.boundingBox.clone();
      if (retained) {
        object.updateWorldMatrix(true, false); group.updateWorldMatrix(true, false);
        bounds.applyMatrix4(group.matrixWorld.clone().invert().multiply(object.matrixWorld));
      }
      records.get(key).box.union(bounds);
      if (activeSurface && isSupported(activeSurface) && part.startsWith('roof-plane:')) tagPart(object, part);
      return object;
    };
    // Keep the original geometry for precise part hits after static batching.
    // These are the meshes already made above, never extra scene meshes.
    const tagPart = (object, part) => {
      object.userData.part = part;
      if (part === 'ceiling' && activeSurface?.state === 'proposal') object.userData.proposal = true;
      const key = ownerKey(object.userData), record = records.get(key);
      (record.partObjects ||= []).push({ object, group: object.parent });
      return object;
    };
    const retainLod = (group, model, part = null) => {
      group.add(model); model.updateWorldMatrix(true, true);
      model.traverse(o => { if (o.isMesh && o.userData.partKey) o.geometry.userData.partKey = o.userData.partKey; });
      model.traverse(object => { if (object.isMesh) {
        const retained=mesh(group, object.geometry, object.material, object);
        if(part)tagPart(retained,part);
      } });
    };
    const roofHeight = (x, y) => heightAt(sections, x, y) ?? Infinity;
    // Plan-space normal (z up), clockwise eave tangent and true uphill feet.
    // Share a frame across coplanar triangles, including separate finish slots;
    // a triangulation diagonal must never restart a course at its own low point.
    const roofUvPlanes = positions => {
      const planes = [];
      for (let i = 0; i < positions.length; i += 9) {
        const a = positions.slice(i + 3, i + 6).map((v, k) => v - positions[i + k]);
        const b = positions.slice(i + 6, i + 9).map((v, k) => v - positions[i + k]);
        const raw = [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
        const len = Math.hypot(...raw);
        if (len < 2e-8) continue;
        const n = raw.map(v => v / len), h = Math.hypot(n[0], n[1]);
        if (n[2] <= .02 || h < Math.sin(2 * Math.PI / 180)) continue;
        const offset = n.reduce((sum, v, k) => sum + v * positions[i + k], 0);
        let plane = planes.find(p => Math.hypot(...p.n.map((v, k) => v - n[k])) < 1e-5 && Math.abs(p.offset - offset) < 1e-4);
        if (!plane) {
          plane = { n, offset, dx: n[0]/h, dy: n[1]/h, minV: Infinity };
          planes.push(plane);
        }
        for (let j = i; j < i + 9; j += 3)
          plane.minV = Math.min(plane.minV, -(positions[j]*plane.dx + positions[j+1]*plane.dy) / plane.n[2]);
      }
      return planes;
    };
    const roofGeometry = (positions, verticalUvs = false, planes = null) => {
      // Clipping can repeat an endpoint, or collapse a tiny sliver when stored
      // as Float32. Reject it in the same precision used by the final mesh.
      const triangles = [];
      for (let i = 0; i < positions.length; i += 9) {
        const p = Array.from(positions.slice(i, i + 9), Math.fround);
        const a = p.slice(3, 6).map((v, k) => v - p[k]);
        const b = p.slice(6, 9).map((v, k) => v - p[k]);
        const twiceArea = Math.hypot(a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]);
        if (twiceArea > 2e-8) triangles.push(...positions.slice(i, i + 9));
      }
      positions = triangles;
      const geometry = new THREE.BufferGeometry(), mapped = [], uv = [];
      geometry.userData.bakePlaneSurface=true;
      for (let i = 0; i < positions.length; i += 3) {
        // This is a rotation, with determinant +1: upward winding survives.
        mapped.push(positions[i], positions[i + 2], -positions[i + 1]);
        uv.push(positions[i], positions[i + 1]);
      }
      if (verticalUvs) for (let i = 0; i < positions.length; i += 9) {
        const dx = positions[i + 3] - positions[i], dy = positions[i + 4] - positions[i + 1];
        const ex = positions[i + 6] - positions[i], ey = positions[i + 7] - positions[i + 1];
        if (Math.abs(dx * ey - dy * ex) > 1e-8) continue;
        const run = Math.hypot(dx, dy) > 1e-8 ? [dx, dy] : [ex, ey], len = Math.hypot(...run);
        if (len < 1e-8) continue;
        if (run[0] < -1e-8 || (Math.abs(run[0]) <= 1e-8 && run[1] < 0)) { run[0] *= -1; run[1] *= -1; }
        for (let j = i; j < i + 9; j += 3) {
          uv[j / 3 * 2] = (positions[j] * run[0] + positions[j + 1] * run[1]) / len;
          uv[j / 3 * 2 + 1] = positions[j + 2];
        }
      }
      else {
        planes ||= roofUvPlanes(positions);
        for (let i = 0; i < positions.length; i += 9) {
          // All three vertices must lie on the plane. This also keeps vertical
          // fascia and downward-facing undersides on their existing UV path.
          const a = positions.slice(i+3, i+6).map((v,k) => v-positions[i+k]);
          const b = positions.slice(i+6, i+9).map((v,k) => v-positions[i+k]);
          if (a[0]*b[1]-a[1]*b[0] <= 0) continue;
          const plane = planes.find(p => [0,3,6].every(j => Math.abs(p.n.reduce((s,v,k) => s+v*positions[i+j+k],0)-p.offset) < 1e-4));
          if (!plane) continue;
          for (let j = i; j < i + 9; j += 3) {
            uv[j/3*2] = positions[j]*plane.dy - positions[j+1]*plane.dx;
            uv[j/3*2+1] = -(positions[j]*plane.dx + positions[j+1]*plane.dy)/plane.n[2] - plane.minV;
          }
        }
      }
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(mapped, 3));
      geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
      geometry.computeVertexNormals(); return geometry;
    };
    let porches = [], porchRoom = () => null, supportCap = () => Infinity;
    const pendingStitching = [], ceilingFaces = [];
    // The slab and its wall strips are prisms. Emit their outside surface:
    // cut buried faces and give coincident, outward faces to the first cell.
    // This also leaves a single face at a step or a partially shared edge.
    const streetSlabGeometry = cells => {
      const positions = [], epsilon = 2e-6;
      const rectangle = (x, y, X, Y) => [[x, y], [X, y], [X, Y], [x, Y]];
      const exposed = (face, cutters) => cutters.reduce((pieces, cutter) => {
        const edges = cutter.flatMap((a, i) => {
          const b = cutter[(i + 1) % cutter.length], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
          return length > epsilon ? [[a, a.map((v, k) => v + (b[k] - v) / length)]] : [];
        });
        if (edges.length < 3) return pieces;
        return pieces.flatMap(piece => {
          let rest = piece;
          const outside = [];
          for (const [a, b] of edges) {
            const part = clipHalf(rest, a, b, -1);
            if (part.length) outside.push(part);
            rest = clipHalf(rest, a, b);
            if (!rest.length) return [piece];
          }
          return outside;
        });
      }, [face]);
      const emit = (face, cutters, toPosition, reverse = false) => {
        for (const ring of exposed(face, cutters))
          for (const [a, b, c] of THREE.ShapeUtils.triangulateShape(ring.map(p => new THREE.Vector2(...p)), []))
            for (const i of reverse ? [a, c, b] : [a, b, c]) positions.push(...toPosition(ring[i]));
      };
      const prisms = cells.flatMap(({polygon, bottom, top}, order) => {
        const points = polygon.map(p => new THREE.Vector2(...p));
        const area = THREE.ShapeUtils.area(points);
        return Math.abs(area) > 1e-8 ? [{polygon: area < 0 ? [...polygon].reverse() : polygon,
          bottom, top, order, bounds: new THREE.Box2().setFromPoints(points).expandByScalar(epsilon)}] : [];
      });
      for (const cell of prisms) {
        const {polygon: ring, bottom, top, order, bounds} = cell;
        const neighbours = prisms.filter(other => other !== cell && bounds.intersectsBox(other.bounds) &&
          other.bottom <= top + epsilon && other.top >= bottom - epsilon);
        for (const down of [false, true]) {
          const z = down ? bottom : top;
          const cutters = neighbours.filter(other => other.bottom <= z + epsilon && other.top >= z - epsilon &&
            ((down ? other.bottom < z - epsilon : other.top > z + epsilon) ||
              (other.order < order && Math.abs(z - (down ? other.bottom : other.top)) <= epsilon)));
          emit(ring, cutters.map(other => other.polygon), ([x, y]) => [x, y, z], down);
        }
        for (let i = 0; i < ring.length; i++) {
          const a = ring[i], b = ring[(i + 1) % ring.length], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
          if (length <= epsilon) continue;
          const dx = (b[0] - a[0]) / length, dy = (b[1] - a[1]) / length;
          const station = p => (p[0] - a[0]) * dx + (p[1] - a[1]) * dy;
          const cutters = [];
          for (const other of neighbours) {
            const lo = Math.max(bottom, other.bottom), hi = Math.min(top, other.top);
            if (hi - lo <= epsilon) continue;
            for (const side of other.order < order ? [1, -1] : [1]) {
              const shift = ([x, y]) => [x + side * epsilon * dy, y - side * epsilon * dx];
              for (const [p, q] of clipBoundarySegment(shift(a), shift(b), [other.polygon]))
                cutters.push(rectangle(station(p), lo, station(q), hi));
            }
          }
          emit(rectangle(0, bottom, length, top), cutters, ([u, z]) => [a[0] + u * dx, a[1] + u * dy, z]);
        }
      }
      const geometry = roofGeometry(positions, true);
      delete geometry.userData.bakePlaneSurface;
      return geometry;
    };
    if (!childrenOnly) {
    if ((!openingWalls || patch?.foundation) && foundation.polygon.length >= 3 && foundation.top > foundation.bottom) {
      use({id: 'foundation'}, 'foundation', 'foundation');
      const triangles = THREE.ShapeUtils.triangulateShape(foundation.polygon.map(p => new THREE.Vector2(...p)), [])
        .map(indices => indices.map(i => foundation.polygon[i]));
      const streetFloor = tracedStreet && lowered.length;
      const parts = lowered.length ? foundationPieces(b, first, triangles, streetFloor ? {} : null)
        : [{polygon: foundation.polygon, top: 0}];
      const slab = b.foundation?.materials?.slab;
      const paintedStreetSlab = tracedStreet && slab?.accent && slab.id === 'painted_trim';
      const finish = paintedStreetSlab
        ? mat('trim', null, slab)
        : material(() => materialSlot(slab, 'patio_concrete', materialKit, tier, materials, mat));
      const add = geometry => {
        const uv = surfaceRef('patio_concrete', null, slab).uv;
        if (slab || uv) {
          const seed = `${b.id}:foundation`;
          if (uv) uvParts.push({geometry,material:finish,seed,offset:uv,key:seed});
          else offsetSurfaceUvs(geometry, finish, seed);
        }
        mesh(local[first.id], geometry, finish, addMesh(local[first.id], geometry, finish),
          null, null, paintedStreetSlab || streetFloor ? 'foundation' : '');
      };
      // The slab stops just under the floor finish, like every upper slab.
      const slabCells = parts.map(({polygon, top}) => ({polygon,
        bottom: Math.min(foundation.bottom - base, top - (b.foundation?.thickness_ft ?? 1)), top: top - FLOOR_GAP_FT}));
      if (!streetFloor) for (const cell of slabCells) add(polygon(cell.polygon, cell.bottom, cell.top));
      // Exterior walls stand on the slab itself: their mitred footprints carry it up to the floor line.
      const rimCells = [];
      for (const wall of b.walls.filter(w => w.level === first.id && w.exterior
        && w.kind !== 'separator' && w.state !== 'ghost' && w.footprint?.length === 4)) {
        const strip = THREE.ShapeUtils.triangulateShape(wall.footprint.map(p => new THREE.Vector2(...p)), [])
          .map(indices => indices.map(i => wall.footprint[i]));
        const rim = lowered.length ? foundationPieces(b, first, strip, streetFloor ? {wall} : null)
          : [{polygon: wall.footprint, top: 0}];
        for (const {polygon: area, top} of rim) {
          if (streetFloor) rimCells.push({polygon: area, bottom: top - FLOOR_GAP_FT, top});
          else add(polygon(area, top - FLOOR_GAP_FT, top));
        }
      }
      if (streetFloor) add(streetSlabGeometry([...slabCells, ...rimCells]));
    }
    const center = b.walls.length ? b.walls.reduce((a, w) => [a[0] + w.from[0] / b.walls.length, a[1] + w.from[1] / b.walls.length], [0, 0]) : [0, 0];
    const wallNormal = w => {
      const length = Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1]);
      const dx = (w.to[0] - w.from[0]) / length, dy = (w.to[1] - w.from[1]) / length;
      const polys = outlines.get(w.level) || [], mid = [(w.from[0] + w.to[0]) / 2, (w.from[1] + w.to[1]) / 2];
      // Only a saved street house names its outside faces: a wall between two
      // rooms can still show one, or both, and the outline cannot tell.
      const shown = w.outside_faces?.[0];
      const sign = shown ? (shown === 'right' ? 1 : -1) : polys.length ? (polys.some(poly => contains(poly, [mid[0] + dy * 0.1, mid[1] - dx * 0.1])) ? -1 : 1)
        : Math.sign(dy * (mid[0] - center[0]) - dx * (mid[1] - center[1])) || 1;
      return { sign, outward: [sign * dy, -sign * dx] };
    };
    // roofHeight hoisted above childrenOnly guard.
    // Row 5: preserve the walled query exactly; only a lower covering
    // supported roof above this floor may replace it with its underside.
    const supportedCeilings = new Map(), supportedFlatCovers = [], supportedRoofUndersides = [];
    supportCap = (x, y, floor, currentHeight) => {
      if (!supportedSections.length) return currentHeight;
      const height = supportedRoofAbove(supportedSections, x, y, floor, currentHeight,
        { cuts: section => supportCuts.get(section), thickness: ROOF_THICKNESS, underside: true,
          ceilingAt: section => supportedCeilings.get(section.roof || section.id) ?? null });
      return height === null ? currentHeight : height;
    };
    const supportingWalls = [];
    function wall(group, from, to, elevation, thickness, top, holes, exterior, role = null, clipRoof = true, profile = {}) {
      const { matrix, length, z } = wallBasis(from, to, elevation);
      if (!length) return;
      const previousRoofContext=wallRoofContext;
      wallRoofContext={surface:activeSurface,baseZ:elevation,fitted:clipRoof&&!!profile.limits,
        gableRake:profile.gableRake,
        span:{from:[from[0]+(profile.offset||0)*(to[1]-from[1])/length,
          from[1]-(profile.offset||0)*(to[0]-from[0])/length],
          normal:[-(to[1]-from[1])/length,(to[0]-from[0])/length],half:thickness/2},
        parents:dormerParentsBySection?.get(activeSurface)};
      const ghostOpenings = holes.filter(h => h.state === 'ghost');
      holes = holes.filter(h => h.state !== 'ghost');
      const start = profile.footprint ? Math.min(...profile.footprint.map(p => p[0])) : -(profile.extendStart || 0);
      const end = profile.footprint ? Math.max(...profile.footprint.map(p => p[0])) : length + (profile.extendEnd || 0), offset = profile.offset || 0;
      // Keep the generated wall volume for testing whether chart edges
      // are exposed, including the height limits and holes cut below.
      const solid = profile.partition && !profile.cutaway ? {matrix: matrix.toArray(), footprint: profile.footprint ||
        [[start, offset - thickness / 2], [end, offset - thickness / 2],
          [end, offset + thickness / 2], [start, offset + thickness / 2]], spans: []} : null;
      if (solid) (group.userData.bakePartitions ||= []).push(solid);
      const samples = Array.from({ length: 17 }, (_, i) => start + (end - start) * i / 16);
      // Include every envelope face boundary crossed by this wall. Uniform
      // samples alone can bridge a narrow valley and put siding above it.
      const dx = to[0] - from[0], dy = to[1] - from[1], positions = profile.positions || envelope.positions;
      const edges = [];
      for (let i = 0; clipRoof && i < positions.length; i += 9) for (let j = 0; j < 3; j++) {
        const a = i + j * 3, c = i + ((j + 1) % 3) * 3;
        edges.push([[positions[a], positions[a + 1]], [positions[c], positions[c + 1]]]);
      }
      edges.push(...(profile.edges || []));
      for (const face of profile.faces || [[0, 0]]) for (const [a, c] of edges) {
        const ex = c[0] - a[0], ey = c[1] - a[1], denominator = dx * ey - dy * ex;
        if (Math.abs(denominator) < 1e-8) continue;
        const ax = a[0] - from[0] - face[0], ay = a[1] - from[1] - face[1];
        const u = (ax * ey - ay * ex) / denominator, v = (ax * dy - ay * dx) / denominator;
        if (u * length > start && u * length < end && v >= -1e-8 && v <= 1 + 1e-8) samples.push(u * length);
      }
      // Partition the surface at opening edges. This treats doors touching the
      // floor as notches (not invalid polygon holes), and clips all upper pieces
      // under the sampled roof, including gable windows near a slope.
      const cuts = [...new Set([start, end, ...samples, ...(profile.roofBoundaries || []), ...(profile.floorCuts || []), ...holes.flatMap(h => [h.u0, h.u1])].filter(u => u >= start && u <= end))].sort((a, c) => a - c);
      if (profile.roofSplits) {
        const crossings = cuts.slice(1).flatMap((c, i) => profile.roofSplits(cuts[i], c));
        cuts.push(...crossings); cuts.sort((a, c) => a - c);
      }
      // Between face boundaries each height limit is linear. Split where
      // the two faces (or a slab cap) exchange which one is lower.
      if (profile.limits) {
        const crossings = [];
        for (let i = 0; i + 1 < cuts.length; i++) {
          const a = cuts[i], c = cuts[i + 1], mid = (a + c) / 2;
          const left = profile.limits(a, mid), right = profile.limits(c, mid);
          for (let j = 0; j < left.length; j++) for (let k = j + 1; k < left.length; k++) {
            const da = left[j] - left[k], dc = right[j] - right[k];
            if (Number.isFinite(da) && Number.isFinite(dc) && da * dc < 0) crossings.push(a + (c - a) * da / (da - dc));
          }
        }
        cuts.push(...crossings); cuts.sort((a, c) => a - c);
      }
      const wallMat = profile.wallMaterial || (role ? mat(role) : mat(exterior ? 'siding' : 'interior_wall'));
      // A roof bearing on this wall's plate can cover just one side of its
      // footprint. The station fit gives both sides the same height, which
      // can leave a flat strip above the low end of the shingle plane.
      const topStorey = tracedStreet && !ordered.some(l => l.elevation > elevation);
      const bearingFaces = tracedStreet && (exterior || topStorey) && clipRoof && !role && profile.footprint
        ? allSections.filter(s => s.level === activeSurface.level &&
          Math.abs(s.plate - elevation - (activeSurface.height ?? levels[s.level]?.ceiling ?? 9)) < .01)
          .flatMap(s => roofClipFaces.get(s)) : [];
      const roofCaps = bearingFaces.length ? (ring, ceiling, relief = 0) => {
        const planAt = ([x, depth]) => [matrix.elements[12] + matrix.elements[0] * x + matrix.elements[8] * depth,
          -matrix.elements[14] - matrix.elements[2] * x - matrix.elements[10] * depth];
        // Clip in the wall's footprint plane. Plane distances are affine,
        // so the boundary through the panel is a straight line.
        const half = (poly, distance, sign = 1) => {
          const d = distance([0, 0]), x = distance([1, 0]) - d, y = distance([0, 1]) - d;
          if (Math.abs(x) + Math.abs(y) < 1e-9) return (d >= 0) === (sign > 0) ? poly : [];
          const foot = [-d * x / (x * x + y * y), -d * y / (x * x + y * y)];
          return clipHalf(poly, foot, [foot[0] + y, foot[1] - x], sign);
        };
        let parts = [{ring, ceiling}];
        for (const face of bearingFaces) {
          const [sx, sy, z] = face.plane;
          const surface = p => {
            const [x, y] = planAt(p);
            return sx * x + sy * y + z - elevation;
          };
          if (!ring.some(p => ceiling(p) > surface(p) + .008)) continue;
          const distances = face.edges.map(([line, length]) => p => {
            const [x, y] = planAt(p);
            return (line[0] * x + line[1] * y + line[2]) / length;
          });
          const inside = distances.reduce((poly, distance) => half(poly, distance), ring);
          const proud = Math.max(...inside.map(p => ceiling(p) - surface(p)));
          // Allow the rise across the thickness of this wall. A cap higher
          // than that belongs to a wall that continues above the roof.
          const crossfall = Math.abs(sx * matrix.elements[8] - sy * matrix.elements[10]) * thickness;
          // At an upper roof junction the station fit can also inherit the
          // other roof's plane for a small part of the meeting edge.
          // Battens project past the wall's sampling plane. At a junction
          // their caps can also pick up the adjacent roof's slope.
          if (proud <= .008 || proud > Math.max(relief, crossfall + (topStorey ? .025 : .008))) continue;
          parts = parts.flatMap(part => {
            const tucked = p => surface(p) - ROOF_THICKNESS / 2;
            const planes = [...distances, p => part.ceiling(p) - tucked(p)];
            let rest = part.ring;
            const outside = [];
            for (const distance of planes) {
              const piece = half(rest, distance, -1);
              if (piece.length) outside.push({ring:piece, ceiling:part.ceiling});
              rest = half(rest, distance);
              if (!rest.length) return [part];
            }
            return [...outside, {ring:rest, ceiling:tucked}];
          });
        }
        return parts;
      } : null;
      // A wall crossing a gable can step up at its end plane. Keep the
      // gable's carry there and subtract only its covered area from the
      // coplanar wall cap, retaining the strip below the roof contact.
      const separateGableContact = geo => {
        if (!profile.gableContacts?.length || profile.cutaway || role) return geo;
        const attrs = Object.entries(geo.attributes), p = geo.attributes.position;
        const values = Object.fromEntries(attrs.map(([name]) => [name, []]));
        const point = new THREE.Vector3(); let changed = false;
        for (let i = 0; i < p.count; i += 3) {
          const triangle = [i, i + 1, i + 2].map(j => {
            point.fromBufferAttribute(p, j).applyMatrix4(matrix);
            return [point.x, -point.z, point.y];
          });
          const contacts = profile.gableContacts.filter(({ axis, end }) =>
            triangle.every(v => Math.abs(v[axis] - end) < 1e-5));
          const pieces = contacts.length ? roofTrianglePieces(triangle.map(v => [v[1 - contacts[0].axis], v[2]]), contacts.flatMap(c => c.polygons))
            : [[[0, 0], [1, 0], [0, 1]]];
          if (pieces.length !== 1 || pieces[0].length !== 3 || pieces[0].some(([u, v], j) => u !== (j === 1 ? 1 : 0) || v !== (j === 2 ? 1 : 0))) changed = true;
          for (const poly of pieces) for (let j = 1; j + 1 < poly.length; j++) for (const [u, v] of [poly[0], poly[j], poly[j + 1]])
            for (const [name, attr] of attrs) for (let k = 0; k < attr.itemSize; k++)
              values[name].push((1 - u - v) * attr.getComponent(i, k) + u * attr.getComponent(i + 1, k) + v * attr.getComponent(i + 2, k));
        }
        if (changed) for (const [name, attr] of attrs)
          geo.setAttribute(name, new THREE.Float32BufferAttribute(values[name], attr.itemSize));
        return geo;
      };
      const panel = (geo, material, ref = null, side = '', bakePart = '', split = true) => {
        if (split && !role && !profile.cutaway && profile.cladding && side === profile.cladding.side) {
          const p = geo.attributes.position;
          const mid = Array.from({length:p.count}, (_,i)=>p.getX(i)).reduce((a,b)=>a+b,0) / p.count;
          const bands = splitCladdingFace(geo, profile.cladding.height_ft + (profile.bottom?.(mid) ?? 0));
          geo.dispose();
          bands.forEach((band, index) => { if (band) panel(band, index ? material : profile.cladding.material,
            index ? ref : profile.cladding.ref, side, bakePart, false); });
          return;
        }
        separateGableContact(geo);
        if (!profile.cutaway) {
          const object = mesh(group, geo.applyMatrix4(matrix), material, null, null, ref, side);
          if (bakePart && plan.neighbourhoodType) object.userData.bakePart = bakePart;
          else if (profile.bakePart) object.userData.bakePart = profile.bakePart;
          return object;
        }
        // Cut variants have plain solid tops, without cladding relief. Batch
        // these triangles into one plan-tone draw per floor at construction.
        const parts = { side: [], top: [] }, normal = geo.attributes.normal;
        for (let i = 0; i < normal.count; i += 3)
          parts[normal.getY(i) > .9 ? 'top' : 'side'].push(i, i + 1, i + 2);
        for (const [face, indices] of Object.entries(parts)) if (indices.length) {
          const part = new THREE.BufferGeometry();
          for (const [name, attr] of Object.entries(geo.attributes)) {
            const size = attr.itemSize, values = new Float32Array(indices.length * size);
            let cursor = 0;
            for (const i of indices) for (let k = 0; k < size; k++)
              values[cursor++] = attr.normalized ? attr.getComponent(i,k) : attr.array[i*size+k];
            part.setAttribute(name, new THREE.Float32BufferAttribute(values, size));
          }
          mesh(group, part.applyMatrix4(matrix), face === 'top'
            ? plain('viewing_wall_top', '#a6a59b') : material, null, null, face === 'top' ? {} : ref, side || face);
        }
        geo.dispose();
      };
      // Keep closed wall/batten tops in floor views. Only nudge an extrusion
      // whose top actually coincides with a roof face, rather than removing
      // every cap with a roof somewhere overhead. A slab-limited top embeds
      // into that slab only for a wall body beneath its footprint; battens
      // and other contacts move down inside the roof shell.
      const separateRoofContact = (geo, a, c, ta, tc, faceOffset, wallBody = false) => {
        if (!exterior || !clipRoof || group === local.gableCut) return;
        const p = geo.attributes.position, n = geo.attributes.normal;
        const expected = j => ta + (tc - ta) * (p.getX(j) - a) / (c - a);
        const points = [], point = new THREE.Vector3();
        for (let i = 0; i < p.count; i += 3) {
          if (n.getY(i) <= 0.3 || ![i, i + 1, i + 2].every(j => Math.abs(p.getY(j) - expected(j)) < 1e-5)) continue;
          const tri = [i, i + 1, i + 2].map(j => {
            point.set(p.getX(j), p.getY(j), p.getZ(j) + faceOffset).applyMatrix4(matrix);
            return [point.x, -point.z, point.y];
          });
          tri.push([0, 1, 2].map(axis => (tri[0][axis] + tri[1][axis] + tri[2][axis]) / 3));
          if (sections.some((s, index) => tri.every(([x, y, z]) => {
            const h = heightAt([s], x, y);
            return h !== null && Math.abs(z - h) <= 0.05 && visibleRoofAt(roofLayers, index, [x, y]);
          }))) points.push(i);
        }
        if (!points.length) return;
        const atSlab = wallBody && Math.abs(elevation + ta - profile.slabCap) < 1e-5 && Math.abs(elevation + tc - profile.slabCap) < 1e-5 &&
          [a, c].every(u => [0, thickness].every(depth => {
            point.set(u, 0, depth + faceOffset).applyMatrix4(matrix);
            return profile.slabOutlines.some(poly => contains(poly, [point.x, -point.z]));
          }));
        // Separate the horizontal contact cap, not the exterior skin that
        // closes the wall through a parent-roof/dormer junction.
        const vertices = wallBody ? points.flatMap(i => [i, i + 1, i + 2]) : Array.from({length:p.count}, (_, i) => i);
        for (const j of vertices) if (Math.abs(p.getY(j) - expected(j)) < 1e-5) p.setY(j, p.getY(j) + (atSlab ? 0.11 : -0.11));
        geo.computeVertexNormals();
      };
      const omitPanelEnds = tracedStreet && !role && !profile.cutaway;
      const panels = [];
      for (let i = 0; i < cuts.length - 1; i++) {
        const a = cuts[i], c = cuts[i + 1], mid = (a + c) / 2;
        if (c - a < 0.0001) continue;
        if (!role) profile.panels?.push([a, c, top(a, mid), top(c, mid)]);
        let intervals = [[profile.bottom?.(mid) ?? 0, Infinity]];
        holes.filter(h => mid > h.u0 && mid < h.u1).forEach(h => {
          intervals = intervals.flatMap(([lo, hi]) => [[lo, Math.min(hi, h.v0)], [Math.max(lo, h.v1), hi]].filter(([p, q]) => q > p));
        });
        const collected = [];
        for (const [lo, hi] of intervals) {
          // Evaluate from this interval's side of a roof/floor boundary. A
          // single shared height at a step would interpolate siding across it.
          const ta = Math.min(hi, top(a, mid)), tc = Math.min(hi, top(c, mid));
          if (ta <= lo && tc <= lo) continue;
          if (solid) solid.spans.push([a, c, lo, ta, tc]);
          collected.push({lo, hi, ta, tc});
        }
        panels.push({a, c, mid, intervals:collected});
      }
      // Neighbours are the emitted panels, including across skipped <.0001 ft
      // slivers. Cache their roof-fitted rings once for both construction and
      // cross-section coverage; no searching generated meshes is necessary.
      if (omitPanelEnds) for (const p of panels) for (const v of p.intervals) {
        const footprint = profile.footprint || [[start,0],[end,0],[end,thickness],[start,thickness]];
        v.rings = footprintPanelRings(footprint, p.a, p.c, v.lo, v.ta, v.tc,
          profile.footprint && !Number.isFinite(v.hi) ? roofCaps : null);
      }
      for (let i = 0; i < panels.length; i++) {
        const {a,c,mid,intervals} = panels[i];
        const ends = omitPanelEnds ? [i ? panelEndBands(panels[i-1], panels[i-1].c) : [],
          i+1 < panels.length ? panelEndBands(panels[i+1], panels[i+1].a) : []] : null;
        for (const {lo,hi,ta,tc,rings} of intervals) {
          if (profile.footprint && !role) {
            for (const [side, geo] of footprintPanel(profile.footprint, a, c, lo, ta, tc, Number.isFinite(hi) ? null : roofCaps, ends, rings)) {
              separateRoofContact(geo, a, c, top(a, mid), top(c, mid), 0, true);
              panel(geo, profile.materials[side] || wallMat, profile.refs?.[side], side);
            }
            continue;
          }
          const shape = new THREE.Shape([[a, lo], [c, lo], [c, Math.max(lo, tc)], [a, Math.max(lo, ta)]].map(p => new THREE.Vector2(...p)));
          const geo = omitPanelEnds ? streetPanelExtrusion(a, c, lo, ta, tc, thickness, ends)
            : new THREE.ExtrudeGeometry(shape, { depth: thickness, bevelEnabled: false, steps: 1 });
          separateRoofContact(geo, a, c, top(a, mid), top(c, mid), offset - thickness / 2, true);
          geo.translate(0, 0, offset - thickness / 2);
          if (profile.materials && !role) {
            const parts = { body: [], left: [], right: [] }, normal = geo.attributes.normal;
            for (let j = 0; j < normal.count; j += 3) {
              const side = normal.getZ(j) < -0.5 ? 'left' : normal.getZ(j) > 0.5 ? 'right' : 'body';
              parts[side].push(j, j + 1, j + 2);
            }
            for (const [side, indices] of Object.entries(parts)) if (indices.length) {
              const part = new THREE.BufferGeometry();
              for (const [name, attr] of Object.entries(geo.attributes)) {
                const values = indices.flatMap(i => Array.from({ length: attr.itemSize }, (_, c) => attr.getComponent(i, c)));
                part.setAttribute(name, new THREE.Float32BufferAttribute(values, attr.itemSize));
              }
              panel(part, profile.materials[side] || wallMat, profile.refs?.[side], side);
            }
            geo.dispose();
          } else panel(geo, wallMat);
        }
      }
      const sign = profile.sign || Math.sign(z.dot(new THREE.Vector3((from[0] + to[0]) / 2 - center[0], 0, -(from[1] + to[1]) / 2 + center[1]))) || 1;
      const localBox = (u, v, w, h, d, material, faceOffset = 0, ref = null, part = '') => {
        const geometry = boxGeometry(w, h, d).translate(u, v, offset + faceOffset).applyMatrix4(matrix);
        // All opening frames share the sashes' grid lighting and static batch.
        if (part === 'window_frame') geometry.userData.bakeExcluded = true;
        return mesh(group, geometry, material, null, null, ref, part);
      };
      const upperBatten = (profile.sidingAsset || materialKit.materials.siding?.asset) === 'board_and_batten';
      const lowerBatten = profile.cladding?.asset === 'board_and_batten';
      if (!profile.cutaway && exterior && (upperBatten || lowerBatten) && !role) {
        for (let u = 0.5; u < length; u += 1) {
          let intervals = [[profile.bottom?.(u) ?? 0, Infinity]];
          holes.filter(h => u > h.u0 - 0.4 && u < h.u1 + 0.4).forEach(h => {
            intervals = intervals.flatMap(([a, c]) => [[a, Math.min(c, h.v0 - 0.35)], [Math.max(a, h.v1 + 0.35), c]].filter(([a, c]) => c - a > 0.1));
          });
          const claddingTop = (profile.cladding?.height_ft ?? 0) + (profile.bottom?.(u) ?? 0);
          if (profile.cladding) intervals = intervals.flatMap(([lo, hi]) => [
            ...(lowerBatten ? [[lo, Math.min(hi, claddingTop)]] : []),
            ...(upperBatten ? [[Math.max(lo, claddingTop), hi]] : [])
          ].filter(([lo, hi]) => hi > lo));
          const edges = [Math.max(start, u - 0.07), ...cuts.filter(c => c > u - 0.07 && c < u + 0.07), Math.min(end, u + 0.07)];
          for (let i = 0; i + 1 < edges.length; i++) for (const [lo, hi] of intervals) {
            const a = edges[i], c = edges[i + 1], mid = (a + c) / 2;
            const ta = Math.min(hi, top(a, mid)), tc = Math.min(hi, top(c, mid));
            if (ta <= lo && tc <= lo) continue;
            const side = sign > 0 ? 'right' : 'left';
            const lower = profile.cladding && hi <= claddingTop;
            const material = lower ? profile.cladding.material : profile.materials?.[side] || wallMat;
            const ref = lower ? profile.cladding.ref : profile.refs?.[side];
            const depth = offset + sign * (thickness / 2 + 0.045) - 0.045;
            if (roofCaps && !Number.isFinite(hi)) {
              const ring = [[a,depth],[c,depth],[c,depth+.09],[a,depth+.09]];
              const fitted = roofCaps(ring, ([u]) => ta + (tc - ta) * (u - a) / (c - a), .09);
              if (fitted.length !== 1 || fitted[0].ring !== ring) {
                for (const [, geometry] of footprintPanel(ring, a, c, lo, ta, tc, () => fitted))
                  panel(geometry, material, ref, side, 'batten', false);
                continue;
              }
            }
            const shape = new THREE.Shape([[a, lo], [c, lo], [c, Math.max(lo, tc)], [a, Math.max(lo, ta)]].map(p => new THREE.Vector2(...p)));
            const geo = new THREE.ExtrudeGeometry(shape, { depth: 0.09, bevelEnabled: false, steps: 1 });
            separateRoofContact(geo, a, c, top(a, mid), top(c, mid), depth);
            geo.translate(0, 0, depth);
            panel(geo, material, ref, side, 'batten', false);
          }
        }
      }
      const wallPiece = activePiece, wallSurface = activeSurface;
      for (const h of holes) {
        if (h.virtualFireplace) continue; // A cut only; the fireplace owns its insert and surround.
        if (h.kind === 'passage') continue;
        use({ ...h, state: wallPiece.ghost ? 'ghost' : h.state }, 'opening', `opening:${h.wall || h.section}:${h.u0}`);
        const width = h.u1 - h.u0, height = h.v1 - h.v0, cu = (h.u0 + h.u1) / 2, cv = (h.v0 + h.v1) / 2;
        const openingBox = (part, u, v, w, height, depth, faceOffset = 0) => {
          if (part === 'casing') {
            const lo = Math.max(0, u - w / 2), hi = Math.min(length, u + w / 2);
            if (hi - lo < .0001) return;
            u = (lo + hi) / 2; w = hi - lo;
          }
          return tagPart(localBox(u, v, w, height, depth, kindMat(part, h), faceOffset, kindRef(part, h), part), part);
        };
        if (exterior) {
          const placement=matrix.clone().multiply(new THREE.Matrix4().makeTranslation(0,0,offset+sign*thickness/2))
            .multiply(new THREE.Matrix4().makeScale(1,1,sign));
          for(const {part,geometry} of shutterParts(h,{tier,start:0,end:length,neighbours:holes}))
            tagPart(mesh(group,bakeMatrix(geometry,placement),kindMat(part,h),null,null,kindRef(part,h),part),part);
        }
        if (h.model) {
          // The hole above has already been cut using opening dimensions alone.
          const placeholder = localBox(cu, cv, width, height, Math.min(thickness, .08), kindMat('window_frame', h), 0, kindRef('window_frame', h), 'window_frame');
          if (placeholder) placeholder.userData.pendingImport = true;
          const openingData = activePiece;
          const pendingKey = `${b.id}:${openingData.pieceId}`;
          const pending = pendingOpenings.get(pendingKey) || {
            id: h.id, asset: h.model, arrived: false, root, map: pendingOpenings, controller: new AbortController(),
            cancel() { this.controller.abort(); if (this.map.get(pendingKey) === this) this.map.delete(pendingKey); },
            adopt(model) {
              if (this.map.get(pendingKey) === this) this.map.delete(pendingKey);
              this.root = model.root; this.map = model.pendingOpenings;
              this.map.set(pendingKey, this); this.map.changed?.();
            },
          };
          pendingOpenings.set(pendingKey, pending);
          const late = source => {
            if (!source) return;
            disposeObject(source);
            if (pending.root.userData.disposed || pending.map.get(pendingKey) !== pending) return;
            pending.arrived = true;
            pending.recordWatching = false;
            pending.map.changed?.();
          };
          if (sourceModels) pendingModels.push(loadModel(h.model, modelKit, late, { tier: modelTier, editor: !viewing, signal: pending.controller.signal, look: lookSet?.keyFor(`${b.id}:${openingData.pieceId}`), onFailure: lighter => {
            onAssetFailure();
            if (!lighter && pending.map.get(pendingKey) === pending) { pending.map.delete(pendingKey); pending.map.changed?.(); }
          } }).then(source => {
            if (!source) return;
            if (!source.userData.modelRecordFallback) pendingOpenings.delete(pendingKey);
            else pending.recordWatching = true;
            if (root.userData.disposed) { disposeObject(source); return; }
            const livePlaceholder = pieces.get(`${b.id}:${openingData.pieceId}`)?.find(o => o === placeholder);
            if (livePlaceholder?.parent) {
              livePlaceholder.removeFromParent(); livePlaceholder.geometry.dispose();
              const objects = pieces.get(`${b.id}:${openingData.pieceId}`); objects.splice(objects.indexOf(livePlaceholder), 1);
            }
            applyPartMaterials(source, source.userData.modelRecord, h.model_materials || {}, modelKit);
            const own_glow = hostedGlowParts(plan,{kind:'opening',id:h.id,building:b.id},glowPartsByHost);
            if (own_glow.length) applyObjectMaterials(source, {...h,own_glow}, {id:`${b.id}:${h.id}`});
            const fitted = fitOpening(source, width, height, thickness);
            fitted.position.set(cu, h.v0, offset);
            if (h.hinge === 'right') fitted.scale.x *= -1;
            if (h.swing === 'out') fitted.scale.z *= -1;
            fitted.updateMatrixWorld(true);
            const saved = activePiece; activePiece = openingData;
            if (source.isLOD) {
              const transform = new THREE.Group(); transform.applyMatrix4(matrix); transform.add(fitted);
              retainLod(group, transform); activePiece = saved; registerRecords(); return;
            }
            fitted.traverse(object => {
              if (object.isMesh) {
                const geometry = bakeMatrix(object.geometry.clone(), matrix.clone().multiply(object.matrixWorld));
                geometry.userData.partKey = object.userData.partKey;
                mesh(group, geometry, object.material);
              }
            });
            activePiece = saved;
            const geometries = new Set(); fitted.traverse(o => { if (o.geometry) geometries.add(o.geometry); }); geometries.forEach(g => g.dispose());
            registerRecords();
            batch(group, { perPiece: !!editableLevel });
          }));
          continue;
        }
        const fw = 0.16;
        const casingOffset = .18;
        for (const u of [h.u0, h.u1]) {
          openingBox('window_frame', u, cv, fw, height, 0.22);
          if (exterior) openingBox('casing', u + (u === h.u0 ? -casingOffset : casingOffset), cv, 0.33, height + 0.66, 0.12, sign * (thickness / 2 + 0.06));
        }
        for (const v of [h.v0, h.v1]) openingBox('window_frame', cu, v, width, fw, 0.22);
        if (exterior) for (const v of [h.v0, h.v1]) if (v > 0.01) openingBox('casing', cu, v + (v === h.v0 ? -casingOffset : casingOffset), width + 0.66, 0.33, 0.12, sign * (thickness / 2 + 0.06));
        if (h.kind === 'door') {
          const leaves = Math.max(1, Math.min(4, Math.trunc(Number(h.panels)) || 1));
          const leafWidth = (width - fw) / leaves, leafHeight = height - fw / 2;
          const hinges = leafHinges(leaves, h.hinge);
          for (let i = 0; i < leaves; i++) {
            const centre = cu - (width - fw) / 2 + (i + .5) * leafWidth;
            const door = buildDoorLeaf({ width: leafWidth, height: leafHeight,
              style: h.door_style || (h.glass === 'half' ? 'half_lite' : 'six_panel'),
              exterior, tier: openingTier, hingeLeft: hinges[i] === 'left', material: part => kindMat(part, h) });
            const placement = matrix.clone().multiply(new THREE.Matrix4().makeTranslation(centre, h.v0, offset));
            for (const object of door.children) {
              const part = object.userData.part;
              tagPart(mesh(group, bakeMatrix(object.geometry, placement), kindMat(part, h), null, null,
                kindRef(part, h), part), part);
            }
            if (openingTier !== 'low' && hinges[i] === 'left' && hinges[i + 1] === 'right') {
              const depth = (exterior ? 1.75 : 1.375) / 12;
              const astragal = openingBox('door', centre + leafWidth / 2, h.v0 + leafHeight / 2,
                1.5 / 12, leafHeight, depth + 2 * .25 / 12);
              astragal.geometry.userData.bakeExcluded = true;
            }
          }
        } else if (h.kind === 'garage') {
          if (profile.cutaway) continue;
          // The floor's shared body owns the door in both full and cut views.
          const doorLevel = h.level || b.walls.find(w => w.id === h.wall)?.level;
          const wallTop = Math.min(top(h.u0, cu), top(cu), top(h.u1, cu));
          const levelCeiling = levels[doorLevel]?.ceiling;
          const ceiling = Number.isFinite(levelCeiling) ? Math.min(levelCeiling, wallTop) : wallTop;
          const door = buildGarageDoor({ ...h, width, head: height, sill: 0 }, {
            material: part => kindMat(part, h), inward: -sign, setback: thickness / 2 + .16, headroom: ceiling - h.v1,
          });
          door.userData.garageOpening.building = b.id;
          const placement = new THREE.Group();
          placement.applyMatrix4(matrix.clone().multiply(new THREE.Matrix4().makeTranslation(cu, h.v0, offset)));
          placement.add(door); (local[doorLevel] || group).add(placement);
          door.updateWorldMatrix(true, true);
          for (const object of door.children) tagPart(mesh(group, object.geometry, object.material, object, null,
            kindRef(object.userData.part, h), object.userData.part), object.userData.part);
        } else if (h.kind === 'window') {
          const units = Math.max(1, Math.trunc(Number(h.panels)) || 1);
          const widths = h.unit_widths, transom = h.transom, transomHeight = transom?.height_ft || 0;
          const boundaries = widths ? [0] : null;
          if (widths) for (const w of widths) boundaries.push(boundaries.at(-1) + w);
          for (let i = 1; i < units; i++) openingBox('window_frame', h.u0 + (widths ? boundaries[i] : width * i / units), cv, fw, height, 0.22);
          for (let i = 0; i < units; i++) {
            const centre = h.u0 + (widths ? boundaries[i] + widths[i] / 2 : width * (i + .5) / units);
            const unitWidth = (widths ? widths[i] : width / units) - fw, unitHeight = height - transomHeight - fw;
            const type = h.unit_types?.[i] || h.window_type || 'double_hung';
            const unit = buildWindowUnit({ width: unitWidth, height: unitHeight,
              type, grille: h.grille,
              grilleRows: h.grille_rows, grilleCols: h.grille_cols, tier: openingTier,
              material: part => kindMat(part, h) });
            const placement = matrix.clone().multiply(new THREE.Matrix4().makeTranslation(centre, h.v0 + fw / 2, offset))
              .multiply(new THREE.Matrix4().makeScale(1, 1, sign));
            for (const object of unit.children) {
              const part = object.userData.part;
              tagPart(mesh(group, bakeMatrix(object.geometry, placement), kindMat(part, h), null, null,
                kindRef(part, h), part), part);
            }
            if (transom) {
              openingBox('window_frame', centre, h.v1 - transomHeight, unitWidth, fw, 0.22);
              const match = transom.grille === 'match', colonial = transom.grille === 'colonial' || match && h.grille === 'colonial';
              const light = buildWindowUnit({type:'fixed',width:unitWidth,height:transomHeight-fw,
                grille:colonial?'colonial':'none',grilleRows:1,
                grilleCols:match && colonial ? windowGrilleColumns({width:unitWidth,height:unitHeight,type,grilleCols:h.grille_cols}) : null,
                tier:openingTier,material:part=>kindMat(part,h)});
              const lightPlacement = matrix.clone().multiply(new THREE.Matrix4().makeTranslation(centre,h.v1-transomHeight+fw/2,offset))
                .multiply(new THREE.Matrix4().makeScale(1,1,sign));
              for (const object of light.children) {
                const part=object.userData.part;
                tagPart(mesh(group,bakeMatrix(object.geometry,lightPlacement),kindMat(part,h),null,null,kindRef(part,h),part),part);
              }
            }
          }
        } else {
          for (let i = 1; i < (h.panels || 1); i++) openingBox('window_frame', h.u0 + width * i / h.panels, cv, fw, height, 0.22);
          if (h.split === 'double_hung') openingBox('window_frame', cu, cv, width, fw, 0.22);
          openingBox('pane', cu, cv, width - fw, height - fw, 0.025);
        }
      }
      // Saved failures stay visible and selectable without cutting siding or
      // drawing a frame at the model's possibly far-outside coordinates.
      // mesh() / batchGhost() supply the shared translucent, dashed outline.
      for (const h of ghostOpenings) {
        const width = Math.min(length, h.u1 - h.u0);
        const cu = Math.max(width / 2, Math.min(length - width / 2, (h.u0 + h.u1) / 2));
        const ceiling = Math.max(0, Math.min(top(cu - width / 2, cu), top(cu), top(cu + width / 2, cu)));
        const height = Math.min(ceiling, h.v1 - h.v0);
        if (width <= 0 || height <= 0) continue;
        const sill = Math.max(0, Math.min(ceiling - height, h.v0));
        use(h, 'opening', `opening:${h.wall || h.section}:${h.u0}`);
        localBox(cu, sill + height / 2, width, height, 0.08, ghost, sign * (thickness / 2 + 0.05));
      }
      activePiece = wallPiece;
      activeSurface = wallSurface;
      wallRoofContext=previousRoofContext;
    }
    const opening = (o, at = o.at) => ({ ...o, u0: at - o.width / 2, u1: at + o.width / 2, v0: o.sill, v1: o.head });
    const wallRoofQueries = new Map(), sectionPlanes = new Map(), wallRoofCuts = new Map(), loweredRoomRoofs = new Map();
    const roofPlanes = s => {
      if (!sectionPlanes.has(s)) sectionPlanes.set(s, planes(s));
      return sectionPlanes.get(s);
    };
    // Restrict a line to the authored footprint (membership faces), or to the old
    // overhang coverage (one face). Work in the roof frame for rotated roofs.
    const roofInterval = (s, w, faces, footprint, includePoint = false,
      low = 0, high = Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1])) => {
      const bounds = wallRoofBounds.get(s), r = footprint ? bounds.authored : bounds.coverage;
      for (const face of faces) {
        const a = roofPoint(s, w.from.map((v, i) => v + face[i]), true);
        const c = roofPoint(s, w.to.map((v, i) => v + face[i]), true);
        for (let i = 0; i < 2; i++) {
          const d = (c[i] - a[i]) / Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1]);
          if (Math.abs(d) < 1e-10) {
            if (a[i] < r[i] - 1e-8 || a[i] > r[i + 2] + 1e-8) return null;
          } else {
            const ends = [(r[i] - a[i]) / d, (r[i + 2] - a[i]) / d];
            low = Math.max(low, Math.min(...ends)); high = Math.min(high, Math.max(...ends));
          }
        }
      }
      return high > low + 1e-8 || (includePoint && high >= low - 1e-8) ? [low, high] : null;
    };
    const wallRoofQuery = (w, start, end) => {
      if (wallRoofQueries.has(w)) return wallRoofQueries.get(w);
      start ??= 0; end ??= Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1]);
      const l = levels[w.level], storey = storeyRoofs.get(w.level), { outward } = wallNormal(w);
      const faces = w.exterior && !w.footprint ? [[0, 0], outward.map(v => -v * w.thickness)]
        : [-.5, .5].map(f => outward.map(v => v * w.thickness * f));
      // Exterior walls belong to a lower roof through their room-side face.
      // Connected walls straddle the line; legacy walls put the outside on it.
      // Interior walls still require both faces under the authored footprint.
      const membership = w.exterior ? [faces[w.footprint ? 0 : 1]] : faces;
      const length = Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1]);
      const direction = w.to.map((v, i) => (v - w.from[i]) / length);
      const at = (u, face) => w.from.map((v, i) => v + direction[i] * u + face[i]);
      const overLoweredRoom = s => {
        if (!loweredRoomRoofs.has(s)) {
          const r = wallRoofBounds.get(s).authored;
          const footprint = [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]].map(p => roofPoint(s, p));
          loweredRoomRoofs.set(s, (b.rooms || []).some(room => room.state !== 'ghost'
            && room.level === roofLevel(s)?.id && room.floor_offset_ft < 0 && polygonsOverlap(footprint, room.polygon)));
        }
        return loweredRoomRoofs.get(s);
      };
      // A cut borrowed or lowered-room roof releases wall caps; on a lowered-room
      // level, a sample fills to the next slab only if neither wall face lies in
      // the roof-frame overhang coverage of an unreleased same-level walled roof.
      const continuingAbove = s => b.walls.some(other => other.exterior && other.state !== 'ghost'
        && levels[other.level]?.elevation > Math.max(s.plate, l.elevation) + 1e-8
        && [other.from, other.to].every(p => Math.abs((p[0] - w.from[0]) * direction[1] - (p[1] - w.from[1]) * direction[0]) < .001)
        && Math.min(...[other.from, other.to].map(p => (p[0] - w.from[0]) * direction[0] + (p[1] - w.from[1]) * direction[1])) < end
        && Math.max(...[other.from, other.to].map(p => (p[0] - w.from[0]) * direction[0] + (p[1] - w.from[1]) * direction[1])) > start);
      const cutPolicy = new Map();
      const respectsCuts = s => {
        // A half-storey gable cheek can run underneath the parent roof.
        // Its discarded eave cannot cap that cheek below the plate.
        if (!cutPolicy.has(s)) cutPolicy.set(s, !!(plan.neighbourhoodType?.volume
          || (s.level && s.level !== w.level) || overLoweredRoom(s) || continuingAbove(s)
          || (w.exterior && l.half && s.kind === 'gable')
          || ordered.some(level => level.half && level.elevation > s.plate + 1e-8)));
        return cutPolicy.get(s);
      };
      const removed = s => {
        if (!respectsCuts(s)) return [];
        if (wallRoofCuts.has(s)) return wallRoofCuts.get(s);
        const above = ordered.filter(l => l.elevation > s.plate + 1e-8);
        if (above.length) floorCutters ||= roofFloorCutters(b);
        const cuts = [...roofLayers.removed[sections.indexOf(s)], ...above.flatMap(l => floorCutters.get(l.id))];
        wallRoofCuts.set(s,cuts); return cuts;
      };
      const survives = (s, p) => !removed(s).length || visibleRoofAt(roofLayers, sections.indexOf(s), p);
      const heights = (u, points = faces.map(face => at(u, face))) => {
        const active = storey.sections.filter(s => membership.every(face => survives(s, at(u, face))));
        return points.map(p => heightAt(active, ...p));
      };
      const loweredSlabBand = storey.sections.some(s => overLoweredRoom(s) && removed(s).length);
      const covering = storey.sections.filter(s => faces.some(face => roofInterval(s, w, [face], false)));
      const blocked = [];
      if (loweredSlabBand) {
        const intervals = storey.sections.filter(s => roofLevel(s)?.id === w.level && !respectsCuts(s))
          .flatMap(s => faces.map(face => roofInterval(s, w, [face], false, true, start, end)).filter(Boolean))
          .sort((a, c) => a[0] - c[0]);
        for (const interval of intervals) {
          const last = blocked.at(-1);
          if (last && interval[0] <= last[1] + 1e-8) last[1] = Math.max(last[1], interval[1]);
          else blocked.push([...interval]);
        }
      }
      const releasedCover = covering.some(s => respectsCuts(s) && removed(s).length);
      const fillsSlabBand = u => !!plan.neighbourhoodType?.volume || (loweredSlabBand
        ? !blocked.some(([a, c]) => u >= a - 1e-5 && u <= c + 1e-5) : releasedCover);
      // Keep coverage-edge vertices low, but collapse the transition to a
      // 0.001 ft step outside coverage instead of a full sampling-segment ramp.
      const slabBoundaries = blocked.flatMap(([a, c]) => [Math.max(start, a - 1e-3), a, c, Math.min(end, c + 1e-3)])
        .filter(u => u >= start && u <= end);
      if (covering.length <= 1 && !covering.some(s => removed(s).length)) {
        const result = { heights, positions: storey.positions, boundaries: slabBoundaries, splits: null, fillsSlabBand };
        wallRoofQueries.set(w, result); return result;
      }
      const line = (p, face) => [p[0] * direction[0] + p[1] * direction[1],
        p[0] * (w.from[0] + face[0]) + p[1] * (w.from[1] + face[1]) + p[2]];
      const value = (p, u) => p[0] * u + p[1];
      const rows = covering.map(s => ({ s, interval: roofInterval(s, w, membership, true),
        faces: faces.map(face => ({ interval: roofInterval(s, w, [face], false), lines: roofPlanes(s).map(p => line(p, face)) })) }));
      const lower = rows.filter(row => row.interval && rows.some(other => other !== row && faces.some((face, f) => {
        const interval = other.faces[f].interval;
        if (!interval) return false;
        const a = Math.max(row.interval[0], interval[0]), c = Math.min(row.interval[1], interval[1]);
        if (c <= a + 1e-8) return false;
        const lines = [...row.faces[f].lines, ...other.faces[f].lines], cuts = [a, c];
        for (let j = 0; j < lines.length; j++) for (let k = j + 1; k < lines.length; k++) {
          const d = lines[j][0] - lines[k][0];
          if (Math.abs(d) > 1e-10) {
            const u = (lines[k][1] - lines[j][1]) / d;
            if (u > a && u < c) cuts.push(u);
          }
        }
        return cuts.some(u => {
          const z = Math.min(...row.faces[f].lines.map(p => value(p, u)));
          return z > l.elevation + .5 && z < Math.min(...other.faces[f].lines.map(p => value(p, u))) - 1e-7;
        });
      })));
      // A same-storey tuck can remove the lower slab beneath the taller
      // roof's eave, beyond its authored rectangle. Wall skin must meet
      // the surviving roof there, rather than stop at the removed lower one.
      const retained = (row,u) => (!respectsCuts(row.s)
        && !membership.some(face=>atRakeWall(w,at(u,face),row.s))) || membership.every(face=>
        visibleRoofAt(roofLayers,sections.indexOf(row.s),at(u,face)));
      const query = (u, points = faces.map(face => at(u, face))) => {
        const result = heights(u, points);
        for (const row of lower) {
          if (u < row.interval[0] - 1e-8 || u > row.interval[1] + 1e-8
              || membership.some(face => roofClippedAt(row.s, ...at(u, face))) || !retained(row,u)) continue;
          faces.forEach((face, f) => {
            const z = heightAt([row.s], ...points[f]);
            if (z !== null && z > l.elevation + .5 && (result[f] === null || z < result[f])) result[f] = z;
          });
        }
        return result;
      };
      // Only the winning pair can introduce a new kink. The upper envelope's
      // existing edges already partition each roof's active side plane.
      const winner = (u, f) => {
        let best = null, height = -Infinity;
        for (const row of rows) {
          const { interval, lines } = row.faces[f];
          if (!interval || u < interval[0] || u > interval[1] || roofClippedAt(row.s, ...at(u, faces[f]))) continue;
          const p = lines.reduce((a, c) => value(a, u) <= value(c, u) ? a : c);
          if (value(p, u) > height) { best = p; height = value(p, u); }
        }
        for (const row of lower) if (u >= row.interval[0] && u <= row.interval[1]) {
          if (membership.some(face => roofClippedAt(row.s, ...at(u, face))) || !retained(row,u)) continue;
          const interval = row.faces[f].interval;
          if (!interval || u < interval[0] || u > interval[1]) continue;
          const p = row.faces[f].lines.reduce((a, c) => value(a, u) <= value(c, u) ? a : c), z = value(p, u);
          if (z > l.elevation + .5 && z < height) { best = p; height = z; }
        }
        return best;
      };
      const splits = (a, c) => {
        const result = [];
        const visit = (a, c, f) => {
          if (c - a < 1e-7) return;
          const epsilon = Math.min(1e-6, (c - a) / 4), p = winner(a + epsilon, f), q = winner(c - epsilon, f);
          if (!p || !q || p === q || Math.abs(p[0] - q[0]) < 1e-10) return;
          const u = (q[1] - p[1]) / (p[0] - q[0]);
          if (u <= a + 1e-7 || u >= c - 1e-7) return;
          result.push(u); visit(a, u, f); visit(u, c, f);
        };
        faces.forEach((_, f) => visit(a, c, f)); return result;
      };
      const positions = lower.length ? new Float32Array([...storey.positions, ...lower.flatMap(({ s }) => {
        if (!storey.sectionPositions.has(s)) storey.sectionPositions.set(s, roofEnvelope([s]).walled.positions);
        return Array.from(storey.sectionPositions.get(s));
      })]) : storey.positions;
      const boundaries = [...lower.flatMap(row => row.interval), ...slabBoundaries];
      // The tuck may change membership on the inside face before it changes
      // the visible roof above the outside face. Split at those exact cuts.
      for (const row of rows) for (const polygon of [...roofTuckPolygons(row.s),
        ...removed(row.s)]) for (const face of membership)
        for (let i = 0; i < polygon.length; i++) {
          const p = polygon[i], q = polygon[(i + 1) % polygon.length], a = at(0, face);
          const ex = q[0] - p[0], ey = q[1] - p[1], d = direction[0] * ey - direction[1] * ex;
          if (Math.abs(d) < 1e-10) continue;
          const u = ((p[0] - a[0]) * ey - (p[1] - a[1]) * ex) / d;
          const t = ((p[0] - a[0]) * direction[1] - (p[1] - a[1]) * direction[0]) / d;
          if (u > 0 && u < length && t >= 0 && t <= 1) boundaries.push(u);
        }
      const result = { heights: lower.length ? query : heights, positions, boundaries, splits: lower.length ? splits : null, fillsSlabBand };
      wallRoofQueries.set(w, result); return result;
    };
    // Null means no aligned wall; intervals are the spans it leaves for fill.
    const ownsGable = (w, section, end) => {
      // The street extractor drops shared partitions. Above an attached
      // lower roof, the rake must supply its own exterior cladding.
      if (tracedStreet && !w.exterior) return null;
      const axis = section.ridge === 'y' ? 1 : 0, other = 1 - axis;
      const from=roofPoint(section,w.from,true),to=roofPoint(section,w.to,true);
      const normal=wallNormal(w).outward;
      const outward=section.roof_frame ? roofPoint(section,w.from.map((v,k)=>v+normal[k]),true).map((v,k)=>v-from[k]) : normal;
      const l = levels[w.level];
      const endSign = end === section.rect[axis] ? -1 : 1;
      const onEnd = Math.abs(from[axis] - end) < 1e-4 && Math.abs(to[axis] - end) < 1e-4;
      const onOuterFace = !onEnd && w.exterior && w.footprint && Math.abs(from[axis] - to[axis]) < 1e-4
        && outward[axis] * endSign > 0.99 && Math.abs(from[axis] + outward[axis] * w.thickness / 2 - end) < 1e-4;
      const aligned = l && w.kind !== 'separator' && w.state !== 'ghost'
        && (w.level === ordered.at(-1).id || roofLevel(section)?.id === w.level)
        && (onEnd || onOuterFace)
        && Math.max(from[other], to[other]) > section.rect[other] && Math.min(from[other], to[other]) < section.rect[other + 2];
      if (!aligned) return null;
      const own = storeyRoofs.get(w.level).sections;
      const low = Math.max(section.rect[other], Math.min(from[other], to[other]));
      const high = Math.min(section.rect[other + 2], Math.max(from[other], to[other]));
      const query = wallRoofQuery(w), direction = Math.sign(to[other] - from[other]);
      const released = [[section.rect[other], low], [high, section.rect[other + 2]]].filter(([a, c]) => c > a);
      const next = ordered[ordered.indexOf(l) + 1];
      const above = (next ? outlines.get(next.id) || [] : []).map(poly=>poly.map(p=>roofPoint(section,p,true)));
      const wallFaces = w.footprint ? [-0.5, 0.5].map(f => outward.map(v => v * w.thickness * f))
        : w.exterior ? [[0, 0], outward.map(v => -v * w.thickness)]
        : [-0.5, 0.5].map(f => outward.map(v => v * w.thickness * f));
      const hasUpperCap = above.length > 0 && above.some(poly => {
        const xs = poly.map(p => p[axis]), os = poly.map(p => p[other]), pad = w.thickness + 1e-4;
        return Math.max(...xs) >= from[axis] - pad && Math.min(...xs) <= from[axis] + pad
          && Math.max(...os) >= low - pad && Math.min(...os) <= high + pad;
      });
      if (!query.splits && own.includes(section) && !hasUpperCap) return released;
      // Every roof plane and footprint boundary partitions this line into
      // linear spans. Test both faces: a wall capped by a lower roof cannot
      // suppress the siding above that roof at the upper gable end.
      const cuts = [low, high, ...query.boundaries.map(u => from[other] + direction * u)];
      if (hasUpperCap) for (const poly of above) for (let i = 0; i < poly.length; i++) {
        const p = poly[i], q = poly[(i + 1) % poly.length];
        for (const face of wallFaces) {
          const lineAxis = from[axis] + face[axis];
          const dp = p[axis] - lineAxis, dq = q[axis] - lineAxis;
          if ((dp <= 0) !== (dq <= 0) && Math.abs(dp - dq) > 1e-10)
            cuts.push(p[other] + (q[other] - p[other]) * dp / (dp - dq));
          else if (Math.abs(dp) <= 1e-10 && Math.abs(dq) <= 1e-10) cuts.push(p[other], q[other]);
        }
      }
      for (const s of new Set([...own, section])) {
        const bounds = roofBounds(s);
        if (section.roof_frame) {
          const points=sectionFaces(s).flatMap(f=>f.polygon).map(p=>roofPoint(section,p,true));
          cuts.push(...points.map(p=>p[other]));
        } else cuts.push(bounds[other], bounds[other + 2], s.rect[other], s.rect[other + 2]);
        const ps = planes(s).map(p=>{
          if (!section.roof_frame) return p;
          const at=q=>{const xy=roofPoint(section,q);return p[0]*xy[0]+p[1]*xy[1]+p[2];};
          const z=at([0,0]);return [at([1,0])-z,at([0,1])-z,z];
        });
        for (const p of ps) for (const q of ps) {
          const slope = p[other] - q[other];
          if (Math.abs(slope) > 1e-8) cuts.push(-((p[axis] - q[axis]) * end + p[2] - q[2]) / slope);
        }
      }
      let spans = [...new Set(cuts.filter(u => u >= low && u <= high))].sort((a, b) => a - b);
      if (query.splits) {
        const extra = spans.slice(1).flatMap((c, i) => {
          const a = (spans[i] - from[other]) * direction, b = (c - from[other]) * direction;
          return query.splits(Math.min(a, b), Math.max(a, b)).map(u => from[other] + direction * u);
        });
        spans = [...new Set([...spans, ...extra])].sort((a, b) => a - b);
      }
      const capAt = u => {
        if (!hasUpperCap) return Infinity;
        const pts = wallFaces.map(face => axis ? [u + face[0], from[1] + face[1]] : [from[0] + face[0], u + face[1]]);
        return pts.some(p => above.some(poly => contains(poly, p))) ? next.elevation - 0.8 : Infinity;
      };
      for (let i = 1; i < spans.length; i++) {
        const a = spans[i - 1], c = spans[i], mid = (a + c) / 2;
        const gap = u => {
          const heights = query.heights((u - from[other]) * direction);
          const top = Math.min(capAt(u), heights[0] === null ? l.elevation + (w.height ?? l.ceiling ?? 9) + .08 : Math.min(...heights.filter(h => h !== null)));
          return top - (heightAt([section], ...roofPoint(section,axis ? [u, end] : [end, u])) ?? top);
        };
        const epsilon = Math.min(1e-6, (c - a) / 4), ga = gap(a + epsilon), gc = gap(c - epsilon);
        if (ga < -1e-5 && gc < -1e-5) released.push([a, c]);
        else if (ga < -1e-5 || gc < -1e-5) {
          const cross = a + epsilon + (c - a - 2 * epsilon) * ga / (ga - gc);
          released.push(ga < -1e-5 ? [a, cross] : [cross, c]);
        } else if (gap(mid) < -1e-5) released.push([a, c]);
      }
      return released;
    };
    // An exterior wall on the gable's storey already owns its face and openings:
    // - Flush with the gable end (onEnd or onOuterFace): owns up to its actual
    //   top even when the gable's plate sits near the storey floor (low-plate
    //   gables excluded from storeyRoofs).
    // - Inset behind the gable end: owns only below section.plate so projecting
    //   gable triangles above the plate stay closed.
    const clipGableBelowPlate = (section, axis, end, positions) => {
      if (!positions.length) return positions;
      const originalPositions=positions;
      if (section.roof_frame) positions=Array.from({length:positions.length/3},(_,i)=>roofPoint(section,positions.slice(i*3,i*3+3),true)).flat();
      const other = 1 - axis, endSign = end === section.rect[axis] ? -1 : 1;
      let minZ = Infinity, minU = Infinity, maxU = -Infinity;
      for (let i = 0; i < positions.length; i += 3) {
        if (positions[i + 2] < minZ) minZ = positions[i + 2];
        if (positions[i + other] < minU) minU = positions[i + other];
        if (positions[i + other] > maxU) maxU = positions[i + other];
      }
      const targetLevel = (roofLevel(section) || first).id;
      const roofGap = plan.neighbourhoodType ? 0 : .08;
      const cutters = [];
      let maxClipZ = -Infinity;
      for (const w of b.walls) {
        if (!w.exterior || w.kind === 'separator' || w.state === 'ghost' || w.level !== targetLevel) continue;
        const from=roofPoint(section,w.from,true),to=roofPoint(section,w.to,true);
        if (Math.abs(from[axis] - to[axis]) > 1e-4) continue;
        if (endSign * (from[axis] - end) > 1e-4) continue;
        if (from[axis] < section.rect[axis] - 1e-4 || from[axis] > section.rect[axis + 2] + 1e-4) continue;
        const normal=wallNormal(w).outward;
        const outward=section.roof_frame ? roofPoint(section,w.from.map((v,k)=>v+normal[k]),true).map((v,k)=>v-from[k]) : normal;
        if (outward[axis] * endSign < 0.99) continue;
        const onEnd = Math.abs(from[axis] - end) < 1e-4;
        const onOuterFace = !onEnd && w.footprint && Math.abs(from[axis] + outward[axis] * w.thickness / 2 - end) < 1e-4;
        const flush = onEnd || onOuterFace;
        if (!flush && minZ >= section.plate - 1e-5) continue;
        const lo = Math.max(section.rect[other], Math.min(from[other], to[other]), minU);
        const hi = Math.min(section.rect[other + 2], Math.max(from[other], to[other]), maxU);
        if (hi <= lo + 1e-5) continue;
        const l = levels[w.level]; if (!l) continue;
        const direction = Math.sign(to[other] - from[other]);
        const query = storeyRoofs.has(w.level) ? wallRoofQuery(w) : null;
        const next = ordered[ordered.indexOf(l) + 1];
        const above = (next ? outlines.get(next.id) || [] : []).map(poly=>poly.map(p=>roofPoint(section,p,true)));
        const wallFaces = w.footprint ? [-0.5, 0.5].map(f => outward.map(v => v * w.thickness * f))
          : [[0, 0], outward.map(v => -v * w.thickness)];
        const hasUpperCap = above.length > 0 && above.some(poly => {
          const xs = poly.map(p => p[axis]), os = poly.map(p => p[other]), pad = w.thickness + 1e-4;
          return Math.max(...xs) >= from[axis] - pad && Math.min(...xs) <= from[axis] + pad
            && Math.max(...os) >= lo - pad && Math.min(...os) <= hi + pad;
        });
        const cuts = query ? [lo, hi, ...query.boundaries.map(u => from[other] + direction * u)] : [lo, hi];
        if (hasUpperCap) for (const poly of above) for (let i = 0; i < poly.length; i++) {
          const p = poly[i], q = poly[(i + 1) % poly.length];
          for (const face of wallFaces) {
            const lineAxis = from[axis] + face[axis];
            const dp = p[axis] - lineAxis, dq = q[axis] - lineAxis;
            if ((dp <= 0) !== (dq <= 0) && Math.abs(dp - dq) > 1e-10)
              cuts.push(p[other] + (q[other] - p[other]) * dp / (dp - dq));
            else if (Math.abs(dp) <= 1e-10 && Math.abs(dq) <= 1e-10) cuts.push(p[other], q[other]);
          }
        }
        // Split at roof bounds, plane kinks, and flat-ceiling intersections along
        // both faces so every span has a linear wall top without step interpolation.
        const pad = w.thickness + 1e-4;
        const flatTargets = [l.elevation + (w.height ?? l.ceiling ?? 9), section.plate];
        if (hasUpperCap) flatTargets.push(next.elevation - 0.8);
        for (const s of sections) {
          const points=section.roof_frame ? sectionFaces(s).flatMap(f=>f.polygon).map(p=>roofPoint(section,p,true)) : null;
          const bounds = points ? [Math.min(...points.map(p=>p[0])),Math.min(...points.map(p=>p[1])),Math.max(...points.map(p=>p[0])),Math.max(...points.map(p=>p[1]))] : roofBounds(s);
          if (bounds[axis + 2] < from[axis] - pad || bounds[axis] > from[axis] + pad) continue;
          if (bounds[other + 2] < lo - 1e-4 || bounds[other] > hi + 1e-4) continue;
          cuts.push(bounds[other], bounds[other + 2]);
          if (points) cuts.push(...points.map(p=>p[other]));
          else cuts.push(s.rect[other],s.rect[other+2]);
          const ps = planes(s).map(p=>{
            if (!section.roof_frame) return p;
            const at=q=>{const xy=roofPoint(section,q);return p[0]*xy[0]+p[1]*xy[1]+p[2];};
            const z=at([0,0]);return [at([1,0])-z,at([0,1])-z,z];
          });
          for (const face of wallFaces) {
            const lineAxis = from[axis] + face[axis];
            for (let j = 0; j < ps.length; j++) {
              const pj = ps[j];
              if (Math.abs(pj[other]) > 1e-8) {
                for (const tz of flatTargets) cuts.push((tz + roofGap - pj[axis] * lineAxis - pj[2]) / pj[other]);
              }
              for (let k = j + 1; k < ps.length; k++) {
                const slope = pj[other] - ps[k][other];
                if (Math.abs(slope) > 1e-8) cuts.push(-((pj[axis] - ps[k][axis]) * lineAxis + pj[2] - ps[k][2]) / slope);
              }
            }
          }
        }
        let spans = [...new Set(cuts.filter(u => u >= lo - 1e-6 && u <= hi + 1e-6).map(u => Math.max(lo, Math.min(hi, u))))].sort((a, c) => a - c);
        if (query?.splits) {
          const extra = spans.slice(1).flatMap((c, i) => {
            const a = (spans[i] - from[other]) * direction, z = (c - from[other]) * direction;
            return query.splits(Math.min(a, z), Math.max(a, z)).map(u => from[other] + direction * u);
          });
          spans = [...new Set([...spans, ...extra.filter(u => u > lo + 1e-6 && u < hi - 1e-6)])].sort((a, c) => a - c);
        }
        const capAt = u => {
          if (!hasUpperCap) return Infinity;
          const pts = wallFaces.map(face => axis ? [u + face[0], from[1] + face[1]] : [from[0] + face[0], u + face[1]]);
          return pts.some(p => above.some(poly => contains(poly, p))) ? next.elevation - 0.8 : Infinity;
        };
        const topAt = u => {
          const pts = wallFaces.map(face => axis ? [u + face[0], from[1] + face[1]] : [from[0] + face[0], u + face[1]]);
          const hs = query ? query.heights((u - from[other]) * direction, pts.map(p=>roofPoint(section,p))) : [null];
          const cap = capAt(u);
          const raw = hs[0] === null
            ? (query?.fillsSlabBand((u - from[other]) * direction) && Number.isFinite(cap)
              ? Math.max(l.elevation + (w.height ?? l.ceiling ?? 9), cap) : l.elevation + (w.height ?? l.ceiling ?? 9))
            : Math.min(...hs.filter(h => h !== null)) - roofGap;
          const visible = pts.map(p => heightAt(sections, ...roofPoint(section,p))).filter(h => h !== null);
          const vis = visible.length ? Math.min(...visible) - roofGap : Infinity;
          const wallTop = Math.min(raw, vis, cap);
          return flush ? wallTop : Math.min(section.plate, wallTop);
        };
        const emitSpan = (a, c, depth = 0) => {
          if (c - a <= 1e-5) return;
          const eps = Math.min(1e-5, (c - a) / 4);
          const ca = capAt(a + eps), cc = capAt(c - eps);
          // Never interpolate across a slab-cap discontinuity.
          if (ca !== cc) {
            if (depth < 24 && c - a > 1e-4) {
              const mid = (a + c) / 2;
              emitSpan(a, mid, depth + 1);
              emitSpan(mid, c, depth + 1);
            }
            return;
          }
          const za = topAt(a + eps), zc = topAt(c - eps);
          if (Math.max(za, zc) <= l.elevation + 1e-5) return;
          const hiZ = Math.max(za, zc);
          if (hiZ > maxClipZ) maxClipZ = hiZ;
          cutters.push([[a, l.elevation], [c, l.elevation], [c, Math.max(l.elevation, zc)], [a, Math.max(l.elevation, za)]]);
        };
        for (let i = 1; i < spans.length; i++) emitSpan(spans[i - 1], spans[i]);
      }
      if (!cutters.length) return originalPositions;
      const out = [];
      for (let i = 0; i < positions.length; i += 9) {
        const tri3 = [0, 3, 6].map(k => positions.slice(i + k, i + k + 3));
        if (tri3.every(p => p[2] >= maxClipZ - 1e-5)) {
          out.push(...positions.slice(i, i + 9));
          continue;
        }
        const tri2 = tri3.map(p => [p[other], p[2]]);
        for (const poly of roofTrianglePieces(tri2, cutters)) {
          // One-sided wall-top samples can leave a sub-millimetre sliver at
          // a roof intersection. Do not emit that numerical seam as siding.
          const points=poly.map(([u,v])=>[0,1].map(k=>tri2[0][k]+u*(tri2[1][k]-tri2[0][k])+v*(tri2[2][k]-tri2[0][k])));
          const area=Math.abs(points.reduce((sum,p,i)=>{const q=points[(i+1)%points.length];return sum+p[0]*q[1]-q[0]*p[1];},0))/2;
          if (area<1e-6) continue;
          for (let j = 1; j + 1 < poly.length; j++) for (const [u, v] of [poly[0], poly[j], poly[j + 1]]) {
            const w0 = 1 - u - v;
            out.push(
              w0 * tri3[0][0] + u * tri3[1][0] + v * tri3[2][0],
              w0 * tri3[0][1] + u * tri3[1][1] + v * tri3[2][1],
              w0 * tri3[0][2] + u * tri3[1][2] + v * tri3[2][2],
            );
          }
        }
      }
      return section.roof_frame ? Array.from({length:out.length/3},(_,i)=>roofPoint(section,out.slice(i*3,i*3+3))).flat() : out;
    };
    const gableContacts = new Map();
    const crossingGables = w => sections.flatMap((section, index) => {
      // Any roof_frame (even a zero turn) skips this plan-axis contact and keeps the step face.
      if (section.roof_frame) return [];
      if (!['gable', 'hip'].includes(section.kind)) return [];
      const axis = section.ridge === 'y' ? 1 : 0, other = 1 - axis;
      // Only a perpendicular crossing has a coplanar panel end. Aligned
      // walls retain the existing ownsGable/window ownership path.
      if (Math.abs(w.to[other] - w.from[other]) > 1e-5) return [];
      if (w.from[other] + w.thickness < section.rect[other] || w.from[other] - w.thickness > section.rect[other + 2]) return [];
      return [section.rect[axis], section.rect[axis + 2]].flatMap((end, i) => {
        if (endKind(section, `${section.ridge}${i}`) === 'hip' ||
            (w.from[axis] - end) * (w.to[axis] - end) >= -1e-8) return [];
        if (!gableContacts.has(section)) gableContacts.set(section,
          gableEnds(sections, index, (roofLevel(section) || first).elevation + .5));
        const rawEnd = [];
        const allPositions = gableContacts.get(section);
        for (let j = 0; j < allPositions.length; j += 9) {
          if ([0, 3, 6].every(k => Math.abs(allPositions[j + k + axis] - end) < 1e-5))
            rawEnd.push(...allPositions.slice(j, j + 9));
        }
        const positions = clipGableBelowPlate(section, axis, end, rawEnd), polygons = [];
        for (let j = 0; j < positions.length; j += 9) {
          const poly = [0, 3, 6].map(k => [positions[j + k + other], positions[j + k + 2]]);
          if ((poly[1][0] - poly[0][0]) * (poly[2][1] - poly[0][1]) -
              (poly[1][1] - poly[0][1]) * (poly[2][0] - poly[0][0]) < 0) poly.reverse();
          polygons.push(poly);
        }
        return polygons.length ? [{ axis, end, polygons }] : [];
      });
    });
    // Half-storey knee walls use this same path and retain the roof caps.
    for (const w of b.walls) {
      yield 'wall';
      if (openingWalls && !openingWalls.has(w.id)) continue;
      if (w.kind === 'separator') continue;
      const l = levels[w.level]; if (!l) continue;
      use(w, 'wall', w.id);
      const length = Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1]);
      if (!length) continue;
      const stopLevel = levelSpan(w.level, 'walls');
      const dx = (w.to[0] - w.from[0]) / length, dy = (w.to[1] - w.from[1]) / length;
      const { sign, outward } = wallNormal(w);
      // Outside face stays on the drawn line. Interior walls retain their
      // centreline and sample both faces to avoid piercing a sloping roof.
      const faces = w.footprint ? [-0.5, 0.5].map(f => outward.map(v => v * w.thickness * f))
        : w.exterior ? [[0, 0], outward.map(v => -v * w.thickness)]
        : [-0.5, 0.5].map(f => outward.map(v => v * w.thickness * f));
      const extension = vertex => {
        if (!w.exterior) return 0;
        const concave = b.walls.some(other => {
          if (other === w || !other.exterior || other.level !== w.level) return false;
          const near = p => Math.hypot(p[0] - vertex[0], p[1] - vertex[1]) < 1e-4;
          const away = near(other.from) ? other.to : near(other.to) ? other.from : null;
          return away && (away[0] - vertex[0]) * outward[0] + (away[1] - vertex[1]) * outward[1] > 1e-6;
        });
        return concave ? w.thickness : 0;
      };
      // Neighbour volumes can have a raised floor elsewhere in the building;
      // only their continuing walls supply this wall's slab and siding rim.
      // Hand-made plans retain the next-level outline rule byte for byte.
      const continuations = candidate => b.walls.filter(other => {
        if (!other.exterior || other.state === 'ghost' || other.kind === 'separator' || other.level !== candidate.id || !other.footprint) return false;
        const ox = other.to[0] - other.from[0], oy = other.to[1] - other.from[1], span = Math.hypot(ox, oy);
        if (!span || Math.abs(dx * oy - dy * ox) / span > 1e-5) return false;
        if (Math.abs((other.from[0] - w.from[0]) * dy - (other.from[1] - w.from[1]) * dx) > (w.thickness + other.thickness) / 2 + .001) return false;
        const stations = [other.from, other.to].map(p => (p[0] - w.from[0]) * dx + (p[1] - w.from[1]) * dy).sort((a, b) => a - b);
        return Math.min(length, stations[1]) - Math.max(0, stations[0]) > .001;
      });
      const volumeWall = plan.neighbourhoodType?.volume && w.exterior && w.footprint;
      const next = volumeWall
        ? ordered.find(candidate => candidate.elevation > l.elevation + .001 && continuations(candidate).length)
        : ordered.find(candidate => candidate.elevation > l.elevation + .001);
      const nextLevels = next ? ordered.filter(candidate => Math.abs(candidate.elevation - next.elevation) < .001) : [];
      const above = next ? volumeWall ? continuations(next).map(w => w.footprint) : nextLevels.flatMap(candidate => outlines.get(candidate.id) || []) : [];
      // A continuing exterior wall closes the space between its authored
      // ceiling and the next slab's underside. Setbacks and free-standing
      // walls retain their authored height, including hand-made plans.
      const continuingSpans = next && w.exterior ? nextLevels.flatMap(continuations).map(other =>
        [other.from, other.to].map(p => (p[0] - w.from[0]) * dx + (p[1] - w.from[1]) * dy).sort((a, b) => a - b)) : [];
      // Centreline spans stop short of a convex mitre. Only a coplanar
      // outside face of the upper wall can continue this skin past its tip.
      const mitredSpans = tracedStreet && w.exterior && w.footprint ? nextLevels.flatMap(continuations).flatMap(other => {
        const edge = outerWallEdge(other, wallNormal(other).outward);
        if (edge.length !== 2 || edge.some(p => Math.abs((p[0] - w.from[0]) * outward[0] +
          (p[1] - w.from[1]) * outward[1] - w.thickness / 2) > 1e-5)) return [];
        return [edge.map(p => (p[0] - w.from[0]) * dx + (p[1] - w.from[1]) * dy).sort((a, b) => a - b)];
      }) : [];
      const storeyRoof = storeyRoofs.get(l.id);
      const at = (u, face) => [w.from[0] + dx * u + face[0], w.from[1] + dy * u + face[1]];
      const footprint = w.footprint?.length === 4 ? w.footprint.map(p => {
        const x = p[0] - w.from[0], y = p[1] - w.from[1];
        return [x * dx + y * dy, x * dy - y * dx];
      }) : null;
      const extendStart = extension(w.from), extendEnd = extension(w.to);
      const start = footprint ? Math.min(...footprint.map(p => p[0])) : -extendStart;
      const end = footprint ? Math.max(...footprint.map(p => p[0])) : length + extendEnd;
      // Query with the wall's full span before ownsGable reuses the cached result.
      const roofQuery = wallRoofQuery(w, start, end);
      const gables = sections.filter(s => ['gable', 'hip'].includes(s.kind)).flatMap(section => {
        const axis = section.ridge === 'y' ? 1 : 0;
        return [section.rect[axis], section.rect[axis + 2]].flatMap((end, i) => {
          if (endKind(section, `${section.ridge}${i}`) === 'hip') return [];
          const released = ownsGable(w, section, end);
          return released === null ? [] : [{ section, end, axis, released }];
        });
      });
      // A baked neighbour is a continuous exterior skin. The ordinary twin's
      // roof clearance would leave a visible slit at its eave after extraction.
      const roofGap = plan.neighbourhoodType || w.exterior && l.half ? 0 : .08;
      const wallHeight = w.height ?? l.ceiling ?? 9;
      // A roof can bear on an upper-storey wall's authored plate. Keep that
      // height where the roof clears it, or sits within the 0.08 ft clearance of it.
      const keepsPlate = w.exterior && w.footprint && (next || (l.elevation > first.elevation
        && storeyRoof.sections.some(s => roofLevel(s) === l && Math.abs(s.plate - l.elevation - wallHeight) < 1e-8)));
      const roofLimit = height => {
        const relative = height - l.elevation;
        return keepsPlate && relative > wallHeight + 1e-8
          ? Math.max(wallHeight, relative - roofGap) : relative - roofGap;
      };
      const wallLimits = new Map();
      const limits = (u, toward = u) => {
        // Stay on this side of a discontinuity, including a section rect's
        // boundary, without moving the actual wall vertices off that boundary.
        const sample = u + Math.sign(toward - u) * Math.min(1e-6, Math.abs(toward - u) / 2);
        const station = `${u}:${sample}`;
        // Panel faces, trim and roof contacts repeatedly ask for the same
        // exact station in this immutable wall context.
        if (wallLimits.has(station)) return wallLimits.get(station);
        const points = faces.map(face => at(sample, face));
        const heights = roofQuery.heights(sample, points);
        const mitred = mitredSpans.some(([a, c]) => sample >= a - 1e-8 && sample <= c + 1e-8);
        const cap = next && (mitred || points.some(p => above.some(poly => contains(poly, p)))) ? next.elevation - 0.8 - l.elevation : Infinity;
        // Fill the slab band only after a removed roof has released this
        // wall. Uncovered authored walls keep their hand-set height.
        // Test the actual vertex too: a one-sided sample just outside a roof
        // must not raise its shared boundary vertex through that roof's edge.
        const continueBand = mitred || continuingSpans.some(([a, c]) => sample >= a - 1e-6 && sample <= c + 1e-6);
        const fillBand = roofQuery.fillsSlabBand(u) || continueBand;
        const roof = heights[0] === null ? [fillBand && Number.isFinite(cap) ? Math.max(wallHeight, cap) : wallHeight]
          : heights.filter(h => h !== null).map(h => continueBand && Number.isFinite(cap)
            ? Math.max(roofLimit(h), wallHeight, cap) : roofLimit(h));
        // R9: even an otherwise uncovered knee wall cannot pierce the visible
        // roof. Apply the all-section envelope cap after R5's storey rule.
        const visible = points.map(p => heightAt(sections, ...p)).filter(h => h !== null)
          .map(roofLimit);
        const rooms = !w.exterior && points.map(p => roomAt(b, l.id, p));
        const ceilings = rooms && rooms.every(r => r && flatCeilingOn(r))
          ? points.map(p => Math.min(l.ceiling, (heightAt(storeyRoof.ceilingSections, ...p) ?? Infinity) - l.elevation - ROOF_THICKNESS - .02)) : [];
        const result = [...roof, ...visible, cap, ...ceilings];
        wallLimits.set(station, result);
        return result;
      };
      const top = (u, toward = u) => Math.max(0, Math.min(...limits(u, toward)));
      const floorProfile = wallFloorProfile(b, w);
      const profile = { bottom: floorProfile.bottom, floorCuts: floorProfile.cuts,
        gableContacts: crossingGables(w),
        offset: w.footprint ? 0 : w.exterior ? -sign * w.thickness / 2 : 0, sign,
        slabCap: next ? next.elevation - 0.8 : NaN,
        slabOutlines: above,
        extendStart, extendEnd, faces, limits,
        positions: roofQuery.positions, roofSplits: roofQuery.splits,
        roofBoundaries: mitredSpans.length ? [...roofQuery.boundaries, ...mitredSpans.flat()] : roofQuery.boundaries,
        edges: [...above, ...(!w.exterior ? (b.rooms || []).filter(r => r.level === l.id && r.state !== 'ghost' && flatCeilingOn(r)).map(r => r.polygon || []) : [])]
          .flatMap(poly => poly.map((p, i) => [p, poly[(i + 1) % poly.length]])), panels: [] };
      const sideRef = side => {
        const direction = side === 'left' ? 1 : -1;
        const mid = [(w.from[0] + w.to[0]) / 2 - direction * dy * (w.thickness / 2 + 0.05),
          (w.from[1] + w.to[1]) / 2 + direction * dx * (w.thickness / 2 + 0.05)];
        const outside = w.exterior && (w.outside_faces?.length === 2 || (side === 'right' ? sign > 0 : sign < 0));
        const room = outside ? null : (b.rooms || []).find(r => r.level === w.level && r.state !== 'ghost' && contains(r.polygon, mid));
        const role = outside ? 'siding' : 'interior_wall';
        return {role, ref:surfaceRef(role, l, w.faces?.[side], {room, roomRole:'wall'})};
      };
      const cladding = lowerCladding(w, l);
      if (w.footprint || w.faces || l.materials || cladding || (b.rooms || []).some(r => r.level === w.level && r.wall_material)) {
        const left = sideRef('left'), right = sideRef('right'), role = w.exterior ? 'siding' : 'interior_wall';
        profile.materials = { body: mat(role, l), left: mat(left.role, l, left.ref), right: mat(right.role, l, right.ref) };
        profile.refs = {body:surfaceRef(role, l), left:left.ref, right:right.ref};
      }
      // A UV/tint-only face still inherits its asset. Reading the raw partial
      // ref here would substitute kit siding and add procedural boards to a
      // wall whose inherited household finish has no board geometry.
      const sidingRef = sideRef(sign > 0 ? 'right' : 'left').ref;
      profile.sidingAsset = materialKitFor({siding:sidingRef}).materials.siding?.asset;
      if (cladding) {
        const ref = surfaceRef('siding', l, cladding.material);
        profile.cladding = {height_ft:cladding.height_ft, side:sign > 0 ? 'right' : 'left', ref,
          material:mat('siding', l, ref), asset:materialKitFor({siding:ref}).materials.siding?.asset};
      }
      if (footprint) profile.footprint = footprint;
      const holes = [...(b.openings || []), ...fireplaceOpenings].filter(o => o.wall === w.id).map(o => {
        const reference = fireplaceOpenings.includes(o) ? {offset:0, step_down_ft:0} : openingFloor(b, w, o.at);
        return opening({ ...o, step_down_ft: reference.step_down_ft,
          sill: o.sill + reference.offset, head: o.head + reference.offset });
      });
      for (const { section, end, axis, released } of gables) for (const o of b.openings || []) {
        if (o.section !== section.id || o.gable !== (end === section.rect[axis] ? 'front' : 'rear')) continue;
        // Gable sill/head are relative to the plate. Project its span onto
        // the owning wall, including reversed and partial wall segments.
        const from=roofPoint(section,w.from,true),to=roofPoint(section,w.to,true);
        const other = 1 - axis, direction = (to[other] - from[other]) / length;
        const at = (o[axis === 0 ? 'y' : 'x'] - from[other]) / direction;
        if (at + o.width / 2 <= 0 || at - o.width / 2 >= length) continue;
        let spans = [[Math.max(0, at - o.width / 2), Math.min(length, at + o.width / 2)]];
        for (const span of released) {
          const [low, high] = span.map(u => (u - from[other]) / direction).sort((a, b) => a - b);
          spans = spans.flatMap(([a, c]) => [[a, Math.min(c, low)], [Math.max(a, high), c]].filter(([a, c]) => c > a));
        }
        for (const [u0, u1] of spans) holes.push({ ...opening({ ...o, sill: o.sill + section.plate - l.elevation,
          head: o.head + section.plate - l.elevation }, at), u0, u1 });
      }
      profile.partition = true;
      wall(wallFull[w.level] || local[w.level], w.from, w.to, l.elevation, w.thickness, top, holes, w.exterior, null, true, profile);
      if (viewing) {
        // Closed plain slabs, including opening notches. Built once;
        // the view only cross-fades these and the unchanged exterior walls.
        const height = cutHeight(l);
        wall(wallCut[w.level], w.from, w.to, l.elevation, w.thickness, () => height,
          holes, w.exterior, null, false, { ...profile, cutaway: true, limits: null, panels: [] });
      }
      wallProfiles.set(w.id, { panels: profile.panels, elevation: l.elevation });
      if (w.exterior && w.state !== 'ghost') supportingWalls.push({ w, l, outward, dx, dy, panels: profile.panels });
      if (w.exterior && l.elevation > 0 && w.level === first.id) wall(local[w.level], w.from, w.to, 0, w.thickness + 0.12, () => l.elevation, [], false, 'base', false, profile);
      stopLevel();
    }
    const emitGable = (gable, porchEdges, { skipBeam = false } = {}) => {
      const section = sections[gable.section], [x0, y0, x1, y1] = section.rect;
      let carry = null;
      const alongX = section.ridge !== 'y';
      use(section, 'roof', `roof:${sectionIndices[gable.section]}`);
      for (const end of (alongX ? [x0, x1] : [y0, y1])) {
        const axis = alongX ? 0 : 1;
        if (endKind(section, `${section.ridge}${end === section.rect[axis] ? 0 : 1}`) === 'hip') continue;
        // Walls own gable fill wherever a top-level wall already follows it.
        const other = 1 - axis;
        const sharedRake = tracedStreet && b.walls.some(w => {
          if (w.exterior || w.level !== roofLevel(section)?.id || w.kind === 'separator' || w.state === 'ghost') return false;
          const a = roofPoint(section, w.from, true), c = roofPoint(section, w.to, true);
          return Math.max(Math.abs(a[axis] - end), Math.abs(c[axis] - end)) < 1e-4 &&
            Math.max(a[other], c[other]) > section.rect[other] &&
            Math.min(a[other], c[other]) < section.rect[other + 2];
        });
        let released = [[section.rect[other], section.rect[other + 2]]];
        for (const row of porchEdges.filter(r => r.section === section && r.side === `${axis ? 'y' : 'x'}${end === section.rect[axis] ? 0 : 1}` && section.gable_ends?.[r.side])) {
          const rLo = Math.min(row.low, row.fillLow ?? row.low), rHi = Math.max(row.high, row.fillHigh ?? row.high);
          released = released.flatMap(([a,c]) => [[a, Math.min(c,rLo)], [Math.max(a,rHi),c]].filter(([a,c]) => c > a + 1e-8));
        }
        let gableFinish;
        for (const w of b.walls) {
          const spans = ownsGable(w, section, end);
          if (spans === null) continue;
          // A facade split at the plate already defines the finish above it.
          // Recovered gable skin needs the same finish as the carrier wall.
          if (tracedStreet && !gableFinish && w.cladding_split
              && Math.abs(levels[w.level].elevation + w.cladding_split.height_ft - section.plate) < 1e-4) {
            gableFinish = w.faces?.[wallNormal(w).sign > 0 ? 'right' : 'left'];
          }
          released = released.flatMap(([a, c]) => spans.map(([low, high]) => [Math.max(a, low), Math.min(c, high)])
            .filter(([low, high]) => high > low + 1e-8));
        }
        const junctions=(rakeClipFaces.get(section)||[]).filter(f=>f.axis===axis&&f.sign===(end===section.rect[axis]?-1:1));
        if (!released.length && !junctions.length) continue;
        carry ??= gableContacts.get(section) ?? gableEnds(sections, gable.section, (roofLevel(section) || first).elevation + .5);
        const localCarry=section.roof_frame ? Array.from({length:carry.length/3},(_,i)=>
          roofPoint(section,carry.slice(i*3,i*3+3),true)).flat() : carry;
        const rawEndPositions = [];
        for (let i = 0; i < localCarry.length; i += 9) if (Math.abs(localCarry[i + axis] - end) < 1e-4) {
          for (const [low, high] of released) {
            let polygon = [0, 3, 6].map(j => localCarry.slice(i + j, i + j + 3));
            for (const [bound, sign] of [[low, 1], [high, -1]]) {
              const clipped = []; let previous = polygon.at(-1);
              for (const p of polygon) {
                const a = sign * (previous[other] - bound), c = sign * (p[other] - bound);
                if ((a >= 0) !== (c >= 0)) clipped.push(previous.map((v, k) => v + a / (a - c) * (p[k] - v)));
                if (c >= 0) clipped.push(p); previous = p;
              }
              polygon = clipped;
            }
            const world=polygon.map(p=>roofPoint(section,p));
            for (let j = 1; j + 1 < world.length; j++) rawEndPositions.push(...world[0], ...world[j], ...world[j + 1]);
          }
        }
        // A wall normally tucks into the slab by .08 ft. At the sloped cut
        // that clearance can be exposed immediately uphill of the shed skin.
        // Restore only the original gable area above the actual wall panels;
        // the lower end fill owns the area removed from this gable below it.
        const recovered=new Map();
        // Do recovery in the roof frame; wall panels and contact polygons are
        // in building coordinates, while the gable end is roof-local.
        const recoveryCarry=localCarry;
        if (junctions.length) for (const {w,l,panels} of supportingWalls) {
          if (w.level!==(roofLevel(section)||first).id) continue;
          if (ownsGable(w,section,end)===null) continue;
          const from=roofPoint(section,w.from,true),to=roofPoint(section,w.to,true);
          if (Math.abs(from[axis]-to[axis])>1e-5 || Math.abs(from[axis]-end)>w.thickness/2+.01) continue;
          const direction=(to[other]-from[other])/Math.hypot(to[0]-from[0],to[1]-from[1]);
          for (const face of junctions) {
            const span=face.polygon.map(p=>roofPoint(section,p,true)[other]),low=Math.min(...span),high=Math.max(...span);
            for (const [a,c,ta,tc] of panels) {
              const u=from[other]+direction*a,v=from[other]+direction*c;
              const lo=Math.max(low,Math.min(u,v)),hi=Math.min(high,Math.max(u,v));
              if (hi<=lo+1e-6) continue;
              // Wall and roof buffers round in different local frames. Keep
              // their shared boundary disjoint through Float32 conversion.
              const wall=[[u,l.elevation],[v,l.elevation],[v,l.elevation+tc+1e-5],[u,l.elevation+ta+1e-5]];
              if (direction<0) wall.reverse();
              const rect=(lo,hi)=>[[lo,-1e6],[hi,-1e6],[hi,1e6],[lo,1e6]];
              const cutters=[rect(-1e6,lo),rect(hi,1e6),wall,...released.map(([lo,hi])=>rect(lo,hi))];
              const sign=end===section.rect[axis]?-1:1;
              const offset=(from[axis]-end)+(w.footprint?sign*w.thickness/2:0);
              const plane=end+offset;
              if(!recovered.has(plane))recovered.set(plane,[]);
              const covered=recovered.get(plane);
              for (let i=0;i<recoveryCarry.length;i+=9) {
                const tri=[0,3,6].map(j=>recoveryCarry.slice(i+j,i+j+3));
                if (tri.some(p=>Math.abs(p[axis]-end)>1e-4)) continue;
                for (const poly of roofTrianglePieces(tri.map(p=>[p[other],p[2]]),[...cutters,...covered])) {
                  const points=poly.map(([u,v])=>tri[0].map((x,k)=>x+u*(tri[1][k]-x)+v*(tri[2][k]-x)+(k===axis?offset:0)));
                  covered.push(points.map(p=>[p[other],p[2]]));
                  const world=points.map(p=>roofPoint(section,p));
                  for(let j=1;j+1<world.length;j++)rawEndPositions.push(...world[0],...world[j],...world[j+1]);
                }
              }
            }
          }
        }
        const endPositions = clipGableBelowPlate(section, axis, end, rawEndPositions);
        if (!endPositions.length) continue;
        const front = end === (alongX ? x0 : y0);
        // Keep the beam and legs at exposed gables. On traced street plans a
        // cross roof can end inside its storey with a leg on the side wall.
        const beamIsBuried = () => {
          const outline = roofLevel(section)?.outline;
          const probe = section.rect.slice(0, 2);
          probe[axis] = end + (front ? -.01 : .01);
          probe[other] = (section.rect[other] + section.rect[other + 2]) / 2;
          return outline?.length >= 3 && contains(outline, roofPoint(section, probe));
        };
        if (!skipBeam && section.gable_beam === true
          && !(tracedStreet && beamIsBuried())
          && !porchEdges.some(r => r.section === section && r.side === `${axis ? 'y' : 'x'}${front ? 0 : 1}`)) {
          if (tracedStreet) {
            // Bevel the exposed ends of the crossbar where the roof drops
            // below the plate. Clip its profile before extruding so the cut
            // stays closed and the legs can still seat under the flat middle.
            const low = section.rect[other] - .35, high = section.rect[other + 2] + .35;
            const bottom = section.plate - .65, top = section.plate;
            const point = u => alongX ? [end, u] : [u, end];
            let profile = [[low, bottom], [high, bottom], [high, top], [low, top]];
            for (const plane of planes(section)) {
              const underside = u => plane[other] * u + plane[axis] * end + plane[2]
                - Math.abs(plane[axis]) * .35 - ROOF_THICKNESS;
              profile = clipHalf(profile, [low, underside(low)], [high, underside(high)], -1);
            }
            if (profile.length) mesh(local[first.id], panelPrism(profile, point(0),
              alongX ? [0, 1] : [1, 0], .7), mat('trim'));
          } else {
            mesh(local[first.id], alongX
              ? boxRect(end - .35, y0 - .35, end + .35, y1 + .35, section.plate - .65, section.plate)
              : boxRect(x0 - .35, end - .35, x1 + .35, end + .35, section.plate - .65, section.plate), mat('trim'));
          }
          for (const u of alongX ? [y0,y1] : [x0,x1]) mesh(local[first.id], alongX
            ? boxRect(end - .3, u - .3, end + .3, u + .3, first.elevation, section.plate - .65)
            : boxRect(u - .3, end - .3, u + .3, end + .3, first.elevation, section.plate - .65), mat('trim'));
        }
        const gableSiding = () => mat('siding', null, gableFinish);
        // A floor or roof with its own siding wears it on its gable ends too.
        const ownSiding = !tracedStreet && (section.materials?.siding || roofLevel(section)?.materials?.siding);
        if (ownSiding) gableFinish = surfaceRef('siding', roofLevel(section), section.materials?.siding);
        const accentSiding = tracedStreet && surfaceRef('siding', roofLevel(section), section.materials?.siding || gableFinish);
        if (accentSiding?.accent || accentSiding?.part) gableFinish = accentSiding;
        const holes = (b.openings || []).filter(o => o.section === section.id && o.gable === (front ? 'front' : 'rear'));
        if (holes.length) {
          const from = alongX ? [end, front ? y1 : y0] : [front ? x0 : x1, end];
          const to = alongX ? [end, front ? y0 : y1] : [front ? x1 : x0, end];
          const other = 1 - axis, direction = Math.sign(to[other] - from[other]);
          // This separate windowed gable extrusion must sit under the roof
          // shell; its top cap previously lay directly on the rake surface.
          const top = u => Math.max(0, roofHeight(...roofPoint(section,[from[0] + (alongX ? 0 : direction * u), from[1] + (alongX ? direction * u : 0)])) - section.plate - ROOF_THICKNESS);
          const openings = holes.map(o => opening(o, (o[alongX ? 'y' : 'x'] - from[other]) * direction));
          for (const [low, high] of released) {
            const a = (direction > 0 ? low : high) - from[other], c = (direction > 0 ? high : low) - from[other];
            const start = a * direction, finish = c * direction;
            const point = u => roofPoint(section,from.map((v, k) => k === other ? v + direction * u : v));
            const holes = openings.filter(o => o.u1 > start && o.u0 < finish)
              .map(o => ({ ...o, u0: Math.max(o.u0, start) - start, u1: Math.min(o.u1, finish) - start }));
            wall(local.gableFull, point(start), point(finish), section.plate, .5, u => top(u + start), holes, true,
              null, true, {...(sharedRake ? {bakePart:'gable-skin',gableRake:section} : {}),
                ...(ownSiding || accentSiding?.accent || accentSiding?.part ? {wallMaterial:gableSiding()} : {})});
            wall(local.gableCut, point(start), point(finish), section.plate, .5, u => Math.min(8, top(u + start)), holes.filter(o => o.v1 <= 8), true,
              ...(ownSiding ? [null, true, {wallMaterial:gableSiding()}] : []));
          }
          const base = [];
          for (let i = 0; i < endPositions.length; i += 9) {
            const triangle = endPositions.slice(i, i + 9);
            if ([2, 5, 8].every(j => triangle[j] <= section.plate + 1e-5)) base.push(...triangle);
          }
          if (base.length) for (const group of [local.gableFull, local.gableCut]) {
            const skin = mesh(group, roofGeometry(base), ownSiding || accentSiding?.accent || accentSiding?.part ? gableSiding() : mat('siding'));
            if (sharedRake) skin.userData.bakePart = 'gable-skin';
          }
        } else {
          const skin = mesh(local.gableFull, roofGeometry(endPositions), gableSiding());
          if (sharedRake) skin.userData.bakePart = 'gable-skin';
          // Clip each triangle to the same eight-foot cutaway used by P0.
          const cut = [];
          for (let i = 0; i < endPositions.length; i += 9) {
            const poly = [0, 3, 6].map(j => endPositions.slice(i + j, i + j + 3)), clipped = [], ceiling = section.plate + 8;
            let previous = poly.at(-1);
            for (const point of poly) {
              if ((previous[2] <= ceiling) !== (point[2] <= ceiling)) {
                const f = (ceiling - previous[2]) / (point[2] - previous[2]);
                clipped.push(previous.map((v, k) => v + f * (point[k] - v)));
              }
              if (point[2] <= ceiling) clipped.push(point);
              previous = point;
            }
            for (let j = 1; j + 1 < clipped.length; j++) cut.push(...clipped[0], ...clipped[j], ...clipped[j + 1]);
          }
          if (cut.length) mesh(local.gableCut, roofGeometry(cut), gableSiding());
        }
      }
    };
    const mergeParts = parts => {
      if (!parts.length) return null;
      const plain = parts.map(g => g.index ? g.toNonIndexed() : g);
      const result = mergeGeometries(plain);
      for (const g of new Set([...parts, ...plain])) g.dispose();
      return result;
    };
    if (openingWalls && !patch) {
      if (gableSections?.size) {
        const patchPorchEdges = porchRoofEdges(b, allSections);
        for (const gable of envelope.gables) {
          if (gableSections.has(sections[gable.section].id)) emitGable(gable, patchPorchEdges, { skipBeam: true });
        }
      }
      drawAnchors();
      // Doorway floor transitions are owned by the opening, too.
      for (const o of b.openings || []) if (openingWalls.has(o.wall)) {
        use(o, 'opening', o.id);
        for (const step of doorwaySteps(b, o)) mesh(local[step.level], polygon(step.polygon, step.bottom, step.top),
          mat('floor', levels[step.level], step.room.floor_material), null, null,
          surfaceRef('floor', levels[step.level], step.room.floor_material));
      }
      buildKitchens();
      registerRecords();
      for(const kitchen of kitchenBatches)kitchen.merge();
      for (const g of mergeGroups) batch(g, { perPiece: !!editableLevel && g.userData.levelKey === editableLevel });
      materials.set('ghostEdges', ghostEdges); materials.set('pick', pickMaterial);
      return { root, groups, pieces, pieceBounds, pickObjects, materials, openingRoofContexts, pendingFireplaceModels, pendingOpenings,
        ready: Promise.all(pendingModels).then(() => Promise.all([...materials.values()].map(m => m.userData.ready))) };
    }
    // Retain the actual envelope geometry for diagnostics after it is merged.
    roofSurfaces.set(b.id, { sections: allSections, positions: allEnvelope.positions, section: allEnvelope.section, side: allEnvelope.side, edge: allEnvelope.edge });
    for (const {zone,panels} of solarZones(b,allEnvelope)) {
      if (patch && !patch.owners.has(zone.id)) continue;
      const roofGroup = zone.roof !== undefined && roofGroups.find(g => g.supported && g.sections.some(s => (s.roof || s.id) === zone.roof))?.group || local.roof;
      const positions=[];
      for(const rect of panels){const corners=solarRect(rect).map(p=>solarPoint(zone.plane,p,.15));
        for(const i of [0,1,2,0,2,3])positions.push(...corners[i]);}
      // A zero-count zone remains selectable and resizable in the editor.
      use(zone,'solar_zone',zone.id);
      if(positions.length)mesh(roofGroup,roofGeometry(positions),plain('solar_panel','#285888'));
      else if(showAnchors){const p=solarRect(zone.rect).map(p=>solarPoint(zone.plane,p,.15)),empty=[];
        for(const i of [0,1,2,0,2,3])empty.push(...p[i]);
        activePiece.editorOverlay = true;
        const object=markEditorOverlay(mesh(roofGroup,roofGeometry(empty),plain('solar_zone','#285888'))); object.material.transparent=true; object.material.opacity=.2;}
    }
    porches = allPorches(b);
    const porchEdges = porchRoofEdges(b, allSections, { fitPosts: tracedStreet });
    postGeometry.screenRows = nextPorches => {
      const grouped = new Map();
      for (const r of porchRoofEdges({ ...b, porches: nextPorches }, allSections)) {
        if (!grouped.has(r.porch)) grouped.set(r.porch, []);
        grouped.get(r.porch).push([r.section.id, r.side, r.line, r.along, r.slope, r.beamLow, r.beamHigh, r.fillLow, r.fillHigh]);
      }
      return grouped;
    };
    porchRoom = po => matchingPorchRoom(b, po, first.id);
    // Hoisted for opening-only kitchens; shared with both fireplace builders.
    // boxFit selects a uniform floor-based fit without changing fireplace fit.
    function buildFireplaceModel({ body, parsed, fp, frame, floor, fpSeed, fpGroup, bakePrefix, fireboxMat, boxFit=null, boxFitFrontMin=null, boxFitTopMin=null, boxFitRestOn=null, modelPart='fireplace', modelId='', routeModelGeometry=null, partFinish=null }) {
      const { hasFirebox, fbW, fbH, fbD, fbBot, fpMatrix } = body;
      if (!parsed.model || !hasFirebox) return;
      const phGeo = boxFit ? bakeMatrix(boxGeometry(fbW,fbH,fbD).translate(0,fbH/2,fbD/2),boxFit)
        : boxGeometry(fbW, fbH, Math.min(fbD, 0.1))
          .translate(0, fbBot + fbH / 2, -fbD + Math.min(fbD, 0.1) / 2).applyMatrix4(fpMatrix);
      const placeholders=[];
      const addPlaceholder=(geometry,slot='model')=>{
        const object=mesh(fpGroup,geometry,slot==='red'?plain('error',twinDanger):fireboxMat,null,fpSeed,null,`${bakePrefix}-${slot==='red'?'red':'model'}`);
        object.userData.pendingImport=true;placeholders.push(object);
        if(boxFit)tagPart(object,modelPart);
      };
      if(boxFit&&routeModelGeometry)routeModelGeometry(phGeo,addPlaceholder);else addPlaceholder(phGeo);
      const placeholder=placeholders[0];
      const fpData = activePiece;
      const fpKey = `${b.id}:${fpData.pieceId}`;
      const pendingKey=fpKey+modelId;
      const copyKey = modelId ? pendingKey : ownerKey(fpData);
      const target = {
        root, fpGroup, pieces, pieceBounds, pickObjects, roofSurfaces, fireplaceModelFrames,
        onLoaded: onFireplaceModelLoaded, adopted: false,
      };
      let ownerMap = pendingFireplaceModels;
      let installed = false;
      let cancelled = false;
      const clearPending = () => {
        if (ownerMap?.get(pendingKey) === pendingEntry) ownerMap.delete(pendingKey);
      };
      const pendingEntry = {
        key: pendingKey,
        ownerKey: fpKey,
        group: fpGroup,
        adopt(liveModel, liveGroup, liveOnLoaded) {
          if (installed || cancelled) return;
          clearPending();
          target.root = liveModel.root;
          target.fpGroup = liveGroup;
          target.pieces = liveModel.pieces;
          target.pieceBounds = liveModel.pieceBounds;
          target.pickObjects = liveModel.pickObjects;
          target.roofSurfaces = liveModel.roofSurfaces;
          target.fireplaceModelFrames = (liveModel.fireplaceModelFrames ||= new Map());
          if (liveOnLoaded !== undefined) target.onLoaded = liveOnLoaded;
          target.adopted = true;
          liveModel.pendingFireplaceModels ||= new Map();
          const prev = liveModel.pendingFireplaceModels.get(pendingKey);
          if (prev && prev !== pendingEntry) prev.cancel?.();
          ownerMap = liveModel.pendingFireplaceModels;
          ownerMap.set(pendingKey, pendingEntry);
        },
        cancel() {
          cancelled = true;
          clearPending();
        },
        setOnLoaded(fn) { target.onLoaded = fn; },
      };
      ownerMap.set(pendingKey, pendingEntry);
      const install = (source, late = false) => {
        if (!source) {
          if (late || cancelled || target.root.userData.disposed || placeholder?.userData.disposed
              || !modelAssetKey(parsed.model, modelKit)?.model) {
            clearPending();
          }
          return;
        }
        if (installed || cancelled || target.root.userData.disposed || placeholder?.userData.disposed) {
          clearPending();
          disposeObject(source);
          return;
        }
        installed = true;
        clearPending();
        const objects = target.pieces.get(fpKey);
        for(const livePlaceholder of placeholders)if (objects?.includes(livePlaceholder)&&livePlaceholder.parent) {
          livePlaceholder.removeFromParent(); livePlaceholder.geometry.dispose();
          objects.splice(objects.indexOf(livePlaceholder), 1);
          if(boxFit)for(const parts of new Set([records.get(fpKey)?.partObjects,target.pickObjects.get(fpKey)?.userData.partObjects])){
            const i=parts?.findIndex(p=>p.object===livePlaceholder);if(i>=0)parts.splice(i,1);
          }
        }
        applyPartMaterials(source, source.userData.modelRecord, fp.model_materials || {}, modelKit);
        const record = source.userData.modelRecord || {};
        const finishFor=(object,slot)=>{
          if(slot==='red')return plain('error',twinDanger);
          if(partFinish){
            const key=object.userData.partKey,part=record.parts?.find(p=>p.key===key);
            const look=part&&resolvePart(part,record.materials,fp.model_materials).material;
            if(partFinish[look])return partFinish[look]();
          }
          return object.material;
        };
        const size = record.size || source.userData.modelSize || source.levels?.[0]?.object?.userData?.modelSize;
        const modelFrame = size && size !== record.size ? { ...record, size } : record;
        // Fire anchors and back mounts use the full normalised copy
        // frame, rather than the jamb-centred frame of wall openings.
        const fitted = new THREE.Group(); fitted.add(normaliseModel(source));
        const innerBox = new THREE.Box3().setFromObject(fitted.children[0]);
        const copySize = innerBox.getSize(new THREE.Vector3()).toArray();
        if (!(copySize[0] > 0 && copySize[1] > 0)) throw new Error('The opening model needs width and height.');
        const placed = !boxFit && fireplaceModelPlacement(b, base, floor, frame, parsed, modelFrame, {
          fbHeightFt: fbH,
          copySizeMeters: copySize,
        });
        if(boxFit){
          const fit=runModelPlacement(innerBox,modelFrame,{width:fbW,height:fbH,depth:fbD,frontMin:boxFitFrontMin,topMin:boxFitTopMin,restOn:boxFitRestOn});
          fitted.scale.setScalar(fit.scale);
          fitted.quaternion.copy(fit.quaternion);
          fitted.position.copy(fit.position);
          fitted.applyMatrix4(boxFit);
        } else if (placed) {
          fitted.scale.set(...placed.feetScale);
          fitted.quaternion.copy(placed.local.quaternion);
          fitted.position.copy(placed.feetPosition);
          target.fireplaceModelFrames.set(fpKey, { frame: modelFrame, transform: placed.world });
        } else {
          const sx = fbW / copySize[0], sy = fbH / copySize[1];
          fitted.scale.set(sx, sy, Math.min(sx, sy, fbD / Math.max(.00001, copySize[2])));
          fitted.position.set(0, fbBot, -fbD + (copySize[2] * fitted.scale.z) / 2);
          fitted.applyMatrix4(fpMatrix);
        }
        fitted.updateMatrixWorld(true);
        if(boxFit&&source.isLOD&&routeModelGeometry){
          // Keep the LOD wrapper/distance policy. Fit-colour each retained
          // mesh in its own frame rather than flattening all LOD levels.
          const leaves=[];fitted.traverse(o=>{if(o.isMesh)leaves.push(o);});
          const oldGeometries=new Set();
          for(const object of leaves){
            const original=object.geometry,geometry=bakeMatrix(original.clone(),object.matrixWorld);
            oldGeometries.add(original);
            const inverse=object.matrixWorld.clone().invert(),parent=object.parent;
            routeModelGeometry(geometry,(g,slot)=>{
              const leaf=object.clone(false);leaf.geometry=bakeMatrix(g,inverse);
              leaf.material=finishFor(object,slot);
              leaf.userData.bakePart=`${bakePrefix}-${slot==='red'?'red':'model'}`;
              parent.add(leaf);
            });
            object.removeFromParent();
          }
          for(const geometry of oldGeometries)geometry.dispose();
          fitted.updateMatrixWorld(true);
        }
        const liveGroup = target.fpGroup;
        if (target.adopted) {
          const addAdopted = (geometry, matOrArr, retained = null, bakePart = null) => {
            const obj = retained || addMesh(liveGroup, geometry, fpData.ghost ? ghost : matOrArr);
            if (fpData.ghost) markEditorOverlay(obj);
            Object.assign(obj.userData, fpData);
            obj.userData.part = modelPart;
            if(bakePart)obj.userData.bakePart=bakePart;
            else if(boxFit&&!obj.userData.bakePart)obj.userData.bakePart=`${bakePrefix}-model`;
            if (geometry.userData.partKey) obj.userData.partKey = geometry.userData.partKey;
            if (!target.pieces.has(fpKey)) target.pieces.set(fpKey, []);
            const list = target.pieces.get(fpKey);
            list.push(obj);
            Object.defineProperty(obj.userData, 'pieceObjects', { value: list, configurable: true });
            const proxy = target.pickObjects.get(fpKey);
            if (proxy) {
              if (!proxy.userData.partObjects) Object.defineProperty(proxy.userData, 'partObjects', { value: [], configurable: true });
              proxy.userData.partObjects.push({ object: obj, group: obj.parent });
            }
            return obj;
          };
          if (source.isLOD) {
            liveGroup.add(fitted); fitted.updateWorldMatrix(true, true);
            fitted.traverse(o => { if (o.isMesh && o.userData.partKey) o.geometry.userData.partKey = o.userData.partKey; });
            fitted.traverse(object => { if (object.isMesh) addAdopted(object.geometry, object.material, object); });
            target.pieces.touch();
            if (late) writeWeatherOpen(fitted, createSkyCover(plan, target.roofSurfaces));
          } else {
            fitted.traverse(object => {
              if (object.isMesh) {
                const geometry = bakeMatrix(object.geometry.clone(), object.matrixWorld);
                geometry.userData.partKey = object.userData.partKey;
                if(routeModelGeometry)routeModelGeometry(geometry,(g,slot)=>addAdopted(g,finishFor(object,slot),null,`${bakePrefix}-${slot==='red'?'red':'model'}`));
                else addAdopted(geometry, object.material);
              }
            });
            const geometries = new Set(); fitted.traverse(o => { if (o.geometry) geometries.add(o.geometry); }); geometries.forEach(g => g.dispose());
            target.pieces.touch();
            batch(liveGroup, { perPiece: !!editableLevel && liveGroup.userData.levelKey === editableLevel });
            if (late) writeWeatherOpen(liveGroup, createSkyCover(plan, target.roofSurfaces));
          }
        } else {
          const saved = activePiece; activePiece = fpData;
          if (source.isLOD) {
            retainLod(liveGroup, fitted, boxFit?modelPart:null); activePiece = saved; registerRecords();
            if (late) writeWeatherOpen(fitted, createSkyCover(plan, target.roofSurfaces));
          } else {
            fitted.traverse(object => {
              if (object.isMesh) {
                const geometry = bakeMatrix(object.geometry.clone(), object.matrixWorld);
                geometry.userData.partKey = object.userData.partKey;
                if(routeModelGeometry)routeModelGeometry(geometry,(g,slot)=>tagPart(mesh(liveGroup,g,finishFor(object,slot),null,fpSeed,null,`${bakePrefix}-${slot==='red'?'red':'model'}`),modelPart));
                else tagPart(mesh(liveGroup, geometry, object.material, null, fpSeed), modelPart);
              }
            });
            activePiece = saved;
            const geometries = new Set(); fitted.traverse(o => { if (o.geometry) geometries.add(o.geometry); }); geometries.forEach(g => g.dispose());
            registerRecords();
            batch(liveGroup, { perPiece: !!editableLevel && liveGroup.userData.levelKey === editableLevel });
            if (late) writeWeatherOpen(liveGroup, createSkyCover(plan, target.roofSurfaces));
          }
        }
        if (placed && late) target.onLoaded?.(fpKey, { frame: modelFrame, transform: placed.world });
      };
      const onModelFailure = () => {
        clearPending();
        onAssetFailure();
      };
      const look = lookSet?.keyFor(copyKey);
      if (!hostFaces && sourceModels) pendingModels.push(loadModel(parsed.model, modelKit, source => install(source, true), {
        tier: modelTier, editor: !viewing, look: partFinish ? null : look, onFailure: onModelFailure,
      }).then(source => install(source), () => { clearPending(); }));
    }
    for (const [index, po] of porches.entries()) {
      if (porchSides(po).type === 'open') continue;
      const pid = po.id || (po === b.porch ? 'porch' : `porch:${index}`);
      porchesWithSides.add(`${b.id}:${pid}`);
      const rm = po.polygon?.length >= 3 ? porchRoom(po) : null;
      if (rm?.id) porchesWithSides.add(`${b.id}:${rm.id}`);
    }
    const coverOverPorch = (porch, coverPoly, coverZ) =>
      coverZ > porch.floorZ + .5 && coverZ <= porch.levelLine + 2 && polygonsOverlap(porch.polygon, coverPoly);
    const porchOwnsCover = (porch, coverPoly, coverZ) =>
      !['ghost', 'proposal'].includes(porch.state) && flatCeilingOn(porch) && coverOverPorch(porch, coverPoly, coverZ);
    const flatCeilingPorches = [];
    for (const r of b.rooms || []) {
      if (r.kind !== 'porch' || !flatCeilingOn(r)) continue;
      const level = levels[r.level];
      if (!level || !(r.polygon?.length >= 3)) continue;
      const porch = porches.find(po => po.polygon && porchRoom(po) === r);
      const floorZ = porch ? (porch.floor ?? level.elevation) + (r.floor_offset_ft || 0) : roomFloor(level, r);
      flatCeilingPorches.push({ state: r.state, flat_ceiling: r.flat_ceiling, polygon: r.polygon, floorZ, levelLine: level.elevation + level.ceiling });
    }
    for (const po of porches) {
      if (!(po.polygon?.length >= 3) || !flatCeilingOn(po) || porchRoom(po)) continue;
      const level = levels[po.level || first.id] || first;
      flatCeilingPorches.push({ state: po.state, flat_ceiling: po.flat_ceiling, polygon: po.polygon, floorZ: po.floor ?? level.elevation, levelLine: level.elevation + level.ceiling });
    }
    for (const {sections, indices, roofLayers, visibleRoof, assembly = roofLayers, assemblyCutters = allSections, exclude, roofSidePlanes, roofIdentity, supported, group: roofGroup} of roofGroups) {
    const removed = assembly.removed?.some(pieces => pieces.length) ? roofRemovedPolygons(sections, assembly) : [];
    const boxSection = supported ? sections[sections.length - 1] : null;
    const boxRecord = boxSection ? b.roofs?.find(r => r.id === (boxSection.roof || boxSection.id)) || boxSection : null;
    const boxThickness = boxSection?.thickness_ft ?? ROOF_THICKNESS;
    const rawSlabBottomAt = (x, y) => {
      const z = heightAt(sections, x, y);
      return z === null ? null : z - boxThickness;
    };
    const supportWallFaceAt = (x, y, out) => {
      let best = 0;
      for (const { w, dx, dy } of supportingWalls) {
        if (!w.footprint?.length) continue;
        const len = Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1]);
        if (!(len > 1e-6)) continue;
        if (out && Math.abs(dx * out[0] + dy * out[1]) > 0.25) continue;
        const ux = (x - w.from[0]) * dx + (y - w.from[1]) * dy;
        const dist = Math.abs((x - w.from[0]) * dy - (y - w.from[1]) * dx);
        if (dist > (w.thickness || 0.5) / 2 + 0.15 || ux < -0.25 || ux > len + 0.25) continue;
        const proj = Math.max(...w.footprint.map(p => (p[0] - x) * out[0] + (p[1] - y) * out[1]));
        if (proj > best && proj <= (w.thickness || 0.5) + 0.1) best = proj;
      }
      return best;
    };
    const underShape = boxSection ? authoredRoofShape(boxRecord, boxSection) : null;
    const prepared = underShape ? prepareUnderside(underShape, {
      THREE, slabBottomAt: rawSlabBottomAt, wallFaceAt: supportWallFaceAt, recordEdges: boxRecord.edges,
    }) : null;
    const activeSupported = supported && !['ghost', 'proposal'].includes(boxSection?.state)
      && !['ghost', 'proposal'].includes(boxRecord?.state);
    let coverPoly = null;
    if (prepared?.hasFlat) {
      supportedCeilings.set(boxSection.roof || boxSection.id, prepared.ceilingZ);
      if (activeSupported && Number.isFinite(prepared.ceilingZ) && prepared.drawnPoly?.length >= 3) {
        coverPoly = prepared.drawnPoly.map(p => roofPoint(underShape, p));
        const coverPositions = [];
        for (const idx of THREE.ShapeUtils.triangulateShape(coverPoly.map(p => new THREE.Vector2(p[0], p[1])), [])) {
          for (const k of idx) coverPositions.push(coverPoly[k][0], coverPoly[k][1], prepared.ceilingZ);
        }
        supportedFlatCovers.push({
          poly: coverPoly,
          ceilingZ: prepared.ceilingZ,
          group: roofGroup,
          positions: coverPositions,
          offset: 0,
        });
      }
    } else if (activeSupported && roofLayers.positions.length) {
      supportedRoofUndersides.push({
        group: roofGroup,
        plate: boxSection?.plate ?? Infinity,
        positions: Array.from(roofLayers.positions, (v, i) => i % 3 === 2 ? v - boxThickness : v),
      });
    }
    const roofTopUvPlanes = roofUvPlanes(roofLayers.positions);
    for (let index = 0; index < sections.length; index++) {
      yield 'roof-section';
      const section = sections[index], positions = [];
      if (patch && !patch.roofs?.has(section.id)) continue;
      const extended = supported
        ? allSections[indices[index]].rect.some((v,k) => v !== authoredSections[indices[index]].rect[k])
        : allSections[indices[index]] !== authoredSections[indices[index]];
      // Shell/fascia follow both kinds of slab cut; shared parts below the
      // roof use only the non-mitre removals collected from the assembly.
      const joined = extended || !!roofLayers.removed?.[index]?.length || !!roofLayers.mitreRemoved?.[index]?.length;
      const thickness = supported ? section.thickness_ft ?? ROOF_THICKNESS : ROOF_THICKNESS;
      const bare = supported && section.fascia === false;
      const supRec = supported ? (b.roofs?.find(r => r.id === (section.roof || section.id)) || section) : null;
      const supUnder = supRec?.underside ?? section.underside;
      const supEnds = supRec?.ends ?? section.ends;
      const flatDrop = supUnder?.kind === 'flat' && Number.isFinite(supUnder.drop_ft) ? Math.max(0, Math.min(3, supUnder.drop_ft)) : 0;
      const coplanarFlatUnderside = supported && supUnder?.kind === 'flat' && flatDrop === 0
        && ((section.kind || supRec?.kind) === 'flat' || !(section.pitch || 0));
      // Only an end that draws its own frame replaces the default rake board,
      // and only a box closed on every side hides the slab's underside.
      const framedEndAt = (a, c, axis, sign) => !!prepared && prepared.isFramedShedEnd.some((framed, i) => {
        if (!framed || prepared.outs[i][axis] * sign < 0.99) return false;
        const p = prepared.drawnPoly[i], q = prepared.drawnPoly[(i + 1) % prepared.n], along = 1 - axis;
        const lo = Math.min(p[along], q[along]) - 1e-3, hi = Math.max(p[along], q[along]) + 1e-3;
        return [a, c].every(v => Math.abs(v[axis] - p[axis]) < 1e-3 && v[along] >= lo && v[along] <= hi);
      });
      const fullyClosedShedBox = !!prepared?.hasFlat && !prepared.hasAnyOpenEnd && (section.kind || supRec?.kind) === 'shed';
      use(section, 'roof', `roof:${indices[index]}`);
      const finishes = new Map(), triangleFinishes = [];
      for (let t = 0; t < roofLayers.section.length; t++) if (roofLayers.section[t] === index) {
        const ref = roofRef(section, roofLayers.edge[t]), key = JSON.stringify([ref, ref.uv ? roofLayers.edge[t] : null]);
        if (!finishes.has(key)) finishes.set(key, { ref, positions: [], stitching: [], edge: roofLayers.edge[t],
          material: mat('roof', roofLevel(section), ref) });
        const finish = finishes.get(key), triangle = Array.from(roofLayers.positions.slice(t*9,t*9+9));
        finish.positions.push(...triangle); positions.push(...triangle); triangleFinishes.push(finish);
      }
      const planePart = edge => `roof-plane:${section.roof || section.id || indices[index]}:${edge}`;
      const boxed = !coplanarFlatUnderside && bare && finishes.size === 1 && positions.length === 18
        && [0,3,6,9,12,15].every(i => {
          const r=roofBounds(section.roof_frame?{...section,roof_frame:null}:section);
          const p=section.roof_frame?roofPoint(section,positions.slice(i,i+2),true):positions.slice(i,i+2);
          return [0,1].every(axis => Math.min(Math.abs(p[axis]-r[axis]),Math.abs(p[axis]-r[axis+2]))<1e-5);
        });
      if (boxed) {
        const {origin,outward,tangent,width,depth}=supportFrame(section), slope=(section.pitch||0)/12;
        const geometry=new THREE.BoxGeometry(width,thickness,depth), p=geometry.attributes.position;
        for(let i=0;i<p.count;i++)p.setY(i,p.getY(i)-slope*p.getZ(i));
        geometry.computeVertexNormals();
        const frame=new THREE.Matrix4().makeBasis(new THREE.Vector3(tangent[0],0,-tangent[1]),
          new THREE.Vector3(0,1,0),new THREE.Vector3(outward[0],0,-outward[1])).setPosition(origin[0],0,-origin[1]);
        geometry.translate(0,section.plate+depth*slope/2-thickness/2,depth/2).applyMatrix4(frame);
        const finish=finishes.values().next().value;
        mesh(roofGroup,geometry,finish.material,null,null,finish.ref,planePart(finish.edge));
      } else for (const finish of finishes.values()) if (finish.positions.length)
        mesh(roofGroup, roofGeometry(finish.positions, false, roofTopUvPlanes), finish.material, null, null, finish.ref, planePart(finish.edge));
      const authored = authoredSections[indices[index]], block = authored.block || authored.rect;
      // Editor only: the live house view and wall panels never show the check marker (user,
      // 2026-11-14: "no idea why it shows on the panel").
      if (!viewing && positions.length && !section.dormer_of
          && authored.rect.every((v, i) => Math.abs(v - block[i]) <= 1)
          && Array.isArray(b.roof?.flags) && b.roof.flags.some(flag => Array.isArray(flag?.block_rect)
            && flag.block_rect.length === 4 && typeof flag.text === 'string'
            && flag.block_rect.every((v, i) => Number.isFinite(v) && Math.abs(v - block[i]) <= 1))) {
        // The shared needs-checking outline keeps the settled roof and its
        // existing pick proxy, so tapping it opens the normal roof card.
        const geometry = roofGeometry(positions);
        const marker = new THREE.LineSegments(new THREE.EdgesGeometry(geometry), ghostEdges);
        geometry.dispose();
        Object.assign(marker.userData, activePiece);
        marker.computeLineDistances(); roofGroup.add(markEditorOverlay(marker));
        // Roof check outlines belong to the same replaceable owner as their
        // shell. Keep them in its registry so a patch removes the old line.
        pieces.get(`${b.id}:${activePiece.pieceId}`).push(marker);
      }
      const underside = [], edges = new Map(), trim = [];
      const below = p => [p[0], p[1], p[2] - thickness];
      const edgeKey = (a, c) => [a, c].map(p => p.map(v => Math.round(v * 1e6)).join(',')).sort().join(':');
      const band = (a, c, output, depth = thickness) => {
        const low = p => [p[0], p[1], p[2] - depth];
        // Triangle edges run counter-clockwise above, so this faces out.
        output.push(...a, ...low(a), ...low(c), ...a, ...low(c), ...c);
      };
      for (let t = 0; t < positions.length; t += 9) {
        const triangle = [0, 3, 6].map(i => positions.slice(t + i, t + i + 3));
        underside.push(...below(triangle[0]), ...below(triangle[2]), ...below(triangle[1]));
        for (let i = 0; i < 3; i++) {
          const a = triangle[i], c = triangle[(i + 1) % 3], key = edgeKey(a, c);
          if (edges.has(key)) edges.delete(key); else edges.set(key, [a, c, triangleFinishes[t/9], triangle]);
        }
      }
      // Convex cuts can leave a long triangle edge opposite several shorter
      // edges. Split those T junctions before cancelling shared shell edges;
      // otherwise triangulation seams incorrectly acquire thickness bands.
      if (joined) splitRoofEdges(edges, edgeKey);
      // The opening is closed by the dormer's inward wall. A thickness band
      // here would face into that wall and z-fight its bottom quarter foot.
      // Use the same opening cells as the skin cutter, including intersections
      // with the parent slope; never suppress the parent's outer perimeter.
      const openingEdges = [...(dormerParentsBySection || [])].flatMap(([d, parents]) =>
        parents.includes(allSections[indices[index]]) ? dormerOpeningPolygons(d, [allSections[indices[index]]])
          .flatMap(poly => poly.map((p, i) => [p, poly[(i + 1) % poly.length]])) : []);
      const openingBounds = openingEdges.length ? roofBounds(section.roof_frame ? {...section, roof_frame:null} : section) : null;
      const onOpening = (a, c) => {
        if (!openingEdges.length) return false;
        const local = [a,c].map(p => roofPoint(section,p,true));
        if ([0,1].some(axis => [openingBounds[axis],openingBounds[axis+2]].some(end => local.every(p => Math.abs(p[axis]-end)<1e-5)))) return false;
        return [a,c,a.map((v,k)=>(v+c[k])/2)].every(p => openingEdges.some(([u,v]) => {
          const dx=v[0]-u[0],dy=v[1]-u[1],length=Math.hypot(dx,dy);
          return length>1e-8 && Math.abs(dx*(p[1]-u[1])-dy*(p[0]-u[0]))<1e-5*length
            && (p[0]-u[0])*(p[0]-v[0])+(p[1]-u[1])*(p[1]-v[1])<1e-5*length;
        }));
      };
      for (const [a, c, finish, triangle] of edges.values()) {
        const identity = JSON.stringify([finish.material.uuid,finish.ref.uv || null]);
        const shared = sections.some((other,j) => j !== index && roofSidePlanes[j].some(plane => {
          if (roofIdentity({section:j,edge:plane.edge}) === identity
              || !triangle.every(p => Math.abs(plane[0]*p[0]+plane[1]*p[1]+plane[2]-p[2]) < 1e-5)) return false;
          const r = roofBounds(other);
          return [a,c,a.map((v,i)=>(v+c[i])/2)].every(p => p[0] >= r[0]-1e-5 && p[0] <= r[2]+1e-5
            && p[1] >= r[1]-1e-5 && p[1] <= r[3]+1e-5
            && Math.abs(Math.min(...roofSidePlanes[j].map(q=>q[0]*p[0]+q[1]*p[1]+q[2]))-p[2]) < 1e-5);
        }));
        // A shared coplanar material seam has no exposed thickness. Two bands
        // here would occupy the same plane (and fight for double-sided looks).
        let valley = false;
        if (!shared && joined) {
          const r = roofBounds(section.roof_frame ? {...section,roof_frame:null} : section);
          const localEdge = section.roof_frame ? [a,c].map(p=>roofPoint(section,p,true)) : [a,c];
          const perimeter = [0,1].some(axis => [r[axis],r[axis+2]].some(end => localEdge.every(p=>Math.abs(p[axis]-end)<1e-5)));
          valley = (!perimeter || extended) && roofValleyEdge(section, a, c, allSections, extended ? 1e-5 : 0);
        }
        if (!shared && !valley && !onOpening(a,c)) band(a, c, finish.stitching);
      }
      const dormerParents = dormerParentsBySection ? dormerParentsBySection.get(allSections[indices[index]]) : null;
      // The skin is already trimmed at the parent's top. Its underside must
      // reach the parent's underside at the opening, rather than stop .25 ft
      // above it and expose an attic slot along their sloping intersection.
      const drawnUnderside = outsideFlatRooms(underside, section);
      if (!boxed && !coplanarFlatUnderside && (!fullyClosedShedBox || extended) && drawnUnderside.length) mesh(roofGroup, roofGeometry(drawnUnderside), bare ? mat('roof', roofLevel(section), roofRef(section)) : kindMat('soffit', section), null, null, bare ? roofRef(section) : kindRef('soffit', section), dormerParents ? 'dormer-underside' : bare ? planePart(finishes.values().next().value?.edge) : '');
      // These outward-facing shell edges are the visible covering thickness.
      for (const finish of finishes.values()) if (!boxed && finish.stitching.length) {
        const stitching = outsideFlatRooms(dormerParents ? clipTrianglesAboveSections(finish.stitching, dormerParents) : finish.stitching, section);
        if (stitching.length) {
          // Reserve traversal order while the later ceilings determine overlap.
          const slot = new THREE.Object3D(); roofGroup.add(slot);
          pendingStitching.push({ group: roofGroup, slot, positions: stitching,
            material: finish.material, ref: finish.ref, part: planePart(finish.edge), surface: activeSurface, piece: activePiece });
        }
      }
      // Only exposed section perimeters receive fascia / rake boards. Face
      // intersections and triangulation edges never grow decorative trim.
      const rect = roofBounds(section.roof_frame ? {...section, roof_frame:null} : section);
      const grownSupported = supported && extended;
      const highAxis = section.low_side?.[0] === 'x' ? 0 : 1;
      const highSign = section.low_side?.[1] === '0' ? 1 : -1;
      const highEnd = rect[highAxis + (highSign > 0 ? 2 : 0)];
      const highCuts=section.kind==='shed'&&!supported ? sections.flatMap(higher=>higher===section?[]:
        shedRakeHighCuts(section,higher,rakeClipFaces.get(higher)||[],false)) : [];
      const trimBounds = roofBounds(section);
      const trimCovers = !supported && !bare ? sections.filter(other => {
        if (other === section) return false;
        const bounds = roofBounds(other);
        return [0, 1].every(axis => bounds[axis] <= trimBounds[axis + 2] + FASCIA.proudFt
          && bounds[axis + 2] >= trimBounds[axis] - FASCIA.proudFt);
      }) : [];
      // Keep authored perimeter trim except the buried high edge. Add only the
      // new rake segments from the slab, without moving closed-end framing.
      // Gutters and rain keep the exposed envelope: upper eaves shelter this band.
      const trimSources = grownSupported ? [[assembly, false], [visibleRoof, true]] : [[supported ? visibleRoof : roofLayers, false]];
      const trimRuns = [];
      for (const [trimRoof, strip] of trimSources) {
        for (let t = 0; !bare && t < trimRoof.section.length; t++) {
          if (trimRoof.section[t] !== index) continue;
          const triangle = [0, 3, 6].map(i => Array.from(trimRoof.positions.slice(t * 9 + i, t * 9 + i + 3)));
          for (let i = 0; i < 3; i++) {
            let a = triangle[i], c = triangle[(i + 1) % 3];
            let edgeA = section.roof_frame ? roofPoint(section,a,true) : a,
              edgeC = section.roof_frame ? roofPoint(section,c,true) : c;
            if (strip) {
              const da = highSign * (edgeA[highAxis] - highEnd), dc = highSign * (edgeC[highAxis] - highEnd);
              if (Math.max(da, dc) <= 1e-5) continue;
              if (Math.min(da, dc) < 0) {
                const p = a.map((v,k) => v + (c[k]-v) * da/(da-dc));
                if (da < 0) a = p; else c = p;
                edgeA = section.roof_frame ? roofPoint(section,a,true) : a;
                edgeC = section.roof_frame ? roofPoint(section,c,true) : c;
              }
            }
            for (let axis = 0; axis < 2; axis++) for (const sign of [-1, 1]) {
              if (grownSupported && axis === highAxis && (strip || sign === highSign)) continue;
              if (!strip && framedEndAt(edgeA, edgeC, axis, sign)) continue;
              const end = rect[axis + (sign > 0 ? 2 : 0)];
              if (Math.abs(edgeA[axis] - end) > 1e-5 || Math.abs(edgeC[axis] - end) > 1e-5) continue;
              const mid = [(edgeA[0] + edgeC[0]) / 2, (edgeA[1] + edgeC[1]) / 2];
              mid[axis] += sign * 1e-4;
              const sample = section.roof_frame ? roofPoint(section, mid) : mid;
              const midZ = (a[2] + c[2]) / 2;
              if (axis===highAxis && sign===highSign && highCuts.some(poly=>contains(poly,sample))) continue;
              // A sheltered board may reach its bearing wall only when the
              // covering roof clears the entire board. Flush intersections
              // keep their shared-edge skip, including abutting roof slabs.
              if (supported) {
                const outside = heightAt(joined ? assemblyCutters : sections, ...sample);
                if (outside !== null && outside >= midZ - 1e-3) continue;
              }
              // Keep the finish just proud of the solid shell's edge so the
              // roof and trim materials never occupy the same vertical plane.
              const proud = p => section.roof_frame
                ? roofPoint(section,roofPoint(section,p,true).map((v,i)=>i===axis?v+sign*FASCIA.proudFt:v))
                : p.map((v, i) => i === axis ? v + sign * FASCIA.proudFt : v);
              if (supported) band(proud(a), proud(c), trim, FASCIA.depthFt);
              else for (const [p, q] of fasciaEdgeRuns(section, a, c, axis, sign, trimCovers, rakeClipFaces.get(activeSurface)))
                trimRuns.push([proud(p), proud(q)]);
            }
          }
        }
      }
      // Retained slabs partition a straight perimeter at every covering face.
      // Rejoin contiguous, equally sloped runs before triangulating the board;
      // those roof partition seams are not decorative fascia seams.
      for (let i = 0; i < trimRuns.length; i++) {
        let [a, c] = trimRuns[i];
        for (let j = i + 1; j < trimRuns.length; j++) {
          const [p, q] = trimRuns[j];
          const delta = c.map((v, k) => v - a[k]), length = Math.hypot(...delta);
          if (length < 1e-6) continue;
          const direction = delta.map(v => v / length);
          const along = v => v.reduce((s, x, k) => s + (x - a[k]) * direction[k], 0);
          const tp = along(p), tq = along(q);
          if (tq <= tp || tp > length + 1e-5 || tq < -1e-5
            || [p, q].some(v => Math.hypot(...v.map((x, k) => x - a[k] - along(v) * direction[k])) > 1e-5)) continue;
          const start = a;
          a = direction.map((v, k) => start[k] + v * Math.min(0, tp));
          c = direction.map((v, k) => start[k] + v * Math.max(length, tq));
          trimRuns.splice(j, 1);
          // A merged run may now connect an earlier candidate.
          j = i;
        }
        band(a, c, trim, FASCIA.depthFt);
      }
      const clearTrim = trim.length && trimCovers.length ? clipTrianglesOutsideSlabs(trim,
        trimCovers, FASCIA.depthFt, trimCovers.flatMap(s=>roofClipFaces.get(s)||[])) : trim;
      const drawnTrim = dormerParents ? clipTrianglesAboveSections(clearTrim, dormerParents) : clearTrim;
      if (drawnTrim.length) {
        const fascia = mesh(roofGroup, roofGeometry(drawnTrim), kindMat('fascia', section), null, null, kindRef('fascia', section));
        if (plan.neighbourhoodType) fascia.userData.bakePart = 'fascia';
      }
      if (!bare) {
        const rawCaps=gableRakeCaps(section,allSections,thickness,other=>roofClipFaces.get(other)||[],rakeInteriorClipFaces.get(section));
        const rakeCaps=dormerParents?clipTrianglesAboveSections(rawCaps,dormerParents):rawCaps;
        if (rakeCaps.length) {
          const fascia=mesh(roofGroup,roofGeometry(rakeCaps),kindMat('fascia',section),null,null,kindRef('fascia',section),'',true);
          if (plan.neighbourhoodType) fascia.userData.bakePart='fascia';
        }
      }
      const roofEndWalls = (index,axis,sign,end)=>supportingWalls.flatMap(row=>{
        const s=sections[index];
        const {w,l,outward}=row,from=roofPoint(s,w.from,true),to=roofPoint(s,w.to,true);
        const normal=roofPoint(s,w.from.map((v,k)=>v+outward[k]),true).map((v,k)=>v-from[k]);
        return l.elevation+.5<s.plate && s.plate<=l.elevation+l.ceiling+2
          && normal[axis]*sign>=.99 && Math.abs(from[axis]-to[axis])<=1e-5
          && sign*(from[axis]-end)<=1e-5 && from[axis]>=s.rect[axis]-1e-5 && from[axis]<=s.rect[axis+2]+1e-5
          ? [{...row,from,to}] : [];
      });
      const wallCover = (index, axis, sign, end) => roofEndWalls(index,axis,sign,end).flatMap(({ from, to, l, panels }) => {
        const along=1-axis,direction = (to[along]-from[along])/Math.hypot(to[0]-from[0],to[1]-from[1]);
        return panels.filter(([, , ta, tc]) => Math.max(ta, tc) > 1e-5).map(([a, c, ta, tc]) => {
          const u = from[along] + direction * a, v = from[along] + direction * c;
          const poly = [[u, l.elevation], [v, l.elevation], [v, l.elevation + tc], [u, l.elevation + ta]];
          return direction > 0 ? poly : poly.reverse();
        });
      });
      const endOffset=(index,axis,sign,end)=>sign*Math.max(0,...roofEndWalls(index,axis,sign,end)
        .map(({w,from})=>sign*(from[axis]-end)+(w.footprint?w.thickness/2:0)));
      const skirtRunsAt = (index, axis, sign) => {
        const s = sections[index], along = 1 - axis, level = roofLevel(s);
        if (!['gable', 'hip'].includes(s.kind)) return null;
        if (s.dormer_of) return [[s.rect[along],s.rect[along+2]]];
        const polys = outlines.get(level?.id) || [];
        if (!polys.length) return null;
        // Sample just inside the bearing wall to disambiguate outline vertices.
        const line = s.rect[axis + (sign > 0 ? 2 : 0)] - sign * 1e-7;
        const runs = [];
        for (const poly of polys) {
          const cuts = [];
          for (let i = 0; i < poly.length; i++) {
            const a = poly[i], b = poly[(i + 1) % poly.length];
            if ((a[axis] > line) !== (b[axis] > line))
              cuts.push(a[along] + (line - a[axis]) / (b[axis] - a[axis]) * (b[along] - a[along]));
          }
          cuts.sort((a,b) => a-b);
          for (let i = 0; i + 1 < cuts.length; i += 2) runs.push([cuts[i], cuts[i+1]]);
        }
        return runs;
      };
      // Street workspaces use the same eave/storey rule as their street bake.
      // Household roofs retain their existing step geometry.
      const rawSteps = supported ? [] : stepFaces(sections, { section: index, exclude, wallCover,
        skirtRuns: skirtRunsAt, visible: roofLayers, rakeContacts: rakeClipFaces, endOffset,
        storey: tracedStreet || streetHouse ? i => roofLevel(sections[i])?.id : null });
      const steps = dormerParents ? clipTrianglesAboveSections(rawSteps, dormerParents) : rawSteps;
      if (steps.length) {
        const step = mesh(roofGroup, roofGeometry(steps, !!tracedStreet),
          tracedStreet ? mat('siding') : mat('siding', roofLevel(section), section.materials?.siding));
        if (tracedStreet) step.userData.bakePart = 'roof-step';
      }
      // Clip standing seams to each face triangle, running down its gradient.
      // Adjacent triangles meet at the same seam spacing in plan feet.
      if (bare && materialKit.materials.roof?.asset === 'standing_seam') {
        // Seams are laid from the roof's edge, at the same spacing as an awning.
        // Merge triangle intervals so a triangulation diagonal adds no caps.
        const {origin, outward, tangent, width} = supportFrame(section);
        const frame = new THREE.Matrix4().makeBasis(new THREE.Vector3(tangent[0], 0, -tangent[1]),
          new THREE.Vector3(0, 1, 0), new THREE.Vector3(outward[0], 0, -outward[1]))
          .setPosition(origin[0], 0, -origin[1]);
        for (let u = -width / 2 + .75; u < width / 2; u += 1.5) {
          const spans = [];
          for (let t = 0; t < positions.length; t += 9) {
            const points = [0,3,6].map(i => positions.slice(t+i,t+i+3));
            const coords = points.map(p => [(p[0]-origin[0])*tangent[0]+(p[1]-origin[1])*tangent[1],
              (p[0]-origin[0])*outward[0]+(p[1]-origin[1])*outward[1], p[2]]);
            const hits = [];
            for (let i = 0; i < 3; i++) {
              const a = coords[i], c = coords[(i+1)%3], d = c[0]-a[0];
              if (Math.abs(d) < 1e-9) continue;
              const f = (u-a[0])/d;
              if (f >= -1e-8 && f <= 1+1e-8) hits.push([a[1]+f*(c[1]-a[1]),a[2]+f*(c[2]-a[2])]);
            }
            hits.sort((a,c)=>a[0]-c[0]);
            if (hits.length >= 2 && hits.at(-1)[0]-hits[0][0] > 1e-7) spans.push([hits[0],hits.at(-1)]);
          }
          spans.sort((a,c)=>a[0][0]-c[0][0]);
          const joined = [];
          for (const span of spans) {
            const last = joined.at(-1);
            if (last && Math.abs(span[0][0]-last[1][0])<1e-6 && Math.abs(span[0][1]-last[1][1])<1e-6
                 && Math.abs((span[1][1]-span[0][1])/(span[1][0]-span[0][0])-(last[1][1]-last[0][1])/(last[1][0]-last[0][0]))<1e-6) last[1]=span[1];
            else joined.push(span);
          }
          for (const [a,c] of joined) {
            const geometry = new THREE.BoxGeometry(.065,.08,c[0]-a[0]), p = geometry.attributes.position;
            const slope=(c[1]-a[1])/(c[0]-a[0]);
            for(let i=0;i<p.count;i++)p.setY(i,p.getY(i)+slope*p.getZ(i));
            geometry.computeVertexNormals();
            geometry.translate(u,(a[1]+c[1])/2+.04,(a[0]+c[0])/2).applyMatrix4(frame);
            const finish = finishes.values().next().value;
            if(finish)mesh(roofGroup,geometry,finish.material,null,null,finish.ref,planePart(finish.edge));
          }
        }
      }
      if (!bare && materialKit.materials.roof?.asset === 'standing_seam') for (let t = 0; t < positions.length; t += 9) {
        const finish = triangleFinishes[t/9];
        const points = [0, 3, 6].map(i => new THREE.Vector3(...positions.slice(t + i, t + i + 3)));
        const normal = new THREE.Vector3().crossVectors(points[1].clone().sub(points[0]), points[2].clone().sub(points[0]));
        if (Math.abs(normal.z) < 1e-9) continue;
        const gradient = new THREE.Vector2(-normal.x / normal.z, -normal.y / normal.z);
        if (gradient.lengthSq() < 1e-10) continue;
        const across = new THREE.Vector2(-gradient.y, gradient.x).normalize();
        const values = points.map(p => across.x * p.x + across.y * p.y);
        for (let d = Math.ceil(Math.min(...values) / 1.5) * 1.5; d < Math.max(...values) - 1e-6; d += 1.5) {
          const hits = [];
          for (let i = 0; i < 3; i++) {
            const j = (i + 1) % 3;
            if (Math.abs(values[j] - values[i]) < 1e-8) continue;
            const f = (d - values[i]) / (values[j] - values[i]);
            if (f >= 0 && f <= 1) hits.push(points[i].clone().lerp(points[j], f));
          }
          if (hits.length < 2) continue;
          const a = new THREE.Vector3(hits[0].x, hits[0].z + 0.04, -hits[0].y);
          const c = new THREE.Vector3(hits[1].x, hits[1].z + 0.04, -hits[1].y);
          const delta = c.clone().sub(a), length = delta.length();
          if (length < 1e-5) continue;
          const geometry = new THREE.BoxGeometry(0.065, 0.08, length);
          geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), delta.normalize()));
          geometry.translate(...a.add(c).multiplyScalar(0.5).toArray());
          mesh(roofGroup, geometry, finish.material, null, null, finish.ref, planePart(finish.edge));
        }
      }
      if (supported && index === sections.length - 1) {
        const record = b.roofs?.find(r => r.id === (section.roof || section.id)) || section;
        const shape = authoredRoofShape(record, section);
        const bAngle = (b.rotation || 0) * Math.PI / 180, cosB = Math.cos(bAngle), sinB = Math.sin(bAngle);
        const roofPorches = allPorches(b);
        const supportWallTopAt = (x, y, out = null) => {
          let best = -Infinity;
          for (const { w, l, dx, dy, panels } of supportingWalls) {
            const len = Math.hypot(w.to[0] - w.from[0], w.to[1] - w.from[1]);
            if (!(len > 1e-6)) continue;
            if (out && Math.abs(dx * out[0] + dy * out[1]) > 0.25) continue;
            const ux = (x - w.from[0]) * dx + (y - w.from[1]) * dy;
            const dist = Math.abs((x - w.from[0]) * dy - (y - w.from[1]) * dx);
            if (dist > (w.thickness || 0.5) / 2 + 0.15 || ux < -0.25 || ux > len + 0.25) continue;
            const uc = Math.max(0, Math.min(len, ux));
            let h = w.height ?? l.ceiling ?? 9;
            if (panels?.length) {
              const p = panels.find(([a, c]) => uc >= a - 1e-4 && uc <= c + 1e-4)
                || panels.reduce((q, r) => Math.abs((r[0] + r[1]) / 2 - uc) < Math.abs((q[0] + q[1]) / 2 - uc) ? r : q);
              h = p[1] > p[0] ? p[2] + (p[3] - p[2]) * Math.max(0, Math.min(1, (uc - p[0]) / (p[1] - p[0]))) : Math.max(p[2], p[3]);
            }
            const top = l.elevation + h;
            if (top > best) best = top;
          }
          return best > -Infinity ? best : null;
        };
        const roofSidingRef = surfaceRef('siding', roofLevel(section), record.materials?.siding);
        const roofSidingAsset = materialKitFor({ siding: roofSidingRef }).materials.siding?.asset || materialKit.materials.siding?.asset;
        const sidingIsBatten = roofSidingAsset === 'board_and_batten';
        const ceilingHeight = prepared?.hasFlat && Number.isFinite(prepared.ceilingZ) ? prepared.ceilingZ : null;
        const slabBottomAt = Number.isFinite(ceilingHeight) ? () => ceilingHeight : rawSlabBottomAt;
        const supportGroundAt = (x, y) => {
          const limit = slabBottomAt(x, y) ?? (section.plate - thickness);
          let floor = -Infinity;
          for (const po of roofPorches) {
            if (!po.polygon || po.polygon.length < 3 || !contains(po.polygon, [x, y])) continue;
            const pr = (b.rooms || []).find(r => r.kind === 'porch' && r.polygon?.length >= 3
              && r.level === (po.level || first.id)
              && (r.id === po.id || (r.polygon.every(p => contains(po.polygon, p)) && po.polygon.every(p => contains(r.polygon, p)))));
            const z = (po.floor ?? 0) + (pr?.floor_offset_ft || 0);
            if (z < limit - 0.05 && z > floor) floor = z;
          }
          for (const r of b.rooms || []) {
            if (r.state === 'ghost' || !r.polygon || r.polygon.length < 3 || !contains(r.polygon, [x, y])) continue;
            const lv = levels[r.level];
            if (!lv) continue;
            const z = roomFloor(lv, r);
            if (z < limit - 0.05 && z > floor) floor = z;
          }
          for (const lv of ordered) {
            if (lv.elevation < limit - 0.05 && lv.elevation > floor
                && (outlines.get(lv.id) || []).some(poly => contains(poly, [x, y]))) floor = lv.elevation;
          }
          if (floor > -Infinity) return floor;
          const wx = position[0] + x * cosB - y * sinB, wy = position[1] + x * sinB + y * cosB;
          return groundAt(plan, wx, wy) - base;
        };
        const porchDownwardCuts = coverPoly
          ? flatCeilingPorches
            .filter(po => porchOwnsCover(po, coverPoly, prepared.ceilingZ))
            .map(po => po.polygon)
          : [];
        const skirtRuns = (a,c,bottom,out) => {
          const length=Math.hypot(c[0]-a[0],c[1]-a[1]);
          if(length<1e-6)return [];
          const dir=c.map((v,i)=>(v-a[i])/length), runs=[];
          let landing=-Infinity;
          for(const {w,l,dx,dy} of supportingWalls) {
            if(!w.exterior||l.elevation>bottom+.05||l.elevation+l.ceiling+2<bottom
              ||Math.abs(dx*out[0]+dy*out[1])>.01)continue;
            const distance=Math.abs((w.from[0]-a[0])*out[0]+(w.from[1]-a[1])*out[1]);
            if(distance>(section.overhang??0)+(w.thickness||.5)+.05)continue;
            const ts=[w.from,w.to].map(p=>((p[0]-a[0])*dir[0]+(p[1]-a[1])*dir[1])/length);
            if(l.elevation>landing+.05){runs.length=0;landing=l.elevation;}
            if(l.elevation<landing-.05)continue;
            const lo=Math.max(0,Math.min(...ts)),hi=Math.min(1,Math.max(...ts));
            if(hi>lo+1e-6)runs.push([lo,hi]);
          }
          if(landing===-Infinity)return null;
          runs.sort((a,b)=>a[0]-b[0]);const merged=[];
          for(const r of runs){const last=merged.at(-1);if(last&&r[0]<=last[1]+1e-6)last[1]=Math.max(last[1],r[1]);else merged.push(r);}
          return merged;
        };
        const underParts = prepared ? undersideGeometry(underShape, {
          THREE, groundAt: supportGroundAt, wallTopAt: supportWallTopAt,
          slabBottomAt: rawSlabBottomAt, wallFaceAt: supportWallFaceAt,
          skirtRuns,
          cuts: exclude.flat(), downwardCuts: porchDownwardCuts, recordEdges: record.edges, sidingIsBatten, _prepared: prepared,
        }) : [];
        const ceilingMitres = roofCeilingMitreCuts(sections, supportedAuthored);
        for (const part of underParts) {
          if (part.slot === 'underside' && ceilingMitres.length) trimRoofPart(part.geometry, ceilingMitres, sections);
          if (removed.length) trimRoofPart(part.geometry, removed, sections);
          if(part.slot==='siding'&&['gable','hip'].includes(underShape.kind)&&part.geometry.attributes.position.count) {
            part.geometry.computeBoundingBox();
            clipToRoofs(part.geometry,allSections.filter((_,i)=>i!==indices[index]),{baseZ:part.geometry.boundingBox.max.y});
          }
          if (!part.geometry.attributes.position.count) { part.geometry.dispose(); continue; }
          let partRef, partMat;
          if (part.slot === 'underside') {
            const ownRef = resolveSlot('underside', { item: record, building: b, level: roofLevel(section) }) || plan.materials?.underside;
            partRef = ownRef ? resolveSurfaceMaterial(plan, undersideMaterialSurface(plan, b, record, kit)).ref : kindRef('soffit', record);
            partMat = ownRef ? mat('porch_ceiling', roofLevel(section), partRef) : kindMat('soffit', record);
          } else if (part.slot === 'fascia') {
            partRef = kindRef('fascia', record);
            partMat = kindMat('fascia', record);
          } else if (part.slot === 'siding') {
            partRef = roofSidingRef;
            partMat = mat('siding', roofLevel(section), record.materials?.siding);
          } else {
            partRef = kindRef('trim', record);
            partMat = kindMat('trim', record);
          }
          tagPart(mesh(roofGroup, part.geometry, partMat, null, null, partRef, part.part), part.part);
        }
        const supportSlabBottomAt = record.support?.kind === 'cable' ? rawSlabBottomAt : slabBottomAt;
        for (const part of supportGeometry(shape, supportPoints(record), {
          THREE, groundAt: supportGroundAt, wallTopAt: supportWallTopAt,
          slabBottomAt: supportSlabBottomAt, wallFaceAt: supportWallFaceAt,
        })) {
          const partSlot = part.slot || 'support';
          const postDefault = partSlot === 'column' && !record.materials?.support;
          const partRef = postDefault ? kindRef('column', record)
            : resolveSurfaceMaterial(plan, supportMaterialSurface(plan, b, record, kit)).ref;
          const partMat = postDefault ? kindMat('column', record)
            : mat('trim', roofLevel(section), partRef);
          tagPart(mesh(roofGroup, part.geometry, partMat, null, null, partRef, part.part), part.part);
        }
      }
    }
    }
    for (const gable of envelope.gables) {
      yield 'gable';
      const section = sections[gable.section];
      if (patch && !patch.roofs?.has(section.id)) continue;
      emitGable(gable, porchEdges);
    }
    if (!hostFaces && (!patch || patch.roofs?.size || patch.porches?.size) && buildingHasGutters(b, allSections)) {
      const sections = allSections;
      const slice = gutters || sliceForBuilding(resolveGutterPlacement(plan, timing), b.id);
      const bAngle = (b.rotation || 0) * Math.PI / 180, cosB = Math.cos(bAngle), sinB = Math.sin(bAngle);
      const bx0 = b.position?.[0] || 0, by0 = b.position?.[1] || 0;
      const gutterOwner = seg => {
        if (!seg) return { owner: null, section: null };
        const midLocal = seg.a && seg.b ? (() => {
          const u = (seg.a[0] + seg.b[0]) * 0.5 / FT - bx0, v = -(seg.a[2] + seg.b[2]) * 0.5 / FT - by0;
          return [cosB * u + sinB * v, -sinB * u + cosB * v, (seg.a[1] + seg.b[1]) * 0.5 / FT - base];
        })() : null;
        const pickClosest = list => {
          if (list.length <= 1 || !midLocal) return list[0] || null;
          let best = list[0], bestD = Infinity;
          for (const s of list) {
            const localSec = s.roof_frame ? { ...s, roof_frame: null } : s;
            const r = roofBounds(localSec);
            const p = s.roof_frame ? roofPoint(s, [midLocal[0], midLocal[1]], true) : midLocal;
            let dEdge;
            if (seg.outward) {
              let ox = seg.outward[0], oy = seg.outward[1];
              if (s.roof_frame) {
                const c = Math.cos(-s.roof_frame.angle), sn = Math.sin(-s.roof_frame.angle);
                const nx = c * ox - sn * oy, ny = sn * ox + c * oy;
                ox = nx; oy = ny;
              }
              if (Math.abs(ox) >= Math.abs(oy)) {
                const ex = ox < 0 ? r[0] : r[2];
                const cy = Math.max(r[1], Math.min(r[3], p[1]));
                dEdge = Math.hypot(p[0] - ex, p[1] - cy);
              } else {
                const ey = oy < 0 ? r[1] : r[3];
                const cx = Math.max(r[0], Math.min(r[2], p[0]));
                dEdge = Math.hypot(p[0] - cx, p[1] - ey);
              }
            } else {
              const cx = Math.max(r[0], Math.min(r[2], p[0]));
              const cy = Math.max(r[1], Math.min(r[3], p[1]));
              dEdge = Math.hypot(cx - p[0], cy - p[1]);
            }
            const cx = Math.max(r[0], Math.min(r[2], p[0]));
            const cy = Math.max(r[1], Math.min(r[3], p[1]));
            const sp = s.roof_frame ? roofPoint(s, [cx, cy]) : [cx, cy];
            const spPlanes = planes(s);
            const sz = spPlanes.length ? Math.min(...spPlanes.map(q => q[0] * sp[0] + q[1] * sp[1] + q[2])) : midLocal[2];
            const d = dEdge + Math.abs(sz - midLocal[2]);
            if (d < bestD) { bestD = d; best = s; }
          }
          return best;
        };
        const withLevel = section => section ? (section.level ? section : { ...section, level: roofLevel(section)?.id }) : null;
        if (seg.roof !== null && seg.roof !== undefined) {
          const matching = sections.filter(s => (s.roof || s.id) === seg.roof);
          const sec = pickClosest(matching);
          return { owner: withLevel(sec), section: sec };
        }
        if (seg.porch !== null && seg.porch !== undefined) {
          const po = allPorches(b).find(p => p.id === seg.porch);
          if (po) {
            const matching = porchGutterSections(po, sections);
            const sec = pickClosest(matching);
            if (po.materials?.gutter) return { owner: po, section: sec };
            return { owner: sec ? withLevel(sec) : po, section: sec };
          }
        }
        const sec = pickClosest(sections);
        return { owner: withLevel(sec), section: sec };
      };
      const gStart = performance.now();
      const gutterParts = buildGutterGeometry(b, base, slice.runs, slice.spouts, seg => {
        const { owner, section: ownerSection } = gutterOwner(seg);
        const dormerParents = dormerParentsBySection && ownerSection ? dormerParentsBySection.get(ownerSection) || null : null;
        const matGutter = kindMat('gutter', owner), refGutter = kindRef('gutter', owner);
        const supportedRoof = owner && isSupported(owner) ? owner.roof || owner.id : null;
        const supportedLevel = supportedRoof ? roofLevel(owner).id : null;
        return { mat: matGutter, ref: refGutter, key: `${matGutter.uuid}:${JSON.stringify(refGutter?.uv || null)}${supportedLevel ? ':supported:' + supportedLevel : ''}`,
          owner: owner?.id || 'gutters', dormerParents,
          seed: `${b.id}:gutter:${owner?.id || 'default'}`, supportedRoof, supportedLevel };
      });
      const gMs = performance.now() - gStart;
      _gutterPlacementStats.lastGeometryMs += gMs;
      if (timing) timing.gutter_geometry_ms = (timing.gutter_geometry_ms || 0) + gMs;
      for (const { geometry: gutterGeo, mat: matGutter, ref: refGutter, seed } of gutterParts) {
        if (refGutter?.uv) uvParts.push({ geometry: gutterGeo, material: matGutter, seed, offset: refGutter.uv, key: JSON.stringify([b.id, seed, refGutter.uv]) });
        else offsetSurfaceUvs(gutterGeo, matGutter, seed);
        if (patch) {
          const ranges = gutterGeo.userData.snapRanges || [];
          const kept = ranges.filter(r => patch.owners.has(r.pieceId));
          if (!kept.length) { gutterGeo.dispose(); continue; }
          // Generate complete runs for their mitres, caps, offsets and spouts,
          // then keep only the affected sections' contributions.
          for (const [name, attr] of Object.entries(gutterGeo.attributes)) {
            const values = new attr.array.constructor(kept.reduce((n, r) => n + r.count, 0) * attr.itemSize);
            let offset = 0;
            for (const r of kept) { values.set(attr.array.subarray(r.start * attr.itemSize, (r.start + r.count) * attr.itemSize), offset); offset += r.count * attr.itemSize; }
            gutterGeo.setAttribute(name, new THREE.BufferAttribute(values, attr.itemSize, attr.normalized));
          }
          let start = 0;
          gutterGeo.userData.snapRanges = kept.map(r => { const next = {...r, start}; start += r.count; return next; });
        }
        const roofGroup = supportedLevels.get(gutterGeo.userData.supportedLevel) || local.roof;
        const gMesh = addMesh(roofGroup, gutterGeo, matGutter);
        gMesh.userData.surfaceKind = 'gutter';
        gMesh.userData.buildingId = b.id;
        gMesh.userData.kind = 'roof';
        gMesh.userData.part = 'gutter';
        gMesh.userData.bakePart = 'gutter';
        if (gutterGeo.userData.snapRanges) gMesh.userData.snapRanges = gutterGeo.userData.snapRanges;
        const lists = new Set();
        for (const id of new Set((gMesh.userData.snapRanges || []).map(r => r.pieceId))) {
          const key = `${b.id}:${id}`;
          if (!pieces.has(key)) pieces.set(key, []);
          pieces.get(key).push(gMesh); lists.add(pieces.get(key));
        }
        Object.defineProperty(gMesh.userData, 'pieceObjectLists', {value: lists});
      }
    }
    const ceilingSlabs = [];
    // Clip plan-space triangles while preserving winding and actual heights.
    const planPieces = (positions, polygons, inside=false) => {
      const output=[];
      for(let i=0;i<positions.length;i+=9){
        const tri=[0,3,6].map(k=>positions.slice(i+k,i+k+3));
        const pieces=inside ? polygons.flatMap(p=>roofTrianglePieces(tri,[p],true)) : roofTrianglePieces(tri,polygons);
        for(const poly of pieces)for(let j=1;j+1<poly.length;j++)for(const [u,v] of [poly[0],poly[j],poly[j+1]])
          output.push(...tri[0].map((x,k)=>x+u*(tri[1][k]-x)+v*(tri[2][k]-x)));
      }
      return output;
    };
    const hasCeilings = (b.rooms || []).some(r => flatCeilingOn(r) || r.ceiling_material || resolveSlot('ceiling', { building: b, level: levels[r.level] }) || plan.materials?.ceiling)
      || porches.some(po => po.polygon?.length >= 3 && flatCeilingOn(po));
    // A half-storey gets its own outline-based slab just like a full level.
    for (const l of ordered) {
      yield 'floor';
      const stopLevel = levelSpan(l.id, 'floors');
      use({ ...l, id: `floor:${l.id}` }, 'floor', `floor:${l.id}`);
      const floorOutlines = outlines.get(l.id);
      const rooms = (b.rooms || []).filter(r => r.level === l.id && r.polygon?.length >= 3);
      const surfaces = rooms.length ? rooms : floorOutlines.map(polygon => ({ polygon }));
      const holes = stairHoles(b, l);
      const lower = exteriorBake && ordered.filter(k => k.elevation < l.elevation).at(-1);
      const lowerIds = lower && new Set(ordered.filter(k => k.elevation === lower.elevation).map(k => k.id));
      const lowerRoofFaces = lowerIds && tracedStreet ? sections
        .filter(s => lowerIds.has(roofLevel(s)?.id) && !s.dormer_of)
        .flatMap(s => roofClipFaces.get(s)) : [];
      const rims = lower && b.walls.filter(w => w.exterior && w.kind !== 'separator' && w.state !== 'ghost'
        && w.footprint?.length === 4 && (lowerIds.has(w.level) || w.level === l.id));
      const upperHasRim = rims && rims.some(w => w.level === l.id);
      const soffitMasks = upperHasRim ? [
        ...[...lowerIds].flatMap(id => outlines.get(id)),
        ...rims.map(w => w.footprint),
      ].flatMap(poly => {
        const points = poly.map(p => new THREE.Vector2(...p));
        const oriented = THREE.ShapeUtils.isClockWise(points) ? [...poly].reverse() : poly;
        const contour = oriented.map(p => new THREE.Vector2(...p));
        return THREE.ShapeUtils.triangulateShape(contour, []).map(tri => tri.map(i => oriented[i]));
      }) : [];
      for (const room of surfaces) {
        yield 'room-floor';
        const selected = !patch || (room.id ? patch.rooms.has(room.id) : patch.floors.has(l.id));
        const poly = room.polygon;
        const porch = room.kind === 'porch' && porches.find(po => po.polygon && porchRoom(po) === room);
        const elevation = (porch ? porch.floor : l.elevation) + (room.floor_offset_ft || 0);
        use(room.id ? room : { ...l, id: `floor:${l.id}` }, room.id ? 'room' : 'floor', `floor:${l.id}`);
        const slabBottom = porch ? elevation - (porchFoundation(porch.foundation).type === 'solid' ? PORCH_SLAB_FT : POST_SLAB_FT)
          : l.id === first.id && !room.floor_offset_ft ? 0 : elevation - FLOOR_SLAB_FT;
        // Rooms stay their own pieces for selection; the level is one floor origin, so a
        // finish running through several rooms stays continuous.
        const floorSeed = `${b.id}:floor:${l.id}`;
        // The lowest floor at grade rests on the foundation, which already fills to this line.
        if (slabBottom < elevation - FLOOR_GAP_FT) {
          const slab = stairFloorGeometry(poly, slabBottom, elevation - FLOOR_GAP_FT, holes);
          // A porch slab's edges show, so they wear the floor's own finish.
          if (selected) mesh(local[l.id], slab, porch ? mat('patio_concrete', l, room.floor_material)
            : mat(l.id === first.id ? 'patio_concrete' : 'interior_wall'), null, floorSeed,
            porch ? surfaceRef('patio_concrete', l, room.floor_material) : null,
            porch && exteriorBake && tier !== 'low' ? 'porch-floor' : '');
          // The street bake drops ordinary floor bodies. Keep just the slab
          // bottom outside the storey below and between the existing rim strips.
          const exposeSoffit = selected && !porch && soffitMasks.length;
          if (hasCeilings || exposeSoffit) {
            const g = slab.index ? slab.toNonIndexed() : slab, p = g.attributes.position, n = g.attributes.normal, positions = [];
            for (let i = 0; i < p.count; i += 3) if (n.getY(i) < -.99)
              for (let j = i; j < i + 3; j++) positions.push(p.getX(j), -p.getZ(j), p.getY(j));
            if (g !== slab) g.dispose();
            if (hasCeilings) ceilingSlabs.push({ group: local[l.id], level: l, elevation: slabBottom, positions });
            if (exposeSoffit) {
              const underside = planPieces(positions, soffitMasks);
              if (underside.length) {
                use({ ...l, id: `floor:${l.id}` }, 'floor', floorSeed);
                tagPart(mesh(local[l.id], roofGeometry(underside), mat('trim', l), null, floorSeed), 'soffit');
                if (room.id) use(room, 'room', `floor:${l.id}`);
              }
            }
          }
          if (!selected) slab.dispose();
        }
        const role = porch ? 'patio_concrete' : 'floor';
        if (selected) mesh(local[l.id], stairFloorGeometry(poly, elevation, elevation, holes), mat(role, l, room.floor_material), null, floorSeed,
          surfaceRef(role, l, room.floor_material),
          porch && exteriorBake && tier !== 'low' ? 'porch-floor' : '');
      }
      // Room boundaries stop at the wall lines. Their slab plus these mitred
      // wall footprints fills the level through to its exterior faces.
      const rimBattens = new Map();
      if (l.id !== first.id && (!patch || patch.floors.has(l.id))) for (const wall of b.walls.filter(w => w.level === l.id && w.exterior
        && w.kind !== 'separator' && w.state !== 'ghost' && w.footprint?.length === 4)) {
        use({ ...l, id: `floor:${l.id}` }, 'floor', `floor:${l.id}`);
        const triangles = THREE.ShapeUtils.triangulateShape(wall.footprint.map(p => new THREE.Vector2(...p)), [])
          .map(indices => indices.map(i => wall.footprint[i]));
        const parts = rooms.some(r => r.floor_offset_ft) ? foundationPieces(b, l, triangles)
          : [{polygon: wall.footprint, top: l.elevation}];
        if (!tracedStreet) {
          for (const {polygon: area, top} of parts) mesh(local[l.id], polygon(area, top - FLOOR_SLAB_FT, top), mat('siding', l));
          continue;
        }
        // The outside edge can run past either centreline endpoint at a
        // mitre. Include the entire edge when finding the roof below it.
        const { sign, outward } = wallNormal(wall);
        const run = wall.to.map((v, i) => v - wall.from[i]), length = Math.hypot(...run);
        const direction = run.map(v => v / length);
        const station = ([x, y]) => (x - wall.from[0]) * direction[0] + (y - wall.from[1]) * direction[1];
        const outsideEdge = outerWallEdge(wall, outward);
        const stations = outsideEdge.length === 2 ? outsideEdge.map(station).sort((a, b) => a - b) : [0, length];
        const at = u => wall.from.map((v, i) => v + u * direction[i] + wall.thickness / 2 * outward[i]);
        const [start, end] = stations.map(at);
        const side = sign > 0 ? 'right' : 'left';
        const cladding = lowerCladding(wall, l);
        const sidingRef = surfaceRef('siding', l, wall.faces?.[side]);
        const ref = cladding ? surfaceRef('siding', l, cladding.material) : sidingRef;
        const material = mat('siding', l, ref);
        const battened = materialKitFor({siding:ref}).materials.siding?.asset === 'board_and_batten';
        // Keep the fitted outer skirt on split walls whose main siding used
        // it before. The finish at the floor line controls the battens.
        const fittedSkirt = battened || (cladding &&
          materialKitFor({siding:sidingRef}).materials.siding?.asset === 'board_and_batten');
        const contacts = lowerRoofFaces.flatMap(({polygon: face, plane: [a, c, k]}) =>
          clipBoundarySegment(start, end, [face]).map(([p, q]) => {
            const lo = station(p), hi = station(q);
            const height = ([x, y]) => a * x + c * y + k;
            return {lo, hi, height};
          }));
        // The roof supplies a skirt only where the exterior wall below does
        // not already close the facade. Use that wall's actual panel top,
        // including its mitre, rather than the centreline or nominal plate.
        const covers = fittedSkirt && contacts.length ? supportingWalls.flatMap(({w, l: host, outward: normal, dx, dy, panels}) => {
          if (!lowerIds.has(w.level) || !w.footprint) return [];
          const edge = outerWallEdge(w, normal);
          if (edge.length !== 2 || edge.some(p => Math.abs(outward[0] * (p[0] - start[0]) +
            outward[1] * (p[1] - start[1])) > 1e-5)) return [];
          const bounds = edge.map(station).sort((a, c) => a - c);
          const origin = station(w.from), directionDot = dx * direction[0] + dy * direction[1];
          return panels.flatMap(([a, c, ta, tc]) => {
            const u = origin + a * directionDot, v = origin + c * directionDot;
            const lo = Math.max(bounds[0], Math.min(u, v)), hi = Math.min(bounds[1], Math.max(u, v));
            if (hi - lo < 1e-6) return [];
            const slope = (tc - ta) / (v - u);
            return [{lo, hi, height: t => host.elevation + ta + slope * (t - u)}];
          });
        }) : [];
        for (const {polygon: area, top} of parts) {
          const bottom = top - FLOOR_SLAB_FT;
          const min = Math.min(...area.map(station)), max = Math.max(...area.map(station));
          const touching = contacts.filter(({lo, hi}) => hi > min + 1e-6 && lo < max - 1e-6);
          const boundaries = [...touching, ...covers.filter(({lo, hi}) => touching.some(s => lo < s.hi && hi > s.lo))];
          const cuts = [...new Set([min, max, ...boundaries.filter(({lo, hi}) => lo < max && hi > min)
            .flatMap(({lo, hi}) => [Math.max(min, lo), Math.min(max, hi)])])]
            .sort((a, c) => a - c);
          const spans = cuts.slice(1).map((hi, i) => {
            const lo = cuts[i], mid = (lo + hi) / 2;
            const contact = touching.filter(row => row.lo <= mid && row.hi >= mid)
              .reduce((best, row) => !best || row.height(at(mid)) > best.height(at(mid)) ? row : best, null);
            const cover = contact && covers.find(row => row.lo <= mid && row.hi >= mid);
            const drops = contact && Math.min(contact.height(at(lo)), contact.height(at(hi))) < bottom;
            return {lo, hi, contact, cover, drops};
          });
          let geometry;
          const edge = fittedSkirt ? area.filter(p => Math.abs(outward[0] * (p[0] - start[0]) +
            outward[1] * (p[1] - start[1])) < 1e-5).map(station).sort((a,c)=>a-c) : [];
          const faceSpans = [];
          if (edge.length >= 2) for (const span of spans) {
            const lo = Math.max(span.lo, edge[0]), hi = Math.min(span.hi, edge.at(-1));
            if (hi - lo < 1e-6) continue;
            const roof = u => span.contact ? span.contact.height(at(u)) - ROOF_THICKNESS : bottom;
            const under = u => Math.min(bottom, Math.max(roof(u), span.cover?.height(u) ?? -Infinity));
            const breaks = [lo, hi];
            // Each part must be planar. Otherwise a diagonal can hang below
            // the wall where the sloped garage roof meets the flat slab.
            const cover = span.cover ? u => span.cover.height(u) : () => bottom;
            for (const distance of [u => roof(u) - bottom, u => cover(u) - bottom, u => roof(u) - cover(u)]) {
              const a = distance(lo), c = distance(hi);
              if (a * c < 0) breaks.push(lo + (hi - lo) * a / (a - c));
            }
            breaks.sort((a,c)=>a-c);
            for (let i = 1; i < breaks.length; i++) {
              const a = breaks[i-1], c = breaks[i];
              if (c - a < 1e-6) continue;
              const za = under(a), zc = under(c), slope = (zc-za)/(c-a);
              const last = faceSpans.at(-1);
              if (last && Math.abs(last.hi-a)<1e-6 && Math.abs(last.top-za)<1e-6 && Math.abs(last.slope-slope)<1e-6) {
                last.hi = c; last.top = zc;
              } else {
                faceSpans.push({lo:a,hi:c,bottom:za,top:zc,slope});
              }
            }
          }
          if (fittedSkirt && faceSpans.some(span => Math.min(span.bottom, span.top) < bottom - 1e-6)) {
            // Keep the slab body at its normal thickness. Only the outside
            // siding needs to reach a lower roof. Extruding each roof-cut
            // interval through the slab made exposed returns at its corners.
            const shell = polygon(area, bottom, top), {position:p,normal:n} = shell.attributes;
            const positions = [];
            for (let i = 0; i < p.count; i += 3) {
              if (n.getX(i)*outward[0] - n.getZ(i)*outward[1] > .999 && [i,i+1,i+2].every(j =>
                Math.abs(outward[0]*(p.getX(j)-start[0]) + outward[1]*(-p.getZ(j)-start[1])) < 1e-5)) continue;
              for (let j = i; j < i + 3; j++) positions.push(p.getX(j), -p.getZ(j), p.getY(j));
            }
            shell.dispose();
            for (const span of faceSpans) {
              const a = at(span.lo), c = at(span.hi), foot = [...a, span.bottom], toe = [...c, span.top];
              const first = [...a, top], last = [...c, top];
              positions.push(...(sign > 0 ? [foot,toe,last,foot,last,first] : [foot,last,toe,foot,first,last]).flat());
            }
            geometry = roofGeometry(positions);
          } else if (fittedSkirt || !spans.some(({drops}) => drops)) {
            geometry = polygon(area, bottom, top);
          } else {
            const strips = spans.flatMap(({lo, hi, contact}) => {
              const clipAt = (poly, u, sign) => {
                const a = at(u);
                return clipHalf(poly, a, a.map((v, i) => v + outward[i]), sign);
              };
              const sign = Math.sign(outward[0] * run[1] - outward[1] * run[0]);
              const strip = clipAt(clipAt(area, lo, sign), hi, -sign);
              if (!strip.length) return [];
              const g = polygon(strip, bottom, top), p = g.attributes.position;
              if (contact) for (let i = 0; i < p.count; i++) if (Math.abs(p.getY(i) - bottom) < 1e-5)
                p.setY(i, Math.min(bottom, contact.height([p.getX(i), -p.getZ(i)]) - ROOF_THICKNESS));
              g.computeVertexNormals();
              return [g];
            });
            geometry = mergeGeometries(strips);
            strips.forEach(g => g.dispose());
          }
          const {position,normal,uv} = geometry.attributes;
          for (let i = 0; i < position.count; i++) {
            if (normal.getX(i) * outward[0] - normal.getZ(i) * outward[1] < .999) continue;
            // Continue the upper wall's (station, height above floor) frame.
            uv.setXY(i, station([position.getX(i), -position.getZ(i)]), position.getY(i) - l.elevation);
          }
          tagPart(mesh(local[l.id], geometry, material, null, ownerKey({buildingId:b.id,pieceId:wall.id}), ref, side), 'floor');
          if (!battened) continue;
          const {matrix} = wallBasis(wall.from, wall.to, 0);
          const key = JSON.stringify([material.uuid, ref.uv || null]);
          if (!rimBattens.has(key)) rimBattens.set(key, {material, ref, strips:[]});
          const {strips} = rimBattens.get(key);
          // Match the upper wall's one-foot stations and its mitred end.
          for (let u = .5; u < length; u += 1) for (const span of faceSpans) {
            const lo = Math.max(u - .07, span.lo), hi = Math.min(u + .07, span.hi);
            if (hi - lo < 1e-5) continue;
            const g = boxGeometry(hi - lo, top - bottom, .09).translate((lo + hi) / 2,
              (top + bottom) / 2, sign * (wall.thickness / 2 + .045));
            const p = g.attributes.position;
            for (let i = 0; i < p.count; i++) if (Math.abs(p.getY(i) - bottom) < 1e-5)
              p.setY(i, span.bottom + (p.getX(i) - span.lo) * span.slope);
            g.computeVertexNormals();
            strips.push(g.applyMatrix4(matrix));
          }
        }
      }
      for (const {material, ref, strips} of rimBattens.values()) if (strips.length) {
        const geometry = mergeGeometries(strips);
        strips.forEach(g => g.dispose());
        const batten = mesh(local[l.id], geometry, material, null, null, ref, 'batten');
        batten.userData.bakePart = 'batten';
      }
      stopLevel();
    }
    const roofUndersides = new Map(), ceilingCaps = new Map(), roofedLevels = new Map();
    const dormerOpenings = [...(dormerParentsBySection || [])].flatMap(([section,parents])=>{
      const fullCuts=dormerOpeningPolygons(section,parents),rows=[];
      const roomCells=room=>THREE.ShapeUtils.triangulateShape(room.polygon.map(p=>new THREE.Vector2(...p)),[]).map(t=>t.map(i=>room.polygon[i]));
      for(const room of b.rooms || []){
        const level=levels[room.level];
        if(!level || ['ghost','proposal'].includes(room.state) || room.kind==='porch' || !(room.polygon?.length>=3)
          || !fullCuts.some(poly=>polygonsOverlap(room.polygon,poly)))continue;
        // The actual floor above wins ownership. An attic slab above a lower
        // room must stay closed; only the room above that slab sees the dormer.
        const exclude=ceilingSlabs.filter(s=>s.level.elevation>level.elevation).flatMap(s=>{
          const cells=[];for(let i=0;i<s.positions.length;i+=9)cells.push([0,3,6].map(k=>s.positions.slice(i+k,i+k+2)));return cells;
        });
        const cuts=dormerOpeningPolygons(section,parents,{floorZ:roomFloor(level,room)+ROOF_THICKNESS+.02,
          ceilingZ:flatCeilingOn(room)?level.elevation+level.ceiling:Infinity,masks:roomCells(room),exclude});
        if(cuts.length)rows.push({section,parents,cuts,level,rooms:[room]});
      }
      const occupied=rows.flatMap(row=>row.cuts);
      const atticCuts=dormerOpeningPolygons(section,parents,{exclude:occupied});
      const atticLevel=levels[section.level] || roofLevel(section) || first;
      if(atticCuts.length)rows.push({section,parents,cuts:atticCuts,level:atticLevel,rooms:[]});
      return rows;
    });
    const roomDormers = room=>dormerOpenings.filter(row=>row.rooms.includes(room));
    const dormerInterior = (row,room=null) => {
      const {section,parents,cuts,level}=row;
      if(!cuts.length || !level)return;
      const owner=room || section;
      if(patch && !(room?patch.rooms.has(room.id):patch.roofs?.has(section.id)))return;
      const corners=[[section.rect[0],section.rect[1]],[section.rect[2],section.rect[1]],
        [section.rect[2],section.rect[3]],[section.rect[0],section.rect[3]]].map(p=>roofPoint(section,p));
      const flat=room && flatCeilingOn(room);
      const clearance=room ? .02 : 0;
      const lowerFaces=parents.flatMap(s=>sectionFaces(s).map(f=>({...f,section:s,plane:[f.plane[0],f.plane[1],
        f.plane[2]-ROOF_THICKNESS*(flat?Math.hypot(f.plane[0],f.plane[1],1):1)-clearance]})));
      const clipPositions=(positions,clipper)=>{
        if(!clipper)return positions;const result=[];
        for(let i=0;i<positions.length;i+=9){const tri=[0,3,6].map(k=>positions.slice(i+k,i+k+3)),polys=clipper(...tri);
          if(polys===null){result.push(...positions.slice(i,i+9));continue;}
          for(const poly of polys)for(let j=1;j+1<poly.length;j++)for(const [u,v] of [poly[0],poly[j],poly[j+1]])
            result.push(...tri[0].map((x,k)=>x+u*(tri[1][k]-x)+v*(tri[2][k]-x)));
        }return result;
      };
      const topClip=createSectionClipper([section],{keep:'below',thickness:0,tuck:0,
        faces:sectionFaces(section).map(f=>({...f,section,plane:[f.plane[0],f.plane[1],
          f.plane[2]-ROOF_THICKNESS*(flat?Math.hypot(f.plane[0],f.plane[1],1):1)-clearance]}))});
      const bottomClip=createSectionClipper(parents,{faces:lowerFaces});
      const cap=flat && createSectionClipper([section],{keep:'below',thickness:0,tuck:0,
        faces:sectionFaces(section).map(f=>({...f,section,plane:[0,0,level.elevation+level.ceiling]}))});
      const floorClip=room && createSectionClipper([section],{
        faces:sectionFaces(section).map(f=>({...f,section,plane:[0,0,roomFloor(level,room)-.02]}))});
      const roomCells=room && THREE.ShapeUtils.triangulateShape(room.polygon.map(p=>new THREE.Vector2(...p)),[]).map(t=>t.map(i=>room.polygon[i]));
      const low=Math.min(level.elevation,...lowerFaces.flatMap(f=>f.polygon.map(p=>f.plane[0]*p[0]+f.plane[1]*p[1]+f.plane[2])))-1;
      const high=Math.max(...sectionFaces(section).flatMap(f=>f.polygon.map(p=>f.plane[0]*p[0]+f.plane[1]*p[1]+f.plane[2])))+1;
      const inside=[];
      for(let edge=0;edge<4;edge++){
        const a=corners[edge],c=corners[(edge+1)%4];
        // Counter-clockwise outline, inward normals, one face per wall.
        const raw=[...a,low,...c,high,...c,low,...a,low,...a,high,...c,high];
        let faces=clipPositions(raw,topClip);
        const aboveParent=clipPositions(faces,bottomClip);
        faces=flat?clipPositions(aboveParent,cap):aboveParent;
        // Section openings are measured from the plate, as in emitGable.
        const localA=roofPoint(section,a,true),localC=roofPoint(section,c,true),axis=Math.abs(localA[0]-localC[0])<1e-6?0:1,along=1-axis;
        if(axis===(section.ridge==='y'?1:0)){
          const end=Math.abs(localA[axis]-section.rect[axis])<1e-6?'front':'rear';
          const holes=(b.openings||[]).filter(o=>o.section===section.id&&o.gable===end).map(o=>{
            const u=o[along===0?'x':'y'];return [[u-o.width/2,section.plate+o.sill],[u+o.width/2,section.plate+o.sill],
              [u+o.width/2,section.plate+o.head],[u-o.width/2,section.plate+o.head]];
          });
          if(holes.length){const output=[];
            for(let i=0;i<faces.length;i+=9){const tri=[0,3,6].map(k=>faces.slice(i+k,i+k+3)),local=tri.map(p=>roofPoint(section,p,true));
              for(const poly of roofTrianglePieces(local.map(p=>[p[along],p[2]]),holes))for(let j=1;j+1<poly.length;j++)for(const [u,v] of [poly[0],poly[j],poly[j+1]])
                output.push(...tri[0].map((x,k)=>x+u*(tri[1][k]-x)+v*(tri[2][k]-x)));
            }faces=output;
          }
        }
        // Cuts already include room/floor ownership and any attic remainder.
        faces=planPieces(faces,cuts,true);
        if(roomCells)faces=planPieces(faces,roomCells,true);
        if(room)faces=clipPositions(faces,floorClip);
        inside.push(...faces);
      }
      use(owner,room?'room':'roof',owner.id);
      // Room interiors live in the same full/cut wall groups as ordinary
      // interior walls, carrying the room's level through merging and picks.
      // An unpainted attic shares the existing soffit finish/batch. A room
      // supplies its interior wall finish just as an ordinary wall face does.
      const ref=room?surfaceRef('interior_wall',level,null,{room,roomRole:'wall'}):kindRef('soffit',section),
        material=room?mat('interior_wall',level,ref):kindMat('soffit',section);
      if(inside.length){
        tagPart(mesh(room?(wallFull[level.id]||local[level.id]):local.roof,roofGeometry(inside,true),material,null,null,ref,'dormer-wall'),'dormer-wall');
        if(room && viewing)tagPart(mesh(wallCut[level.id],roofGeometry(inside,true),material,null,null,ref,'dormer-wall'),'dormer-wall');
      }
      if(room && flatCeilingOn(room)){
        const top=[];
        for(let t=0;t<roofLayers.section.length;t++)if(sections[roofLayers.section[t]]===section){
          const tri=Array.from(roofLayers.positions.slice(t*9,t*9+9));
          const u=tri.slice(3,6).map((v,k)=>v-tri[k]),v=tri.slice(6,9).map((v,k)=>v-tri[k]);
          const nz=u[0]*v[1]-u[1]*v[0];
          if(Math.abs(nz)<1e-8)continue;
          const depth=ROOF_THICKNESS*Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],nz)/Math.abs(nz);
          top.push(...tri.map((v,k)=>k%3===2?v-depth:v));
        }
        let bounded=planPieces(top,cuts,true);
        const plane=level.elevation+level.ceiling;
        const stairCuts=ceilingStairHoles(level,plane).flatMap(h => trimHole(h, room.polygon));
        // The roof cutter takes convex counter-clockwise masks; stair
        // outlines are clockwise and can include turns and landings.
        if(stairCuts.length)bounded=planPieces(bounded,stairCuts.flatMap(h=>
          THREE.ShapeUtils.triangulateShape(h.map(p=>new THREE.Vector2(...p)),[]).map(t=>t.map(i=>h[i]))));
        // Partition at the flat plane before lowering the upper slice; simply
        // clamping triangle vertices would tilt a triangle crossing the cap.
        const capZ=plane+.02;
        const capFaces=sectionFaces(section).map(f=>({...f,section,plane:[0,0,capZ]}));
        const below=createSectionClipper([section],{faces:capFaces,keep:'below',thickness:0,tuck:0});
        const above=createSectionClipper([section],{faces:capFaces});
        // Coplanar triangles are accepted by either clipper. Assign each whole
        // triangle once, and send only strict crossings through both clippers.
        const belowOut=[],aboveOut=[];
        for(let i=0;i<bounded.length;i+=9){
          const tri=bounded.slice(i,i+9),zs=[tri[2],tri[5],tri[8]];
          if(Math.max(...zs)<=capZ+1e-6)belowOut.push(...tri);
          else if(Math.min(...zs)>=capZ-1e-6)aboveOut.push(...tri);
          else {
            belowOut.push(...clipPositions(tri,below));
            aboveOut.push(...clipPositions(tri,above));
          }
        }
        bounded=[...belowOut,...aboveOut.map((v,k)=>k%3===2?capZ:v)];
        const positions=[];
        // The cells are already masked to this room and its higher slabs.
        // Re-clipping them as overlapping supports creates hairline leftover
        // triangles at Float32 roof intersections. Reverse the surviving
        // slab cells directly, with the usual ceiling clearance.
        for(let i=0;i<bounded.length;i+=9){
          const [a,c,e]=[0,3,6].map(k=>bounded.slice(i+k,i+k+3));
          if(Math.abs((c[0]-a[0])*(e[1]-a[1])-(e[0]-a[0])*(c[1]-a[1]))<2e-6)continue;
          const [af,cf,ef]=[a,c,e].map(p=>p.map(Math.fround));
          if(Math.abs((cf[0]-af[0])*(ef[1]-af[1])-(ef[0]-af[0])*(cf[1]-af[1]))<2e-6)continue;
          for(const p of [a,e,c])positions.push(p[0],p[1],p[2]-.02);
        }
        if(positions.length){
          rememberRoomCeiling(level,positions,room);
          const ceiling=mesh(local.roof,roofGeometry(positions),kindMat('ceiling',room),null,null,kindRef('ceiling',room),'ceiling');
          tagPart(ceiling,'ceiling');
        }
      }
    };
    let closedRoofLayers=null;
    const roofUndersideFor = (level, flat = false, all = false, closed = false, room = null) => {
      closed=closed && !!dormerParentsBySection;
      // Room keys cover flat rooms only; their ceiling Z fully determines flattening.
      const key = `${level.id}:${flat}:${all}:${closed}:${room ? roomCeilingZ(room,level) : ''}`;
      if (!roofUndersides.has(key)) {
        if (!flat) {
          // Ceiling coverage consumes supports in order. Parent roofs claim
          // coverage first; a dormer may only supply its bearing opening,
          // never the overhang which still has intact parent roof below it.
          const supports = sections.filter(s => s.plate > level.elevation + .5
            || dormerOpenings.some(row=>row.section===s&&row.level===level&&row.rooms.length));
          if (dormerParentsBySection) supports.sort((a,b)=>Number(dormerParentsBySection.has(a))-Number(dormerParentsBySection.has(b)));
          const roof = roofEnvelope(supports, { interior }).walled;
          const positions = [], masks = new Map();
          for(let i=0;i<roof.positions.length;i+=9){
            const section=supports[roof.section[i/9]],parents=dormerParentsBySection?.get(section);
            const tri=Array.from(roof.positions.slice(i,i+9),(v,k)=>k%3===2?v-ROOF_THICKNESS:v);
            if(parents){
              if(!masks.has(section))masks.set(section,dormerOpeningPolygons(section,parents));
              positions.push(...planPieces(tri,masks.get(section),true));
            }else positions.push(...tri);
          }
          roofUndersides.set(key, positions);
        } else {
          const positions = [];
          let drawn = all ? allRoofLayers : roofLayers;
          if(closed){
            // The ordinary ceiling keeps the unbroken parent support. Only
            // the below-plane room opening cells are removed later, so an
            // attic dormer leaves every room-owned buffer exactly alone.
            closedRoofLayers ||= roofEnvelope(sections,{retainLower:true,exclude,materialKey:roofIdentity,interior,openDormers:false}).walled;
            if(!all || !supportedSections.length)drawn=closedRoofLayers;
            else {
              const rows=[{mesh:closedRoofLayers,indices:sectionIndices},...roofGroups.filter(g=>g.supported).map(g=>({mesh:g.roofLayers,indices:g.indices}))];
              drawn={positions:new Float32Array(rows.flatMap(r=>Array.from(r.mesh.positions))),
                section:new Int32Array(rows.flatMap(r=>Array.from(r.mesh.section,i=>r.indices[i])))};
            }
          }
          // Use the very triangles drawn above, including tucks, solid joins
          // and retained lower roofs. A cape's plate can sit at its floor.
          for (let i = 0; i < drawn.positions.length; i += 9) {
            const tri = Array.from(drawn.positions.slice(i, i + 9));
            const ux = tri[3] - tri[0], uy = tri[4] - tri[1], uz = tri[5] - tri[2];
            const vx = tri[6] - tri[0], vy = tri[7] - tri[1], vz = tri[8] - tri[2];
            const nz = ux * vy - uy * vx;
            if (Math.abs(nz) < 1e-8) continue;
            const section = (all ? allSections : sections)[drawn.section[i / 9]];
            const thickness = isSupported(section) ? section.thickness_ft ?? ROOF_THICKNESS : ROOF_THICKNESS;
            const depth = thickness * Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, nz) / Math.abs(nz);
            // Retain roof coverage, but a bearing above the room contributes
            // the flat plane rather than an artificial slab-thickness bevel.
            const flatZ = room && !roofLowersCeiling(section,room,level) ? roomCeilingZ(room,level)+.02 : null;
            positions.push(...tri.map((v, j) => j % 3 === 2 ? flatZ ?? v - depth : v));
          }
          roofUndersides.set(key, positions);
        }
      }
      return roofUndersides.get(key);
    };
    const hasRoofOverLevel = level => {
      if (!roofedLevels.has(level.id)) {
        // Only a walled roof makes the building level strict. A supported
        // cover still caps ceilings locally without roofing the whole level.
        const positions = roofUndersideFor(level, true, false);
        roofedLevels.set(level.id, positions.some((v, i) => i % 3 === 2 && v > level.elevation + 1e-7));
      }
      return roofedLevels.get(level.id);
    };
    const roomCeilingCoverage = new Map();
    const polygonBounds = poly => [0, 1].map(axis => Math.min(...poly.map(p => p[axis])))
      .concat([0, 1].map(axis => Math.max(...poly.map(p => p[axis]))));
    const boundsOverlap = (a, c) => [0, 1].every(axis => a[axis] <= c[axis + 2] && c[axis] <= a[axis + 2]);
    const rememberRoomCeiling = (level, patch, piece) => {
      if (!b.stairs?.length || piece.state === 'ghost' || piece.state === 'proposal') return;
      if (!roomCeilingCoverage.has(level.id)) roomCeilingCoverage.set(level.id, []);
      const polygons = roomCeilingCoverage.get(level.id);
      for (let i = 0; i < patch.length; i += 9) {
        const tri = [0, 3, 6].map(j => [patch[i + j], patch[i + j + 1]]);
        if (Math.abs((tri[1][0] - tri[0][0]) * (tri[2][1] - tri[0][1])
          - (tri[1][1] - tri[0][1]) * (tri[2][0] - tri[0][0])) > 1e-8) polygons.push({ polygon: tri, bounds: polygonBounds(tri) });
      }
    };
    const porchFlatCeilings = new Map();
    const ceilingStairHoles = (level, flatZ = level.elevation + level.ceiling) => {
      const nextLevel = ordered.find(l => l.elevation > level.elevation);
      // A flight reaching the next floor shares that slab's opening, even
      // when a plenum separates the room ceiling from the floor above.
      return (b.stairs || []).flatMap(s => stairHoles({ ...b, stairs: [s] }, {
        elevation: nextLevel && s.rise_to >= nextLevel.elevation ? nextLevel.elevation : flatZ,
      }));
    };
    const drawFlatCeiling = (piece, pieceKind, fallbackId, level, floorZ, isPorch, captureOnly = false) => {
      const supports = ceilingSlabs.filter(s => s.level.elevation > level.elevation && s.elevation > floorZ)
        .sort((a, c) => a.elevation - c.elevation);
      const levelLine = isPorch ? level.elevation + level.ceiling : roomCeilingZ(piece,level);
      const porchSpec = isPorch ? { state: piece.state, flat_ceiling: piece.flat_ceiling, polygon: piece.polygon, floorZ, levelLine } : null;
      const overheadFlatCovers = porchSpec
        ? supportedFlatCovers
          .filter(c => porchOwnsCover(porchSpec, c.poly, c.ceilingZ))
          .sort((a, c) => a.ceilingZ - c.ceilingZ)
        : [];
      const unownedFlatCovers = porchSpec
        ? supportedFlatCovers
          .filter(c => coverOverPorch(porchSpec, c.poly, c.ceilingZ) && !porchOwnsCover(porchSpec, c.poly, c.ceilingZ))
        : [];
      const roofSupport = { group: local.roof, positions: roofUndersideFor(level, true, !isPorch, !isPorch, isPorch ? null : piece) };
      const porchSupSupports = isPorch ? supportedRoofUndersides : [];
      const roofSupports = [...overheadFlatCovers, roofSupport, ...porchSupSupports];
      supports.push(...roofSupports);
      let flatZ = levelLine;
      if (isPorch) {
        const lowestRoof = lowestSupportHeight(piece.polygon, roofSupports, [], floorZ);
        if (Number.isFinite(lowestRoof)) flatZ = Math.min(levelLine, lowestRoof);
      }
      const cuts = ceilingStairHoles(level, flatZ).flatMap(h => trimHole(h, piece.polygon));
      const dormerCuts=isPorch?[]:roomDormers(piece).flatMap(row=>row.cuts);
      cuts.push(...dormerCuts);
      for (const cover of unownedFlatCovers) {
        if (cover.poly.length >= 3) cuts.push(cover.poly);
      }
      const ceilingMat = isPorch ? mat('porch_ceiling', level, piece.ceiling_material) : kindMat('ceiling', piece);
      const ceilingRef = isPorch ? surfaceRef('porch_ceiling', level, piece.ceiling_material) : kindRef('ceiling', piece);
      const capPositions = roofSupport.positions;
      if (!ceilingCaps.has(capPositions)) ceilingCaps.set(capPositions, prepareCeilingCaps(capPositions));
      use(piece, pieceKind, fallbackId);
      for (const [group, rawPatch] of flatCeilingPatches(piece, supports, flatZ, {
        cuts, fallbackGroup: local.roof, requireSupport: !isPorch && hasRoofOverLevel(level), floorZ,
        // Supported porch covers keep their explicit flat soffit/ownership
        // rule. Rooms also close against supported roofs at contact edges.
        preparedCaps: ceilingCaps.get(capPositions),
      })) {
        // The dormer walls close this opening. A ceiling cap along its edge
        // would put a second, ceiling-finished wall in the same opening.
        let patch=rawPatch;
        if(dormerCuts.length){
          const clipped=planPieces(rawPatch,dormerCuts),clean=[];
          const boundaries=[piece.polygon,...dormerCuts].flatMap(poly=>poly.map((a,i)=>[a,poly[(i+1)%poly.length]]));
          const near=(p,a,c)=>{
            const dx=c[0]-a[0],dy=c[1]-a[1],length=dx*dx+dy*dy;
            const t=length?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length)):0;
            return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)<.05+1e-6;
          };
          for(let i=0;i<clipped.length;i+=9){
            const tri=[0,3,6].map(k=>clipped.slice(i+k,i+k+3).map(Math.fround)),[a,c,e]=tri;
            const u=c.map((v,k)=>v-a[k]),v=e.map((v,k)=>v-a[k]),nz=u[0]*v[1]-u[1]*v[0];
            const area2=Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],nz);
            if(area2<2e-6)continue;
            // Once a hole intersects an old cap, its fragments can become
            // room/opening boundary faces. The wall owns those fragments.
            const probes=[...tri,a.map((x,k)=>(x+c[k]+e[k])/3)];
            if(Math.abs(nz)<=area2*1e-5 && probes.every(v=>boundaries.some(([p,q])=>near(v,p,q))))continue;
            clean.push(...clipped.slice(i,i+9));
          }
          patch=clean;
        }
        if (!['ghost', 'proposal'].includes(piece.state)) ceilingFaces.push(...verticalFaces(patch));
        if (captureOnly) continue;
        if (isPorch && patch.length) porchFlatCeilings.set(piece.id || fallbackId, flatZ);
        rememberRoomCeiling(level, patch, piece);
        const ceiling = mesh(group, roofGeometry(patch, true), ceilingMat, null, null, ceilingRef, 'ceiling');
        tagPart(ceiling, 'ceiling');
      }
    };
    // Cold builds and scoped patches emit the same additions: beams belong to
    // their porch, while aprons and closed ends belong to the roof section.
    // The apron extends fascia without changing its legacy triangulation.
    const quad = (out,a,c,d,e) => out.push(...a,...c,...d,...a,...d,...e);
    const edgePoint = (row,u,line,z) => row.axis ? [u,line,z] : [line,u,z];
    const roofFramePositions = (section,positions) => {
      if(!section.roof_frame)return positions;
      const result=[];for(let i=0;i<positions.length;i+=3)result.push(...roofPoint(section,positions.slice(i,i+3)));return result;
    };
    const roofFrameGeometry = (section,geometry) => {
      if(!section.roof_frame)return geometry;
      const {origin,angle}=section.roof_frame;
      return geometry.applyMatrix4(new THREE.Matrix4().makeTranslation(origin[0],0,-origin[1])
        .multiply(new THREE.Matrix4().makeRotationY(angle)).multiply(new THREE.Matrix4().makeTranslation(-origin[0],0,origin[1])));
    };
    const porchLines = new Map();
    const beamLine = row => {
      if (!porchLines.has(row.porch)) {
        const level = levels[row.level] || first, floorZ = (row.porch.floor ?? level.elevation) + (row.owner.floor_offset_ft || 0);
        const levelLine = level.elevation + level.ceiling;
        const spec = { ...row.owner, polygon:row.porch.polygon, floorZ, levelLine };
        const covers = supportedFlatCovers.filter(c => porchOwnsCover(spec,c.poly,c.ceilingZ));
        const supports = [...covers,{positions:roofUndersideFor(level,true,false)},...supportedRoofUndersides];
        const lowest = lowestSupportHeight(row.porch.polygon,supports,[],floorZ);
        porchLines.set(row.porch,Number.isFinite(lowest) ? Math.min(levelLine,lowest) : levelLine);
      }
      return porchLines.get(row.porch);
    };
    const porchBeams = new Map(), porchFraming = new Map();
    const rememberFraming = (porch, object) => {
      if (!porchFraming.has(porch)) porchFraming.set(porch, []);
      porchFraming.get(porch).push(object);
      return object;
    };
    const pushDownQuad = (out, a, c, d, e) => {
      const area2 = (c[0] - a[0]) * (d[1] - a[1]) - (c[1] - a[1]) * (d[0] - a[0]);
      if (area2 < 0) quad(out, a, c, d, e);
      else quad(out, a, e, d, c);
    };
    const pushOutwardTri = (out, a, c, d, axis, sign) => {
      const nx = (c[1] - a[1]) * (d[2] - a[2]) - (c[2] - a[2]) * (d[1] - a[1]);
      const ny = (c[2] - a[2]) * (d[0] - a[0]) - (c[0] - a[0]) * (d[2] - a[2]);
      const dot = (axis === 0 ? nx : ny) * sign;
      if (dot >= 0) out.push(...a, ...c, ...d);
      else out.push(...a, ...d, ...c);
    };
    for (const row of porchEdges) {
      yield 'porch-edge';
      const {porch,owner,section,axis,other,low,high,line,wall:aligned} = row, level=levels[row.level] || first, z=beamLine(row);
      const plainSection=section.roof_frame?{...section,roof_frame:null}:section;
      const bLo = row.beamLow ?? low, bHi = row.beamHigh ?? high;
      const fLo = row.fillLow ?? bLo, fHi = row.fillHigh ?? bHi;
      const sign = row.side[1] === '0' ? -1 : 1;
      const isRake = rakeSides(plainSection).includes(row.side);
      const endFill = section.gable_ends?.[row.side];
      const isClosed = !!(endFill && isRake && !((tracedStreet || streetHouse) && endFill === 'open'));
      const framePoint = (u, face, height, fill = false) => {
        const offset = face - line;
        if (fill) {
          const corner = Math.abs(u - fLo) < 1e-8 ? row.cornerLow : Math.abs(u - fHi) < 1e-8 ? row.cornerHigh : null;
          if (corner) u = framingCornerAt(row, corner, offset, true);
        }
        return edgePoint(row, u, framingLineAt(row, u) + offset, height);
      };
      const porchIndex=porches.indexOf(porch),porchId=porch.id || (porch===b.porch?'porch':`porch:${porchIndex}`);
      // Legacy room-only porches are selectable as rooms, as in findPiece.
      use(porch,porchIndex<0?'room':'porch',porchId);
      const beamPoint = (u, offset) => {
        const corner = Math.abs(u - bLo) < 1e-4 ? row.cornerLow : Math.abs(u - bHi) < 1e-4 ? row.cornerHigh : null;
        if (corner) u = framingCornerAt(row, corner, offset);
        return edgePoint(row, u, framingLineAt(row, u) + offset, z - BEAM_DEPTH);
      };
      if (owner.porch_beam !== false) {
        const half = BEAM_WIDTH / 2;
        const footprint = tracedStreet && [[bLo,-half],[bHi,-half],[bHi,half],[bLo,half]]
          .map(([u,offset]) => roofPoint(section,beamPoint(u,offset)).slice(0,2));
        if (!porchBeams.has(porchId)) porchBeams.set(porchId, []);
        porchBeams.get(porchId).push({ line, along: row.along, slope: row.slope, edgeLine: row.edgeLine, axis, low: bLo, high: bHi, bottom: z - BEAM_DEPTH, section, footprint });
      }
      if (owner.porch_beam !== false && (!patch || patch.owners.has(porchId))) {
        const geometry = axis ? boxRect(bLo,line-BEAM_WIDTH/2,bHi,line+BEAM_WIDTH/2,z-BEAM_DEPTH,z)
          : boxRect(line-BEAM_WIDTH/2,bLo,line+BEAM_WIDTH/2,bHi,z-BEAM_DEPTH,z);
        const p = geometry.attributes.position;
        for (let i = 0; i < p.count; i++) {
          const u = axis ? p.getX(i) : -p.getZ(i);
          const offset = (axis ? -p.getZ(i) : p.getX(i)) - line;
          const [x,y] = beamPoint(u,offset);
          p.setXYZ(i,x,p.getY(i),-y);
        }
        geometry.computeVertexNormals();
        rememberFraming(porch, mesh(local.roof,roofFrameGeometry(section,geometry),kindMat('trim',porch),null,null,kindRef('trim',porch),'porch-beam'));
      }
      if (patch && !patch.roofs?.has(section.id)) continue;
      use(section,'roof',section.id);
      const bounds = roofBounds(plainSection), ps = planes(plainSection);
      const planeZAt = (u, face) => {
        const [x, y] = edgePoint(row, u, face, 0);
        return ps.length ? Math.min(...ps.map(p => p[0] * x + p[1] * y + p[2])) : section.plate;
      };
      if (owner.porch_beam !== false) {
        const fasciaEdge = bounds[axis + (sign > 0 ? 2 : 0)];
        const fasciaLine = fasciaEdge + sign * FASCIA.proudFt;
        const faceLine = line + sign * BEAM_WIDTH / 2;
        const overhangDepth = sign * (fasciaEdge - faceLine);
        const sLo = isRake && isClosed
          ? (row.cornerLow ? Math.min(fLo, bounds[other]) : fLo)
          : (row.cornerLow ? (row.cornerLow.otherClosed || !row.cornerLow.through ? row.cornerLow.farFace : Math.min(bLo, bounds[other])) : bLo);
        const sHi = isRake && isClosed
          ? (row.cornerHigh ? Math.max(fHi, bounds[other + 2]) : fHi)
          : (row.cornerHigh ? (row.cornerHigh.otherClosed || !row.cornerHigh.through ? row.cornerHigh.farFace : Math.max(bHi, bounds[other + 2])) : bHi);
        let apronEmitted = false;
        if (!isClosed) {
          const apron=[],p=u=>edgePoint(row,u,fasciaEdge,0);
          const top=u=>Math.max(z,Math.min(section.plate,heightAt([plainSection],...p(u).slice(0,2)) ?? section.plate)-FASCIA.depthFt);
          // At a street valley, the apron ends with the exposed roof edge.
          // Using the full framing span leaves trim under the adjoining roof.
          const runs = [];
          if (tracedStreet && !isSupported(section) && !section.roof_frame) {
            const index = allSections.indexOf(section);
            for (let i = 0; i < allEnvelope.section.length; i++) {
              if (allEnvelope.section[i] !== index) continue;
              const points = [0,3,6].map(k=>allEnvelope.positions.slice(i*9+k,i*9+k+3));
              for (let j = 0; j < points.length; j++) {
                const a=points[j], c=points[(j+1)%points.length];
                if (Math.abs(a[axis]-fasciaEdge)>1e-5 || Math.abs(c[axis]-fasciaEdge)>1e-5) continue;
                const lo=Math.max(sLo,Math.min(a[other],c[other])), hi=Math.min(sHi,Math.max(a[other],c[other]));
                if (hi-lo>1e-5) runs.push([lo,hi]);
              }
            }
            runs.sort((a,c)=>a[0]-c[0]);
            for (let i=runs.length-1;i>0;i--) if (runs[i][0]<=runs[i-1][1]+1e-5) {
              runs[i-1][1]=Math.max(runs[i-1][1],runs[i][1]);
              runs.splice(i,1);
            }
          } else {
            runs.push([sLo,(sLo+sHi)/2],[(sLo+sHi)/2,sHi]);
          }
          for(const [lo,hi] of runs){
            // Include the ridge and the intersections with the flat plate so
            // a straight apron segment cannot pass through a pitched shell.
            const cuts=[lo,hi];
            if (tracedStreet) {
              const edge = ps.map(p=>[p[other],p[axis]*fasciaEdge+p[2]]);
              for (const [slope,intercept] of edge) {
                const u=(section.plate-intercept)/slope;
                if(u>lo&&u<hi)cuts.push(u);
              }
              for (const [i,[slope,intercept]] of edge.entries()) for (const [m,k] of edge.slice(i+1)) {
                const u=(k-intercept)/(slope-m);
                if(u>lo&&u<hi)cuts.push(u);
              }
              cuts.sort((a,c)=>a-c);
            }
            for (let i=0;i+1<cuts.length;i++){
              const a=cuts[i],c=cuts[i+1],ta=top(a),tc=top(c);
              if(c-a>1e-7&&Math.max(ta,tc)>z+1e-5)quad(apron,edgePoint(row,a,fasciaLine,z),edgePoint(row,c,fasciaLine,z),edgePoint(row,c,fasciaLine,tc),edgePoint(row,a,fasciaLine,ta));
            }
          }
          if(axis===0&&sign<0 || axis===1&&sign>0)for(let i=0;i<apron.length;i+=9){const c=apron.slice(i+3,i+6);apron.splice(i+3,3,...apron.slice(i+6,i+9));apron.splice(i+6,3,...c);}
          if(apron.length){
            apronEmitted = true;
            rememberFraming(porch, tagPart(mesh(local.roof,roofGeometry(roofFramePositions(section,apron)),kindMat('fascia',section),null,null,kindRef('fascia',section),'porch-fascia-extension'),'porch-fascia-extension'));
          }
        }
        // Boxed soffit from fascia back to beam/closed-end outer face (Rule 4).
        // Joins the existing soffit batch with zero extra draws or materials.
        // Supported roofs already own their finished underside, including its
        // overhang and ceiling material. Do not add a second layer below it.
        if (!isSupported(section) && overhangDepth > 1e-4 && (section.kind === 'shed' || section.gable_ends?.[row.side] !== 'pent') && sHi - sLo > 1e-5) {
          const soffit = [];
          if (isRake && isClosed) {
            const cuts = [sLo, sHi];
            for (const u of [fLo, fHi]) if (u > sLo + 1e-5 && u < sHi - 1e-5) cuts.push(u);
            for (let i = 0; i < ps.length; i++) for (let j = i + 1; j < ps.length; j++) {
              const pa = ps[i], pc = ps[j], den = pa[other] - pc[other];
              if (Math.abs(den) < 1e-8) continue;
              const u = -((pa[axis] - pc[axis]) * fasciaEdge + pa[2] - pc[2]) / den;
              if (u > sLo + 1e-5 && u < sHi - 1e-5) cuts.push(u);
            }
            cuts.sort((a, c) => a - c);
            const zRake = u => planeZAt(u, fasciaEdge) - FASCIA.depthFt;
            for (let i = 0; i + 1 < cuts.length; i++) {
              const a = cuts[i], c = cuts[i + 1];
              if (c - a <= 1e-5) continue;
              const za = zRake(a), zc = zRake(c);
              pushDownQuad(soffit,
                framePoint(a, faceLine, za), framePoint(c, faceLine, zc),
                edgePoint(row, c, fasciaEdge, zc), edgePoint(row, a, fasciaEdge, za));
            }
            // Close the vertical corner wedge at faceLine between the sloped rake
            // soffit and the horizontal eave soffit across the eave overhang band.
            if (row.cornerLow && fLo - sLo > 1e-4) {
              const zOuter = zRake(sLo), zInner = zRake(fLo), zEave = Math.min(z, zOuter);
              if (zInner > zEave + 1e-4) {
                pushOutwardTri(soffit,
                  framePoint(sLo, faceLine, zEave), framePoint(fLo, faceLine, zEave),
                  framePoint(fLo, faceLine, zInner), axis, sign);
                if (zOuter > zEave + 1e-4) {
                  pushOutwardTri(soffit,
                    framePoint(sLo, faceLine, zEave), framePoint(fLo, faceLine, zInner),
                    framePoint(sLo, faceLine, zOuter), axis, sign);
                }
              }
            }
            if (row.cornerHigh && sHi - fHi > 1e-4) {
              const zOuter = zRake(sHi), zInner = zRake(fHi), zEave = Math.min(z, zOuter);
              if (zInner > zEave + 1e-4) {
                pushOutwardTri(soffit,
                  framePoint(fHi, faceLine, zEave), framePoint(sHi, faceLine, zEave),
                  framePoint(fHi, faceLine, zInner), axis, sign);
                if (zOuter > zEave + 1e-4) {
                  pushOutwardTri(soffit,
                    framePoint(sHi, faceLine, zEave), framePoint(sHi, faceLine, zOuter),
                    framePoint(fHi, faceLine, zInner), axis, sign);
                }
              }
            }
          } else if (!isRake || apronEmitted) {
            const zFasciaBot = planeZAt((sLo + sHi) / 2, fasciaEdge) - FASCIA.depthFt;
            const zOuter = Math.min(z, zFasciaBot);
            const zInner = Math.max(z - BEAM_DEPTH, zOuter);
            pushDownQuad(soffit,
              framePoint(sLo, faceLine, zInner), framePoint(sHi, faceLine, zInner),
              edgePoint(row, sHi, fasciaEdge, zOuter), edgePoint(row, sLo, fasciaEdge, zOuter));
          }
          if (soffit.length) {
            rememberFraming(porch, tagPart(mesh(local.roof, roofGeometry(roofFramePositions(section, soffit)), kindMat('soffit', section), null, null, kindRef('soffit', section), 'porch-soffit'), 'porch-soffit'));
          }
        }
      }
      if (!isClosed) continue;
      const thickness=aligned?.thickness || BEAM_WIDTH, positions=[];
      const outerFace = line + sign * BEAM_WIDTH / 2, innerFace = outerFace - sign * thickness;
      const left = Math.min(outerFace, innerFace), right = Math.max(outerFace, innerFace);
      const roofTop=(u,face)=>{
        const [x,y]=framePoint(u,face,0,true);
        return Math.max(z,Math.min(...ps.map(p=>p[0]*x+p[1]*y+p[2]-ROOF_THICKNESS*Math.hypot(p[0],p[1],1))));
      };
      // Split at every roof-plane intersection, including asymmetric ridges
      // and clipped gables; both faces stop square to the roof underside.
      const cuts=[fLo,fHi];
      for(const face of [left,right])for(let i=0;i<ps.length;i++)for(let j=i+1;j<ps.length;j++){
        const a=ps[i],c=ps[j],along=1-axis,den=a[along]-c[along]+(a[axis]-c[axis])*(row.slope || 0);
        if(Math.abs(den)<1e-8)continue;
        const intercept=face-(row.slope || 0)*(row.along || 0);
        const u=-((a[axis]-c[axis])*intercept+a[2]-c[2])/den;if(u>fLo&&u<fHi)cuts.push(u);
      }
      cuts.sort((a,c)=>a-c);
      for(let i=0;i+1<cuts.length;i++){
        const a=cuts[i],c=cuts[i+1];
        const al=framePoint(a,left,z,true),cl=framePoint(c,left,z,true),ar=framePoint(a,right,z,true),cr=framePoint(c,right,z,true);
        const atl=framePoint(a,left,roofTop(a,left),true),ctl=framePoint(c,left,roofTop(c,left),true);
        const atr=framePoint(a,right,roofTop(a,right),true),ctr=framePoint(c,right,roofTop(c,right),true);
        quad(positions,al,cl,ctl,atl);quad(positions,cr,ar,atr,ctr);quad(positions,atl,ctl,ctr,atr);
        if(i===0)quad(positions,ar,al,atl,atr);
        if(i===cuts.length-2)quad(positions,cl,cr,ctr,ctl);
      }
      if(axis===0)for(let i=0;i<positions.length;i+=9){const c=positions.slice(i+3,i+6);positions.splice(i+3,3,...positions.slice(i+6,i+9));positions.splice(i+6,3,...c);}
      use(section,'roof',section.id);
      const siding=aligned?.faces?.[wallNormal(row.sourceWall || aligned).sign>0?'right':'left'] || aligned?.materials?.siding;
      rememberFraming(porch, tagPart(mesh(local.roof,roofGeometry(roofFramePositions(section,positions),true),mat('siding',level,siding),null,null,surfaceRef('siding',level,siding),'gable-end-wall'),'gable-end-wall'));
    }
    for(const section of allSections)for(const side of rakeSides(section)) {
      if (patch && !patch.roofs?.has(section.id)) continue;
      if(section.kind==='shed' || section.gable_ends?.[side]!=='pent')continue;
      const plainSection=section.roof_frame?{...section,roof_frame:null}:section,framed=porchRoofFrame(b,section);
      const axis=side[0]==='x'?0:1,other=1-axis,sign=side[1]==='0'?-1:1,bounds=roofBounds(plainSection);
      const rows=porchEdges.filter(r=>r.section===section&&r.side===side),edge=section.rect[axis+(sign>0?2:0)];
      const aligned=alignedEndWall(framed,(roofLevel(section)||first).id,axis,edge,section.rect[other],section.rect[other+2]);
      const line=rows.find(r=>r.wall)?.wall.from[axis] ?? aligned?.from[axis] ?? rows[0]?.line ?? edge,outer=bounds[axis+(sign>0?2:0)];
      if(sign*(outer-line)<=1e-5)continue;
      const row={axis},low=bounds[other],high=bounds[other+2],slope=(section.pitch || 0)/12;
      const eave=axis ? [bounds[0],(section.rect[1]+section.rect[3])/2] : [(section.rect[0]+section.rect[2])/2,bounds[1]];
      const z=heightAt([plainSection],...eave) ?? section.plate,innerZ=z+Math.abs(outer-line)*slope;
      let polygon=[edgePoint(row,low,outer,z),edgePoint(row,high,outer,z),edgePoint(row,high,line,innerZ),edgePoint(row,low,line,innerZ)];
      // The pent meets the sloping rakes: its low edge spans rake to rake,
      // while the high corners stop where they reach the main roof planes.
      for(const plane of planes(plainSection)){
        const clipped=[],distance=p=>plane[0]*p[0]+plane[1]*p[1]+plane[2]-p[2];let previous=polygon.at(-1);
        if(!previous)break;
        for(const p of polygon){const a=distance(previous),c=distance(p);
          if((a>=-1e-8)!==(c>=-1e-8))clipped.push(previous.map((v,k)=>v+a/(a-c)*(p[k]-v)));
          if(c>=-1e-8)clipped.push(p);previous=p;
        }
        polygon=clipped;
      }
      polygon=polygon.filter((p,i,all)=>Math.hypot(...p.map((v,k)=>v-all[(i+all.length-1)%all.length][k]))>1e-7);
      if(polygon.length<3)continue;
      if(polygon.reduce((n,p,i)=>{const q=polygon[(i+1)%polygon.length];return n+p[0]*q[1]-p[1]*q[0];},0)<0)polygon.reverse();
      const top=[];for(let i=1;i+1<polygon.length;i++)top.push(...polygon[0],...polygon[i],...polygon[i+1]);
      use(section,'roof',section.id);
      const pent=tagPart(mesh(local.roof,roofGeometry(roofFramePositions(section,top)),mat('roof',roofLevel(section),roofRef(section)),null,null,roofRef(section),'gable-pent'),'gable-pent');
      pent.userData.eaveAttachment=allSections.indexOf(section);
      const underside=[];
      for(let i=0;i<top.length;i+=9)
        for(const start of [i,i+6,i+3])underside.push(top[start],top[start+1],top[start+2]-FASCIA.depthFt);
      tagPart(mesh(local.roof,roofGeometry(roofFramePositions(section,underside)),kindMat('soffit',section),null,null,kindRef('soffit',section),'gable-pent-soffit'),'gable-pent-soffit');
      const fascia=[];
      for(let i=0;i<polygon.length;i++){
        const p=polygon[i],q=polygon[(i+1)%polygon.length];
        if(Math.abs(p[axis]-line)<1e-5&&Math.abs(q[axis]-line)<1e-5)continue;
        quad(fascia,p,p.map((v,k)=>k===2?v-FASCIA.depthFt:v),q.map((v,k)=>k===2?v-FASCIA.depthFt:v),q);
      }
      tagPart(mesh(local.roof,roofGeometry(roofFramePositions(section,fascia)),kindMat('fascia',section),null,null,kindRef('fascia',section),'gable-pent-fascia'),'gable-pent-fascia');
    }
    for (const room of b.rooms || []) {
      yield 'room-ceiling';
      // A roof-only patch still needs the same ceiling occluders as a cold
      // build. Calculate them without emitting or registering the room again.
      const captureOnly = patch && !patch.rooms.has(room.id);
      if (captureOnly && !pendingStitching.length) continue;
      const level = levels[room.level];
      if (!level || !(room.polygon?.length >= 3)) continue;
      if(!captureOnly)for(const row of roomDormers(room))dormerInterior(row,room);
      if (!flatCeilingOn(room)) {
        if (captureOnly) continue;
        const slot = vaultedCeilingSlot(plan, b, level, room);
        if (!slot) continue;
        const supports = ceilingSlabs.filter(s => s.level.elevation > level.elevation && s.elevation > roomFloor(level, room))
          .sort((a, c) => a.elevation - c.elevation);
        supports.push({ group: local.roof, positions: roofUndersideFor(level) });
        use(room, 'room', room.id);
        for (const [group, patch] of ceilingPatches(room, supports)) {
          rememberRoomCeiling(level, patch, room);
          const ceiling = mesh(group, roofGeometry(patch), kindMat('ceiling', room), null, null, kindRef('ceiling', room), 'ceiling');
          tagPart(ceiling, 'ceiling');
        }
        continue;
      }
      const isPorch = room.kind === 'porch';
      const porch = isPorch && porches.find(po => po.polygon && porchRoom(po) === room);
      const floorZ = porch ? (porch.floor ?? level.elevation) + (room.floor_offset_ft || 0) : roomFloor(level, room);
      drawFlatCeiling(room, 'room', room.id, level, floorZ, isPorch, captureOnly);
    }
    // Stairwell ceilings begin
    for(const row of dormerOpenings)if(!row.rooms.length)dormerInterior(row);
    const stairCutEdges = (stair, cut, cutLevel, floor, cutOutlines) => {
      const below = ordered[ordered.indexOf(cutLevel)-1];
      const ceilings = below ? (b.rooms || []).filter(r => r.level === below.id && r.polygon?.length >= 3
        && !['ghost', 'proposal'].includes(r.state) && !['porch', 'open_air', 'open-air', 'outdoor'].includes(r.kind)
        && flatCeilingOn(r)).map(r => ({polygon:r.polygon, z:roomCeilingZ(r,below)})) : [];
      // Reuse the actual final wall panels, including roof/room/slab refits.
      // Ordinary uncovered walls retain their authored height; they do not
      // automatically rise through a plenum to the slab above.
      const walls = below ? (b.walls || []).filter(w => w.level === below.id
        && !['ghost', 'proposal'].includes(w.state) && w.kind !== 'separator').flatMap(w => {
        const length = Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
        if (!length) return [];
        const u=w.to.map((v,i)=>(v-w.from[i])/length),n=[-u[1],u[0]],half=(w.thickness??.33)/2;
        const at=(s,t)=>w.from.map((v,i)=>v+u[i]*s+n[i]*t);
        const profile=wallProfiles.get(w.id);
        return (profile?.panels || [[0,length,w.height??below.ceiling,w.height??below.ceiling]])
          .filter(([a,b])=>b>a).map(([a,b,z0,z1])=>({
            polygon:[at(a,-half),at(b,-half),at(b,half),at(a,half)],
            height:p=>below.elevation+z0+(z1-z0)*((p[0]-w.from[0])*u[0]+(p[1]-w.from[1])*u[1]-a)/(b-a),
          }));
      }) : [];
      // Sloped soffit/shaft faces start at the floor and run upward. They
      // never cover this band below the slab, so it is required for both modes.
      return stairHoleEdges(stairOpening(stair, .01, cut), floor-FLOOR_SLAB_FT, floor, cutOutlines, {ceilings,walls});
    };
    for (const [index, stair] of (b.stairs || []).entries()) {
      if (patch && !patch.owners.has(stair.id || `stair:${index}`)) continue;
      if (stair.state === 'ghost' || stair.state === 'proposal') continue;
      const lower = levels[stair.level];
      const opening = lower ? stairOpening(stair, 0, { start: lower.elevation, elevation: stair.rise_to }) : [];
      if (!lower || !opening.length) continue;
      const upper = levels[stair.to_level] || ordered.find(l => Math.abs(l.elevation - stair.rise_to) < 1e-5);
      const openingBounds = polygonBounds(opening);
      const upperRooms = (b.rooms || []).filter(r => r.level === upper?.id && r.polygon?.length >= 3 && r.state !== 'ghost');
      const openKinds = ['porch', 'open_air', 'open-air', 'outdoor'];
      if (openKinds.includes(upper?.kind) || upperRooms.some(r => openKinds.includes(r.kind)
        && polygonsOverlap(r.polygon, opening)) || porches.some(po => ((upper && po.level === upper.id) || Math.abs(po.floor - stair.rise_to) < 1e-5)
        && po.polygon?.length >= 3 && polygonsOverlap(po.polygon, opening))) continue;
      const underUpper = upper && (outlines.get(upper.id) || []).some(poly => opening.every(p => contains(poly, p)));
      const headRoom = underUpper && upperRooms.find(r => r.state !== 'proposal' && contains(r.polygon, stair.to));
      const ceilingRoom = headRoom && flatCeilingOn(headRoom) ? headRoom : null;
      // Without an owning flat room, the open shaft keeps its roof-following cap.
      const upperCeiling = ceilingRoom ? roomCeilingZ(ceilingRoom, upper) : upper && upper.elevation + upper.ceiling;
      const ceilingMat = kindMat('ceiling', stair), ceilingRef = kindRef('ceiling', stair);
      use(stair, 'stair', `stair:${index}`);
      const draw = (group, patch) => {
        if (!patch.length) return;
        const ceiling = mesh(group, roofGeometry(patch, true), ceilingMat, null, null, ceilingRef, 'ceiling');
        tagPart(ceiling, 'ceiling');
      };
      const headFloors = new Map();
      const headFloor = level => {
        if (!headFloors.has(level.id)) {
          // First room containing the head, like the slab's room order.
          const room = (b.rooms || []).find(r => r.level === level.id && r.polygon?.length >= 3
            && contains(r.polygon, stair.to));
          headFloors.set(level.id, level.elevation + (room?.floor_offset_ft || 0));
        }
        return headFloors.get(level.id);
      };
      for (const cutLevel of ordered.filter(l => l.elevation > lower.elevation && l.elevation <= stair.rise_to)) {
        const cut = { start: lower.elevation, elevation: cutLevel.elevation }, cutOpening = stairOpening(stair, 0, cut);
        // This also closes an opening left out of upstairs room polygons,
        // where no individual slab contains a complete cutout. A flight can
        // cut more than one storey; every actual cut needs its thickness face.
        const cutOutlines = outlines.get(cutLevel.id) || [];
        if (!cutOpening.length || !cutOutlines.some(poly => trimHole(cutOpening, poly).length)) continue;
        const floor = headFloor(cutLevel);
        // Extruded slabs already wall holes and room notches. Sit the finish
        // just inside the opening so it hides those faces without z-fighting.
        draw(local[cutLevel.id], stairCutEdges(stair, cut, cutLevel, floor, cutOutlines));
      }
      const stacked = underUpper && (b.stairs || []).some(s => s.level === upper.id
        && !['ghost', 'proposal'].includes(s.state) && polygonsOverlap(stairOpening(s), opening));
      // The upper flight owns its volume and underside. Keep slab cut edges,
      // but never run this flight's soffit or shaft closures through that one.
      if (stair.ceiling === 'sloped' && underUpper && !stacked && !(stair.path?.length >= 3)) {
        const roof = roofUndersideFor(upper, true, true, false, ceilingRoom);
        if (!ceilingCaps.has(roof)) ceilingCaps.set(roof, prepareCeilingCaps(roof));
        const { soffit, sides, foot } = stairwellSoffit(stair, lower.elevation + lower.ceiling,
          upperCeiling, headFloor(upper),
          { preparedCaps: ceilingCaps.get(roof), floorZ: stair.rise_to, closureInset: .01, polygon: opening });
        draw(local[upper.id], [...soffit, ...sides, ...foot]);
      } else {
        const level = underUpper ? upper : lower;
        const supports = ceilingSlabs.filter(s => s.level.elevation > level.elevation && s.elevation > stair.rise_to)
          .sort((a, c) => a.elevation - c.elevation);
        const roof = roofUndersideFor(level, true, true, false, ceilingRoom);
        supports.push({ group: local.roof, positions: roof });
        if (!ceilingCaps.has(roof)) ceilingCaps.set(roof, prepareCeilingCaps(roof));
        for (const [group, patch] of flatCeilingPatches({ polygon: opening }, supports,
          underUpper ? upperCeiling : 1e9, {
            cuts: underUpper ? [...ceilingStairHoles(upper), ...(roomCeilingCoverage.get(upper.id) || [])
              .filter(c => boundsOverlap(c.bounds, openingBounds)).map(c => c.polygon)] : [],
            fallbackGroup: local.roof, requireSupport: underUpper ? hasRoofOverLevel(upper) : true,
            floorZ: stair.rise_to, preparedCaps: ceilingCaps.get(roof),
          })) draw(group, patch);
      }
    }
    // Stairwell ceilings end
    for (const [index, po] of porches.entries()) {
      yield 'porch';
      if (!po.polygon) continue;
      const porchId = po === b.porch ? 'porch' : `porch:${index}`;
      if (patch && !patch.porches?.has(po.id || porchId)) continue;
      use(po, 'porch', porchId);
      const room = porchRoom(po), foundation = porchFoundation(po.foundation), solid = foundation.type === 'solid';
      const floor = po.floor + (room?.floor_offset_ft || 0);
      const slabBottom = floor - (solid ? PORCH_SLAB_FT : POST_SLAB_FT);
      const onGrade = porchOnGrade(plan, b, po, floor, base);
      const restsOnRoof = porchRestsOnRoof(po, slabBottom, allSections);
      const framingBottom = solid || onGrade || restsOnRoof ? slabBottom : slabBottom - PORCH_BEAM_FT;
      const slot = (name, role) => material(() => materialSlot(foundation.materials[name], role, materialKit, tier, materials, mat));
      if (!room) {
        mesh(local[first.id], polygon(po.polygon, slabBottom, floor), mat('patio_concrete'),
          null, null, null, exteriorBake && tier !== 'low' ? 'porch-floor' : '');
        if (po.polygon.length >= 3 && flatCeilingOn(po)) {
          const porchLevel = levels[po.level || first.id] || first;
          drawFlatCeiling(po, 'porch', porchId, porchLevel, po.floor ?? porchLevel.elevation, true);
        }
      }
      if (!restsOnRoof && (solid || onGrade)) {
        mesh(local[first.id], porchPlinthGeometry(plan, b, po, slabBottom, base),
          solid ? slot('solid', 'base') : mat('patio_concrete'), null, null,
          solid ? surfaceRef('base', null, foundation.materials.solid) : null, 'foundation');
      } else if (!restsOnRoof) {
        const geometry = porchSupportGeometry(plan, b, po, floor, base);
        if (geometry.posts) mesh(local[first.id], geometry.posts, slot('posts', 'trim'), null, null,
          surfaceRef('trim', null, foundation.materials.posts), 'foundation-posts');
        if (geometry.beams) mesh(local[first.id], geometry.beams, slot('beams', 'trim'), null, null,
          surfaceRef('trim', null, foundation.materials.beams), 'foundation-beams');
        if (geometry.skirt) mesh(local[first.id], geometry.skirt, slot('skirt', 'lattice'), null, null,
          surfaceRef('lattice', null, foundation.materials.skirt), 'foundation-skirt');
      }
      // Infinity where no roof covers the point.
      const roofCapAt = (x, y, tuck = 0.05) => {
        const roof = lowestRoofAbove(sections, x, y, floor);
        // Tuck into the roof shell, allowing for the triangulated surface's
        // small difference from the analytic height at overlapping sections.
        const height = roof !== null && roof !== undefined ? roof - ROOF_THICKNESS + tuck : Infinity;
        return supportCap(x, y, floor, height);
      };
      const topAt = (x, y, tuck = 0.05) => {
        const capped = roofCapAt(x, y, tuck);
        return Number.isFinite(capped) ? capped : first.elevation + first.ceiling;
      };
      const sideRoomFor = next => room || { ...next, kind: 'porch', level: next.level || first.id };
      const clipPolyHalfPlane = (poly, nx, ny, d) => {
        if (!poly.length) return [];
        const out = [];
        let prev = poly[poly.length - 1], prevD = nx * prev[0] + ny * prev[1] - d;
        for (const cur of poly) {
          const curD = nx * cur[0] + ny * cur[1] - d;
          if ((prevD <= 1e-7) !== (curD <= 1e-7)) {
            const t = prevD / (prevD - curD);
            out.push([prev[0] + (cur[0] - prev[0]) * t, prev[1] + (cur[1] - prev[1]) * t]);
          }
          if (curD <= 1e-7) out.push(cur);
          prev = cur; prevD = curD;
        }
        const clean = [];
        for (const p of out) {
          const last = clean[clean.length - 1];
          if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 1e-6) clean.push(p);
        }
        if (clean.length > 1 && Math.hypot(clean[0][0] - clean[clean.length - 1][0], clean[0][1] - clean[clean.length - 1][1]) <= 1e-6) clean.pop();
        return clean.length >= 3 ? clean : [];
      };
      const polyArea2D = poly => {
        let a = 0;
        for (let i = 0; i < poly.length; i++) {
          const p = poly[i], q = poly[(i + 1) % poly.length];
          a += p[0] * q[1] - q[0] * p[1];
        }
        return Math.abs(a) * 0.5;
      };
      const fireplaceFramesFor = next => {
        const sr = sideRoomFor(next);
        return (next.fireplaces || []).map((fp, fpIndex) => ({
          fpIndex, fp, parsed: porchFireplace(fp), frame: porchFireplaceFrame(b, sr, fp),
        })).filter(entry => entry.frame);
      };
      const fireplaceFrames = fireplaceFramesFor(po);
      const columnResult = (c, fpList = fireplaceFrames) => {
        const h = c.size / 2;
        const x0 = c.at[0] - h, x1 = c.at[0] + h, y0 = c.at[1] - h, y1 = c.at[1] + h;
        const footprint = [[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
        const covers = roofsOver(allSections,footprint,floor);
        // Query the entire square, including a ridge/hip inside it and a
        // partial eave overlap whose post centre is outside the roof.
        const heights=covers.flatMap(s=>(roofClipFaces.get(s) || []).flatMap(face=> {
          let poly=face.polygon;
          for(const [nx,ny,d] of [[1,0,x1],[-1,0,-x0],[0,1,y1],[0,-1,-y0]]) poly=clipPolyHalfPlane(poly,nx,ny,d);
          return poly.map(([x,y])=>face.plane[0]*x+face.plane[1]*y+face.plane[2]);
        }));
        const safeTop = heights.length ? Math.max(...heights) : topAt(...c.at);
        // A traced post bears on the beam's underside. Use its actual
        // framed footprint, including the fitted corner ends.
        const beamSeats = tracedStreet ? (porchBeams.get(po.id || porchId) || [])
          .filter(beam => contains(beam.footprint,c.at)).map(beam => beam.bottom) : [];
        const top = Math.min(safeTop, ...beamSeats);
        if (solid && top <= floor) return { geometry: null, fullBox: null };
        const full = clipToRoofs(boxRect(x0,y0,x1,y1,floor,top),covers,{keep:'below',thickness:ROOF_THICKNESS});
        if (!full.attributes.position.count) { full.dispose(); return {geometry:null,fullBox:null}; }
        full.computeBoundingBox();const fullBox=full.boundingBox.clone();
        if (!fpList.length) return { geometry:full, fullBox };
        const finish = geometry => {
          if (geometry) {
            clipToRoofs(geometry,covers,{keep:'below',thickness:ROOF_THICKNESS});
            if (!geometry.attributes.position.count) { geometry.dispose(); geometry=null; }
          }
          return {geometry,fullBox};
        };
        let pieces2D = [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]];
        let overlapped = false;
        for (const { frame } of fpList) {
          const uX = [-frame.inward[1], frame.inward[0]];
          const uZ = [frame.inward[0], frame.inward[1]];
          const fX = uX[0] * frame.face[0] + uX[1] * frame.face[1];
          const fZ = uZ[0] * frame.face[0] + uZ[1] * frame.face[1];
          const halfW = frame.length / 2, D = frame.depth_ft;
          const nextPieces = [];
          for (const poly of pieces2D) {
            let inside = clipPolyHalfPlane(poly, -uX[0], -uX[1], halfW - fX);
            inside = clipPolyHalfPlane(inside, uX[0], uX[1], halfW + fX);
            inside = clipPolyHalfPlane(inside, -uZ[0], -uZ[1], D - fZ);
            inside = clipPolyHalfPlane(inside, uZ[0], uZ[1], fZ);
            if (!inside.length || polyArea2D(inside) <= 1e-6) {
              nextPieces.push(poly);
              continue;
            }
            overlapped = true;
            let rem = poly;
            for (const [nx, ny, d] of [
              [uX[0], uX[1], fX - halfW],
              [-uX[0], -uX[1], -(fX + halfW)],
              [uZ[0], uZ[1], fZ - D],
              [-uZ[0], -uZ[1], -fZ],
            ]) {
              const outPart = clipPolyHalfPlane(rem, nx, ny, d);
              if (outPart.length >= 3 && polyArea2D(outPart) > 1e-5) nextPieces.push(outPart);
              rem = clipPolyHalfPlane(rem, -nx, -ny, -d);
              if (!rem.length) break;
            }
          }
          pieces2D = nextPieces;
          if (!pieces2D.length) break;
        }
        if (!overlapped) return {geometry:full,fullBox};
        full.dispose();
        if (!pieces2D.length) return { geometry: null, fullBox };
        const extruded = pieces2D.map(poly => {
          const g = polygon(poly, floor, top);
          return g.index ? g.toNonIndexed() : g;
        });
        const merged = extruded.length === 1 ? extruded[0] : mergeGeometries(extruded);
        if (extruded.length > 1) for (const g of extruded) g.dispose();
        return finish(merged);
      };
      const columnGeometry = (c, fpList = fireplaceFrames) => columnResult(c, fpList).geometry;
      const sideBays = next => {
        const result = [];
        for (const run of sideRuns(b, sideRoomFor(next), next)) {
          const { edge, side, from, to } = run;
          const posts = [];
          for (const c of next.columns || []) {
            if (!c?.at) continue;
            const size = c.size || 0;
            const dx = c.at[0] - side.a[0], dy = c.at[1] - side.a[1];
            const u = dx * side.axis[0] + dy * side.axis[1];
            const d = Math.abs(dx * side.out[0] + dy * side.out[1]);
            if (d <= size / 2 + 0.1 + 1e-6 && u >= from - 1e-6 && u <= to + 1e-6) {
              posts.push({ u, half: size / 2 });
            }
          }
          posts.sort((p, q) => p.u - q.u);
          const bays = [];
          let cursor = from, startPost = false;
          for (const p of posts) {
            const pLo = Math.max(from, p.u - p.half), pHi = Math.min(to, p.u + p.half);
            if (pLo - cursor >= PORCH_SIDES.minRunFt - 1e-6) {
              bays.push({ lo: cursor, hi: pLo, startPost, endPost: true });
            }
            if (pHi > cursor) { cursor = pHi; startPost = true; }
          }
          if (to - cursor >= PORCH_SIDES.minRunFt - 1e-6) {
            bays.push({ lo: cursor, hi: to, startPost, endPost: false });
          }
          if (bays.length) result.push({ edge, side, from, to, bays });
        }
        return result;
      };
      const postContext = {pieceBounds, pickObjects};
      postGeometry.set(po.id, { group:local[first.id], adopt(group, bounds, picks) {
        this.group = group; postContext.pieceBounds = bounds; postContext.pickObjects = picks;
      }, material:()=>kindMat('column',po), columns(next) {
        const result=new Map(), rows=[], finish=kindMat('column',po), ref=kindRef('column',po), seed=`${b.id}:${po.id}`;
        const nextFps = fireplaceFramesFor(next);
        for (const [i,c] of (next.columns || []).entries()) {
          const geometry=columnGeometry(c, nextFps);result.set(postRef(next,i),geometry);if(!geometry)continue;
          if(ref?.uv)rows.push({geometry,material:finish,seed,offset:ref.uv,key:seed});
          else offsetSurfaceUvs(geometry,finish,seed);
        }
        offsetSurfaceUvParts(rows);return result;
      }, refreshCover(next) {
        const slab=postContext.pieceBounds.get(`${b.id}:${po.id}`)?.box, proxy=postContext.pickObjects.get(`${b.id}:${po.id}`);
        if (!slab || !proxy) return;
        const base=roomCoverBounds.get(po.id) || slab, cover=base.clone();
        if (porchSides(next).type === 'open') {
          for (const [i,c] of (next.columns || []).entries()) {
            const bounds=postContext.pieceBounds.get(`${b.id}:${postRef(next,i)}`)?.box;
            const outside=Math.hypot(Math.max(base.min.x-c.at[0],0,c.at[0]-base.max.x),Math.max(base.min.z+c.at[1],0,-c.at[1]-base.max.z));
            if (bounds && outside<=4) cover.union(bounds);
          }
        }
        setProxyCover(proxy, cover, slab);
      }, screenKey: (next, edgeRows = null) => {
        const rows = (edgeRows || postGeometry.screenRows(porches.map(p => p === po ? next : p))).get(next) || [];
        // Posts can change these projections without changing any beam row.
        const ends = fireplaceFramesFor(next).map(({ frame, parsed }) => {
          const obstacles = porchFireplaceObstacles(b, sideRoomFor(next), next, frame, parsed);
          return [['mantel', frame.length / 2, PORCH_FIREPLACE.mantelOverhangFt],
            ['hearth', frame.firebox.width_ft / 2, PORCH_FIREPLACE.hearthOverhangFt]]
            .map(([slot, half, overhang]) => {
              if (!parsed[slot]) return null;
              const end = fireplaceEnds(half, overhang, obstacles[slot]);
              return [end.left, end.right].map(v => Math.round(v * 1e4) / 1e4);
            });
        });
        return JSON.stringify([porchSides(next), next.doors || [], next.fireplaces || [], sideBays(next).map(({ edge, from, to, bays }) => [edge, from, to, bays]), rows, ends]);
      } });
      for (const [columnIndex, c] of (po.columns || []).entries()) {
        const { geometry, fullBox } = columnResult(c, fireplaceFrames);
        if (!fullBox) continue;
        const porchId = activePiece.pieceId;
        activePiece = { ...activePiece, kind: 'porch_post', pieceId: postRef(po, columnIndex), parentPieceId: porchId, part: 'column' };
        const postKey = ownerKey(activePiece);
        if (geometry) {
          tagPart(mesh(local[first.id], geometry, kindMat('column', po), null, `${b.id}:${porchId}`, kindRef('column', po), 'column'), 'column');
          records.get(postKey).box.union(fullBox);
        } else {
          if (!pieces.has(postKey)) pieces.set(postKey, []);
          if (!records.has(postKey)) records.set(postKey, { data: { ...activePiece }, group: local[first.id], box: new THREE.Box3() });
          records.get(postKey).box.union(fullBox);
        }
        if (!porchColumnBounds.has(porchId)) porchColumnBounds.set(porchId, new THREE.Box3());
        const bounds = records.get(postKey).box;
        const slab = records.get(`${b.id}:${porchId}`)?.box;
        // Existing houses include posts a few feet beyond a porch outline.
        // Keep their historical cover bytes, but a remote moved post cannot
        // stretch that box across the yard (same 4 ft vicinity as following).
        const outside = slab ? Math.hypot(Math.max(slab.min.x-c.at[0],0,c.at[0]-slab.max.x),
          Math.max(slab.min.z+c.at[1],0,-c.at[1]-slab.max.z)) : 0;
        if (outside <= 4) porchColumnBounds.get(porchId).union(bounds);
        use(po, 'porch', porchId);
      }
      for (const [stairIndex, stair] of (po.stairs || []).entries()) {
        const frame = porchStairFrame(b, room || { ...po, kind: 'porch', level: po.level || first.id }, stair);
        if (!frame) continue;
        // Sample the actual lot terrain, then return the emitted geometry to
        // the same building-local group as the slab (including its base).
        const angle = (b.rotation || 0) * Math.PI / 180, cos = Math.cos(angle), sin = Math.sin(angle);
        const rotate = p => [cos * p[0] - sin * p[1], sin * p[0] + cos * p[1]];
        const a = rotate(frame.a), worldFrame = { ...frame,
          a: [a[0] + position[0], a[1] + position[1]], axis: rotate(frame.axis), out: rotate(frame.out) };
        const porchPiece = activePiece;
        activePiece = { ...porchPiece, kind: 'porch_stair', pieceId: stairRef(po, stairIndex), parentPieceId: porchPiece.pieceId, part: 'stair' };
        stairFlight(plan, worldFrame, base + floor, stair, (geometry, part, role, stairSlot) => {
          geometry.translate(-position[0], -base, position[1]).rotateY(-angle);
          // Unslotted bodies share the solid foundation (or the porch slab
          // for post foundations); treads share the slab's finish and UVs.
          const foundationBody = !stairSlot && part === 'riser' && solid;
          const slabPart = !stairSlot && part !== 'rail' && !foundationBody;
          const slabLevel = room ? levels[room.level] : null;
          const ref = foundationBody ? surfaceRef('base', null, foundation.materials.solid)
            : slabPart ? surfaceRef('patio_concrete', slabLevel, room?.floor_material) : surfaceRef(role, null, stairSlot);
          const finish = foundationBody ? slot('solid', 'base') : slabPart ? mat('patio_concrete', slabLevel, room?.floor_material)
            : ref.accent && (part === 'tread' || part === 'riser') ? mat(role, null, stairSlot)
            : material(() => materialSlot(stairSlot, role, materialKit, tier, materials, mat));
          tagPart(mesh(local[first.id], geometry, finish, null, `${b.id}:${porchPiece.pieceId}`,
            ref, `stair:${part}`), 'stair');
        }, null, base + floor, { topTread: !!stair.materials?.tread });
        activePiece = porchPiece;
      }
      const sides = porchSides(po);
      const sideRoom = sideRoomFor(po);
      const doorFrames = (po.doors || []).map((door, doorIndex) => ({
        doorIndex, door, parsed: porchDoor(door), frame: porchDoorFrame(b, sideRoom, door),
      })).filter(entry => entry.frame);
      if (sides.type !== 'open' || doorFrames.length || fireplaceFrames.length) {
        const face = PORCH_SIDES.frameFaceFt, depth = PORCH_SIDES.frameDepthFt, jamb = PORCH_DOOR.jambFt;
        const beams = porchBeams.get(po.id || porchId) || [];
        const sidePoint = (side, u) => [side.a[0] + side.axis[0] * u, side.a[1] + side.axis[1] * u];
        const bayBeamBottom = (side, u0, u1) => {
          const p0 = sidePoint(side, u0), p1 = sidePoint(side, u1);
          let best = Infinity;
          for (const beam of beams) {
            const q0 = beam.section.roof_frame ? roofPoint(beam.section, p0, true) : p0;
            const q1 = beam.section.roof_frame ? roofPoint(beam.section, p1, true) : p1;
            const tol = Math.max(1, Math.abs(beam.line - (beam.edgeLine ?? beam.line)) + 0.1) + 1e-5;
            if (Math.abs(q0[beam.axis] - framingLineAt(beam, q0[1-beam.axis])) > tol || Math.abs(q1[beam.axis] - framingLineAt(beam, q1[1-beam.axis])) > tol) continue;
            const other = 1 - beam.axis;
            const lo = Math.min(q0[other], q1[other]), hi = Math.max(q0[other], q1[other]);
            if (Math.min(hi, beam.high) - Math.max(lo, beam.low) > 1e-5) best = Math.min(best, beam.bottom);
          }
          return best;
        };
        const flatCeilingZ = porchFlatCeilings.get(room?.id) ?? porchFlatCeilings.get(po.id || porchId);
        let roofEdges2D = null;
        const getRoofEdges2D = () => {
          if (roofEdges2D) return roofEdges2D;
          roofEdges2D = [];
          for (const pos of [roofLayers?.positions || envelope.positions, ...supportedRoofUndersides.map(s => s.positions)]) {
            if (!pos) continue;
            for (let i = 0; i < pos.length; i += 9) {
              for (let j = 0; j < 3; j++) {
                const a = i + j * 3, c = i + ((j + 1) % 3) * 3;
                roofEdges2D.push([[pos[a], pos[a + 1]], [pos[c], pos[c + 1]]]);
              }
            }
          }
          return roofEdges2D;
        };
        const sampleProfile = (side, u0, u1) => {
          const p0 = sidePoint(side, u0), p1 = sidePoint(side, u1);
          const dx = p1[0] - p0[0], dy = p1[1] - p0[1], len = u1 - u0;
          const cuts = [u0, u1];
          const steps = Math.max(1, Math.ceil(len * 2));
          for (let k = 1; k < steps; k++) cuts.push(u0 + len * k / steps);
          for (const [a, c] of getRoofEdges2D()) {
            const ex = c[0] - a[0], ey = c[1] - a[1], den = dx * ey - dy * ex;
            if (Math.abs(den) < 1e-8) continue;
            const ax = a[0] - p0[0], ay = a[1] - p0[1];
            const t = (ax * ey - ay * ex) / den, v = (ax * dy - ay * dx) / den;
            if (t > 1e-5 && t < 1 - 1e-5 && v >= -1e-6 && v <= 1 + 1e-6) cuts.push(u0 + t * len);
          }
          cuts.sort((a, b) => a - b);
          const dedup = [];
          for (const u of cuts) if (!dedup.length || u - dedup[dedup.length - 1] > 1e-5) dedup.push(u);
          if (dedup.length && dedup[dedup.length - 1] < u1 - 1e-6) dedup.push(u1);
          const raw = dedup.map(u => {
            // A supported cover is cut exactly at the house wall. Evaluate
            // endpoint heights just inside the bay, retaining its coordinates.
            const sampleU = Math.max(u0 + 1e-4, Math.min(u1 - 1e-4, u));
            const p = sidePoint(side, sampleU);
            // Both faces of the frame must fit below the covering roof. A face
            // past a flush roof edge is uncovered and must not cap the other.
            const z = Math.min(...[-depth / 2, 0, depth / 2].map(d =>
              roofCapAt(p[0] + d * side.out[0], p[1] + d * side.out[1], 0)));
            return [u, Number.isFinite(z) ? z : first.elevation + first.ceiling];
          });
          const capped = [];
          for (let i = 0; i < raw.length; i++) {
            const [u, z] = raw[i];
            if (flatCeilingZ !== undefined && i > 0) {
              const [pu, pz] = raw[i - 1];
              if ((pz - flatCeilingZ) * (z - flatCeilingZ) < -1e-10) {
                const frac = (flatCeilingZ - pz) / (z - pz);
                capped.push([pu + (u - pu) * frac, flatCeilingZ]);
              }
            }
            capped.push([u, flatCeilingZ !== undefined ? Math.min(z, flatCeilingZ) : z]);
          }
          const out = [capped[0]];
          for (let i = 1; i + 1 < capped.length; i++) {
            const prev = out[out.length - 1], cur = capped[i], next = capped[i + 1];
            const t = (cur[0] - prev[0]) / (next[0] - prev[0]);
            const interp = prev[1] + (next[1] - prev[1]) * t;
            if (Math.abs(cur[1] - interp) > 1e-4) out.push(cur);
          }
          if (capped.length > 1) out.push(capped[capped.length - 1]);
          return out;
        };
        const evalProfile = (pts, u) => {
          if (u <= pts[0][0] + 1e-7) return pts[0][1];
          const last = pts[pts.length - 1];
          if (u >= last[0] - 1e-7) return last[1];
          for (let i = 0; i + 1 < pts.length; i++) {
            const [u0, z0] = pts[i], [u1, z1] = pts[i + 1];
            if (u <= u1 + 1e-7) return u1 - u0 > 1e-9 ? z0 + (z1 - z0) * ((u - u0) / (u1 - u0)) : z0;
          }
          return last[1];
        };
        const sliceProfile = (pts, a, b) => {
          const out = [[a, evalProfile(pts, a)]];
          for (const p of pts) if (p[0] > a + 1e-5 && p[0] < b - 1e-5) out.push(p);
          out.push([b, evalProfile(pts, b)]);
          return out;
        };
        const offsetProfile = (pts, delta, minZ) => {
          const out = [];
          for (let i = 0; i < pts.length; i++) {
            const [u, z] = pts[i], oz = z + delta;
            if (i > 0) {
              const [pu, pz] = pts[i - 1], poz = pz + delta;
              if ((poz - minZ) * (oz - minZ) < -1e-10) {
                const frac = (minZ - poz) / (oz - poz);
                out.push([pu + (u - pu) * frac, minZ]);
              }
            }
            out.push([u, Math.max(minZ, oz)]);
          }
          return out;
        };
        const addBox = (bucket, side, u0, u1, z0, z1, d = depth, outOffset = 0) => {
          const w = u1 - u0, h = z1 - z0;
          if (w <= 1e-5 || h <= 1e-5) return;
          const mid = (u0 + u1) / 2, p = sidePoint(side, mid);
          const px = p[0] + side.out[0] * outOffset, py = p[1] + side.out[1] * outOffset;
          bucket.push(boxGeometry(w, h, d).rotateY(Math.atan2(side.axis[1], side.axis[0])).translate(px, (z0 + z1) / 2, -py));
        };
        const addScreen = (bucket, side, u0, u1, z0, z1) => {
          if (u1 - u0 <= 1e-5 || z1 - z0 <= 1e-5) return;
          const shape = new THREE.Shape();
          shape.moveTo(u0, z0); shape.lineTo(u1, z0); shape.lineTo(u1, z1); shape.lineTo(u0, z1); shape.closePath();
          bucket.push(new THREE.ShapeGeometry(shape).applyMatrix4(wallBasis(side.a, side.b, 0).matrix));
        };
        const addVerticalProfile = (bucket, side, u0, u1, zBot, topPts, d = depth) => {
          if (u1 - u0 <= 1e-5) return;
          const pts = sliceProfile(topPts, u0, u1);
          if (Math.max(...pts.map(p => p[1])) <= zBot + 1e-5) return;
          if (pts.length === 2 && Math.abs(pts[0][1] - pts[1][1]) <= 1e-5) {
            addBox(bucket, side, u0, u1, zBot, pts[0][1], d);
            return;
          }
          const poly = [[u0, zBot], [u1, zBot]];
          for (let i = pts.length - 1; i >= 0; i--) {
            const z = Math.max(zBot, pts[i][1]);
            if (i === pts.length - 1 && z <= zBot + 1e-6) continue;
            if (i === 0 && z <= zBot + 1e-6) continue;
            poly.push([pts[i][0], z]);
          }
          if (poly.length >= 3) bucket.push(panelPrism(poly, side.a, side.axis, d));
        };
        const addTopRailProfile = (bucket, side, pts, minZ) => {
          const botPts = offsetProfile(pts, -face, minZ);
          const us = [...new Set([...pts.map(p => p[0]), ...botPts.map(p => p[0])])].sort((a, b) => a - b);
          for (let i = 0; i + 1 < us.length; i++) {
            const u0 = us[i], u1 = us[i + 1];
            if (u1 - u0 <= 1e-5) continue;
            const t0 = Math.max(minZ, evalProfile(pts, u0)), t1 = Math.max(minZ, evalProfile(pts, u1));
            const b0 = Math.max(minZ, t0 - face), b1 = Math.max(minZ, t1 - face);
            if (t0 - b0 <= 1e-5 && t1 - b1 <= 1e-5) continue;
            if (Math.abs(t1 - t0) <= 1e-5 && Math.abs(b1 - b0) <= 1e-5) {
              addBox(bucket, side, u0, u1, b0, t0);
            } else {
              const poly = [[u0, b0], [u1, b1]];
              if (t1 - b1 > 1e-6) poly.push([u1, t1]);
              if (t0 - b0 > 1e-6) poly.push([u0, t0]);
              if (poly.length >= 3) bucket.push(panelPrism(poly, side.a, side.axis, depth));
            }
          }
        };
        const addScreenProfile = (bucket, side, zBot, topPts) => {
          const clipped = offsetProfile(topPts, 0, zBot);
          let run = [];
          const flush = () => {
            if (run.length >= 2) {
              const u0 = run[0][0], u1 = run[run.length - 1][0];
              if (u1 - u0 > 1e-5) {
                const shape = new THREE.Shape();
                shape.moveTo(u0, zBot); shape.lineTo(u1, zBot);
                for (let i = run.length - 1; i >= 0; i--) {
                  if (i === run.length - 1 && run[i][1] <= zBot + 1e-6) continue;
                  if (i === 0 && run[i][1] <= zBot + 1e-6) continue;
                  shape.lineTo(run[i][0], run[i][1]);
                }
                shape.closePath();
                bucket.push(new THREE.ShapeGeometry(shape).applyMatrix4(wallBasis(side.a, side.b, 0).matrix));
              }
            }
            run = [];
          };
          for (let i = 0; i + 1 < clipped.length; i++) {
            const a = clipped[i], c = clipped[i + 1];
            if (Math.max(a[1], c[1]) > zBot + 1e-5) {
              if (!run.length) run.push(a);
              run.push(c);
            } else {
              flush();
            }
          }
          flush();
        };
        const midTop = floor + sides.rail_in / 12, midBot = midTop - face, plateTop = floor + face;
        if (sides.type !== 'open') {
          const frameParts = [], lowerParts = [], kneeParts = [], screenParts = [];
          for (const { edge, side, bays } of sideBays(po)) {
            const edgeDoors = doorFrames.filter(d => d.frame.edge === edge);
            for (const bay of bays) {
              if (bay.hi - bay.lo <= 1e-4) continue;
              const isScreened = sides.type === 'screened';
              const doorAtStart = !bay.startPost && edgeDoors.some(d => Math.abs((d.frame.start + d.frame.length) - bay.lo) < 1e-4);
              const doorAtEnd = !bay.endPost && edgeDoors.some(d => Math.abs(d.frame.start - bay.hi) < 1e-4);
              const beamBottom = isScreened ? bayBeamBottom(side, bay.lo, bay.hi) : Infinity;
              const followProfile = isScreened && !Number.isFinite(beamBottom);
              if (followProfile) {
                const bayPts = sampleProfile(side, bay.lo, bay.hi);
                if (Math.max(...bayPts.map(p => p[1])) <= floor + 1e-4) continue;
                let clearLo = bay.lo, clearHi = bay.hi;
                if (!bay.startPost && !bay.endPost && bay.hi - bay.lo <= 2 * face + 1e-5) {
                  const fillLo = doorAtStart ? bay.lo + face : bay.lo;
                  const fillHi = doorAtEnd ? bay.hi - face : bay.hi;
                  if (fillHi - fillLo > 1e-4) addVerticalProfile(frameParts, side, fillLo, fillHi, floor, bayPts);
                  continue;
                }
                if (!bay.startPost) {
                  if (!doorAtStart) addVerticalProfile(frameParts, side, bay.lo, Math.min(bay.hi, bay.lo + face), floor, bayPts);
                  clearLo = bay.lo + face;
                }
                if (!bay.endPost) {
                  if (!doorAtEnd) addVerticalProfile(frameParts, side, Math.max(clearLo, bay.hi - face), bay.hi, floor, bayPts);
                  clearHi = bay.hi - face;
                }
                const clearWidth = clearHi - clearLo;
                if (clearWidth <= 1e-4) continue;
                const clearPts = sliceProfile(bayPts, clearLo, clearHi);
                const platePts = clearPts.map(([u, z]) => [u, Math.min(plateTop, z)]);
                addVerticalProfile(frameParts, side, clearLo, clearHi, floor, platePts);
                addTopRailProfile(frameParts, side, clearPts, plateTop);
                const topBotPts = offsetProfile(clearPts, -face, plateTop);
                const subCount = clearWidth > PORCH_SIDES.mullionMaxFt + 1e-6
                  ? Math.max(1, Math.ceil((clearWidth - 1e-6) / PORCH_SIDES.mullionMaxFt)) : 1;
                const subW = (clearWidth - (subCount - 1) * face) / subCount;
                const subBays = [];
                for (let k = 0; k < subCount; k++) {
                  const sLo = clearLo + k * (subW + face), sHi = sLo + subW;
                  if (sHi - sLo > 1e-4) subBays.push([sLo, sHi]);
                  if (k + 1 < subCount) addVerticalProfile(frameParts, side, sHi, sHi + face, plateTop, topBotPts);
                }
                for (const [sLo, sHi] of subBays) {
                  const subBotPts = sliceProfile(topBotPts, sLo, sHi);
                  const minSubBot = Math.min(...subBotPts.map(p => p[1]));
                  const maxSubBot = Math.max(...subBotPts.map(p => p[1]));
                  const hasMid = midTop <= minSubBot + 1e-4 && midBot >= plateTop - 1e-4;
                  if (hasMid) {
                    addBox(frameParts, side, sLo, sHi, midBot, midTop);
                    if (maxSubBot > midTop + 1e-4) addScreenProfile(screenParts, side, midTop, subBotPts);
                    if (midBot > plateTop + 1e-4) {
                      if (sides.lower === 'screen') {
                        addScreen(screenParts, side, sLo, sHi, plateTop, midBot);
                      } else if (sides.lower === 'knee_wall') {
                        kneeParts.push(panelPrism([[sLo, plateTop], [sHi, plateTop], [sHi, midBot], [sLo, midBot]],
                          side.a, side.axis, PORCH_SIDES.kneeDepthFt));
                      } else {
                        const p0 = sidePoint(side, sLo), p1 = sidePoint(side, sHi);
                        buildRailing([p0[0], p0[1], plateTop], [p1[0], p1[1], plateTop],
                          { style: sides.lower, height_in: (midBot - plateTop) * 12 },
                          g => lowerParts.push(g), 0, true, true);
                      }
                    }
                  } else if (maxSubBot > plateTop + 1e-4) {
                    if (sides.lower === 'screen') {
                      addScreenProfile(screenParts, side, plateTop, subBotPts);
                    } else if (sides.lower === 'knee_wall') {
                      addVerticalProfile(kneeParts, side, sLo, sHi, plateTop, subBotPts, PORCH_SIDES.kneeDepthFt);
                    } else {
                      if (minSubBot > plateTop + 1e-4) {
                        const p0 = sidePoint(side, sLo), p1 = sidePoint(side, sHi);
                        buildRailing([p0[0], p0[1], plateTop], [p1[0], p1[1], plateTop],
                          { style: sides.lower, height_in: (minSubBot - plateTop) * 12 },
                          g => lowerParts.push(g), 0, true, true);
                      }
                      if (maxSubBot > Math.max(plateTop, minSubBot) + 1e-4) {
                        addScreenProfile(screenParts, side, Math.max(plateTop, minSubBot), subBotPts);
                      }
                    }
                  }
                }
                continue;
              }
              const topZ = isScreened ? beamBottom : midTop;
              if (topZ <= floor + 1e-4) continue;
              let clearLo = bay.lo, clearHi = bay.hi;
              if (!bay.startPost && !bay.endPost && bay.hi - bay.lo <= 2 * face + 1e-5) {
                const fillLo = doorAtStart ? bay.lo + face : bay.lo;
                const fillHi = doorAtEnd ? bay.hi - face : bay.hi;
                if (fillHi - fillLo > 1e-4) addBox(frameParts, side, fillLo, fillHi, floor, topZ);
                continue;
              }
              if (!bay.startPost) {
                if (!doorAtStart) addBox(frameParts, side, bay.lo, Math.min(bay.hi, bay.lo + face), floor, topZ);
                clearLo = bay.lo + face;
              }
              if (!bay.endPost) {
                if (!doorAtEnd) addBox(frameParts, side, Math.max(clearLo, bay.hi - face), bay.hi, floor, topZ);
                clearHi = bay.hi - face;
              }
              const clearWidth = clearHi - clearLo;
              if (clearWidth <= 1e-4) continue;
              if (isScreened) {
                const topBot = Math.max(plateTop, topZ - face);
                addBox(frameParts, side, clearLo, clearHi, floor, Math.min(plateTop, topZ));
                if (topZ > plateTop + 1e-4) addBox(frameParts, side, clearLo, clearHi, topBot, topZ);
                const subCount = clearWidth > PORCH_SIDES.mullionMaxFt + 1e-6
                  ? Math.max(1, Math.ceil((clearWidth - 1e-6) / PORCH_SIDES.mullionMaxFt)) : 1;
                const subW = (clearWidth - (subCount - 1) * face) / subCount;
                const subBays = [];
                for (let k = 0; k < subCount; k++) {
                  const sLo = clearLo + k * (subW + face), sHi = sLo + subW;
                  if (sHi - sLo > 1e-4) subBays.push([sLo, sHi]);
                  if (k + 1 < subCount && topBot > plateTop + 1e-4) {
                    addBox(frameParts, side, sHi, sHi + face, plateTop, topBot);
                  }
                }
                const hasMid = midTop <= topBot + 1e-4 && midBot >= plateTop - 1e-4;
                for (const [sLo, sHi] of subBays) {
                  if (hasMid) addBox(frameParts, side, sLo, sHi, midBot, midTop);
                  if (topBot > midTop + 1e-4) addScreen(screenParts, side, sLo, sHi, hasMid ? midTop : plateTop, topBot);
                  const lowerTop = hasMid ? midBot : topBot;
                  if (lowerTop > plateTop + 1e-4) {
                    if (sides.lower === 'screen') {
                      addScreen(screenParts, side, sLo, sHi, plateTop, lowerTop);
                    } else if (sides.lower === 'knee_wall') {
                      kneeParts.push(panelPrism([[sLo, plateTop], [sHi, plateTop], [sHi, lowerTop], [sLo, lowerTop]],
                        side.a, side.axis, PORCH_SIDES.kneeDepthFt));
                    } else {
                      const p0 = sidePoint(side, sLo), p1 = sidePoint(side, sHi);
                      buildRailing([p0[0], p0[1], plateTop], [p1[0], p1[1], plateTop],
                        { style: sides.lower, height_in: (lowerTop - plateTop) * 12 },
                        g => lowerParts.push(g), 0, true, true);
                    }
                  }
                }
              } else {
                addBox(frameParts, side, clearLo, clearHi, midBot, midTop);
                if (midBot > floor + 1e-4) {
                  const p0 = sidePoint(side, clearLo), p1 = sidePoint(side, clearHi);
                  buildRailing([p0[0], p0[1], floor], [p1[0], p1[1], floor],
                    { style: sides.lower, height_in: (midBot - floor) * 12 },
                    g => lowerParts.push(g), 0, true, true);
                }
              }
            }
          }
          const emitSides = (parts, finish, ref, bakePart) => {
            const geometry = mergeParts(parts);
            if (!geometry) return;
            tagPart(mesh(local[first.id], geometry, finish, null, null, ref, bakePart), 'porch_sides');
          };
          if (frameParts.length) {
            const frameMat = sides.materials.frame
              ? material(() => materialSlot(sides.materials.frame, 'trim', materialKit, tier, materials, mat))
              : kindMat('column', po);
            const frameRef = sides.materials.frame ? surfaceRef('trim', null, sides.materials.frame) : kindRef('column', po);
            emitSides(frameParts, frameMat, frameRef, 'porch-sides-frame');
          }
          if (lowerParts.length) {
            const lowerMat = material(() => materialSlot(sides.materials.lower, 'black_metal', materialKit, tier, materials, mat));
            emitSides(lowerParts, lowerMat, surfaceRef('black_metal', null, sides.materials.lower), 'porch-sides-lower');
          }
          if (kneeParts.length) {
            const kneeMat = material(() => materialSlot(sides.materials.knee, 'siding', materialKit, tier, materials, mat));
            emitSides(kneeParts, kneeMat, surfaceRef('siding', null, sides.materials.knee), 'porch-sides-knee');
          }
          if (screenParts.length) {
            const screenMat = sides.materials.screen
              ? material(() => materialSlot(sides.materials.screen, 'screen', materialKit, tier, materials, mat))
              : kindMat('screen', po);
            const screenRef = sides.materials.screen ? surfaceRef('screen', null, sides.materials.screen) : kindRef('screen', po);
            emitSides(screenParts, screenMat, screenRef, 'porch-sides-screen');
          }
        }
        if (doorFrames.length) {
          const skippedEdges = new Set(sides.skip.map(p => skipEdge(b, sideRoom, p)).filter(e => e !== null));
          const porchPiece = activePiece, doorSeed = `${b.id}:${porchPiece.pieceId}`;
          const leafDepth = 1 / 12, doubleGap = 0.25 / 12;
          for (const { doorIndex, door, parsed, frame } of doorFrames) {
            const side = roomSide(sideRoom, frame.edge);
            if (!side) continue;
            activePiece = { ...porchPiece, kind: 'porch_door', pieceId: doorRef(po, doorIndex), parentPieceId: porchPiece.pieceId, part: 'door' };
            const sideType = skippedEdges.has(frame.edge) ? 'open' : sides.type;
            const u0 = frame.start, u1 = frame.start + frame.length;
            const doorFrameSlot = parsed.materials.frame || sides.materials.frame;
            const doorFrameMat = doorFrameSlot
              ? material(() => materialSlot(doorFrameSlot, 'trim', materialKit, tier, materials, mat))
              : kindMat('column', po);
            const doorFrameRef = doorFrameSlot ? surfaceRef('trim', null, doorFrameSlot) : kindRef('column', po);
            const doorScreenSlot = parsed.materials.screen || sides.materials.screen;
            const doorScreenMat = doorScreenSlot
              ? material(() => materialSlot(doorScreenSlot, 'screen', materialKit, tier, materials, mat))
              : kindMat('screen', po);
            const doorScreenRef = doorScreenSlot ? surfaceRef('screen', null, doorScreenSlot) : kindRef('screen', po);
            const doorFrameParts = [], doorScreenParts = [], doorLowerParts = [];
            const addDoorHardware = (l0, l1, zBot, zTop, hingeLeft, isGate) => {
              const spanH = zTop - zBot;
              if (spanH < 0.8 || l1 - l0 <= face) return;
              const knuckleW = 0.75 / 12, knuckleH = 3.5 / 12, knuckleD = 0.75 / 12;
              const knuckleLo = hingeLeft ? l0 : l1 - knuckleW;
              const knuckleOut = depth / 2 + knuckleD / 2 - 0.1 / 12;
              const zs = isGate
                ? [zBot + spanH * 0.25, zBot + spanH * 0.75]
                : [zBot + 1, (zBot + zTop) / 2, zTop - 1].filter(z => z - knuckleH / 2 >= zBot + 0.05 && z + knuckleH / 2 <= zTop - 0.05);
              for (const hz of zs) {
                addBox(doorFrameParts, side, knuckleLo, knuckleLo + knuckleW, hz - knuckleH / 2, hz + knuckleH / 2, knuckleD, knuckleOut);
              }
              const latchU = hingeLeft ? l1 - face / 2 : l0 + face / 2;
              const pullW = 0.6 / 12, pullH = isGate ? 4.5 / 12 : 7 / 12, pullStand = 0.9 / 12, pullBar = 0.6 / 12;
              const pullZ = isGate
                ? Math.max(zBot + face + pullH / 2, zTop - face - pullH / 2)
                : Math.min(zTop - face - pullH / 2 - 0.1, Math.max(zBot + face + pullH / 2 + 0.1, midTop + 0.35));
              for (const sign of [1, -1]) {
                addBox(doorFrameParts, side, latchU - pullW / 2, latchU + pullW / 2, pullZ - pullH / 2, pullZ + pullH / 2, pullBar, sign * (leafDepth / 2 + pullStand));
                for (const dz of [pullH / 2 - pullW / 2, -(pullH / 2 - pullW / 2)]) {
                  addBox(doorFrameParts, side, latchU - pullW / 2, latchU + pullW / 2, pullZ + dz - pullW / 2, pullZ + dz + pullW / 2, pullStand, sign * (leafDepth / 2 + pullStand / 2));
                }
              }
            };
            const leafSpans = frame.double
              ? [[u0, (u0 + u1) / 2 - doubleGap / 2, true], [(u0 + u1) / 2 + doubleGap / 2, u1, false]]
              : [[u0, u1, frame.hinge === 'left']];
            let holeHeight = 0;
            if (sideType === 'railing') {
              const gateTop = midTop;
              holeHeight = Math.max(0, gateTop - floor);
              addBox(doorFrameParts, side, u0 - jamb, u0, floor, gateTop, depth);
              addBox(doorFrameParts, side, u1, u1 + jamb, floor, gateTop, depth);
              if (!door.model && holeHeight > 1e-4) {
                for (const [l0, l1, hingeLeft] of leafSpans) {
                  if (l1 - l0 <= 1e-4) continue;
                  addBox(doorFrameParts, side, l0, Math.min(l1, l0 + face), floor, gateTop, leafDepth);
                  addBox(doorFrameParts, side, Math.max(l0 + face, l1 - face), l1, floor, gateTop, leafDepth);
                  const inLo = l0 + face, inHi = l1 - face;
                  if (inHi - inLo > 1e-4) {
                    const botTop = Math.min(gateTop, floor + face);
                    const topBot = Math.max(botTop, gateTop - face);
                    addBox(doorFrameParts, side, inLo, inHi, floor, botTop, leafDepth);
                    if (gateTop > botTop + 1e-4) addBox(doorFrameParts, side, inLo, inHi, topBot, gateTop, leafDepth);
                    if (topBot > botTop + 1e-4) {
                      const p0 = sidePoint(side, inLo), p1 = sidePoint(side, inHi);
                      buildRailing([p0[0], p0[1], botTop], [p1[0], p1[1], botTop],
                        { style: sides.lower, height_in: (topBot - botTop) * 12 },
                        g => doorLowerParts.push(g), 0, true, true);
                    }
                  }
                  addDoorHardware(l0, l1, floor, gateTop, hingeLeft, true);
                }
              }
            } else {
              const isScreened = sideType === 'screened';
              const beamBottom = bayBeamBottom(side, u0, u1);
              const followProfile = !Number.isFinite(beamBottom);
              const topPts = followProfile ? sampleProfile(side, u0, u1) : null;
              const topBotPts = isScreened && followProfile ? offsetProfile(topPts, -face, floor) : null;
              const limitZ = isScreened
                ? (followProfile ? Math.min(...topBotPts.map(p => p[1])) : beamBottom - face)
                : (followProfile ? Math.min(...topPts.map(p => p[1])) : beamBottom);
              const doorHeight = Math.min(frame.height_ft, Math.max(0, limitZ - jamb - floor));
              const doorTop = floor + doorHeight, headTop = doorTop + jamb;
              holeHeight = doorHeight;
              if (isScreened) {
                if (followProfile) {
                  const leftSample = u0 > 1e-5 ? sampleProfile(side, Math.max(0, u0 - jamb), u0) : [[u0, topPts[0][1]]];
                  const leftJambPts = u0 - jamb < leftSample[0][0] - 1e-5 ? [[u0 - jamb, leftSample[0][1]], ...leftSample] : leftSample;
                  const rightSample = u1 < side.length - 1e-5 ? sampleProfile(side, u1, Math.min(side.length, u1 + jamb)) : [[u1, topPts.at(-1)[1]]];
                  const rightJambPts = u1 + jamb > rightSample.at(-1)[0] + 1e-5 ? [...rightSample, [u1 + jamb, rightSample.at(-1)[1]]] : rightSample;
                  addVerticalProfile(doorFrameParts, side, u0 - jamb, u0, floor, leftJambPts, depth);
                  addVerticalProfile(doorFrameParts, side, u1, u1 + jamb, floor, rightJambPts, depth);
                  addTopRailProfile(doorFrameParts, side, topPts, floor);
                  addBox(doorFrameParts, side, u0, u1, doorTop, headTop, depth);
                  addScreenProfile(doorScreenParts, side, headTop, topBotPts);
                } else {
                  const topBot = Math.max(floor, beamBottom - face);
                  addBox(doorFrameParts, side, u0 - jamb, u0, floor, beamBottom, depth);
                  addBox(doorFrameParts, side, u1, u1 + jamb, floor, beamBottom, depth);
                  addBox(doorFrameParts, side, u0, u1, topBot, beamBottom, depth);
                  addBox(doorFrameParts, side, u0, u1, doorTop, headTop, depth);
                  if (topBot > headTop + 1e-4) addScreen(doorScreenParts, side, u0, u1, headTop, topBot);
                }
              } else {
                addBox(doorFrameParts, side, u0 - jamb, u0, floor, headTop, depth);
                addBox(doorFrameParts, side, u1, u1 + jamb, floor, headTop, depth);
                addBox(doorFrameParts, side, u0, u1, doorTop, headTop, depth);
              }
              if (!door.model && doorHeight > 1e-4) {
                for (const [l0, l1, hingeLeft] of leafSpans) {
                  if (l1 - l0 <= 1e-4) continue;
                  addBox(doorFrameParts, side, l0, Math.min(l1, l0 + face), floor, doorTop, leafDepth);
                  addBox(doorFrameParts, side, Math.max(l0 + face, l1 - face), l1, floor, doorTop, leafDepth);
                  const inLo = l0 + face, inHi = l1 - face;
                  if (inHi - inLo > 1e-4) {
                    const botTop = Math.min(doorTop, floor + face);
                    const topBot = Math.max(botTop, doorTop - face);
                    addBox(doorFrameParts, side, inLo, inHi, floor, botTop, leafDepth);
                    if (doorTop > botTop + 1e-4) addBox(doorFrameParts, side, inLo, inHi, topBot, doorTop, leafDepth);
                    const hasMid = midTop <= topBot + 1e-4 && midBot >= botTop - 1e-4;
                    if (hasMid) {
                      addBox(doorFrameParts, side, inLo, inHi, midBot, midTop, leafDepth);
                      if (topBot > midTop + 1e-4) addScreen(doorScreenParts, side, inLo, inHi, midTop, topBot);
                      if (midBot > botTop + 1e-4) addScreen(doorScreenParts, side, inLo, inHi, botTop, midBot);
                    } else if (topBot > botTop + 1e-4) {
                      addScreen(doorScreenParts, side, inLo, inHi, botTop, topBot);
                    }
                  }
                  addDoorHardware(l0, l1, floor, doorTop, hingeLeft, false);
                }
              }
            }
            const emitDoor = (parts, finish, ref, bakePart) => {
              const geometry = mergeParts(parts);
              if (!geometry) return;
              tagPart(mesh(local[first.id], geometry, finish, null, doorSeed, ref, bakePart), 'door');
            };
            if (doorFrameParts.length) emitDoor(doorFrameParts, doorFrameMat, doorFrameRef, 'porch-door-frame');
            if (doorLowerParts.length) {
              const lowerMat = material(() => materialSlot(sides.materials.lower, 'black_metal', materialKit, tier, materials, mat));
              emitDoor(doorLowerParts, lowerMat, surfaceRef('black_metal', null, sides.materials.lower), 'porch-door-lower');
            }
            if (doorScreenParts.length) emitDoor(doorScreenParts, doorScreenMat, doorScreenRef, 'porch-door-screen');
            if (door.model && holeHeight > 1e-4) {
              const doorGroup = local[first.id], holeW = frame.length;
              const pMid = sidePoint(side, (u0 + u1) / 2);
              const phGeo = boxGeometry(holeW, holeHeight, Math.min(depth, 0.08))
                .rotateY(Math.atan2(side.axis[1], side.axis[0]))
                .translate(pMid[0], floor + holeHeight / 2, -pMid[1]);
              const placeholder = mesh(doorGroup, phGeo, doorFrameMat, null, doorSeed, doorFrameRef, 'porch-door-model');
              if (placeholder) placeholder.userData.pendingImport = true;
              const doorData = activePiece;
              const doorEnd = sidePoint(side, u1);
              const doorBasis = wallBasis(frame.a, doorEnd, floor);
              const outDot = doorBasis.z.x * frame.out[0] - doorBasis.z.z * frame.out[1];
              let installed = false;
              const install = (source, late = false) => {
                if (!source) return;
                if (installed || root.userData.disposed || placeholder?.userData.disposed) { disposeObject(source); return; }
                installed = true;
                const key = ownerKey(doorData);
                const objects = pieces.get(key);
                const livePlaceholder = objects?.find(o => o === placeholder);
                if (livePlaceholder?.parent) {
                  livePlaceholder.removeFromParent(); livePlaceholder.geometry.dispose();
                  objects.splice(objects.indexOf(livePlaceholder), 1);
                }
                applyPartMaterials(source, source.userData.modelRecord, door.model_materials || {}, modelKit);
                const fitted = fitOpening(source, holeW, holeHeight, depth);
                fitted.position.set(holeW / 2, 0, 0);
                if (frame.hinge === 'right') fitted.scale.x *= -1;
                if ((frame.swing === 'out') !== (outDot < 0)) fitted.scale.z *= -1;
                fitted.updateMatrixWorld(true);
                const saved = activePiece; activePiece = doorData;
                if (source.isLOD) {
                  const transform = new THREE.Group(); transform.applyMatrix4(doorBasis.matrix); transform.add(fitted);
                  retainLod(doorGroup, transform); activePiece = saved; registerRecords();
                  if (late) writeWeatherOpen(transform, createSkyCover(plan, roofSurfaces));
                  return;
                }
                fitted.traverse(object => {
                  if (object.isMesh) {
                    const geometry = bakeMatrix(object.geometry.clone(), doorBasis.matrix.clone().multiply(object.matrixWorld));
                    geometry.userData.partKey = object.userData.partKey;
                    tagPart(mesh(doorGroup, geometry, object.material, null, doorSeed), 'door');
                  }
                });
                activePiece = saved;
                const geometries = new Set(); fitted.traverse(o => { if (o.geometry) geometries.add(o.geometry); }); geometries.forEach(g => g.dispose());
                registerRecords();
                batch(doorGroup, { perPiece: !!editableLevel && doorGroup.userData.levelKey === editableLevel });
                if (late) writeWeatherOpen(doorGroup, createSkyCover(plan, roofSurfaces));
              };
              if (!hostFaces && sourceModels) pendingModels.push(loadModel(door.model, modelKit, source => install(source, true), { tier: modelTier, editor: !viewing, look:lookSet?.keyFor(ownerKey(doorData)), onFailure: onAssetFailure }).then(source => install(source)));
            }
            activePiece = porchPiece;
          }
        }
        if (fireplaceFrames.length) {
          const porchPiece = activePiece, fpSeed = `${b.id}:${porchPiece.pieceId}`;
          const {stone:fpSurroundRole, mantel:fpMantelRole} = fireplaceRoles(materialKit);
          const fireboxMat = plain('firebox', '#161618', { roughness: 0.95 });
          const bAngle = (b.rotation || 0) * Math.PI / 180, bCos = Math.cos(bAngle), bSin = Math.sin(bAngle);
          const toWorldPlan = p => [position[0] + bCos * p[0] - bSin * p[1], position[1] + bSin * p[0] + bCos * p[1]];
          const fpLevel = po.level || first.id;
          const battenObstacles = [...(outlines.get(fpLevel) || []), ...b.walls
            .filter(w => w.level === fpLevel && w.exterior && w.kind !== 'separator' && w.state !== 'ghost')
            .map(w => {
              if (w.footprint?.length >= 3) return w.footprint;
              // Exterior wall lines are the outside face; thickness goes inward.
              const { outward } = wallNormal(w);
              const inner = p => p.map((v, i) => v - outward[i] * w.thickness);
              return [w.from, w.to, inner(w.to), inner(w.from)];
            })];
          for (const { fpIndex, fp, parsed, frame } of fireplaceFrames) {
            const side = roomSide(sideRoom, frame.edge);
            if (!side) continue;
            const ref = fireplaceRef(po, fpIndex);
            activePiece = { ...porchPiece, kind: 'porch_fireplace', pieceId: ref, parentPieceId: porchPiece.pieceId, part: 'fireplace' };
            const body = buildFireplaceBody({
              THREE, boxGeometry, clipPolyHalfPlane, polyArea2D, lowestRoofAbove, supportCap, ROOF_THICKNESS, FASCIA,
              sectionHeight, contains, bumpOutShedPitch, fireplaceShedChecks, fireplaceErrors, notes,
              roofTrianglePieces, fireplaceOpeningBase, PORCH_FIREPLACE, material, materialSlot, materialSlotAsset,
              mat, surfaceRef, materialKit, tier, materials, mergeParts, tagPart, mesh, roofRef, roofLevel, kindRef,
              kindMat, roofGeometry, quad,
            }, {
              frame, parsed, floor, cells: { roofEdges: getRoofEdges2D() }, placement: frame.placement,
              obstacles: porchFireplaceObstacles(b, sideRoom, po, frame, parsed),
              ref, seed: fpSeed, group: local[first.id], bakePrefix: 'porch-fireplace',
              faces: { roofGroup: local.roof, surface: po }, battenObstacles, first, buildingId: b.id,
              framingBottom, flatCeilingZ, sections, allSections, framing: porchFraming.get(po) || [],
              beamBottom: bayBeamBottom(side, frame.start, frame.start + frame.length),
              roofFallback: () => porchEdges.find(r => r.porch === po)?.section
                || allSections.find(s => s.rect && contains(po.polygon, [(s.rect[0] + s.rect[2]) / 2, (s.rect[1] + s.rect[3]) / 2])) || null,
              fpSurroundRole, fpMantelRole, fireboxMat,
            });
            if (!body) { activePiece = porchPiece; continue; }
            buildFireplaceModel({ body, parsed, fp, frame, floor, fpSeed, fpGroup: local[first.id], bakePrefix: 'porch-fireplace', fireboxMat });
            activePiece = porchPiece;
          }
        }
      }
    }
    for (const { fp, parsed, frame } of roomFireplaces) {
      if (patch ? !patch.owners.has(fp.id) : !!openingWalls) continue;
      const level = frame.level || first, room = frame.room, floor = frame.floor;
      use({ ...fp, level:level.id }, 'room_fireplace', fp.id);
      activePiece.parentPieceId = room.id; activePiece.part = 'fireplace';
      const roofPositions = roofUndersideFor(level, true, true, true, flatCeilingOn(room) ? room : null);
      const roofEdges = [];
      for (let i=0; i<roofPositions.length; i+=9) for (let j=0;j<3;j++) {
        const a=i+j*3,c=i+((j+1)%3)*3;
        roofEdges.push([[roofPositions[a],roofPositions[a+1]],[roofPositions[c],roofPositions[c+1]]]);
      }
      // Flat rooms use their ceiling's bearing rule; vaulted rooms follow the roof underside.
      const sampler = positions => (x,y) => {
        let height = Infinity;
        for (let i=0;i<positions.length;i+=9) {
          const ax=positions[i],ay=positions[i+1],bx=positions[i+3],by=positions[i+4],cx=positions[i+6],cy=positions[i+7];
          const det=(by-cy)*(ax-cx)+(cx-bx)*(ay-cy);
          if(Math.abs(det)<1e-10)continue;
          const u=((by-cy)*(x-cx)+(cx-bx)*(y-cy))/det,v=((cy-ay)*(x-cx)+(ax-cx)*(y-cy))/det;
          if(u>=-1e-7&&v>=-1e-7&&u+v<=1+1e-7){
            const z=u*positions[i+2]+v*positions[i+5]+(1-u-v)*positions[i+8];
            if(z>floor+1e-5)height=Math.min(height,z);
          }
        }
        return Number.isFinite(height)?height:null;
      };
      const heightAt = sampler(roofPositions);
      // Exterior flush chases still stop below the actual roof, outside the flat room.
      const chaseHeightAt = frame.placement === 'flush' ? sampler(roofUndersideFor(level, true, true, true)) : null;
      const fpSeed = `${b.id}:${fp.id}`;
      const {stone:fpSurroundRole, mantel:fpMantelRole} = fireplaceRoles(materialKit);
      const fireboxMat = plain('firebox', '#161618', { roughness:0.95 });
      const wallTop = level.elevation + (frame.wall.height ?? level.ceiling);
      const chaseGutters = [];
      if (frame.placement === 'flush' && buildingHasGutters(b, allSections)) {
        const slice = gutters || sliceForBuilding(resolveGutterPlacement(plan, timing), b.id);
        const angle=(b.rotation||0)*Math.PI/180,c=Math.cos(angle),s=Math.sin(angle);
        const localBottom=p=>{
          const x=p[0]/FT-(b.position?.[0]||0),y=-p[2]/FT-(b.position?.[1]||0);
          return [c*x+s*y,-s*x+c*y,p[1]/FT-base-GUTTER.profileIn/12];
        };
        for (const run of slice.runs) {
          if (run.building != null && run.building !== b.id) continue;
          for (const seg of run.segments || []) {
            if (!seg.a || !seg.b || Math.max(seg.a[1],seg.b[1])/FT-base <= floor+1e-5) continue;
            chaseGutters.push({a:localBottom(seg.a),b:localBottom(seg.b)});
          }
        }
      }
      const body = buildFireplaceBody({
        THREE, boxGeometry, clipPolyHalfPlane:clipRoomFireplacePoly,
        polyArea2D:poly=>Math.abs(poly.reduce((sum,p,i)=>{const q=poly[(i+1)%poly.length];return sum+p[0]*q[1]-q[0]*p[1];},0))/2,
        lowestRoofAbove, supportCap, ROOF_THICKNESS, FASCIA, sectionHeight, contains, bumpOutShedPitch,
        fireplaceShedChecks, fireplaceErrors, notes, roofTrianglePieces, fireplaceOpeningBase, PORCH_FIREPLACE,
        material, materialSlot, materialSlotAsset, mat, surfaceRef, materialKit, tier, materials, mergeParts, tagPart,
        mesh, roofRef, roofLevel, kindRef, kindMat, roofGeometry, quad,
      }, {
        frame, parsed, floor, cells:{roofEdges,heightAt,chaseHeightAt}, placement:frame.placement,
        obstacles:roomFireplaceObstacles(b,frame,parsed),ref:fp.id,seed:fpSeed,group:local[level.id],bakePrefix:'room-fireplace',
        faces:{roofGroup:local.roof,surface:room},battenObstacles:[],first:level,buildingId:b.id,
        flatCeilingZ:flatCeilingOn(room)?roomCeilingZ(room,level):undefined,
        sections,allSections,framing:[],fpSurroundRole,fpMantelRole,fireboxMat,
        upperRole:'interior_wall',upperSurface:surfaceRef('interior_wall',level,frame.wall.faces?.[fp.host.side],{room,roomRole:'wall'}),
        roomChase:frame.placement==='flush'?{depth:(frame.wall.thickness||0)+2,wallDepth:frame.wall.thickness||0,
          bottom:(patch ? foundationShape(plan,b).bottom : foundation.bottom)-base,top:wallTop,gutters:chaseGutters}:null,
      });
      if(body)buildFireplaceModel({body,parsed,fp,frame,floor,fpSeed,fpGroup:local[level.id],bakePrefix:'room-fireplace',fireboxMat});
    }
    yield* buildKitchenSteps();
    function buildKitchens(){ for (const _ of buildKitchenSteps()) {} }
    function* buildKitchenSteps(){
      for(const level of b.levels||[]){
        const runs=kitchenRuns.filter(r=>(floorPiece(r)?islandFrame(b,r)?.room?.level:runFrame(b,r)?.wall.level)===level.id);
        // Material ranges must include every run on a level, including when a
        // structure patch replaces just one room's kitchen.
        if(!runs.length||openingWalls&&!patch&&!(b.walls||[]).some(w=>openingWalls.has(w.id)&&w.level===level.id)||patch&&!runs.some(r=>patch.owners.has(r.id)))continue;
        const runGroup=local[level.id];if(!runGroup)continue;
        runGroup.userData.runDragMaterials={red:plain('error',twinDanger),dark:plain('firebox','#161618',{roughness:.95}),glass,hood:kindMat('cabinet',{level:level.id})};
        runGroup.userData.runDragModelPlacement=(id,slot)=>runModelRecordPlacement(cachedModelRecord(id,kit),slot);
        const context={THREE,boxGeometry,bakeMatrix,mergeParts,mesh,tagPart,material,
          materialSlot,materialKit,materials,mat,kindMat,kindRef,surfaceRef,batch,
          use:(piece,kind,id,parent)=>{use(piece,kind,id);activePiece.parentPieceId=parent;},
          dark:plain('firebox','#161618',{roughness:.95}),glass,
          red:()=>plain('error',twinDanger),
          whiteAppliance:()=>plain('appliance','#f2f3f5',{roughness:.25,metalness:.05}),
          buildApplianceModel:({element,index,run,frame,width,height,depth,matrix,frontMin=null,topMin=null,restOn=null,group,seed,bakePrefix,routeGeometry,partFinish=null,measureOnly=false})=>{
            const placement=runModelRecordPlacement(cachedModelRecord(element.model,kit),{width,height,depth,frontMin,topMin,restOn});
            if(measureOnly)return placement;
            buildFireplaceModel({body:{hasFirebox:true,fbW:width,fbH:height,fbD:depth,fbBot:frame.floor,fpMatrix:matrix},
              parsed:{model:element.model},fp:run,frame,floor:frame.floor,fpSeed:seed,fpGroup:group,
              bakePrefix,fireboxMat:mat('stainless',level),boxFit:matrix,boxFitFrontMin:frontMin,boxFitTopMin:topMin,boxFitRestOn:restOn,modelPart:'run',modelId:`:element:${index}`,routeModelGeometry:routeGeometry,partFinish});
            return placement;
          },
        };
        const spec={building:b,runs,level,group:runGroup,tier,detail:hostFaces?BAKE_SOURCE_TIER:TIERS[tier]?.runDetail,
          seed:`${b.id}:${level.id}:kitchen-run`,bakePrefix:'kitchen-run'};
        const kitchen=yield* buildKitchenRunSteps(context,spec);
        kitchenBatches.push(kitchen);
        if(kitchen.group&&!hostFaces&&(tier==='low'||tier==='medium')){
          // The neutral house already has High geometry. Rebuild only the
          // authored runs for alpha coverage, including slots whose finish
          // changes the shape of the run.
          registerCanonicalRunAlpha(kitchen.group,collect=>{
            const temporary=new THREE.Group(),parent=new THREE.Group();
            temporary.scale.setScalar(FT);
            parent.position.copy(runGroup.position);parent.rotation.copy(runGroup.rotation);
            temporary.add(parent);
            const savedMaterials=new Map(materials),keepMaterials=new Set(savedMaterials.values());
            let owner;
            const cleanup=()=>{
              const disposed=new Set();
              disposeObject(temporary,{keepMaterials,skipMaterials:disposed});
              for(const finish of generatedMaterials)
                if(!keepMaterials.has(finish)&&!disposed.has(finish))finish.dispose();
            };
            let generatedMaterials=[];
            try{
              const coverage=buildKitchenRuns({...context,
                use:(piece,kind,pieceId,parentPieceId)=>{owner={kind,pieceId,parentPieceId,buildingId:b.id,ghost:piece.state==='ghost'};},
                mesh:(group,geometry,finish,unused,seed,ref,bakePart)=>{
                  const part=new THREE.Mesh(geometry,finish);
                  Object.assign(part.userData,owner,{bakePart});group.add(part);return part;
                },
                tagPart:(part,name)=>{part.userData.part=name;return part;},
                buildApplianceModel:args=>context.buildApplianceModel({...args,measureOnly:true}),
              },{...spec,group:parent,detail:BAKE_SOURCE_TIER});
              coverage.merge();
              temporary.scale.setScalar(1);
              parent.matrixAutoUpdate=false;parent.matrix.copy(kitchen.group.matrixWorld);
              temporary.updateMatrixWorld(true);
              coverage.group?.traverse(collect);
              generatedMaterials=[...new Set(materials.values())];
              return cleanup;
            }catch(error){generatedMaterials=[...new Set(materials.values())];cleanup();throw error;}
            finally{
              materials.clear();
              for(const [key,finish] of savedMaterials)materials.set(key,finish);
            }
          });
        }
      }
    }
    for (const [index, s] of (b.stairs || []).entries()) {
      if (patch && !patch.owners.has(s.id || `stair:${index}`)) continue;
      use(s, 'stair', `stair:${index}`);
      const l = levels[s.level] || first;
      for (const part of stairGeometry(s, l.elevation, boxGeometry, b)) tagPart(mesh(local[l.id], part.geometry, kindMat(part.kind, s), null, null, kindRef(part.kind, s), part.kind), part.kind);
    }
    for (const chimney of b.chimneys || []) {
      if (patch ? !patch.owners.has(chimney.id) : !!openingWalls) continue;
      use(chimney, 'chimney', chimney.id);
      const role = 'porch_brick';
      const ref = surfaceRef(role, null, chimney.material);
      const a = (b.rotation || 0) * Math.PI / 180, [w,d] = chimney.size_ft || [3,3];
      const bottom = Math.min(...[-1,1].flatMap(sx=>[-1,1].map(sy=>{
        const x=chimney.at[0]+sx*w/2,y=chimney.at[1]+sy*d/2;
        return groundAt(plan, position[0]+x*Math.cos(a)-y*Math.sin(a), position[1]+x*Math.sin(a)+y*Math.cos(a));
      })))-base;
      // Absolute height is a traced street override. Household chimneys
      // deliberately use top_ft and the roof search, including demo imports.
      const top = tracedStreet ? chimney.height : undefined;
      for (const geometry of chimneyGeometry(chimney, allSections, bottom, b, top))
        tagPart(mesh(local.roof, geometry, mat(role, null, ref), null, null, ref, 'chimney'), 'chimney');
    }
    for (const opening of b.openings || []) {
      if (patch && !patch.walls.has(opening.wall)) continue;
      use(opening, 'opening', `opening:${opening.wall}:${opening.at}`);
      for (const step of doorwaySteps(b, opening)) mesh(local[step.level], polygon(step.polygon, step.bottom, step.top),
        mat('floor', levels[step.level], step.room.floor_material), null, null,
        surfaceRef('floor', levels[step.level], step.room.floor_material));
    }
    }
    const itemIds = new Set((b.items || []).filter(item => item.asset).map(item => item.id));
    const fixtureFallbacks = new Map();
    const drawFixture = (f, index, group = null, owner = null) => {
      if (!objectShown(f, showAnchors || !!editableLevel)) return;
      use(owner || f, owner ? 'item' : 'fixture', `fixture:${index}`);
      const l = levels[f.level]; if (!l || !f.rect) return;
      drafted(f);
      const g = group || local[l.id], [x0, y0, x1, y1] = f.rect;
      const floorRoom = f.host && !f.host.floor ? null
        : b.rooms?.find(r => r.id === f.host?.floor) || roomAt(b, l.id, [(x0+x1)/2, (y0+y1)/2]);
      const z = roomFloor(l, floorRoom) + (f.z0 || 0), h = f.height || 1;
      const box = (a, c, d, e, lo, hi, m, part = null) => {
        const origin = [(x0 + x1) / 2, z, -(y0 + y1) / 2];
        const geometry = boxRect(a, c, d, e, lo, hi).translate(-origin[0], -origin[1], -origin[2]);
        const object = applyObject(new THREE.Mesh(geometry, m), f, { units: 1, id: `${b.id}:${f.id}` });
        object.position.set(origin[0], origin[1] + (f.elevation || 0), origin[2]); object.updateMatrixWorld(true);
        bakeMatrix(geometry, object.matrixWorld);
        const result = mesh(g, geometry, object.material, null, null, part ? kindRef(part, f) : null, part || '');
        return part ? tagPart(result, part) : result;
      };
      if (['counter', 'vanity'].includes(f.kind)) {
        box(x0, y0, x1, y1, z, z + h - 0.12, kindMat('cabinet', f), 'cabinet');
        box(x0 - 0.05, y0 - 0.05, x1 + 0.05, y1 + 0.05, z + h - 0.12, z + h, kindMat('counter', f), 'counter');
      } else if (f.kind === 'shower') {
        box(x0, y0, x1, y1, z, z + 0.2, kindMat('shower_tile', f), 'shower_tile');
        box(x0, y0, x1, y0 + 0.04, z + 0.2, z + h, kindMat('shower_glass', f), 'shower_glass');
      } else if (f.kind === 'sofa') {
        box(x0, y0, x1, y1, z, z + h / 2, plain('fabric', '#8c8f94'));
        box(x0, y1 - 0.8, x1, y1, z, z + h, plain('fabric', '#8c8f94'));
      } else if (['table', 'bench'].includes(f.kind)) {
        box(x0, y0, x1, y1, z + h - 0.15, z + h, mat('floor'));
        for (const x of [x0 + 0.2, x1 - 0.2]) for (const y of [y0 + 0.2, y1 - 0.2]) box(x - 0.08, y - 0.08, x + 0.08, y + 0.08, z, z + h - 0.15, mat('floor'));
      } else {
        const m = ['fridge', 'grill'].includes(f.kind) ? mat('stainless') : plain(f.kind, f.color || (f.kind === 'toilet' ? '#f4f4f2' : '#2f3338'));
        box(x0, y0, x1, y1, z, z + h, m);
      }
    };
    for (const [index, f] of (b.fixtures || []).entries()) {
      if (patch && !patch.children.has(f.id)) continue;
      if (itemIds.has(f.id)) fixtureFallbacks.set(f.id, { piece: f, index });
      else drawFixture(f, index);
    }
    for (const [index, l] of (patch ? [] : b.lights || []).entries()) {
      if (!l.device && !objectShown(l, showAnchors || !!editableLevel)) continue;
      use(l, 'light', `light:${index}`);
      const level = levels[l.level] || first;
      const height = l.room === 'Porch' ? level.elevation + level.ceiling - 2 : Math.min(level.elevation + level.ceiling - 0.25, roofHeight(...l.at) - 0.5);
      let y = height;
      if (supportedSections.length) {
        const porch = l.room === 'Porch' && porches.find(po => (po.level || first.id) === level.id && contains(po.polygon, l.at));
        const room = (b.rooms || []).find(r => r.level === level.id && r.polygon?.length >= 3 && contains(r.polygon, l.at));
        const floor = porch ? porch.floor + (porchRoom(porch)?.floor_offset_ft || 0) : room ? roomFloor(level, room) : level.elevation;
        y = supportCap(...l.at, floor, height);
      }
      const size = l.kind === 'recessed' ? 0.6 : 1.4;
      const light = new THREE.RectAreaLight('#ffc98a', l.kind === 'recessed' ? 9 : 6, size, size);
      if (l.device) light.userData.bakedLampId = l.device;
      light.position.set(l.at[0], y, -l.at[1]); light.lookAt(l.at[0], y - 1, -l.at[1]);
      light.userData.level = levelKey(level.id); light.userData.elevation = base + level.elevation; light.visible = false;
      Object.assign(light.userData, activePiece);
      light.userData.levelId = level.id;
      light.userData.room = roomAt(b, level.id, l.at)?.id ?? l.room;
      local.lights.add(light); roomLights.push(light);
      const geometry = boxRect(-size / 2, -size / 2, size / 2, size / 2, 0, .05);
      const object = applyObject(new THREE.Mesh(geometry, fixture), l, { units: 1, id: `${b.id}:${l.id}` }); drafted(l);
      object.position.set(l.at[0], y + (l.elevation || 0), -l.at[1]); object.updateMatrixWorld(true);
      bakeMatrix(geometry, object.matrixWorld); mesh(local[level.id], geometry, object.material);
    }
    function hostLevel(host, home = b) {
      const b = home;
      host ||= {};
      if (host.piece) return levels[pieceFrame(b,host.piece)?.level] || first;
      if (host.fireplace) {
        const fp = b.fireplaces?.find(f => f.id === host.fireplace);
        return fp ? hostLevel(fp.host, b) : first;
      }
      const surface = 'wall' in host ? b.walls.find(w => w.id === host.wall)
        : 'floor' in host || 'ceiling' in host ? (b.rooms || []).find(r => r.id === (host.floor ?? host.ceiling))
        : (b.roofs || []).find(r => r.id === host.roof);
      return levels[surface?.level] || first;
    }
    function drawAnchors() {
    for (const anchor of b.anchors || []) {
      if (openingWalls && !openingChildren?.has(anchor.id)) continue;
      if (!anchor.device && !objectShown(anchor, showAnchors || !!editableLevel)) continue;
      const equipment=['meter','electric_panel','charger'].includes(anchor.kind);
      if(!showAnchors && !equipment)continue;
      // A light already has a fixture registered under this same identity.
      if (anchor.kind === 'light') continue;
      let point;
      try { point = !anchor.host ? freeObjectPoint(b, anchor) : anchor.kind==='parking'?parkingPoint(b,anchor,plan,(anchor.offset || 0)+.04,groundAt):hostPoint(b, anchor.host, (anchor.offset || 0) + 0.04); }
      catch { continue; } // Missing hosts remain represented by model flags.
      const anchorLevel = !anchor.host && levels[anchor.level] || hostLevel(anchor.host);
      use(anchor, 'anchor', anchor.id);
      if(anchor.kind==='parking'){
        activePiece.editorOverlay = true;
        const width=anchor.width || 9,depth=anchor.depth || 18,angle=(anchor.rotation || 0)*Math.PI/180;
        const material=plain('parking_outline','#d7dbe0');
        const segment=(x,y,w,d)=>{const g=boxRect(x-w/2,y-d/2,x+w/2,y+d/2,point[2],point[2]+.025);
          g.rotateY(angle);g.translate(point[0],0,-point[1]);markEditorOverlay(mesh(local[anchorLevel.id],g,material));};
        for(let x=-width/2;x<width/2;x+=1.5)for(const y of [-depth/2,depth/2])segment(Math.min(x+.5,width/2),y,Math.min(1,width/2-x),.12);
        for(let y=-depth/2;y<depth/2;y+=1.5)for(const x of [-width/2,width/2])segment(x,Math.min(y+.5,depth/2),.12,Math.min(1,depth/2-y));
        if(!parkingIcon){
          const canvas=document.createElement('canvas');canvas.width=canvas.height=192;const ctx=canvas.getContext('2d');
          ctx.scale(8,8);ctx.strokeStyle='#d7dbe0';ctx.lineWidth=1.5;ctx.lineCap='round';ctx.lineJoin='round';
          for(const [tag,a] of LUCIDE.car){
            if(tag==='path' && typeof Path2D==='function')ctx.stroke(new Path2D(a.d));
            if(tag==='circle'){ctx.beginPath();ctx.arc(Number(a.cx),Number(a.cy),Number(a.r),0,Math.PI*2);ctx.stroke();}
          }
          const texture=new THREE.CanvasTexture(canvas);texture.colorSpace=THREE.SRGBColorSpace;
          parkingIcon=plain('parking_icon','#ffffff',{map:texture,transparent:true,alphaTest:.05,depthWrite:false,side:THREE.DoubleSide});
        }
        const glyph=new THREE.PlaneGeometry(4,4).rotateX(-Math.PI/2).rotateY(angle).translate(point[0],point[2]+.04,-point[1]);
        markEditorOverlay(mesh(local[anchorLevel.id],glyph,parkingIcon));
        continue;
      }
      const geometry = equipment ? new THREE.BoxGeometry(1.2,.4,anchor.kind==='meter'?1.5:2) : new THREE.CylinderGeometry(0.22, 0.22, 0.06, 16);
      const wall = b.walls.find(w => w.id === anchor.host?.wall);
      if (wall) {
        const dx = wall.to[0] - wall.from[0], dy = wall.to[1] - wall.from[1];
        const direction = anchor.host.side === 'right' ? -1 : 1;
        geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0),
          new THREE.Vector3(-dy * direction, 0, -dx * direction).normalize()));
      }
      let anchorMaterial = plain(equipment?'equipment':'anchor',equipment?'#8c9399':'#38bdf8');
      if (!anchor.device) {
        const object = applyObject(new THREE.Mesh(geometry, anchorMaterial), anchor, { units: 1, id: `${b.id}:${anchor.id}` });
        object.updateMatrixWorld(true); bakeMatrix(geometry, object.matrixWorld); anchorMaterial = object.material; drafted(anchor);
      }
      geometry.translate(point[0], point[2] + (anchor.elevation || 0), -point[1]);
      if (!equipment) activePiece.editorOverlay = true;
      const marker = mesh(local[anchorLevel.id], geometry, anchorMaterial);
      if (!equipment) markEditorOverlay(marker);
      if(anchor.kind==='meter' && wall){
        const dial=new THREE.CylinderGeometry(.4,.4,.07,24);
        const dx=wall.to[0]-wall.from[0],dy=wall.to[1]-wall.from[1],direction=anchor.host.side==='right'?-1:1;
        const normal=new THREE.Vector3(-dy*direction,0,-dx*direction).normalize();
        dial.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),normal));
        dial.translate(point[0]+normal.x*.25,point[2],-point[1]+normal.z*.25);
        mesh(local[anchorLevel.id],dial,plain('meter_dial','#e7e9e5'));
      }
    }
    }
    // Ceiling closing faces own interior steps. Subtract their actual overlap
    // from the shell band, leaving its uncovered/exterior area intact. No bias
    // or extra surface is needed, and both ceilings and roofs keep their owner.
    for (const row of pendingStitching) {
      const positions = withoutCeilingFaces(row.positions, ceilingFaces);
      const order = row.group.children.indexOf(row.slot);
      row.group.remove(row.slot);
      if (!positions.length) continue;
      activeSurface = row.surface; activePiece = row.piece;
      const geometry=roofGeometry(positions),rakeFaces=rakeInteriorClipFaces.get(activeSurface);
      if (rakeFaces?.length) clipRoofGeometry(geometry,allSections,{faces:rakeFaces,tuck:0});
      mesh(row.group, geometry, row.material, null, null, row.ref, row.part, true);
      row.group.children.splice(order, 0, row.group.children.pop());
    }
    if (hostFaces) { for (const kitchen of kitchenBatches) kitchen.merge(); return; }
    yield 'records';
    drawAnchors();
    // Proxies retain identity after settled render meshes are merged. Their
    // layer is never enabled on a rendering camera (including shadow cameras).
    function registerRecords() {
      offsetSurfaceUvParts(uvParts.splice(0));
      for (const [key, { data, group, box, partObjects }] of records) {
        if (box.isEmpty() || pieceBounds.has(key)) continue;
        pieceBounds.set(key, { box: box.clone(), group, data });
        // Foundation ownership supports patch replacement; it adds no new pick.
        if (data.kind === 'foundation' || viewing && group === local.cleaners) continue;
        const size = box.getSize(new THREE.Vector3()), center = box.getCenter(new THREE.Vector3());
        const wall = b.walls.find(w => w.id === data.pieceId);
        let geometry, outlinePositions;
        const profile = wall && wallProfiles.get(wall.id), panels = profile?.panels.filter(([a, c]) => c > a);
        if (panels?.length) {
          // Follow the wall's drawn top (gables, dormer cheeks, steps), so a
          // tall wall's pick never stands above the roof that covers it.
          const bottom = box.min.y - profile.elevation, depth = wall.thickness + 0.2;
          const outline = [[panels[0][0], bottom], [panels.at(-1)[1], bottom]];
          for (const [a, c, ta, tc] of [...panels].reverse()) outline.push([c, Math.max(bottom, tc)], [a, Math.max(bottom, ta)]);
          // Equal-height adjacent panels share an outline point. A zero edge
          // makes ExtrudeGeometry's bevel-vector calculation divide by zero,
          // even with bevels off. Shape closes the contour itself.
          const same=(p,q)=>p[0]===q[0]&&p[1]===q[1];
          const clean=outline.filter((p,i)=>!i||!same(p,outline[i-1]));
          if(clean.length>1&&same(clean[0],clean.at(-1)))clean.pop();
          geometry = new THREE.ExtrudeGeometry(new THREE.Shape(clean.map(p => new THREE.Vector2(...p))), { depth, bevelEnabled: false, steps: 1 })
            .translate(0, 0, -depth / 2).applyMatrix4(wallBasis(wall.from, wall.to, profile.elevation).matrix);
        } else if (wall) {
          const basis = wallBasis(wall.from, wall.to, box.min.y);
          geometry = boxGeometry(basis.length, size.y, wall.thickness + 0.2).translate(basis.length / 2, size.y / 2, 0).applyMatrix4(basis.matrix);
        } else if (data.kind === 'roof') {
          const index = allSections.findIndex((s, i) => (s.id || `roof:${i}`) === data.pieceId), positions = [];
          for (let t = 0; t < allRoofLayers.section.length; t++) if (allRoofLayers.section[t] === index) positions.push(...allRoofLayers.positions.slice(t * 9, t * 9 + 9));
          geometry = roofGeometry(positions);
          // Roof and support hits share one identity, visibility and lock path.
          // These pick-only triangles never enter a render or shadow camera.
          const supportParts = (partObjects || []).map(p => p.object).filter(o => (o.userData.part || '').startsWith('support:'));
          if (supportParts.length) {
            outlinePositions = roofOutlinePositions(geometry.attributes.position.array, supportParts);
            const picks = [geometry, ...supportParts.map(o => o.geometry)].map(g => {
              const copy = g.index ? g.toNonIndexed() : g.clone();
              for (const name of Object.keys(copy.attributes)) if (!['position', 'normal', 'uv'].includes(name)) copy.deleteAttribute(name);
              return copy;
            });
            const combined = mergeGeometries(picks);
            for (const g of picks) g.dispose();
            if (combined) { geometry.dispose(); geometry = combined; }
          }
        } else geometry = boxGeometry(Math.max(0.01, size.x), Math.max(0.01, size.y), Math.max(0.01, size.z)).translate(...center.toArray());
        const proxy = new THREE.Mesh(geometry, pickMaterial);
        Object.assign(proxy.userData, data); proxy.layers.set(PICK_LAYER);
        if (data.kind === 'room') {
          // Floor meshes are untagged, so include the full piece list rather
          // than only partObjects. Ceilings, roof-domain porch beams and porch
          // side parts enter cover separately (or stay out of the flat cover
          // box): unioning a beam or side frame with tall posts invents a high
          // flat roof over the porch interior.
          const base = new THREE.Box3();
          for (const object of pieces.get(key) || []) if (object.userData.part !== 'ceiling'
              && object.userData.bakePart !== 'porch-beam'
              && object.userData.part !== 'porch_sides') {
            object.geometry.computeBoundingBox();
            base.union(object.geometry.boundingBox);
          }
          if (base.isEmpty()) base.copy(box);
          roomCoverBounds.set(data.pieceId, base);
          const coverBox = base.clone();
          const columns = porchesWithSides.has(key) ? null : porchColumnBounds.get(data.pieceId);
          if (columns) coverBox.union(columns);
          // Preserve legacy porch-column cover while picks/framing keep the
          // full room height. The same base survives live post moves.
          setProxyCover(proxy, coverBox, box);
        }
        if (outlinePositions) Object.defineProperty(proxy.userData, 'outlinePositions', { value: outlinePositions, writable: true, configurable: true });
        if (data.kind === 'roof' && (partObjects || []).some(p => (p.object.userData.part || '').startsWith('support:'))) proxy.userData.supportPick = true;
        if (partObjects) Object.defineProperty(proxy.userData, 'partObjects', { value: partObjects });
        group.add(proxy); pickObjects.set(key, proxy);
      }
      pieces.touch();
    }
    yield 'registered';
    registerRecords();
    for(const kitchen of kitchenBatches)kitchen.merge();
    // Ghost batching disposes its source meshes. Retain the drawn slab and
    // seams for rain first: legacy ghost awnings still intercepted rain,
    // although their gutter flag never created a solid gutter or spout.
    // Supports must not become little rain-catching roof surfaces.
    for (const [level, group] of supportedLevels) group.traverse(o => {
      const record = b.roofs?.find(r => r.id === o.userData.pieceId) || allSections.find(s => (s.roof || s.id) === o.userData.pieceId);
      if (!o.isMesh || o.layers.isEnabled(PICK_LAYER) || !o.userData.ghost || o.userData.kind !== 'roof'
          || record?.position && record?.why
          || (o.userData.part || '').startsWith('support:')
          || o.userData.surfaceKind === 'gutter' || !o.geometry?.attributes.position) return;
      if (!ghostRoofCover.has(b.id)) ghostRoofCover.set(b.id, []);
      const target = ghostRoofCover.get(b.id), p = o.geometry.attributes.position, index = o.geometry.index;
      const chain = [], matrix = new THREE.Matrix4();
      for (let parent = o; parent && parent !== local[level]; parent = parent.parent) {
        if (parent.matrixAutoUpdate) parent.updateMatrix();
        chain.push(parent.matrix);
      }
      for (let i = chain.length - 1; i >= 0; i--) matrix.multiply(chain[i]);
      const vertices = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()], normal = new THREE.Vector3();
      for (let i = 0; i < (index?.count ?? p.count); i += 3) {
        vertices.forEach((v, j) => v.fromBufferAttribute(p, index ? index.getX(i+j) : i+j).applyMatrix4(matrix));
        THREE.Triangle.getNormal(...vertices, normal);
        if (normal.y > .001) for (const v of vertices) target.push(v.x, -v.z, v.y);
      }
    });
    for (const [key, { data }] of records) if (data.ghost) ghostBatches.push(batchGhost(root, pieces.get(key), ghost, ghostEdges));
    const models = new Map(), lateItems = new Map(), itemGroups = new Map();
    const cleanerGroup = local.cleaners;
    if (!patch) clearPieceHostChecks(plan,b.id);
    let hostMeshes = patch?.childrenOnly ? pieceHostMeshes : null;
    const shown = (b.items || []).filter(item => (!patch || patch.children.has(item.id)) && item.asset && objectShown(item, showAnchors || !!editableLevel));
    // A lamp's light is baked where it hangs, so its seat may not depend on this tier or on patched
    // buffers. A cold High build already draws the canonical faces. An opening patch installs no items.
    const canonical = item => item.object_kind === 'lamp' && item.host?.piece && item.state !== 'ghost' && !openingOnly
      && (patch || !['high', 'max'].includes(tier) && tieredHost(item.host.piece));
    const lampHosts = shown.filter(canonical).map(item => item.host.piece);
    const faces = lampHosts.length ? yield* hostFaceSteps(plan, b, lampHosts, kit, tier, {viewing, gutters, reuseMaterials: materials}) : null;
    const faceMeshes = faces && pieceRenderMeshIndex(faces.root, {includeHidden: true});
    const jobs = shown.map(async item => {
      const asset = item.asset.replace(/^polyhaven:/, '');
      let point, source, seat = 0, lift = 0;
      try { point = item.host ? hostPoint(b, item.host, item.offset || 0) : freeObjectPoint(b, item); }
      catch { /* Retain any legacy fixture when its host is unavailable. */ }
      if (point && item.host?.piece && item.state !== 'ghost') {
        const frame=pieceFrame(b,item.host.piece), normal=pieceVector(frame,item.host.normal);
        const stored=hostPoint(b,item.host),ref=item.host.piece;
        // Display cutaways may hide an unchanged host. Its retained geometry
        // still defines the attachment, independent of the current view.
        const own=canonical(item)?faceMeshes:hostMeshes ||= pieceRenderMeshIndex(root,{includeHidden:true});
        const objects=own.get(pieceHostKey(b.id,ref)) || [];
        const frameGroup=own===faceMeshes?faces.groups.levels[levelKey(first.id)].children[0]:local[first.id];
        const seated=reseatPiecePoint(stored,normal,objects,frameGroup,{building:b.id,ref});
        lift=faceSeat(stored,seated.point,normal);
        if(item.object_kind==='lamp'){
          seat=lift;
          point=stored.map((v,i)=>v+normal[i]*((item.offset || 0)+seat));
        }else point=seated.point.map((v,i)=>v+normal[i]*(item.offset || 0));
        setPieceHostCheck(plan,b.id,item,frame,stored,!seated.hit);
      }
      drafted(item);
      const seatOwner = seatedFor(item, b);
      const fallback = fixtureFallbacks.get(item.id);
      // Keep an expired request's fallback separate from shared batches, so a
      // late model can replace just that item without disturbing its neighbours.
      let holder = new THREE.Group();
      let ghostUpdate = null;
      const key = `${b.id}:${item.id}`;
      // Who may draw this item's model. A patch that replaces or deletes the item drops the entry, and a patch's
      // own entry moves to the live model with its pieces while its model is still loading: a late model is drawn
      // only while the building it would be drawn in still holds this very entry. The entry goes when the
      // model is drawn, or when the load fails for good and the fallback is up; an overdue load keeps it.
      const pending = {
        live: null, tried: false, drawn: false, failed: false,
        owner: () => pending.live?.model || { root, pendingItems },
        wanted: () => {
          const owner = pending.owner();
          return !owner.root.userData.disposed && owner.pendingItems.get(key) === pending;
        },
        forget() { if (pending.owner().pendingItems.get(key) === pending) pending.owner().pendingItems.delete(key); },
        fail() { pending.failed = true; if (pending.tried) pending.forget(); },
        adopt(model, options) {
          if (pending.drawn) return;
          pending.live = { model, ...options };
          model.pendingItems.set(key, pending);
          // The drawn fallback now belongs to the live building.
          pieces.delete(key); pieceBounds.delete(key); pickObjects.delete(key); records.delete(key);
          holder = new THREE.Group(); ghostUpdate = null;
        },
      };
      const draw = (source, late = false) => {
        if (!pending.wanted()) { if (source) disposeObject(source); return; }
        const { live } = pending;
        pending.tried = true;
        if (source) pending.drawn = true;
        if (pending.drawn || pending.failed) pending.forget();
        if (!live) return drawItem(source, late);
        // The patch is gone. Draw in its detached groups, then exchange this one item in the live building.
        const install = () => {
          for (const [name, value] of live.model.materials) materials.set(name, value);
          const own = new LampRecords();
          try {
            drawItem(source, late, own);
            for (const [name, value] of materials) if (!live.model.materials.has(name)) live.model.materials.set(name, value);
            const only = map => new Map(map.has(key) ? [[key, map.get(key)]] : []);
            return live.install(live.model, { materials, lamps: own, pieces: only(pieces),
              pieceBounds: only(pieceBounds), pickObjects: only(pickObjects) }, new Set([key]), { domains: live.domains });
          } finally { own.dispose(); }
        };
        if (!live.onLateItem) install();
        else if (live.onLateItem(install) === false && source) disposeObject(source);
      };
      // The view that shows this building may hold a late model back (`hold`) while a gesture previews over the
      // accepted plan. Whether it is still wanted is asked when it is let through.
      const arrive = source => {
        const { hold } = pending.owner().pendingItems, install = () => draw(source, true);
        if (hold) hold(install); else install();
      };
      // An accepted move only deforms what is drawn, so a late model takes its place from the building the view shows
      // now (`building`, set by the view that adopts this model). The seat stays the one measured here: a lamp hung
      // on a piece keeps it, and its record says what it was measured on.
      const standing = late => {
        const captured = { home: b, piece: item, at: point };
        const home = late && pending.owner().pendingItems.building?.(), piece = home && home.items?.find(i => i.id === item.id);
        if (!piece) return captured;
        try {
          if (!piece.host) return { home, piece, at: freeObjectPoint(home, piece) };
          if (!lift || !piece.host.piece) return { home, piece, at: hostPoint(home, piece.host, piece.offset || 0) };
          const normal = pieceVector(pieceFrame(home, piece.host.piece), piece.host.normal);
          return { home, piece, at: hostPoint(home, piece.host).map((v, i) => v + normal[i] * ((piece.offset || 0) + lift)) };
        } catch { return captured; } // Its host is gone from the shown building; the settle that follows owns it.
      };
      const drawItem = (source, late, seats = lamps) => {
        if (!source && !fallback) return;
        const { home, piece: item, at: point } = standing(late);
        const level = !source && fallback ? levels[fallback.piece.level] : !item.host && levels[item.level] || hostLevel(item.host, home);
        if (!level) {
          // This copy borrowed record overrides from the still-live scene cache.
          if (source) disposeObject(source, { keepMaterials: new Set(materials.values()) });
          return;
        }
        const proxy = pickObjects.get(key);
        if (proxy) { proxy.removeFromParent(); proxy.geometry.dispose(); pickObjects.delete(key); }
        for (const object of pieces.get(key) || []) {
          let parent = object.parent; object.removeFromParent(); object.geometry?.dispose();
          while (parent && parent !== holder && parent !== cleanerGroup
              && parent !== itemGroups.get(level.id) && parent !== local[level.id] && !parent.children.length) {
            const ancestor = parent.parent; parent.removeFromParent(); parent = ancestor;
          }
        }
        if (ghostUpdate) { ghostBatches.splice(ghostBatches.indexOf(ghostUpdate), 1); ghostUpdate = null; }
        holder.clear(); holder.removeFromParent();
        pieces.delete(key); pieceBounds.delete(key); records.delete(key);
        if (!itemGroups.has(level.id)) {
          const group = new THREE.Group(); local[level.id].add(group); itemGroups.set(level.id, group);
        }
        // A cleaner can travel to another storey/building. Give it a stable
        // building frame outside the authored level's visibility mask from
        // the start; the live controller follows its current dock's mask.
        const mobileCleaner = source && viewing && item.state !== 'ghost'
          && ['robot_vacuum', 'robot_mop'].includes(item.object_kind);
        const group = mobileCleaner ? cleanerGroup : source && !late ? itemGroups.get(level.id) : holder;
        if (group === holder) local[level.id].add(holder);
        if (source) {
          const model = source;
          const frame = placementFrame(model);
          const mounted = hostedLampTransform(home, item, point, frame);
          applyPartMaterials(model, model.userData.modelRecord, item.model_materials || {}, modelKit);
          const own_glow = hostedGlowParts(plan,{kind:'item',id:item.id,building:b.id},glowPartsByHost);
          applyObject(model, {...item, own_glow}, { id: `${b.id}:${item.id}`, rotate: !mounted });
          // Structural finish reuse must not give a replacement asset the old
          // item's imported materials (even when its piece id is unchanged).
          cacheModelMaterials(model, 'item:' + b.id + ':' + item.id + ':' + JSON.stringify([asset, model.userData.modelMaterialKey])
            + ':' + objectMaterialKey(item, `${b.id}:${item.id}`, model.userData.modelRecord) + ':' + JSON.stringify([item.model_materials || {},own_glow]), materials);
          if (mounted) {
            model.quaternion.copy(mounted.quaternion);
            model.position.copy(mounted.position).divideScalar(FT);
          } else model.position.set(point[0], point[2] + (item.elevation || 0), -point[1]);
          model.updateMatrixWorld(true);
          const lamp = seats && lampRecord(model, item, key, { seat, frame });
          if (lamp) seats.set(key, { ...lamp, seatedFor: seatOwner });
          use(item, 'item', item.id);
          if (viewing && ['mower', 'robot_vacuum', 'robot_mop', 'cleaner_dock'].includes(item.object_kind)) {
            Object.assign(model.userData, {twinRobot: true, mobileRobot: item.object_kind !== 'cleaner_dock', twinMower: item.object_kind === 'mower', pieceId: item.id, buildingId: b.id, kind: 'item'});
            retainLod(group, model); registerRecords(); return;
          }
          if (model.isLOD) {
            retainLod(group, model); registerRecords(); return;
          }
          model.traverse(object => {
            if (object.isMesh) {
              const geometry = bakeMatrix(object.geometry.clone(), object.matrixWorld);
              geometry.userData.partKey = object.userData.partKey;
              mesh(group, geometry, object.material);
            }
          });
          const geometries = new Set(); model.traverse(o => { if (o.geometry) geometries.add(o.geometry); });
          geometries.forEach(g => g.dispose());
        } else drawFixture(fallback.piece, fallback.index, group, item);
        registerRecords();
        if (item.state === 'ghost' && pieces.has(key)) {
          ghostUpdate = batchGhost(root, pieces.get(key), ghost, ghostEdges); ghostBatches.push(ghostUpdate);
        }
        if (late) {
          batch(holder, { perPiece: levelKey(level.id) === editableLevel });
          if (!pending.live) writeWeatherOpen(holder, createSkyCover(plan, roofSurfaces));
        }
      };
      // Nowhere to stand: nothing is loaded, and only a fallback is drawn.
      if (!point) { if (!root.userData.disposed) drawItem(); return; }
      if (!sourceModels) return;
      pendingItems.set(key, pending);
      const look = lookSet?.keyFor(key), requestKey = look ? JSON.stringify([asset, look]) : asset;
      if (!models.has(requestKey)) {
        lateItems.set(requestKey, []);
        models.set(requestKey, loadModel(asset, modelKit, model => {
          const waiting = lateItems.get(requestKey).filter(entry => entry.pending.wanted());
          if (!waiting.length) disposeObject(model);
          for (const entry of waiting) entry.arrive(model.clone(true));
        }, { tier: modelTier, editor: !viewing, look, onFailure: lighter => {
          onAssetFailure();
          if (!lighter) for (const entry of lateItems.get(requestKey)) entry.pending.fail();
        } }));
      }
      lateItems.get(requestKey).push({ pending, arrive });
      source = await models.get(requestKey);
      draw(source?.clone(true));
    });
    faces?.discard(); // Every job seats before its first await.
    pendingModels.push(Promise.all(jobs).then(() => {
      for (const [level, group] of itemGroups) batch(group, { perPiece: levelKey(level) === editableLevel });
    }));
    if (timing) {
      timing.buildings.push({ id: b.id, levels: levelTiming,
        generate: Math.max(0, performance.now() - buildingStart - (detail.materials - buildingMaterials) - (detail.batch - buildingBatch)) });
      ++timing.counts.buildings; timing.counts.levels += b.levels.length;
    }
  }
  yield 'cover';
  // Merge within independently switchable domains, never across a floor cut.
  // Capture the actual roof surfaces, including supported roofs,
  // before material batching loses their independent transforms.
  for (const b of plan.buildings || []) {
    const domain = groups.roof.children.find(g => g.userData.buildingId === b.id);
    const supportedIds = new Set((b.roof?.sections || []).flatMap((s, i) => isSupported(s) ? [s.id || `roof:${i}`] : []));
    const coverParts = new Map();
    const positions = [...(ghostRoofCover.get(b.id) || [])], slabs = [], slabProxies = [], attachments = new Map(), a = new THREE.Vector3(), c = new THREE.Vector3(), d = new THREE.Vector3(), n = new THREE.Vector3();
    if (positions.length) coverParts.set(`${b.id}:ghostRoofCover`, {roof: [...positions], slab: []});
    const capture = (o, target, ceiling = false, space = domain) => {
      if (!o.isMesh || o.userData.ghost || o.userData.surfaceKind === 'gutter' || !o.geometry?.attributes.position) return;
      // A standalone porch's first piece can now be a roof-domain beam, which
      // places its generic pick box here too. Only its actual surfaces cover.
      if (o.layers.isEnabled(PICK_LAYER) && ['porch','porch_fireplace','room_fireplace','run'].includes(o.userData.kind)) return;
      const p = o.userData.coverPositions ? new THREE.BufferAttribute(o.userData.coverPositions, 3) : o.geometry.attributes.position;
      const index = o.userData.coverPositions ? null : o.geometry.index;
      // Stay in building-local feet. Updating parent world matrices here
      // introduces the root's metre scale before mergeStatic runs, changing
      // its float roundoff (and the otherwise byte-identical UV golden).
      const chain = [], matrix = new THREE.Matrix4();
      for (let parent = o; parent && parent !== space; parent = parent.parent) {
        if (parent.matrixAutoUpdate) parent.updateMatrix();
        chain.push(parent.matrix);
      }
      for (let i = chain.length - 1; i >= 0; i--) matrix.multiply(chain[i]);
      const start = target.length;
      for (let i = 0; i < (index?.count ?? p.count); i += 3) {
        for (const [v, j] of [[a, 0], [c, 1], [d, 2]]) v.fromBufferAttribute(p, index ? index.getX(i+j) : i+j).applyMatrix4(matrix);
        THREE.Triangle.getNormal(a, c, d, n);
        if (ceiling ? Math.abs(n.y) <= .001 : n.y <= .001) continue;
        for (const v of [a, c, d]) target.push(v.x, -v.z, v.y);
      }
      if (target === positions || target === slabs) {
        const key = `${b.id}:${o.userData.pieceId}`;
        if (!coverParts.has(key)) coverParts.set(key, {roof: [], slab: []});
        const part = coverParts.get(key)[target === positions ? 'roof' : 'slab'];
        for (let i = start; i < target.length; i++) part.push(target[i]);
      }
    };
    domain?.traverse(o => {
      capture(o, positions);
      if(Number.isInteger(o.userData.eaveAttachment)){
        const section=o.userData.eaveAttachment;
        const secObj=roofSurfaces.get(b.id)?.sections?.[section];
        const attKey=o.userData.eaveAttachmentKey || (secObj ? `${b.id}:${secObj.id}` : `${b.id}:${o.userData.pieceId}`);
        if(!attachments.has(attKey))attachments.set(attKey,{section,positions:[]});
        capture(o, attachments.get(attKey).positions);
      }
    });
    for (const group of Object.values(groups.levels)) if (group.userData.buildingId === b.id)
      for (const space of group.children) space.traverse(o => {
        const partName = o.userData.part || '';
        if (o.userData.kind === 'roof' && !o.layers.isEnabled(PICK_LAYER) && supportedIds.has(o.userData.pieceId)
            && !partName.startsWith('support:') && partName !== 'underside'
            && partName !== 'underside:front' && !partName.startsWith('end:')) capture(o, positions, false, space);
        if (o.userData.part === 'ceiling' || ['floor', 'room'].includes(o.userData.kind)) {
          if (o.layers.isEnabled(PICK_LAYER) && o.userData.kind === 'room'
              && porchesWithSides.has(`${b.id}:${o.userData.pieceId}`)) return;
          const start=slabs.length;
          capture(o, slabs, o.userData.part === 'ceiling', space);
          if (o.userData.kind === 'room' && o.layers.isEnabled(PICK_LAYER)) slabProxies.push({object:o,space,start,count:slabs.length-start});
        }
      });
    if (roofSurfaces.has(b.id)) Object.assign(roofSurfaces.get(b.id), {coverPositions: positions, slabPositions: slabs, coverParts,
      refreshPostCover() {
        const surface=roofSurfaces.get(b.id),previous=surface.slabPositions;
        if (previous.length!==slabs.length) return false;
        let next=null;
        for (const {object,space,start,count} of slabProxies) {
          const part=[];capture(object,part,false,space);
          if (part.length!==count) return false;
          // Rebuilding a Float32 post bound can differ by a few millionths of
          // a foot from the authored bound. That is no cover change.
          if (part.some((v,i)=>Math.abs(v-previous[start+i])>1e-5)) {
            next ||= previous.slice();
            for(let i=0;i<count;i++)next[start+i]=part[i];
          }
        }
        if (next) surface.slabPositions=next;
        return true;
      },
      eaveAttachmentParts:new Map([...attachments].map(([k,v])=>[k,v])),
      eaveAttachments:[...attachments.entries()].sort(([ka,a],[kb,b])=>a.section-b.section||(ka<kb?-1:ka>kb?1:0)).map(([,v])=>v)});
  }
  for (const g of mergeGroups) {
    yield 'batch';
    yield* batchSteps(g, { perPiece: !!editableLevel && g.userData.levelKey === editableLevel });
  }
  groups.gableCut.visible = false;
  const updateGhosts = () => ghostBatches.forEach(update => update());
  updateGhosts();
  // The view's supplementary room meshes still use the plan's floor role.
  if (plan.buildings?.length && !materials.has('floor')) material(() => materials.set('floor', kitMaterial('floor', materialKitFor(plan.materials), tier, undefined, bakedHouse)));
  const ready = Promise.all(pendingModels).then(() => Promise.all([...materials.values()].map(m => m.userData.ready)));
  // These two shared materials may have no objects in a settled-only plan.
  materials.set('ghostEdges', ghostEdges); materials.set('pick', pickMaterial);
  if (timing) detail.generate += Math.max(0, performance.now() - generationStart - (detail.materials - materialBefore) - (detail.batch - batchBefore));
  return { root, groups, pieces, pieceBounds, pickObjects, lamps, roofSurfaces, roomLights, levelElevations, materials, ready, updateGhosts, notes, postGeometry, openingRoofContexts, fireplaceModelFrames, pendingFireplaceModels, pendingItems, pendingOpenings, fireplaceErrors, fireplaceShedChecks,
    stale: false, get degraded() { return failedModel || [...materials.values()].some(m => m.userData.assetFailed); } };
}
