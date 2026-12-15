// The bevelled footprint used by both the stone mesh and yard surface queries.
export function paverProfile(poly) {
  const n = poly.length;
  const centre = poly.reduce((a, q) => a.map((v, k) => v + q[k] / n), [0, 0]);
  const normals = poly.map((a, i) => {
    const b = poly[(i + 1) % n], d = Math.hypot(b[0] - a[0], b[1] - a[1]);
    return [(a[1] - b[1]) / d, (b[0] - a[0]) / d];
  });
  const bevel = Math.min(.25 / 12, ...normals.map((v, i) =>
    (v[0] * (centre[0] - poly[i][0]) + v[1] * (centre[1] - poly[i][1])) / 3));
  const inset = poly.map((a, i) => {
    const u = normals[(i + n - 1) % n], v = normals[i], d = 1 + u[0] * v[0] + u[1] * v[1];
    return a.map((x, k) => x + bevel * (u[k] + v[k]) / Math.max(1e-8, d));
  });
  return {bevel, inset};
}
