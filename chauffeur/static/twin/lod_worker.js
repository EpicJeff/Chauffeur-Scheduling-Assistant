// No import-map dependencies: module workers receive the page's versioned URL.
// Also used by the bounded main-thread fallback, with a yield between chunks.
export async function simplifyMesh(mesh, simplifier, yieldWork = async () => {}) {
  const { indices, attributes, ratio, error, weights, lockBorder } = mesh;
  const names = Object.keys(attributes), hashes = new Map(), source = [], welded = new Uint32Array(indices.length);
  // Match BufferGeometryUtils.mergeVertices' 1e-4 tolerance across ALL
  // attributes, preserving normal/UV/colour seams after the material merge.
  for (let start = 0; start < indices.length; start += 8192) {
    for (let i = start; i < Math.min(start + 8192, indices.length); ++i) {
      const vertex = indices[i]; let hash = '';
      for (const name of names) {
        const { array, itemSize } = attributes[name];
        for (let c = 0; c < itemSize; ++c) hash += `${Math.trunc(array[vertex * itemSize + c] * 1e4 + .5)},`;
      }
      let index = hashes.get(hash);
      if (index === undefined) { index = source.length; source.push(vertex); hashes.set(hash, index); }
      welded[i] = index;
    }
    await yieldWork();
  }
  const positions = new Float32Array(source.length * 3), normals = new Float32Array(source.length * 3);
  const uv = attributes.uv, stride = uv ? 5 : 3, values = new Float32Array(source.length * stride);
  for (let start = 0; start < source.length; start += 8192) {
    for (let i = start; i < Math.min(start + 8192, source.length); ++i) {
      const v = source[i];
      for (let c = 0; c < 3; ++c) {
        positions[i * 3 + c] = attributes.position.array[v * attributes.position.itemSize + c];
        if (attributes.normal) normals[i * 3 + c] = attributes.normal.array[v * 3 + c];
      }
    }
    await yieldWork();
  }
  if (!attributes.normal) {
    for (let start = 0; start < welded.length; start += 8190) {
      for (let i = start; i < Math.min(start + 8190, welded.length); i += 3) {
        const a = welded[i] * 3, b = welded[i + 1] * 3, c = welded[i + 2] * 3;
        const ab = [positions[a] - positions[b], positions[a + 1] - positions[b + 1], positions[a + 2] - positions[b + 2]];
        const cb = [positions[c] - positions[b], positions[c + 1] - positions[b + 1], positions[c + 2] - positions[b + 2]];
        const n = [cb[1] * ab[2] - cb[2] * ab[1], cb[2] * ab[0] - cb[0] * ab[2], cb[0] * ab[1] - cb[1] * ab[0]];
        for (const v of [a, b, c]) for (let k = 0; k < 3; ++k) normals[v + k] += n[k];
      }
      await yieldWork();
    }
  }
  for (let start = 0; start < source.length; start += 8192) {
    for (let i = start; i < Math.min(start + 8192, source.length); ++i) {
      const length = attributes.normal ? 1 : Math.hypot(...normals.subarray(i * 3, i * 3 + 3)) || 1;
      for (let c = 0; c < 3; ++c) values[i * stride + c] = normals[i * 3 + c] / length;
      if (uv) for (let c = 0; c < 2; ++c) values[i * stride + 3 + c] = uv.array[source[i] * uv.itemSize + c];
    }
    await yieldWork();
  }
  await simplifier.ready;
  await yieldWork();
  const [reduced, measuredError] = simplifier.simplifyWithAttributes(welded, positions, 3, values, stride, weights,
    null, Math.max(3, Math.floor(indices.length * ratio / 3) * 3), error, lockBorder ? ['LockBorder'] : []);
  const used = [], remap = new Map(), compact = new Uint32Array(reduced.length);
  for (let i = 0; i < reduced.length; ++i) {
    const v = reduced[i];
    if (!remap.has(v)) { remap.set(v, used.length); used.push(v); }
    compact[i] = remap.get(v);
    if (i % 8192 === 8191) await yieldWork();
  }
  const vertices = Uint32Array.from(used, v => source[v]);
  const normal = attributes.normal ? null : Float32Array.from(used.flatMap(v => Array.from(values.subarray(v * stride, v * stride + 3))));
  return { indices: compact, vertices, normal, measuredError };
}

const CHUNK = 8190;
const UVS = ['uv', 'uv1', 'uv2', 'uv3'];

function includePoint(box, positions, offset) {
  for (let axis = 0; axis < 3; ++axis) {
    box.min[axis] = Math.min(box.min[axis], positions[offset + axis]);
    box.max[axis] = Math.max(box.max[axis], positions[offset + axis]);
  }
}
const bounds = () => ({ min: [Infinity, Infinity, Infinity], max: [-Infinity, -Infinity, -Infinity] });
const span = box => Math.max(0, ...box.max.map((max, axis) => max - box.min[axis]));

function faceNormal(positions, a, b, c) {
  const x = positions[b] - positions[a], y = positions[b+1] - positions[a+1], z = positions[b+2] - positions[a+2];
  const u = positions[c] - positions[a], v = positions[c+1] - positions[a+1], w = positions[c+2] - positions[a+2];
  const nx = y*w-z*v, ny = z*u-x*w, nz = x*v-y*u;
  const length = Math.hypot(nx, ny, nz);
  return length ? [nx/length, ny/length, nz/length] : null;
}

function faceKey(a, b, c) {
  if (a < b && a < c) return `${a},${b},${c}`;
  return b < c ? `${b},${c},${a}` : `${c},${a},${b}`;
}

async function weldPart(chunks, tolerance, doubled, yieldWork) {
  const positions = [], sources = [], indices = [], cells = new Map(), faces = new Set();
  let removedOpposite = false, weldError = 0, hadSurface = false;
  for (const { indices: drawn, attributes } of chunks) {
    const input = attributes.position.array;
    const welded = new Map();
    const vertex = index => {
      if (welded.has(index)) return welded.get(index);
      const offset = index * 3;
      const point = [input[offset], input[offset+1], input[offset+2]];
      const key = (tolerance ? point.map(x => Math.round(x / tolerance)) : point).join(',');
      let id = cells.get(key);
      if (id === undefined) {
        id = sources.length;
        cells.set(key, id);
        positions.push(...point);
        sources.push([]);
      }
      weldError = Math.max(weldError, Math.hypot(...point.map((x, k) => x - positions[id*3+k])));
      const normal = attributes.normal?.array.subarray(offset, offset+3);
      const source = { id, index, attributes, normal, seen: 0 };
      welded.set(index, source);
      return source;
    };
    for (let start = 0; start < drawn.length; start += CHUNK) {
      for (let i = start; i < Math.min(start + CHUNK, drawn.length); i += 3) {
        const normal = faceNormal(input, drawn[i]*3, drawn[i+1]*3, drawn[i+2]*3);
        if (!normal) continue;
        hadSurface = true;
        const corners = [vertex(drawn[i]), vertex(drawn[i+1]), vertex(drawn[i+2])];
        const [a, b, c] = corners.map(source => source.id);
        if (a === b || b === c || a === c || !faceNormal(positions, a*3, b*3, c*3)) continue;
        for (const source of corners) {
          if (!source.normal || !Math.hypot(...source.normal)) {
            sources[source.id].push({ ...source, normal });
          } else {
            const [x, y, z] = source.normal;
            const reversed = x*normal[0] + y*normal[1] + z*normal[2] < 0;
            const use = reversed ? 2 : 1;
            if (source.seen & use) continue;
            source.seen |= use;
            // One authored vertex can face both ways. Match each use by its
            // original winding, then write the same authored attributes.
            sources[source.id].push(reversed ? { ...source, reversed, vertex: source } : source);
          }
        }
        const key = faceKey(a, b, c);
        if (faces.has(key)) continue;
        if (doubled && faces.has(faceKey(a, c, b))) { removedOpposite = true; continue; }
        faces.add(key);
        indices.push(a, b, c);
      }
      await yieldWork();
    }
  }
  // A part smaller than the model's weld grid still needs its own surface.
  if (!indices.length && hadSurface && tolerance) return weldPart(chunks, 0, doubled, yieldWork);
  return { positions: Float32Array.from(positions), indices: Uint32Array.from(indices), sources, removedOpposite, weldError };
}

async function connectedPieces(part, yieldWork) {
  const { indices, positions } = part;
  const links = Uint32Array.from({ length: positions.length / 3 }, (_, i) => i);
  function find(i) {
    while (links[i] !== i) { links[i] = links[links[i]]; i = links[i]; }
    return i;
  }
  for (let i = 0; i < indices.length; i += 3) {
    const a = find(indices[i]);
    links[find(indices[i+1])] = a;
    links[find(indices[i+2])] = a;
    if ((i + 3) % CHUNK === 0) await yieldWork();
  }
  const pieces = new Map();
  for (let i = 0; i < indices.length; i += 3) {
    const id = find(indices[i]);
    if (!pieces.has(id)) pieces.set(id, { indices: [], box: bounds() });
    const piece = pieces.get(id);
    for (let j = i; j < i + 3; ++j) {
      piece.indices.push(indices[j]);
      includePoint(piece.box, positions, indices[j]*3);
    }
    if ((i + 3) % CHUNK === 0) await yieldWork();
  }
  return Array.from(pieces.values(), piece => ({ indices: Uint32Array.from(piece.indices), span: span(piece.box) }));
}

async function reducePart(part, method, error, simplifier, yieldWork) {
  let limit = error;
  for (let attempt = 0; attempt <= 8; ++attempt, limit /= 2) {
    const exact = [], changing = [];
    let count = 0;
    for (const piece of part.pieces) {
      if (piece.indices.length <= 64 * 3 && piece.span > 4 * limit) exact.push(piece.indices);
      else { changing.push(piece.indices); count += piece.indices.length; }
    }
    if (!count) return { lists: exact, error: part.weldError };
    const input = new Uint32Array(count);
    let offset = 0;
    for (const list of changing) { input.set(list, offset); offset += list.length; }
    // Meshopt's error is relative to this part. Reserve the displacement
    // already spent merging near-coincident positions.
    const relative = Math.max(0, limit - part.weldError) / part.size;
    await yieldWork();
    const [output, measured] = method === 'merge'
      ? simplifier.simplify(input, part.positions, 3, 3, relative, ['Prune'])
      : simplifier.simplifySloppy(input, part.positions, 3, null, 3, relative);
    if (output.length && Number.isFinite(measured) && measured <= relative) {
      return { lists: [...exact, output], error: part.weldError + measured * part.size };
    }
    if (!output.length && exact.length && Number.isFinite(measured) && measured <= relative) {
      return { lists: exact, error: part.weldError + measured * part.size };
    }
  }
  return { lists: [part.indices], error: part.weldError };
}

async function restoreAttributes(part, lists, yieldWork) {
  const { positions, sources, sizes } = part, indices = [], attributes = {};
  const values = Object.fromEntries(Object.keys(sizes).map(name => [name, []]));
  const vertices = new Map();
  for (const list of lists) for (let start = 0; start < list.length; start += CHUNK) {
    for (let i = start; i < Math.min(start + CHUNK, list.length); i += 3) {
      const normal = faceNormal(positions, list[i]*3, list[i+1]*3, list[i+2]*3);
      if (!normal) continue;
      const corners = [];
      for (let corner = i; corner < i + 3; ++corner) {
        const id = list[corner], candidates = sources[id];
        let fallback = candidates[0], ordinary, reversed;
        let dot = -Infinity, ordinaryDot = -Infinity, reversedDot = -Infinity;
        for (const source of candidates) {
          const [x, y, z] = source.normal;
          const similarity = x*normal[0] + y*normal[1] + z*normal[2];
          if (similarity > dot) { dot = similarity; fallback = source; }
          if (source.reversed) {
            if (-similarity > reversedDot) { reversedDot = -similarity; reversed = source; }
          } else if (similarity > ordinaryDot) {
            ordinaryDot = similarity; ordinary = source;
          }
        }
        corners.push({ id, fallback, dot, ordinary, ordinaryDot, reversed, reversedDot });
      }
      // A shared vertex can belong to either patch. Choose from the evidence
      // for the whole face, and keep the original fallback for mixed faces.
      const useOrdinary = corners.every(corner => corner.ordinaryDot >= .5);
      const useReversed = !useOrdinary && corners.every(corner => corner.reversedDot >= .5);
      const onlyReversed = !useOrdinary && !useReversed &&
        corners.every(({ id }) => sources[id].every(source => source.reversed));
      const fallbackNormal = onlyReversed ? normal.map(value => -value) : normal;
      for (const { id, fallback, dot, ordinary, reversed, reversedDot } of corners) {
        const matchesReversed = useReversed || (onlyReversed && reversedDot >= .5);
        let best = useOrdinary ? ordinary : matchesReversed ? reversed : fallback;
        const matched = useOrdinary || matchesReversed || (!onlyReversed && dot >= .5);
        const chosenNormal = matched ? best.normal : fallbackNormal;
        best = best.vertex || best;
        if (!vertices.has(best)) vertices.set(best, new Map());
        const variants = vertices.get(best), key = matched ? '' : chosenNormal.join(',');
        if (!variants.has(key)) {
          variants.set(key, values.position.length / 3);
          values.position.push(positions[id*3], positions[id*3+1], positions[id*3+2]);
          values.normal.push(...chosenNormal);
          for (const name of Object.keys(sizes)) {
            if (name === 'position' || name === 'normal') continue;
            const attr = best.attributes[name];
            for (let k = 0; k < sizes[name]; ++k) {
              values[name].push(k < (attr?.itemSize ?? 0) ? attr.array[best.index*attr.itemSize+k] : name === 'color' ? 1 : 0);
            }
          }
        }
        indices.push(variants.get(key));
      }
    }
    await yieldWork();
  }
  for (const [name, itemSize] of Object.entries(sizes)) attributes[name] = { itemSize, array: Float32Array.from(values[name]) };
  return { attributes, indices: Uint32Array.from(indices), doubled: part.removedOpposite, slot: part.slot };
}

export async function simplifyModel(model, simplifier, yieldWork = async () => {}) {
  const { parts, ratio, reduce } = model, modelBounds = bounds();
  let original = 0;
  for (const { chunks } of parts) for (const { indices, attributes } of chunks) {
    original += indices.length / 3;
    for (let start = 0; start < indices.length; start += CHUNK) {
      for (let i = start; i < Math.min(start + CHUNK, indices.length); ++i) includePoint(modelBounds, attributes.position.array, indices[i]*3);
      await yieldWork();
    }
  }
  const size = span(modelBounds), goal = Math.floor(original * ratio);
  const prepared = [];
  await simplifier.ready;
  for (const { chunks, slot } of parts) {
    const part = await weldPart(chunks, size / 10000, reduce.doubled, yieldWork);
    if (!part.indices.length) continue;
    part.size = simplifier.getScale(part.positions, 3);
    part.pieces = await connectedPieces(part, yieldWork);
    part.sizes = { position: 3, normal: 3 };
    for (const { attributes } of chunks) for (const name of [...UVS, 'color']) {
      if (attributes[name]) part.sizes[name] = Math.max(part.sizes[name] || 0, attributes[name].itemSize);
    }
    part.slot = slot;
    prepared.push(part);
  }
  function tally(results) {
    return results.reduce((sum, result) => sum + result.lists.reduce((n, list) => n + list.length / 3, 0), 0);
  }
  async function atError(error) {
    const results = [];
    for (const part of prepared) results.push(await reducePart(part, reduce.method, error, simplifier, yieldWork));
    return results;
  }
  let best = prepared.map(part => ({ lists: [part.indices], error: part.weldError }));
  if (tally(best) > goal) {
    // Share the error budget across parts. A fixed per-part share of the
    // triangle goal would make small exact pieces crowd out bigger reductions.
    let low = 0, high = size * reduce.drift / 100;
    best = await atError(high);
    if (tally(best) <= goal) for (let step = 0; step < 7; ++step) {
      const mid = (low + high) / 2, result = await atError(mid);
      if (tally(result) <= goal) { best = result; high = mid; }
      else low = mid;
    }
  }
  const meshes = [];
  let maxError = 0;
  for (const [i, part] of prepared.entries()) {
    const result = best[i];
    const mesh = await restoreAttributes(part, result.lists, yieldWork);
    // An index collapse can leave collinear faces that have no usable normal.
    if (!mesh.indices.length) {
      meshes.push(await restoreAttributes(part, [part.indices], yieldWork));
      maxError = Math.max(maxError, part.weldError);
    } else {
      meshes.push(mesh);
      maxError = Math.max(maxError, result.error);
    }
  }
  const triangles = meshes.reduce((sum, mesh) => sum + mesh.indices.length / 3, 0);
  const error = size ? 100 * maxError / size : 0;
  return { meshes, stats: { triangles, goal, error, reached: triangles <= goal } };
}

// Kept separate so Node can exercise the real message protocol without a browser.
export async function handleLodMessage({ id, simplifierUrl, mesh, model }, send) {
  try {
    const { MeshoptSimplifier } = await import(simplifierUrl);
    if (model) {
      const result = await simplifyModel(model, MeshoptSimplifier);
      const transfers = result.meshes.flatMap(m => [m.indices.buffer, ...Object.values(m.attributes).map(a => a.array.buffer)]);
      send({ id, ...result }, transfers);
      return;
    }
    const result = await simplifyMesh(mesh, MeshoptSimplifier);
    send({ id, ...result }, [result.indices.buffer, result.vertices.buffer, ...(result.normal ? [result.normal.buffer] : [])]);
  } catch (error) { send({ id, error: error.message || String(error) }); }
}
if (typeof WorkerGlobalScope !== 'undefined' && globalThis instanceof WorkerGlobalScope) {
  globalThis.onmessage = event => handleLodMessage(event.data, (message, transfers) => globalThis.postMessage(message, transfers));
}
