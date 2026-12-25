// The texture footprint used by the colour pass. The atlas caller supplies
// the size of a single image because its UVs run from 0 to 1 over that image.
// 0.18 is fitted: mesh trees at 95 and 220 ft against a 16x supersampled
// picture without mips. Higher fattens near leaves, lower thins far crowns.
export const PLANT_ALPHA_GLSL = `
const float PLANT_ALPHA_MIP_GAIN = 0.18;

float plantMipLod(vec2 uv, vec2 size) {
  vec2 texel = uv * size;
  vec2 dx = dFdx(texel), dy = dFdy(texel);
  return 0.5 * log2(max(1.0, max(dot(dx, dx), dot(dy, dy))));
}

float plantMipAlpha(float alpha, float lod) {
  return min(1.0, alpha * (1.0 + max(0.0, lod) * PLANT_ALPHA_MIP_GAIN));
}
`;
