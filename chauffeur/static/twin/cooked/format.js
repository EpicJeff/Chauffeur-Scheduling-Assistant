// A cooked house: what Baked draws, saved finished, so a screen can show it
// without the house generator. No three.js in here: the PC writes with it, the
// screen reads with it, and the tests run it in plain Node.
//
// cook.json  {version, key, baked, round, scene, files: [{id, bytes, gzip, unpacked}]}
//   gzip     Gzip is inside the file, never HTTP Content-Encoding. Offsets use unpacked bytes.
//   id       SHA-256 of the stored file. scene is the id of the file holding the scene as JSON.
//   key      see cookKey(). Two cooks with the same contents have the same key.
//   baked    key of the finished light (lamp layers) this cook was made from; those stay in its store.
// scene      see validateScene().
import {BODY_UNIFORMS, STAR_UNIFORMS} from './sky_fields.js';

export const COOK_VERSION = 2;
export const MAX_FILE_BYTES = 64 * 1024 ** 2; // The upload limit of one file, as for baked light.
export const MAX_TOTAL_BYTES = 1024 * 1024 ** 2;
export const MAX_FILES = 4096;
export const CHUNK_BYTES = 32 * 1024 ** 2;    // Small arrays share files of about this size.
export const PASSES = ['depth', 'color', 'plant', 'low'];
export const MATERIAL_TYPES = ['depth', 'baked', 'plant', 'low'];

const ARRAYS = {Float32Array, Uint32Array, Int32Array, Uint16Array, Int16Array, Uint8Array, Int8Array};
const COOK_FIELDS = ['version', 'key', 'baked', 'round', 'scene', 'files'];
const SCENE_FIELDS = ['version', 'views', 'geometries', 'textures', 'materials', 'draws', 'bindings', 'light', 'report'];
const ACCESSOR_FIELDS = ['file', 'type', 'offset', 'length', 'itemSize', 'normalized'];

const fail = message => { throw new Error(message); };
const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const whole = (value, low = 0) => Number.isSafeInteger(value) && value >= low;
const hex = (value, length) => typeof value === 'string' && value.length === length && !/[^0-9a-f]/.test(value);
const fields = (value, names) => plain(value) && Object.keys(value).length === names.length
    && names.every(name => Object.hasOwn(value, name));
const numbers = (value, length) => Array.isArray(value) && value.length === length && value.every(Number.isFinite);

// ---- SHA-256 ----------------------------------------------------------------
// crypto.subtle is missing on plain http, which is how the app is opened at home.
const K = new Uint32Array(64), START = new Uint32Array(8);
{
    let found = 0;
    for (let n = 2; found < 64; n++) {
        let prime = true;
        for (let d = 2; d * d <= n; d++) if (n % d === 0) { prime = false; break; }
        if (!prime) continue;
        const part = x => Math.floor((x - Math.floor(x)) * 2 ** 32);
        if (found < 8) START[found] = part(Math.sqrt(n));
        K[found++] = part(Math.cbrt(n));
    }
}
export function sha256(bytes) {
    const h = START.slice(), w = new Uint32Array(64);
    const tail = new Uint8Array(((bytes.length % 64) + 9 > 64 ? 128 : 64));
    const full = bytes.length - bytes.length % 64;
    tail.set(bytes.subarray(full)); tail[bytes.length - full] = 0x80;
    const size = new DataView(tail.buffer);
    size.setUint32(tail.length - 8, Math.floor(bytes.length / 2 ** 29)); size.setUint32(tail.length - 4, bytes.length * 8 >>> 0);
    const run = (data, end) => {
        for (let at = 0; at < end; at += 64) {
            for (let i = 0, p = at; i < 16; i++, p += 4) w[i] = data[p] << 24 | data[p + 1] << 16 | data[p + 2] << 8 | data[p + 3];
            for (let i = 16; i < 64; i++) {
                const x = w[i - 15], y = w[i - 2];
                w[i] = w[i - 16] + ((x >>> 7 | x << 25) ^ (x >>> 18 | x << 14) ^ x >>> 3) + w[i - 7]
                    + ((y >>> 17 | y << 15) ^ (y >>> 19 | y << 13) ^ y >>> 10);
            }
            let [a, b, c, d, e, f, g, k] = h;
            for (let i = 0; i < 64; i++) {
                const t = k + ((e >>> 6 | e << 26) ^ (e >>> 11 | e << 21) ^ (e >>> 25 | e << 7)) + (e & f ^ ~e & g) + K[i] + w[i] | 0;
                const u = ((a >>> 2 | a << 30) ^ (a >>> 13 | a << 19) ^ (a >>> 22 | a << 10)) + (a & b ^ a & c ^ b & c) | 0;
                k = g; g = f; f = e; e = d + t | 0; d = c; c = b; b = a; a = t + u | 0;
            }
            h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += k;
        }
    };
    run(bytes, full); run(tail, tail.length);
    return [...h].map(value => value.toString(16).padStart(8, '0')).join('');
}

// ---- cook.json --------------------------------------------------------------
export function cookKey({baked, round, scene, files}) {
    const rows = files.map(({id, bytes, gzip, unpacked}) => `${id}:${bytes}:${gzip ? 1 : 0}:${unpacked}`).sort();
    return sha256(new TextEncoder().encode(['cook2', baked, round, scene, ...rows].join('\n'))).slice(0, 32);
}

export function validateCook(cook) {
    if (!fields(cook, COOK_FIELDS) || cook.version !== COOK_VERSION) fail('Not a version 2 cooked house.');
    if (!hex(cook.key, 32) || !hex(cook.baked, 32) || !hex(cook.scene, 64) || !whole(cook.round)) fail('The cooked house has an invalid key.');
    if (!Array.isArray(cook.files) || !cook.files.length || cook.files.length > MAX_FILES) fail('The cooked house lists no files.');
    const ids = new Set();
    let storedTotal = 0, unpackedTotal = 0;
    for (const file of cook.files) {
        if (!fields(file, ['id', 'bytes', 'gzip', 'unpacked']) || !hex(file.id, 64) || ids.has(file.id) || !whole(file.bytes, 1) || file.bytes > MAX_FILE_BYTES
            || typeof file.gzip !== 'boolean' || !whole(file.unpacked, 1) || file.unpacked > MAX_FILE_BYTES
            || (file.gzip ? file.bytes >= file.unpacked : file.bytes !== file.unpacked)) {
            fail('The cooked house lists an invalid file.');
        }
        ids.add(file.id);
        storedTotal += file.bytes; unpackedTotal += file.unpacked;
        if (storedTotal > MAX_TOTAL_BYTES || unpackedTotal > MAX_TOTAL_BYTES) fail('The cooked house is too large.');
    }
    if (!ids.has(cook.scene)) fail('The cooked house does not list its scene.');
    if (cookKey(cook) !== cook.key) fail('The cooked house does not match its key.');
    return cook;
}

// ---- Arrays in files --------------------------------------------------------
// Collects typed arrays and whole files. Equal contents are stored once. Contents
// decide, not the object: Baked rewrites one index buffer for each view.
export function createPacker({chunkBytes = CHUNK_BYTES, maxBytes = MAX_FILE_BYTES} = {}) {
    const files = new Map(), known = new Map();
    let open = [], openBytes = 0;
    const seal = bytes => {
        if (!bytes.length) fail('A cooked file cannot be empty.');
        if (bytes.length > maxBytes) fail('A cooked file is larger than one upload may be.');
        const id = sha256(bytes);
        if (!files.has(id)) files.set(id, bytes);
        return id;
    };
    const flush = () => {
        if (!open.length) return;
        const bytes = new Uint8Array(openBytes);
        for (const {source, accessor} of open) bytes.set(source, accessor.offset);
        const id = seal(bytes);
        for (const {accessor} of open) accessor.file = id;
        open = []; openBytes = 0;
    };
    return {
        // The accessor's file is filled in by finish().
        array(values, {itemSize = 1, normalized = false} = {}) {
            const type = values?.constructor?.name;
            if (!Object.hasOwn(ARRAYS, type)) fail(`A cooked house cannot store ${type}.`);
            if (!whole(itemSize, 1) || !values.length || values.length % itemSize) fail('A cooked array needs whole items.');
            const size = values.byteLength + (4 - values.byteLength % 4) % 4;
            if (size > maxBytes) fail('A cooked array is larger than one upload may be.');
            // Copied now: the live scene may rewrite its buffers before finish().
            const source = new Uint8Array(values.buffer, values.byteOffset, values.byteLength).slice();
            const key = `${type}:${itemSize}:${normalized}:${sha256(source)}`;
            if (known.has(key)) return known.get(key);
            if (openBytes && openBytes + size > chunkBytes) flush();
            const accessor = {file: null, type, offset: openBytes, length: values.length, itemSize, normalized};
            open.push({source, accessor});
            openBytes += size;
            known.set(key, accessor);
            return accessor;
        },
        file: seal,
        async finish(scene, {baked, round}) {
            if (typeof CompressionStream !== 'function') fail('This browser cannot gzip a cooked house.');
            flush();
            const stored = new Map(), rows = [], remap = new Map();
            const pictures = new Set(scene.textures.filter(t => t.source.mime).map(t => t.source.file));
            async function save(data, compress) {
                let bytes = data, gzip = false;
                if (compress) {
                    const zipped = new Uint8Array(await new Response(new Blob([data]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer());
                    if (zipped.length < data.length) {bytes = zipped; gzip = true;}
                }
                const id = sha256(bytes);
                if (!stored.has(id)) {stored.set(id, bytes); rows.push({id, bytes:bytes.length, gzip, unpacked:data.length});}
                return id;
            }
            for (const [id, data] of files) remap.set(id, await save(data, !pictures.has(id)));
            function rewrite(value) {
                if (!value || typeof value !== 'object') return;
                if (value.file) value.file = remap.get(value.file) ?? value.file;
                Object.values(value).forEach(rewrite);
            }
            for (const accessor of known.values()) rewrite(accessor);
            rewrite(scene);
            const bytes = new TextEncoder().encode(JSON.stringify(scene));
            const id = await save(bytes, true);
            const cook = {version: COOK_VERSION, key: '', baked, round, scene: id, files: rows};
            cook.key = cookKey(cook);
            validateCook(cook);
            validateScene(JSON.parse(new TextDecoder().decode(bytes)), cook);
            return {cook, files:stored};
        },
    };
}

// A view into the file, never a copy: the bytes go straight to the graphics chip.
export function readArray(accessor, files) {
    const bytes = files.get(accessor.file);
    if (!bytes) fail('A cooked file has not been loaded.');
    const Type = ARRAYS[accessor.type], start = bytes.byteOffset + accessor.offset;
    if (accessor.offset + accessor.length * Type.BYTES_PER_ELEMENT > bytes.byteLength) fail('A cooked array runs past its file.');
    if (start % Type.BYTES_PER_ELEMENT) fail('A cooked file must be loaded into its own buffer.');
    return new Type(bytes.buffer, start, accessor.length);
}

// ---- The scene --------------------------------------------------------------
// views       [{name, camera: {position, target, up, fov, near, far}, limits}] The first is the default.
// geometries  [{attributes: {name: accessor}, gpuTypes?: {name: three GPU type}}]
//             gpuTypes preserves integer shader inputs (notably bakedPoint).
// textures    [{source: accessor, or {file, mime}, width, height, depth, params}]
// materials   [{type, params, maps: {slot: texture index}, options, bindings: [names in scene.bindings]}]
//             The reader rebuilds the inputs of Baked's own material functions from these.
// draws       [{name, pass, geometry, matrix, renderOrder, layers, instances, show}]
//             Optional kinds: one per view, counts of model/plant/other triangles before instancing.
//             Optional instanceGpuTypes has the same meaning for named instances.
//             show has one entry for each view: null, or {index: accessor or null, material}.
//             Cut floors and hidden pieces are therefore already left out.
//             Optional bulb is a key in light.glow.bulbs: drawn only while that bulb is on.
// bindings    {name: {uniform: value}} Frozen season, weather and haze values.
// light       Finished daylight, reflections, glow, sky and lamps; written by light_writer.js.
// report      {draws, triangles, left: [{name, reason, triangles}]} for each view, in order.
export function validateScene(scene, cook) {
    if (!fields(scene, SCENE_FIELDS) || scene.version !== COOK_VERSION) fail('Not a version 2 cooked scene.');
    const sizes = new Map(cook.files.map(file => [file.id, file.unpacked]));
    const accessor = (value, what) => {
        if (!fields(value, ACCESSOR_FIELDS) || !Object.hasOwn(ARRAYS, value.type) || !whole(value.offset) || value.offset % 4
            || !whole(value.length, 1) || !whole(value.itemSize, 1) || value.length % value.itemSize || typeof value.normalized !== 'boolean') {
            fail(`${what} has an invalid array.`);
        }
        if (!sizes.has(value.file)) fail(`${what} uses a file the cook does not list.`);
        if (value.offset + value.length * ARRAYS[value.type].BYTES_PER_ELEMENT > sizes.get(value.file)) fail(`${what} runs past its file.`);
        return value.length / value.itemSize;
    };
    const at = (list, index, what) => whole(index) && index < list.length ? list[index] : fail(`${what} points to nothing.`);
    for (const name of ['views', 'geometries', 'textures', 'materials', 'draws', 'report']) {
        if (!Array.isArray(scene[name])) fail(`The cooked scene has no list of ${name}.`);
    }
    if (!plain(scene.bindings) || !plain(scene.light)) fail('The cooked scene has no light or bindings.');
    validateLight(scene.light, accessor);
    if (!scene.views.length || new Set(scene.views.map(view => view?.name)).size !== scene.views.length) fail('The cooked scene needs views with their own names.');
    for (const {name, camera} of scene.views) {
        if (typeof name !== 'string' || !name || !plain(camera) || !['position', 'target', 'up'].every(key => numbers(camera[key], 3))
            || ![camera.fov, camera.near, camera.far].every(value => Number.isFinite(value) && value > 0)) fail('A cooked view has no valid camera.');
    }
    const counts = scene.geometries.map(({attributes, gpuTypes}, i) => {
        if (!plain(attributes) || !attributes.position) fail(`Geometry ${i} has no positions.`);
        if (gpuTypes !== undefined && (!plain(gpuTypes) || Object.entries(gpuTypes).some(([name, type]) =>
            !Object.hasOwn(attributes, name) || ![1013, 1015].includes(type)))) fail(`Geometry ${i} has invalid GPU types.`);
        const items = Object.entries(attributes).map(([name, value]) => accessor(value, `Geometry ${i} ${name}`));
        if (new Set(items).size !== 1) fail(`Geometry ${i} has attributes of different lengths.`);
        return items[0];
    });
    scene.textures.forEach((texture, i) => {
        if (![texture.width, texture.height, texture.depth].every(value => whole(value, 1)) || !plain(texture.params)) fail(`Texture ${i} has no size.`);
        if (Object.hasOwn(texture.source ?? {}, 'mime')) {
            if (!fields(texture.source, ['file', 'mime']) || !sizes.has(texture.source.file)) fail(`Texture ${i} has no picture.`);
        } else accessor(texture.source, `Texture ${i}`);
    });
    scene.materials.forEach((material, i) => {
        if (!MATERIAL_TYPES.includes(material.type) || !plain(material.params) || !plain(material.maps) || !plain(material.options)
            || !Array.isArray(material.bindings)) fail(`Material ${i} is incomplete.`);
        for (const [slot, index] of Object.entries(material.maps)) at(scene.textures, index, `Material ${i} ${slot}`);
        for (const name of material.bindings) if (!Object.hasOwn(scene.bindings, name)) fail(`Material ${i} needs the missing values ${name}.`);
    });
    const totals = scene.views.map(() => ({draws: 0, triangles: 0}));
    scene.draws.forEach((draw, i) => {
        if (!PASSES.includes(draw.pass) || !numbers(draw.matrix, 16) || !Number.isFinite(draw.renderOrder) || !whole(draw.layers)
            || !Array.isArray(draw.show) || draw.show.length !== scene.views.length) fail(`Draw ${i} is incomplete.`);
        at(scene.geometries, draw.geometry, `Draw ${i}`);
        if (draw.kinds !== undefined && (!Array.isArray(draw.kinds) || draw.kinds.length !== scene.views.length)) fail(`Draw ${i} has invalid kinds.`);
        if (draw.bulb !== undefined && (typeof draw.bulb !== 'string' || !draw.bulb
            || scene.light.glow && !scene.light.glow.bulbs?.some(bulb => bulb.key === draw.bulb))) fail(`Draw ${i} has an unknown bulb.`);
        if (draw.diffusers !== undefined) {
            const color = scene.geometries[draw.geometry].attributes.color;
            if (!Array.isArray(draw.diffusers) || color?.type !== 'Float32Array' || color.itemSize !== 3
                || color.normalized || draw.instances !== null) fail(`Draw ${i} has invalid diffusers.`);
            const spans = [];
            for (const row of draw.diffusers) {
                if (!fields(row, ['lamps','start','count','base','gain']) || !Array.isArray(row.lamps) || !row.lamps.length
                    || new Set(row.lamps).size !== row.lamps.length || row.lamps.some(id => typeof id !== 'string' || !id
                        || scene.light.lamps && !scene.light.lamps.some(l => l.id === id))
                    || !whole(row.start) || !whole(row.count,1) || row.start + row.count > counts[draw.geometry]
                    || !Number.isFinite(row.gain) || row.gain < 0 || row.base?.type !== 'Float32Array'
                    || row.base.itemSize !== 3 || row.base.normalized || accessor(row.base, 'Diffuser base') !== row.count
                    || spans.some(([a,b]) => row.start < b && row.start + row.count > a)) fail(`Draw ${i} has invalid diffusers.`);
                spans.push([row.start,row.start+row.count]);
            }
        }
        let instances = 1;
        if (draw.instances !== null) {
            if (!plain(draw.instances) || draw.instances.matrix?.itemSize !== 16) fail(`Draw ${i} has invalid copies.`);
            instances = accessor(draw.instances.matrix, `Draw ${i} copies`);
            for (const [name, value] of Object.entries(draw.instances)) {
                if (accessor(value, `Draw ${i} ${name}`) !== instances) fail(`Draw ${i} has values for a different number of copies.`);
            }
        }
        if (draw.instanceGpuTypes !== undefined && (!plain(draw.instanceGpuTypes)
            || Object.entries(draw.instanceGpuTypes).some(([name, type]) => !Object.hasOwn(draw.instances ?? {}, name)
                || ![1013, 1015].includes(type)))) fail(`Draw ${i} has invalid instance GPU types.`);
        draw.show.forEach((shown, view) => {
            if (shown === null) {if (draw.kinds !== undefined && draw.kinds[view] !== null) fail(`Draw ${i} has kinds in a hidden view.`); return;}
            if (!fields(shown, ['index', 'material'])) fail(`Draw ${i} is incomplete.`);
            at(scene.materials, shown.material, `Draw ${i}`);
            let corners = counts[draw.geometry];
            if (shown.index !== null) {
                corners = accessor(shown.index, `Draw ${i} index`);
                if (!['Uint16Array', 'Uint32Array'].includes(shown.index.type) || shown.index.itemSize !== 1) fail(`Draw ${i} has an invalid index.`);
            }
            if (corners % 3) fail(`Draw ${i} has a broken triangle.`);
            if (draw.kinds !== undefined) {
                const kinds=draw.kinds[view];
                if (!plain(kinds) || Object.keys(kinds).some(k => !['model','plant','other'].includes(k))
                    || Object.values(kinds).some(v => !whole(v)) || Object.values(kinds).reduce((a,b)=>a+b,0) !== corners/3) fail(`Draw ${i} has invalid kinds.`);
            }
            totals[view].draws++; totals[view].triangles += corners / 3 * instances;
        });
    });
    if (scene.report.length !== scene.views.length || scene.report.some((row, i) => row?.draws !== totals[i].draws
        || row.triangles !== totals[i].triangles || !Array.isArray(row.left) || row.left.some(left => typeof left?.name !== 'string'
        || typeof left.reason !== 'string' || !left.reason || !whole(left.triangles)))) fail('The cook report does not match its scene.');
    return scene;
}

// Geometry-only intermediate scenes have no light yet.
function validateLight(light, accessor) {
    if (!Object.keys(light).length) return;
    const bad = () => fail('The cooked light is invalid.');
    const vec = v => numbers(v, 3);
    const palette = p => fields(p, ['up','side','down']) && Object.values(p).every(vec);
    if (!fields(light, ['sum','sun','reflections','lamps','renderer','time','sky','background','glow'])) bad();
    const sum = light.sum;
    if (!fields(sum, ['baked','sky','fill','sun']) || !hex(sum.baked, 32) || !vec(sum.sky)
        || !fields(sum.sun, ['direction','rgb']) || !(sum.sun.direction === null || vec(sum.sun.direction)) || !vec(sum.sun.rgb)
        || !fields(sum.fill, ['hemi','env']) || !Object.values(sum.fill).every(palette)) bad();
    const data = (list, type, length) => {
        if (!Array.isArray(list) || !list.length) bad();
        let total = 0;
        for (const a of list) { accessor(a, 'Light'); if (a.type !== type || a.itemSize !== 1 || a.normalized) bad(); total += a.length; }
        if (total !== length) bad();
    };
    const direct = light.sun;
    if (direct !== null) {
        if (!fields(direct, ['direction','rgb','page','layers','format','data']) || !vec(direct.direction) || !vec(direct.rgb)
            || !whole(direct.page, 1) || !whole(direct.layers, 1) || direct.format !== 'R8') bad();
        data(direct.data, 'Uint8Array', direct.page ** 2 * direct.layers);
    }
    const r = light.reflections;
    if (r !== null) {
        if (!fields(r, ['size','maxLod','layers','format','levels','tableCapacity','placeCount','centre','min','max','avg','sunDir','sunRgb','skyFillLum'])
            || !whole(r.size, 1) || (r.size & (r.size - 1)) || !whole(r.maxLod) || r.maxLod > Math.log2(r.size)
            || !whole(r.layers, 1) || !['R11F_G11F_B10F','RGBA16F'].includes(r.format)
            || !whole(r.tableCapacity, 1) || !whole(r.placeCount) || r.placeCount > r.tableCapacity
            || ![r.sunDir,r.sunRgb,r.skyFillLum].every(vec)
            || !Array.isArray(r.levels) || r.levels.length !== r.maxLod + 1) bad();
        for (const name of ['centre','min','max','avg']) {
            accessor(r[name], 'Reflection places');
            if (r[name].type !== 'Float32Array' || r[name].itemSize !== 4 || r[name].normalized || r[name].length !== r.tableCapacity * 4) bad();
        }
        r.levels.forEach((level, i) => {
            if (!fields(level, ['size','data']) || level.size !== r.size >> i) bad();
            data(level.data, r.format === 'RGBA16F' ? 'Uint16Array' : 'Uint32Array', level.size ** 2 * r.layers * (r.format === 'RGBA16F' ? 4 : 1));
        });
    }
    if (!Array.isArray(light.lamps)) bad();
    const ids = new Set();
    for (const lamp of light.lamps) {
        if (!fields(lamp, ['id','members','name','on','rgb','onRgb','glow']) || typeof lamp.id !== 'string' || !lamp.id || ids.has(lamp.id)
            || !Array.isArray(lamp.members) || !lamp.members.length || !lamp.members.every(m => typeof m === 'string' && m)
            || typeof lamp.name !== 'string' || typeof lamp.on !== 'boolean' || !vec(lamp.rgb) || !vec(lamp.onRgb)
            || !fields(lamp.glow, ['rgb','level']) || !vec(lamp.glow.rgb) || !Number.isFinite(lamp.glow.level) || lamp.glow.level < 0) bad();
        ids.add(lamp.id);
    }
    if (light.background !== null && (!fields(light.background, ['color']) || !vec(light.background.color))) bad();
    if (light.sky !== null) {
        const sky = light.sky;
        if (light.background !== null || !fields(sky, ['cube','bodies','stars'])
            || !fields(sky.cube, ['size','format','faces']) || !whole(sky.cube.size, 1)
            || sky.cube.format !== 'RGBA16F' || !Array.isArray(sky.cube.faces) || sky.cube.faces.length !== 6
            || !fields(sky.bodies, ['sun','moon','moonLoaded']) || typeof sky.bodies.moonLoaded !== 'boolean') bad();
        for (const face of sky.cube.faces) data([face], 'Uint16Array', sky.cube.size ** 2 * 4);
        const mesh = (row, spec, star = false) => {
            if (row === null) return;
            if (!fields(row, star ? ['uniforms','visible','renderOrder','loaded'] : ['uniforms','visible','renderOrder'])
                || typeof row.visible !== 'boolean' || !Number.isFinite(row.renderOrder)
                || star && typeof row.loaded !== 'boolean' || !fields(row.uniforms, Object.keys(spec))) bad();
            for (const [key, lanes] of Object.entries(spec)) {
                const value = row.uniforms[key];
                if (lanes ? !fields(value, ['type','value']) || value.type !== 'Vector' + lanes || !numbers(value.value, lanes)
                    : !Number.isFinite(value)) bad();
            }
        };
        mesh(sky.bodies.sun, BODY_UNIFORMS); mesh(sky.bodies.moon, BODY_UNIFORMS); mesh(sky.stars, STAR_UNIFORMS, true);
    }
    const glow = light.glow;
    if (!fields(glow, ['items','bulbs']) || !Array.isArray(glow.items) || !Array.isArray(glow.bulbs)) bad();
    const keys = new Set(), itemIds = new Set();
    for (const bulb of glow.bulbs) {
        if (!fields(bulb, ['key','layer','on','rgb','level','onRgb','onLevel']) || typeof bulb.key !== 'string' || !bulb.key
            || keys.has(bulb.key) || bulb.layer !== null && !ids.has(bulb.layer) || typeof bulb.on !== 'boolean'
            || !vec(bulb.rgb) || !vec(bulb.onRgb) || ![bulb.level,bulb.onLevel].every(v => Number.isFinite(v) && v >= 0)) bad();
        keys.add(bulb.key);
    }
    const allowed = ['id','lamp','kind','position','normal','radius','axis','u','v','walls','h','e','bg'];
    for (const item of glow.items) {
        if (!plain(item) || Object.keys(item).some(key => !allowed.includes(key))
            || typeof item.id !== 'string' || !item.id || itemIds.has(item.id)
            || !['point','line','area','screen','patch'].includes(item.kind) || !vec(item.position)
            || Object.hasOwn(item, 'lamp') && (typeof item.lamp !== 'string' || !item.lamp)) bad();
        for (const key of ['normal','axis','u','v','e']) if (Object.hasOwn(item, key) && !vec(item[key])) bad();
        for (const key of ['radius','h']) if (Object.hasOwn(item, key) && (!Number.isFinite(item[key]) || item[key] < 0)) bad();
        if (Object.hasOwn(item, 'walls') && (!Array.isArray(item.walls) || !item.walls.every(vec))) bad();
        if (Object.hasOwn(item, 'bg') && !(Number.isFinite(item.bg) && item.bg >= 0 || vec(item.bg))) bad();
        itemIds.add(item.id);
    }
    const renderer = light.renderer;
    if (!fields(renderer, ['toneMapping','exposure','outputColorSpace','backgroundIntensity','environmentIntensity'])
        || !whole(renderer.toneMapping) || typeof renderer.outputColorSpace !== 'string'
        || !['exposure','backgroundIntensity','environmentIntensity'].every(k => Number.isFinite(renderer[k]) && renderer[k] >= 0)) bad();
    if (light.time !== null && (typeof light.time !== 'string' || !/^\d{4}-\d\d-\d\dT/.test(light.time) || !Number.isFinite(Date.parse(light.time)))) bad();
}
