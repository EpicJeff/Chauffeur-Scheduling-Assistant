// Unsigned miniature IEEE floats used by R11F_G11F_B10F.
export function unpackFloat(bits, mantissa) {
    const unit = 2 ** mantissa, exp = Math.floor(bits / unit), frac = bits % unit;
    if (exp === 31) {
        if (frac) throw new Error('NaN in cooked reflection light.');
        return Infinity;
    }
    return exp ? (1 + frac / unit) * 2 ** (exp - 15) : frac * 2 ** (-14 - mantissa);
}
export function packFloat(value, mantissa) {
    if (Number.isNaN(value) || value < 0) throw new Error('Invalid cooked reflection light.');
    const unit = 2 ** mantissa;
    if (value === Infinity) return 31 * unit;
    if (!value) return 0;
    const exp = Math.floor(Math.log2(value));
    const quantum = 2 ** (Math.max(-14, exp) - mantissa);
    const raw = value / quantum, floor = Math.floor(raw), rem = raw - floor;
    const rounded = floor + (rem > .5 || rem === .5 && floor % 2 ? 1 : 0);
    if (exp < -14) return rounded;
    return Math.min(31 * unit, (exp + 14) * unit + rounded);
}
export const pack111110 = (r, g, b) => (packFloat(r, 6) | packFloat(g, 6) << 11 | packFloat(b, 5) << 22) >>> 0;
