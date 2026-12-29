import {HEADER as POINT_HEADER, MAX_RAW_BYTES} from './point_reader.js';
export const BAKED_VERSION = 1;
export const TILE = 64;
const MAX_COLUMNS = 32;
const TILE_BYTES = TILE * TILE * 3;

function checkDimensions(width, height) {
    if (![width, height].every(size => Number.isSafeInteger(size) && size > 0 && size % TILE === 0)) {
        throw new Error('Page dimensions must be positive multiples of 64.');
    }
}

export function tilePlace(tile, {width, height}) {
    checkDimensions(width, height);
    const across = width / TILE;
    const perPage = across * (height / TILE);
    const withinPage = tile % perPage;
    return {
        page: Math.floor(tile / perPage),
        x: (withinPage % across) * TILE,
        y: Math.floor(withinPage / across) * TILE,
    };
}

export function tileSource(index, columns) {
    return {x: (index % columns) * TILE, y: Math.floor(index / columns) * TILE};
}

export function packLayer({width, height, pages, rgb}) {
    checkDimensions(width, height);
    if (!Number.isSafeInteger(pages) || pages < 0 || rgb.length !== width * height * pages * 3) {
        throw new Error('The light values must match the page dimensions and count.');
    }
    let scale = 0;
    for (const value of rgb) {
        if (Number.isFinite(value) && value > scale) scale = value;
    }
    const tiles = [];
    if (scale === 0) return {scale, tiles, columns: 0, rows: 0, pixels: new Uint8Array(0)};

    const kept = [];
    const scratch = new Uint8Array(TILE_BYTES);
    const count = rgb.length / TILE_BYTES;
    for (let tile = 0; tile < count; tile++) {
        const {page, x, y} = tilePlace(tile, {width, height});
        let lit = false;
        let destination = 0;
        for (let row = 0; row < TILE; row++) {
            const start = ((page * height + y + row) * width + x) * 3;
            for (let offset = start; offset < start + TILE * 3; offset++) {
                const value = rgb[offset];
                const byte = value > 0 && Number.isFinite(value) ? Math.round(255 * Math.sqrt(value / scale)) : 0;
                scratch[destination++] = byte;
                lit ||= byte > 0;
            }
        }
        if (lit) {
            tiles.push(tile);
            kept.push(scratch.slice());
        }
    }

    const columns = Math.min(tiles.length, MAX_COLUMNS);
    const rows = Math.ceil(tiles.length / columns);
    const stride = columns * TILE * 3;
    const pixels = new Uint8Array(stride * rows * TILE);
    kept.forEach((bytes, index) => {
        const {x, y} = tileSource(index, columns);
        for (let row = 0; row < TILE; row++) {
            const start = row * TILE * 3;
            pixels.set(bytes.subarray(start, start + TILE * 3), (y + row) * stride + x * 3);
        }
    });
    return {scale, tiles, columns, rows, pixels};
}

export function unpackLayer({width, height, pages, scale, tiles, columns, pixels, power = 2}) {
    checkDimensions(width, height);
    const rgb = new Float32Array(width * height * pages * 3);
    const stride = columns * TILE * 3;
    tiles.forEach((tile, index) => {
        const place = tilePlace(tile, {width, height});
        const source = tileSource(index, columns);
        for (let row = 0; row < TILE; row++) {
            const from = (source.y + row) * stride + source.x * 3;
            const to = ((place.page * height + place.y + row) * width + place.x) * 3;
            for (let offset = 0; offset < TILE * 3; offset++) {
                const value = pixels[from + offset] / 255;
                rgb[to + offset] = value ** power * scale;
            }
        }
    });
    return rgb;
}

const MANIFEST_FIELDS = ['version', 'key', 'inputs', 'layout', 'page', 'pages', 'vertexPages', 'models', 'points', 'layers'];
const MODEL_FIELDS = ['id', 'first', 'count'];
const LAYER_FIELDS = ['id', 'kind', 'scale', 'tiles', 'columns', 'bytes'];
const KINDS = ['lamp', 'sky', 'fill', 'fill-env', 'sun', 'detail'];
export const isFillKind = kind => kind === 'fill' || kind === 'fill-env';
const whole = (value, minimum = 0) => Number.isSafeInteger(value) && value >= minimum;
const hex = value => typeof value === 'string' && value.length === 32 && !/[^0-9a-f]/.test(value);

function hasFields(value, fields) {
    return value !== null && typeof value === 'object' && !Array.isArray(value)
        && Object.keys(value).length === fields.length
        && fields.every(field => Object.hasOwn(value, field));
}

const vector = value => Array.isArray(value) && value.length === 3
    && Array.from(value).every(Number.isFinite);
const position = value => vector(value) && Math.hypot(...value) <= 10000;

function validGlow(glow) {
    return hasFields(glow, ['patches', 'bulbs'])
        && Array.isArray(glow.patches) && glow.patches.length <= 32
        && Array.from(glow.patches).every(patch => hasFields(patch, ['position', 'normal', 'h', 'e'])
            && position(patch.position) && vector(patch.normal)
            && Math.hypot(...patch.normal) >= .999 && Math.hypot(...patch.normal) <= 1.001
            && Number.isFinite(patch.h) && patch.h > 0 && vector(patch.e) && patch.e.every(value => value >= 0))
        && Array.isArray(glow.bulbs) && glow.bulbs.length <= 64
        && Array.from(glow.bulbs).every(bulb => hasFields(bulb, ['position', 'walls'])
            && position(bulb.position) && Array.isArray(bulb.walls) && bulb.walls.length <= 2
            && Array.from(bulb.walls).every(wall => vector(wall) && Math.hypot(...wall) <= 1));
}

export function validateBaked(manifest) {
    const rules = ['pointRule', 'fillRule'].filter(name => Object.hasOwn(manifest ?? {}, name));
    if (!hasFields(manifest, [...MANIFEST_FIELDS, ...rules]) || rules.some(name => manifest[name] !== 1) ||
        manifest.version !== BAKED_VERSION) {
        throw new Error('Upload a version 1 baked light manifest with the required fields.');
    }
    const {key, inputs, layout, page, pages, vertexPages, models, layers} = manifest;
    if (!hex(key)) {
        throw new Error('A baked light key must contain 32 lowercase hexadecimal characters.');
    }
    if (!hex(inputs)) throw new Error('Baked light inputs must contain 32 lowercase hexadecimal characters.');
    if (typeof layout !== 'string' || !layout.length || [...layout].length > 200) {
        throw new Error('The baked light layout must contain 1 to 200 characters.');
    }
    checkDimensions(page, page);
    if (!whole(pages, 1) || !whole(vertexPages) || !Array.isArray(layers)) {
        throw new Error('The manifest must list its page counts and layers.');
    }
    if (!Array.isArray(models)) throw new Error('The manifest must list its placed models.');
    const {points} = manifest;
    if (!models.length && points !== null) {
        throw new Error('Baked model points require at least one model.');
    }
    if (models.length && (!hasFields(points, ['bytes', 'raw']) || !whole(points.bytes, 1) || points.bytes > 64 * 1024 ** 2
            || !whole(points.raw, POINT_HEADER) || points.raw > MAX_RAW_BYTES)) {
        throw new Error('Baked model points must list valid compressed and unpacked file sizes.');
    }
    const modelIds = new Set();
    const capacity = BigInt(vertexPages) * BigInt(page) ** 2n;
    let end = 0n;
    for (const model of models) {
        if (!hasFields(model, MODEL_FIELDS) || typeof model.id !== 'string' || !model.id.length
            || modelIds.has(model.id) || !whole(model.first) || !whole(model.count, 1)) {
            throw new Error('Each baked model needs a unique identifier and a nonempty point range.');
        }
        const first = BigInt(model.first);
        if (first < end || first + BigInt(model.count) > capacity || first + BigInt(model.count) > 2n ** 31n) {
            throw new Error('Model point ranges must ascend without overlap and fit the vertex pages.');
        }
        end = first + BigInt(model.count);
        modelIds.add(model.id);
    }

    const ids = new Set();
    const singletons = new Set();
    const across = BigInt(page / TILE);
    for (const layer of layers) {
        const kind = layer?.kind;
        const hasGlow = kind === 'lamp' && Object.hasOwn(layer, 'glow');
        const fields = kind === 'lamp' ? [...LAYER_FIELDS, 'lamp', ...(layer.power === 5 ? ['power'] : []),
            ...(hasGlow ? ['glow'] : [])]
            : kind === 'sun' ? [...LAYER_FIELDS, 'direction'] : LAYER_FIELDS;
        if (!KINDS.includes(kind) || !hasFields(layer, fields)) {
            throw new Error('Each baked light layer needs a valid kind and the required fields.');
        }
        const {id, lamp, direction, scale, tiles, columns, bytes} = layer;
        if (typeof id !== 'string' || id.length > 64 || !/^[a-z0-9]/.test(id) || /[^a-z0-9-]/.test(id) || ids.has(id)) {
            throw new Error('Each baked light layer needs a unique lowercase identifier.');
        }
        ids.add(id);
        if (kind === 'sky' || isFillKind(kind) || kind === 'detail') {
            if (singletons.has(kind)) throw new Error(`A bake can have only one ${kind} layer.`);
            singletons.add(kind);
        }
        if (isFillKind(kind) && id !== kind) throw new Error(`The ${kind} layer needs the identifier ${kind}.`);
        if (kind === 'lamp' && (typeof lamp !== 'string' || !lamp.length)) {
            throw new Error('A lamp layer needs a device identifier.');
        }
        if (hasGlow && !validGlow(layer.glow)) throw new Error('Invalid baked lamp glow.');
        if (kind === 'sun') {
            if (!Array.isArray(direction) || direction.length !== 3 || !direction.every(Number.isFinite)) {
                throw new Error('A sun layer needs a unit direction with three finite numbers.');
            }
            const length = Math.hypot(...direction);
            if (length < 0.999 || length > 1.001) {
                throw new Error('A sun layer needs a unit direction with three finite numbers.');
            }
        }
        if (!Number.isFinite(scale) || scale < 0 || !Array.isArray(tiles)
            || !whole(columns) || columns > MAX_COLUMNS || !whole(bytes)
            || (tiles.length ? scale === 0 || columns === 0 || bytes === 0 : bytes !== 0)) {
            throw new Error('The layer scale, tiles, columns and byte count must describe its packed picture.');
        }
        const tileCount = across * across * (kind === 'detail' ? 4n * BigInt(pages)
            : BigInt(pages) + BigInt(vertexPages));
        let previous = -1;
        for (const tile of tiles) {
            if (!whole(tile) || tile <= previous || BigInt(tile) >= tileCount) {
                throw new Error('Layer tiles must be in range and strictly ascending.');
            }
            previous = tile;
        }
    }
    return manifest;
}
