import {sampleRadiance, sampleSkyIrradiance} from './sky/atmosphere.js';
// 1 is High's own fill. Lower values blend in the baked sky.
export const DEFAULT_SHARE = 1;
export const SCALE_FACTORS = Object.freeze({
    sky: 1,
    sunDirect: 1 / Math.PI,
    sunBounce: 1,
    hemisphere: 1 / Math.PI,
    environment: 1,
});

const QUAD_NODES = [0.0694318442, 0.3300094782, 0.6699905218, 0.9305681558];
const QUAD_WEIGHTS = [0.1739274226, 0.3260725774, 0.3260725774, 0.1739274226];
const ZERO = [0,0,0];
export const clamp01 = v => Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0;
const srgbToLinear = c => {
    const v = clamp01(c);
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
};

export function unitVector(direction) {
    if (!direction) return null;
    const raw = Array.isArray(direction) || ArrayBuffer.isView(direction)
        ? direction : [direction.x, direction.y, direction.z];
    const len = Math.hypot(raw[0], raw[1], raw[2]);
    if (!Number.isFinite(len) || len <= 1e-8) return null;
    return [raw[0] / len, raw[1] / len, raw[2] / len];
}

export function finiteRgb(rgb, fallback = ZERO) {
    if (!rgb) return [...fallback];
    if (rgb.isColor) return [Math.max(0, rgb.r), Math.max(0, rgb.g), Math.max(0, rgb.b)];
    return [0, 1, 2].map(i => Number.isFinite(rgb[i]) ? Math.max(0, rgb[i]) : fallback[i]);
}

export function rgbZero(rgb) {
    return !rgb || (rgb[0] <= 0 && rgb[1] <= 0 && rgb[2] <= 0);
}

export function rgbChanged(a, b) {
    for (let i = 0; i < 3; i++) {
        const x = a?.[i] ?? 0, y = b?.[i] ?? 0;
        if (x !== y && (x === 0 || y === 0 || Math.abs(x - y) > Math.max(Math.abs(x), Math.abs(y)) * 0.005)) {
            return true;
        }
    }
    return false;
}

export function sunActiveFor(lookState) {
    return Boolean(lookState?.sun?.direction && lookState.sun.direction[1] > 0 && !rgbZero(lookState.sun.rgb));
}

// Cosine-weighted horizontal irradiance in the anti-sun hemisphere: avoids the
// narrow solar Mie forward-scatter spike so shaded vertical walls match High's PMREM.
function antiSunSideIrradiance(state) {
    const sun = state.sunDir || [0, 1, 0];
    const az = Math.atan2(sun[2], sun[0]) + Math.PI;
    const nx = Math.cos(az), nz = Math.sin(az);
    const side = [0, 0, 0];
    for (let ring = 0; ring < 4; ring++) {
        const c = QUAD_NODES[ring], s = Math.sqrt(1 - c * c), w = QUAD_WEIGHTS[ring] * 2 * c / 8;
        for (let a = 0; a < 8; a++) {
            const phi = a * Math.PI / 4;
            const d = [nx * c - nz * s * Math.cos(phi), s * Math.sin(phi), nz * c + nx * s * Math.cos(phi)];
            const rad = sampleRadiance(d, state);
            side[0] += rad[0] * w;
            side[1] += rad[1] * w;
            side[2] += rad[2] * w;
        }
    }
    return side;
}

export function daylightLook({
    look,
    sunDirection = null,
    cloudTransmittance,
    share = DEFAULT_SHARE,
    skyIrradiance = null,
    overcast = 0,
    fog = 0,
    moonDirection = null,
    moonFraction = 0,
} = {}) {
    const s = clamp01(share);
    const dir = unitVector(sunDirection);
    const hasLook = look && typeof look === 'object';
    const rawSun = hasLook
        ? (cloudTransmittance !== undefined && Number.isFinite(look.sunClear)
            ? look.sunClear * clamp01(cloudTransmittance)
            : Number.isFinite(look.sun)
                ? look.sun * (cloudTransmittance !== undefined && !Number.isFinite(look.sunClear) ? clamp01(cloudTransmittance) : 1)
                : 0)
        : 0;
    const sunActive = Boolean(dir && dir[1] > 0 && rawSun > 0);
    const sunColorLinear = hasLook && look.sunColor
        ? [0, 1, 2].map(i => srgbToLinear(look.sunColor[i]))
        : [1, 1, 1];
    const bounceRgb = sunActive
        ? sunColorLinear.map(c => c * rawSun * SCALE_FACTORS.sunBounce)
        : [0, 0, 0];
    const directSunRgb = sunActive
        ? sunColorLinear.map(c => c * rawSun * SCALE_FACTORS.sunDirect)
        : [0, 0, 0];

    const ambient = hasLook && Number.isFinite(look.ambient) ? Math.max(0, look.ambient) : 0;
    const environment = hasLook && Number.isFinite(look.environment) ? Math.max(0, look.environment) : 0;
    const skyFill = finiteRgb(hasLook ? (look.skyFill ?? look.skyColor) : null, [1, 1, 1]);
    const groundFill = finiteRgb(hasLook ? (look.groundFill ?? look.groundColor) : null, skyFill);

    const hemiTop = skyFill.map(c => c * ambient * SCALE_FACTORS.hemisphere);
    const hemiBottom = groundFill.map(c => c * ambient * SCALE_FACTORS.hemisphere);

    let envTop = ZERO, envBottom = ZERO, envSide = ZERO;
    if (environment > 0) {
        let irr = skyIrradiance;
        if (!irr) {
            const state = {
                sunDir: dir || [0, -1, 0],
                moonDir: unitVector(moonDirection) || [0, -1, 0],
                moonFraction: clamp01(moonFraction),
                overcast: clamp01(overcast),
                fog: clamp01(fog),
            };
            const base = sampleSkyIrradiance(state);
            irr = {top: base.top, bottom: base.bottom, side: antiSunSideIrradiance(state)};
        }
        const top = finiteRgb(irr.top);
        const bottom = finiteRgb(irr.bottom, top);
        const side = irr.side ? finiteRgb(irr.side) : [0, 1, 2].map(i => 0.5 * (top[i] + bottom[i]));
        const factor = environment * SCALE_FACTORS.environment;
        envTop = top.map(c => c * factor);
        envBottom = bottom.map(c => c * factor);
        envSide = side.map(c => c * factor);
    }

    const hemiSide = [0, 1, 2].map(i => 0.5 * (hemiTop[i] + hemiBottom[i]));
    const fillTop = [0, 1, 2].map(i => hemiTop[i] + envTop[i]);
    const fillBottom = [0, 1, 2].map(i => hemiBottom[i] + envBottom[i]);
    const fillSide = [0, 1, 2].map(i => hemiSide[i] + envSide[i]);
    const scale = rgb => rgb.map(c => c * s);
    const palettes = {
        hemi: {up: scale(hemiTop), side: scale(hemiSide), down: scale(hemiBottom)},
        env: {up: scale(envTop), side: scale(envSide), down: scale(envBottom)},
    };

    const skyRgb = fillTop.map(c => c * SCALE_FACTORS.sky * (1 - s));
    const result = {
        share: s,
        sunDirection: dir,
        sky: skyRgb,
        bounce: {direction: dir, rgb: bounceRgb},
        sun: {direction: dir, rgb: directSunRgb},
        fill: {
            top: fillTop,
            bottom: fillBottom,
            side: fillSide,
            share: s,
        },
        apply(sum, daylight) {
            sum?.setSky(skyRgb);
            sum?.setFill?.(palettes);
            sum?.setSun(dir, bounceRgb);
            return daylight?.update(result);
        },
    };
    return result;
}

