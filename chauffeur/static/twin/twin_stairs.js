import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { wallRooms, roomAt, roomFloor, openingFloor } from './twin_floors.js';
import { FLOOR_SLAB_FT, stairOpening, stairNosingLine } from './twin_ceilings.js';
import { cutPolygons } from './pool_features.js';

// Pure plan-space classification: side +1 is left while walking upstairs.
export function railingStretches(building, stair) {
  const dx = stair.to[0] - stair.from[0], dy = stair.to[1] - stair.from[1], length = Math.hypot(dx, dy);
  if (!(length > 0 && stair.risers > 0)) return {left: [], right: []};
  const end = length - length / stair.risers, levels = building?.levels || [];
  const start = levels.find(l => l.id === stair.level)?.elevation || 0;
  const rise = stair.rise_to - start, step = rise / stair.risers;
  const walls = (building?.walls || []).flatMap(wall => {
    if (['ghost', 'proposal'].includes(wall.state) || wall.kind === 'separator' || !wall.from || !wall.to) return [];
    const wx = wall.to[0] - wall.from[0], wy = wall.to[1] - wall.from[1], size = Math.hypot(wx, wy);
    if (!size || Math.abs((wx * dx + wy * dy) / (size * length)) < Math.cos(Math.PI / 18) - 1e-10) return [];
    const level = levels.find(l => l.id === wall.level);
    if (!level || ['ghost', 'proposal'].includes(level.state)) return [];
    return [{wall, size, x: wx / size, y: wy / size, bottom: level.elevation,
      top: level.elevation + (wall.height || level.ceiling || 8),
      openings: (building.openings || []).filter(o => o.wall === wall.id && !['ghost', 'proposal'].includes(o.state))}];
  });
  const classify = (side, mode) => {
    if (mode === 'none' || !(end > 0)) return [];
    if (mode !== 'auto' || !building) return [{u0: 0, u1: end, kind: mode === 'wall' ? 'wall' : 'open'}];
    const samples = [];
    for (let u = 0; u < end; u += 1 / 4) samples.push(u);
    samples.push(end);
    const kinds = samples.map(u => {
      const px = stair.from[0] + dx / length * u - dy / length * side * stair.width / 2;
      const py = stair.from[1] + dy / length * u + dx / length * side * stair.width / 2;
      const height = start + step + rise * u / length + 3;
      return walls.some(({wall, size, x, y, bottom, top, openings}) => {
        const rx = px - wall.from[0], ry = py - wall.from[1], along = rx * x + ry * y;
        if (along < -1e-9 || along > size + 1e-9 || Math.abs(rx * y - ry * x) > (wall.thickness || 0) / 2 + 4 / 12 + 1e-9
          || height < bottom || height > top) return false;
        return !openings.some(o => Math.abs(along - o.at) <= o.width / 2 + 1e-9 && o.sill <= height - bottom && height - bottom <= o.head);
      }) ? 'wall' : 'open';
    });
    const runs = [];
    for (let i = 0; i < samples.length; i++) {
      const u0 = i ? (samples[i - 1] + samples[i]) / 2 : 0;
      const u1 = i === samples.length - 1 ? end : (samples[i] + samples[i + 1]) / 2;
      if (runs.at(-1)?.kind === kinds[i]) runs.at(-1).u1 = u1;
      else runs.push({u0, u1, kind: kinds[i]});
    }
    const merged = [];
    for (const run of runs) {
      if (run.kind === 'wall' && run.u1 - run.u0 < 1) run.kind = 'open';
      if (merged.at(-1)?.kind === run.kind) merged.at(-1).u1 = run.u1;
      else merged.push(run);
    }
    return merged;
  };
  return {left: classify(1, stair.railing?.left ?? 'auto'), right: classify(-1, stair.railing?.right ?? 'auto')};
}

// Each kind leaves as one plain, non-indexed geometry. Body geometry and the
// legacy rail loop below retain their original construction and attribute bytes.
function addRailing(parts, s, box, building, point, length, run, step, rise) {
  const groups = new Map(), pitch = rise / length, end = length - run, look = s.railing.look || 'wood_spindles';
  const z = u => step + pitch * Math.min(u, end);
  const tread = u => step * (Math.min(s.risers - 1, Math.max(0, Math.floor(u / run + 1e-9))) + 1);
  const add = (kind, geometry) => {
    if (!groups.has(kind)) groups.set(kind, []);
    const plain = geometry.index ? geometry.toNonIndexed() : geometry;
    if (plain !== geometry) geometry.dispose();
    for (const name of Object.keys(plain.attributes)) if (!['position', 'normal', 'uv'].includes(name)) plain.deleteAttribute(name);
    groups.get(kind).push(plain);
  };
  // Open-flight stringers share the old rail kind. Include them in that bucket
  // when using the new path, while keeping their actual geometry unchanged.
  for (let i = parts.length - 1; i >= 0; i--) if (parts[i].kind === 'stair_rail') add('stair_rail', parts.splice(i, 1)[0].geometry);
  const cube = (kind, u, across, bottom, top, along, width) => {
    if (!(top > bottom)) return;
    add(kind, box(along, top - bottom, width).rotateY(Math.atan2(s.to[1] - s.from[1], s.to[0] - s.from[0]))
      .translate(...point(u, across, (top + bottom) / 2).toArray()));
  };
  const round = (kind, a, b, radius, segments) => {
    const axis = b.clone().sub(a), size = axis.length();
    if (!(size > 1e-9)) return;
    axis.divideScalar(size);
    // Put a radial vertex on the upward pitch normal, so the actual rail top
    // follows the specified height even when the flight is rotated in plan.
    const radial = new THREE.Vector3(0, 1, 0).addScaledVector(axis, -axis.y);
    if (radial.lengthSq() < 1e-9) radial.set(0, 0, 1);
    radial.normalize();
    const tangent = new THREE.Vector3().crossVectors(axis, radial);
    const geometry = new THREE.CylinderGeometry(radius, radius, size, segments, 1, true);
    const uv = geometry.attributes.uv;
    for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * 2 * Math.PI * radius, uv.getY(i) * size);
    geometry.applyMatrix4(new THREE.Matrix4().makeBasis(tangent, axis, radial));
    geometry.translate(...a.clone().add(b).multiplyScalar(.5).toArray()); add(kind, geometry);
  };
  // Closed raked prism with physical UVs on each face. The top and bottom
  // are vertical height functions, rather than a rotated box's overhangs.
  const raked = (kind, u0, u1, across, width, bottom, top) => {
    const vertices = [point(u0, across - width / 2, bottom(u0)), point(u1, across - width / 2, bottom(u1)),
      point(u1, across - width / 2, top(u1)), point(u0, across - width / 2, top(u0)),
      point(u0, across + width / 2, bottom(u0)), point(u1, across + width / 2, bottom(u1)),
      point(u1, across + width / 2, top(u1)), point(u0, across + width / 2, top(u0))];
    const positions = [], uvs = [];
    for (const indices of [[0, 1, 2, 3], [7, 6, 5, 4], [0, 4, 5, 1], [3, 2, 6, 7], [0, 3, 7, 4], [1, 5, 6, 2]]) {
      const face = indices.map(i => vertices[i]), origin = face[0], u = face[1].clone().sub(origin).normalize();
      const normal = new THREE.Vector3().crossVectors(u, face[2].clone().sub(origin)).normalize();
      const v = new THREE.Vector3().crossVectors(normal, u);
      for (const i of [0, 1, 2, 0, 2, 3]) {
        const p = face[i], delta = p.clone().sub(origin); positions.push(...p.toArray()); uvs.push(delta.dot(u), delta.dot(v));
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2)); geometry.computeVertexNormals(); add(kind, geometry);
  };
  for (const [name, stretches] of Object.entries(railingStretches(building, s))) {
    const side = name === 'left' ? 1 : -1;
    const balusterWidth = look === 'posts' ? .12 : look === 'metal_spindles' ? .5 / 12 : look === 'knee_wall' ? 4.5 / 12 : 1.75 / 12;
    const railHeight = look === 'posts' ? .16 : look === 'knee_wall' ? 1.5 / 12 : 2.25 / 12;
    const railWidth = look === 'posts' ? .16 : look === 'knee_wall' ? 6 / 12 : 2.5 / 12;
    // Keep the widest part inside the flight and clear of closed stringers.
    const inset = Math.max(look === 'posts' ? .08 : 1.75 / 12, balusterWidth / 2, railWidth / 2,
      s.style === 'closed' ? 1 / 8 + Math.max(balusterWidth, railWidth) / 2 + 1 / 96 : 0);
    const across = side * (s.width / 2 - inset);
    for (const [index, stretch] of stretches.entries()) {
      const {u0, u1, kind} = stretch;
      if (kind === 'wall') {
        const radius = .75 / 12, railAcross = side * (s.width / 2 - 3.5 / 12);
        const centre = u => z(u) + 3 - radius * Math.hypot(1, pitch);
        round('stair_rail', point(u0, railAcross, centre(u0)), point(u1, railAcross, centre(u1)), radius, 8);
        for (const u of [u0, u1]) round('stair_rail', point(u, railAcross, centre(u)),
          point(u, side * s.width / 2, centre(u)), radius, 8);
        const gaps = Math.ceil((u1 - u0) / 4);
        for (let i = 0; i <= gaps; i++) {
          const u = u0 + (u1 - u0) * i / gaps, top = centre(u) - radius;
          cube('stair_rail', u, side * (s.width / 2 - 1.5 / 12), top - 2.5 / 12, top, .75 / 12, 3 / 12);
        }
        continue;
      }
      raked('stair_rail', u0, u1, across, railWidth, u => z(u) + 3 - railHeight, u => z(u) + 3);
      if (look === 'knee_wall') {
        raked('stair_knee_wall', u0, u1, across, 4.5 / 12, u => Math.max(0, z(u) - step), u => z(u) + 3 - railHeight);
        continue;
      }
      const newels = [];
      if (look !== 'posts') {
        // The full cap's front face starts at the first riser; the stem rests
        // on the floor rather than floating at the first tread height.
        if (u0 === 0) newels.push({u: 5 / 24, foot: u0, half: false});
        else if (stretches[index - 1]?.kind === 'wall') newels.push({u: u0, half: true});
        if (stretches[index + 1]?.kind === 'wall') newels.push({u: u1, half: true});
        for (const {u, foot = u, half} of newels) {
          const width = half ? Math.max(1.75 / 12, railWidth) : 3.5 / 12;
          const capWidth = half ? Math.max(2.5 / 12, width) : 5 / 12;
          const offset = Math.max(inset, (s.style === 'closed' ? 1 / 8 + 1 / 96 : 0) + capWidth / 2);
          const at = side * (s.width / 2 - offset), top = z(foot) + 3 + 4 / 12;
          cube('stair_newel', u, at, foot === 0 ? 0 : tread(u), top - 1.5 / 12, 3.5 / 12, width);
          cube('stair_newel', u, at, top - 1.5 / 12, top, 5 / 12, capWidth);
        }
      }
      const spindle = u => {
        if (newels.some(n => Math.abs(n.u - u) < 3.5 / 24 + balusterWidth / 2 - 1e-9)) return;
        const bottom = tread(u), top = z(u) + 3 - railHeight;
        if (look === 'metal_spindles') round('stair_baluster', point(u, across, bottom), point(u, across, top), .25 / 12, 6);
        else cube('stair_baluster', u, across, bottom, top, balusterWidth, balusterWidth);
      };
      if (look === 'posts') {
        const gaps = Math.max(1, Math.ceil((u1 - u0) / 4));
        for (let i = 0; i <= gaps; i++) spindle(u0 + (u1 - u0) * i / gaps);
      } else for (let i = 0; i < s.risers; i++) for (const fraction of look === 'metal_spindles' ? [1 / 6, 1 / 2, 5 / 6] : [1 / 4, 3 / 4]) {
        const u = run * (i + fraction);
        if (u >= u0 && u <= u1) spindle(u);
      }
    }
  }
  const meta = {stair_rail: ['handrail', 'porch_ceiling'], stair_baluster: ['baluster', 'trim'],
    stair_newel: ['newel', 'porch_ceiling'], stair_knee_wall: ['knee_wall', 'interior_wall']};
  for (const [kind, geometries] of groups) {
    const geometry = mergeGeometries(geometries); geometries.forEach(g => g.dispose());
    const [part, role] = meta[kind]; parts.push({part, role, kind, geometry});
  }
}

// Minimise the vertical separation of planes on their actual shared domains.
// Splitting at slab holes and tread edges avoids a sampling interval hiding a
// narrow obstruction. Coordinates here are plan feet, independent of the tier.
export function headClearance(building, stair) {
  const start = building.levels.find(l => l.id === stair.level)?.elevation;
  const dx = stair.to[0] - stair.from[0], dy = stair.to[1] - stair.from[1], run = Math.hypot(dx, dy);
  const { rise, pitch, stepRun, step, nosing } = stairNosingLine(stair, start, run);
  if (!(run > 0 && rise > 0 && stair.risers > 0)) return Infinity;
  const along = p => ((p[0] - stair.from[0]) * dx + (p[1] - stair.from[1]) * dy) / run;
  const height = p => start + step + pitch * (along(p) + nosing);
  const across = p => (-(p[0] - stair.from[0]) * dy + (p[1] - stair.from[1]) * dx) / run;
  const first = -nosing, last = run - stepRun - nosing;
  const half = stair.width / 2 - (stair.style === 'closed' ? 1 / 8 : 0);
  // Retain line intersections too: a one-riser flight has just one nosing.
  const clip = (poly, distance) => poly.flatMap((p, i) => {
    const q = poly[(i + 1) % poly.length], a = distance(p), b = distance(q), points = a >= -1e-10 ? [p] : [];
    if (a * b < 0) points.push(p.map((v, j) => v + (q[j] - v) * a / (a - b)));
    return points;
  });
  const area = poly => Math.abs(poly.reduce((sum, p, i) => {
    const q = poly[(i + 1) % poly.length]; return sum + p[0] * q[1] - p[1] * q[0];
  }, 0)) / 2;
  let lowest = Infinity;
  const measure = (polygon, overhead, holes = []) => {
    if (polygon.length < 3) return;
    for (let part of cutPolygons(polygon, holes)) {
      for (const distance of [p => along(p) - first, p => last - along(p), p => across(p) + half, p => half - across(p)]) {
        if (!part.length) break;
        part = clip(part, distance);
      }
      if (!part.length) continue;
      if (last - first > 1e-9 && area(part) < 1e-10) continue;
      // A cut boundary is not overhead floor, including for a single nosing.
      if (last - first <= 1e-9 && holes.some(hole => part.every(p => hole.every((a, i) => {
        const b = hole[(i + 1) % hole.length]; return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) <= 1e-9;
      })))) continue;
      const gaps = part.map(p => overhead(p) - height(p)), hi = Math.max(...gaps), lo = Math.min(...gaps);
      if (hi >= -1e-8) lowest = Math.min(lowest, Math.max(0, lo));
    }
  };
  for (const level of building.levels) {
    if (['ghost', 'proposal'].includes(level.state) || level.elevation <= start) continue;
    const hole = level.elevation <= stair.rise_to ? stairOpening(stair, 0, { start, elevation: level.elevation }) : [];
    const rooms = (building.rooms || []).filter(r => r.level === level.id && !['ghost', 'proposal'].includes(r.state));
    const slabs = rooms.length ? rooms.map(r => ({ polygon: r.polygon, offset: r.floor_offset_ft || 0 }))
      : level.outline?.length ? [{ polygon: level.outline, offset: 0 }] : [];
    for (const slab of slabs) if (slab.polygon?.length >= 3)
      measure(slab.polygon, () => level.elevation + slab.offset - FLOOR_SLAB_FT, hole.length ? [hole] : []);
  }
  for (const other of building.stairs || []) {
    if (other === stair || other.id && other.id === stair.id || ['ghost', 'proposal'].includes(other.state)) continue;
    const base = building.levels.find(l => l.id === other.level)?.elevation;
    if (!Number.isFinite(base)) continue;
    const ox = other.to[0] - other.from[0], oy = other.to[1] - other.from[1], length = Math.hypot(ox, oy), up = other.rise_to - base;
    if (!(length > 0 && up > 0 && other.risers > 0)) continue;
    const u = p => ((p[0] - other.from[0]) * ox + (p[1] - other.from[1]) * oy) / length;
    if (other.style === 'closed') {
      const slope = up / length, bottom = p => base + up / other.risers + slope * (u(p) + 1 / 12) - 11 / 12 * Math.hypot(1, slope);
      // The finished underside starts where the pitch band meets its floor.
      const foot = Math.max(0, (base - bottom(other.from)) / slope);
      const poly = foot < length ? stairOpening({ ...other, from: other.from.map((v, i) => v + [ox, oy][i] / length * foot) }) : [];
      measure(poly, bottom);
    } else if (other.style === 'open') {
      const treadRun = length / other.risers, step = up / other.risers, thick = Math.min(.15, step / 3);
      for (let i = 0; i < other.risers; i++) {
        const at = t => other.from.map((v, k) => v + [ox, oy][k] / length * t);
        measure(stairOpening({ ...other, from: at(i * treadRun), to: at((i + 1) * treadRun) }), () => base + step * (i + 1) - thick);
      }
    } else measure(stairOpening(other), () => base);
  }
  return lowest;
}

// Closed boxes with the generator's physical UVs. Feet, building-local X/-Z.
export function stairGeometry(s, elevation, box, building = null) {
  const dx = s.to[0] - s.from[0], dy = s.to[1] - s.from[1], length = Math.hypot(dx, dy), angle = Math.atan2(dy, dx);
  const rise = s.rise_to - elevation, run = length / s.risers, step = rise / s.risers, parts = [];
  if (!(length > 0 && rise > 0 && s.risers > 0)) return parts;
  const open = s.style === 'open';
  if (s.style !== 'closed') for (let i = 0; i < s.risers; i++) {
    const height = rise * (i + 1) / s.risers, thickness = open ? Math.min(.15, step / 3) : height;
    parts.push({ part: open ? 'tread' : 'solid', role: 'floor', kind: 'stair_tread', geometry: box(run, thickness, s.width).rotateY(angle)
      .translate(s.from[0] + dx * (i + .5) / s.risers, elevation + height - thickness / 2, -s.from[1] - dy * (i + .5) / s.risers) });
  }
  const point = (u, side, z) => new THREE.Vector3(s.from[0] + dx / length * u - dy / length * side,
    elevation + z, -s.from[1] - dy / length * u - dx / length * side);
  if (s.style === 'closed') {
    const tread = 1 / 12, nosing = 1 / 12, riser = 1 / 16, stringer = 1 / 8;
    for (let i = 0; i < s.risers; i++) {
      parts.push({ part: 'tread', kind: 'stair_tread', role: 'floor', geometry: box(run + nosing, tread, s.width - 2 * stringer).rotateY(angle)
        .translate(...point(run * (i + .5) - nosing / 2, 0, step * (i + 1) - tread / 2).toArray()) });
      const height = step - tread;
      parts.push({ part: 'riser', kind: 'stair_riser', role: 'trim', geometry: box(riser, height, s.width - 2 * stringer).rotateY(angle)
        .translate(...point(run * i + riser / 2, 0, step * i + height / 2).toArray()) });
    }
    // Actual nosings are at u = i * run - nosing, z = step * (i + 1).
    // Convert the square-to-pitch offsets to vertical offsets before clipping.
    const pitch = rise / length, square = Math.hypot(1, pitch);
    const bottom = u => step + pitch * (u + nosing) - 11 / 12 * square;
    const top = u => step + pitch * (u + nosing) + 2 / 12 * square;
    // Convex faces, with orthonormal UV axes in feet on each actual surface.
    const surface = () => {
      const positions = [], uvs = [];
      return {
        face(vertices) {
          const origin = vertices[0], u = vertices[1].clone().sub(origin).normalize();
          const normal = new THREE.Vector3().crossVectors(u, vertices[2].clone().sub(origin)).normalize();
          const v = new THREE.Vector3().crossVectors(normal, u);
          for (let i = 1; i < vertices.length - 1; i++) for (const p of [origin, vertices[i], vertices[i + 1]]) {
            positions.push(...p.toArray());
            const delta = p.clone().sub(origin); uvs.push(delta.dot(u), delta.dot(v));
          }
        },
        geometry() {
          const g = new THREE.BufferGeometry();
          g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
          g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
          g.computeVertexNormals(); return g;
        },
      };
    };
    const band = [[0, bottom(0)], [length, bottom(length)], [length, top(length)], [0, top(0)]];
    let section = band;
    // Clip the skirt between both floors, keeping a horizontal top at the head.
    for (const [height, sign] of [[0, 1], [rise, -1]]) {
      const clipped = [];
      const push = p => { if (!clipped.length || Math.hypot(p[0] - clipped.at(-1)[0], p[1] - clipped.at(-1)[1]) > 1e-9) clipped.push(p); };
      for (let i = 0; i < section.length; i++) {
        const a = section[i], b = section[(i + 1) % section.length];
        const aIn = sign * (a[1] - height) >= 0, bIn = sign * (b[1] - height) >= 0;
        if (aIn) push(a);
        if (aIn !== bIn) push([a[0] + (b[0] - a[0]) * (height - a[1]) / (b[1] - a[1]), height]);
      }
      if (clipped.length > 1 && Math.hypot(clipped[0][0] - clipped.at(-1)[0], clipped[0][1] - clipped.at(-1)[1]) <= 1e-9) clipped.pop();
      section = clipped;
    }
    for (const side of [-1, 1]) {
      const lo = side < 0 ? -s.width / 2 : s.width / 2 - stringer, hi = lo + stringer;
      const outer = section.map(([u, z]) => point(u, lo, z)), inner = section.map(([u, z]) => point(u, hi, z));
      const skin = surface(); skin.face(outer); skin.face([...inner].reverse());
      for (let i = 0; i < section.length; i++) {
        const j = (i + 1) % section.length;
        skin.face([outer[i], inner[i], inner[j], outer[j]]);
      }
      parts.push({ part: 'stringer', kind: 'stair_riser', role: 'trim', geometry: skin.geometry() });
    }
    const start = Math.max(0, -bottom(0) / pitch), underside = surface(), half = s.width / 2 - stringer;
    if (start < length) {
      underside.face([point(start, -half, bottom(start)), point(start, half, bottom(start)), point(length, half, bottom(length)), point(length, -half, bottom(length))]);
      if (rise - tread > bottom(length))
        underside.face([point(length, -half, bottom(length)), point(length, half, bottom(length)), point(length, half, rise - tread), point(length, -half, rise - tread)]);
      parts.push({ part: 'underside', kind: 'ceiling', role: 'ceiling', geometry: underside.geometry() });
    }
  }
  const beam = (a, b, width, depth, part, role) => {
    const direction = b.clone().sub(a), geometry = box(width, direction.length(), depth);
    geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.normalize()));
    geometry.translate(...a.clone().add(b).multiplyScalar(.5).toArray());
    parts.push({ part, role, kind: 'stair_rail', geometry });
  };
  if (open) for (const side of [-1, 1]) {
    const across = side * (s.width / 2 - .2);
    beam(point(0, across, -.2), point(length, across, rise - .2), .18, .25, 'stringer', 'porch_ceiling');
  }
  if (s.railing) {
    addRailing(parts, s, box, building, point, length, run, step, rise);
    return parts;
  }
  const sides = { none: [], left: [1], right: [-1], both: [-1, 1] }[s.rail || 'none'] || [];
  for (const side of sides) {
    const across = side * (s.width / 2 - .08), end = Math.max(0, length - run);
    const posts = Math.max(1, Math.ceil(end / 4));
    for (let i = 0; i <= posts; i++) {
      const u = end * i / posts, z = step + u / length * rise;
      beam(point(u, across, z), point(u, across, z + 3), .12, .12, 'post', 'porch_ceiling');
    }
    beam(point(0, across, step + 3), point(end, across, rise + 3), .16, .16, 'handrail', 'porch_ceiling');
  }
  return parts;
}

// Derived on every build: neither a stored stair nor a tier-dependent detail.
export function doorwaySteps(building, opening) {
  if (!['door', 'slider', 'bifold', 'passage', 'garage'].includes(opening.kind) || opening.state === 'ghost') return [];
  const wall = building.walls.find(w => w.id === opening.wall);
  if (!wall || wall.state === 'ghost') return [];
  const reference = openingFloor(building, wall, opening.at), step = reference.step_down_ft;
  if (!(step > 0)) return [];
  const rooms = wallRooms(building, wall, opening.at), lower = rooms.reduce((a, b) => (a.floor_offset_ft || 0) < (b.floor_offset_ft || 0) ? a : b);
  const dx = wall.to[0] - wall.from[0], dy = wall.to[1] - wall.from[1], length = Math.hypot(dx, dy);
  const axis = [dx / length, dy / length], normal = [-axis[1], axis[0]];
  const centre = wall.from.map((v, i) => v + axis[i] * opening.at), inset = (wall.thickness || 0) + .05;
  const sign = roomAt(building, wall.level, centre.map((v, i) => v + normal[i] * inset)) === lower ? 1 : -1;
  const n = Math.ceil(step / (7.5 / 12)), tread = 11 / 12;
  const floor = roomFloor(building.levels.find(l => l.id === wall.level), lower);
  return Array.from({ length: n }, (_, i) => {
    const corner = (along, out) => centre.map((v, k) => v + axis[k] * along + sign * normal[k] * ((wall.thickness || 0) / 2 + out));
    return { polygon: [corner(-opening.width / 2, i * tread), corner(opening.width / 2, i * tread),
      corner(opening.width / 2, (i + 1) * tread), corner(-opening.width / 2, (i + 1) * tread)],
      bottom: floor, top: floor + step * (n - i) / n, riser: step / n, room: lower, level: wall.level };
  });
}
