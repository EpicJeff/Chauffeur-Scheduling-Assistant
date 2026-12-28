/**
 * Argyle Character ("Drop") Wardrobe Parts Loader on three.js r187.
 * Fetches only worn baked `.bin` parts (all 16 wardrobe ids are baked),
 * merges them into ONE mesh (1 draw, 0 textures).
 *
 * Contract:
 *   export async function loadParts(THREE, { hat, glasses, scarf }, meta, { url }) ->
 *     Promise<{ mesh, setDark, setArmPose, triangles, hidesTip, dispose }>
 */

export const DEFAULT_COLORS = Object.freeze({
  hat: Object.freeze({
    beanie: '#d65f5f', cap: '#3f6fb5', sunhat: '#e3c078', party: '#e56fa8',
    crown: '#e2b23c', wizard: '#4a4aa8', flower: '#f0a3bd', headphones: '#3b4350',
  }),
  glasses: Object.freeze({
    round: '#3b3340', square: '#7b4a2f', sunglasses: '#23232b', star: '#e2b23c', heart: '#d64f72',
  }),
  scarf: Object.freeze({
    knitted: '#d9604c', bandana: '#3f8f8a', bowtie: '#b8384f',
  }),
});

export const HAT_KEEPS_TIP = new Set(['flower', 'headphones', 'crown']);

export const BAKED_PARTS = Object.freeze({
  hat: new Set(['beanie', 'cap', 'sunhat', 'party', 'crown', 'wizard', 'flower', 'headphones']),
  glasses: new Set(['round', 'square', 'sunglasses', 'star', 'heart']),
  scarf: new Set(['knitted', 'bandana', 'bowtie']),
});

const clamp = (x, lo, hi) => (x < lo ? lo : x > hi ? hi : x);
const mix = (a, b, t) => a + (b - a) * t;
const srgbToLin = (c) => { const x = clamp(c, 0, 1); return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
const shadeCol = (c, m, l = 0) => [clamp(c[0] * m + l, 0.006, 0.98), clamp(c[1] * m + l, 0.006, 0.98), clamp(c[2] * m + l, 0.006, 0.98)];
const mixCol = (a, b, t) => [mix(a[0], b[0], t), mix(a[1], b[1], t), mix(a[2], b[2], t)];

function makePalette(hex, fallbackHex) {
  const raw = typeof hex === 'string' && /^#[0-9a-fA-F]{6}$/.test(hex.trim()) ? hex.trim() : fallbackHex;
  const n = parseInt(raw.slice(1), 16);
  let base = [srgbToLin(((n >> 16) & 255) / 255), srgbToLin(((n >> 8) & 255) / 255), srgbToLin((n & 255) / 255)];
  const lum = 0.2126 * base[0] + 0.7152 * base[1] + 0.0722 * base[2];
  if (lum < 0.018) base = [mix(0.022, base[0], 0.45), mix(0.024, base[1], 0.45), mix(0.030, base[2], 0.45)];
  else if (lum > 0.86) base = shadeCol(base, 0.86 / lum);
  const cream = [0.92, 0.88, 0.82];
  return {
    base, cream,
    light: mixCol(base, cream, lum < 0.12 ? 0.62 : 0.56),
    deep: shadeCol(base, lum < 0.08 ? 0.55 : 0.42, 0.004),
  };
}

function resolveBakedRoles(partKey, pal) {
  if (partKey === 'hat_cap') {
    return { pri: pal.base, sec: mixCol(pal.light, pal.cream, 0.50), acc: pal.deep };
  }
  if (partKey === 'hat_sunhat') {
    return { pri: pal.base, sec: shadeCol(pal.base, 0.85), acc: mixCol(pal.deep, [0.80, 0.22, 0.34], 0.55) };
  }
  if (partKey === 'hat_beanie') {
    return { pri: pal.base, sec: mixCol(pal.base, pal.light, 0.20), acc: mixCol(pal.light, pal.cream, 0.58) };
  }
  if (partKey === 'hat_party') {
    return { pri: pal.base, sec: mixCol(pal.light, pal.cream, 0.64), acc: mixCol([0.88, 0.62, 0.14], pal.cream, 0.28) };
  }
  if (partKey === 'hat_crown') {
    return { pri: pal.base, sec: mixCol(pal.base, [1.0, 0.88, 0.34], 0.30), acc: [0.84, 0.08, 0.24] };
  }
  if (partKey === 'hat_wizard') {
    return { pri: pal.base, sec: shadeCol(pal.base, 0.38, 0.012), acc: [0.96, 0.74, 0.16] };
  }
  if (partKey === 'hat_flower') {
    return { pri: pal.base, sec: [0.16, 0.56, 0.22], acc: [0.98, 0.68, 0.08] };
  }
  if (partKey === 'hat_headphones') {
    return { pri: mixCol(pal.base, [0.32, 0.36, 0.44], 0.24), sec: mixCol(pal.base, pal.light, 0.42), acc: mixCol(pal.light, pal.cream, 0.68) };
  }
  if (partKey === 'scarf_knitted') {
    return { pri: pal.base, sec: mixCol(pal.light, pal.cream, 0.76), acc: mixCol(pal.light, pal.cream, 0.80) };
  }
  if (partKey === 'scarf_bandana') {
    return { pri: pal.base, sec: mixCol(pal.light, pal.cream, 0.82), acc: pal.deep };
  }
  if (partKey === 'scarf_bowtie') {
    return { pri: pal.base, sec: shadeCol(pal.base, 0.72, 0.008), acc: pal.deep };
  }
  if (partKey === 'glasses_square') {
    return { pri: pal.base, sec: mixCol(pal.base, [0.78, 0.48, 0.20], 0.36), acc: pal.deep };
  }
  return { pri: pal.base, sec: mixCol(pal.base, pal.light, 0.30), acc: pal.deep };
}

// ---------------------------------------------------------------------------
// Ultra-lean tactile material shader (0 textures, neutral studio lighting)
// aMat: x=matId (+16 for scarf flex), y=pat, z=ao, w=alpha
//   matId: 0:knit 1:cotton/felt 2:straw 3:metal 4:plastic 5:lens
// ---------------------------------------------------------------------------

const PARTS_VERT = /* glsl */ `
precision highp float;
in vec3 position;in vec3 normal;in vec3 aColor;in vec4 aMat;in vec3 aKnit;
uniform mat4 modelMatrix;uniform mat4 viewMatrix;uniform mat4 projectionMatrix;
uniform vec4 uArmPose;
out vec3 vWorldPos;out vec3 vLocalPos;out vec3 vNormalW;out vec3 vColor;out vec4 vMat;out vec3 vKnit;
void main(){
  vec3 p=position,n=normal;
  if(aMat.x>8.0){
    float raise=p.x<0.0?uArmPose.x:uArmPose.y;
    float uR=pow(clamp((raise-0.04)/1.70,0.0,1.0),0.78);
    if(uR>0.001){
      float ang=atan(abs(p.x),p.z+0.0038);
      float wA=smoothstep(0.62,1.12,ang)*(1.0-smoothstep(1.68,2.18,ang));
      float wY=smoothstep(0.26,0.36,p.y);
      float w=wA*wY*uR;
      if(w>0.001){
        vec3 oc=vec3(0.0,0.4745,-0.0038),ir=vec3(2.4599,2.5572,2.6012);
        vec3 q0=(p-oc)*ir;float k0=length(q0);
        vec3 p2=p+vec3(0.0,0.21*w,-0.05*w);
        vec3 q1=(p2-oc)*ir;
        p=oc+(q1*(k0/max(length(q1),1e-4)))/ir;
        n=normalize(n+vec3(0.0,0.14*w,0.0));
      }
    }
  }
  vLocalPos=p;vColor=aColor;vMat=aMat;vKnit=aKnit;
  vec4 wp=modelMatrix*vec4(p,1.0);vWorldPos=wp.xyz;
  mat3 m3=mat3(modelMatrix[0].xyz,modelMatrix[1].xyz,modelMatrix[2].xyz);
  vNormalW=normalize(m3*n);gl_Position=projectionMatrix*viewMatrix*wp;
}`;

const PARTS_FRAG = /* glsl */ `
precision highp float;
uniform vec3 cameraPosition;uniform float uDark;
in vec3 vWorldPos;in vec3 vLocalPos;in vec3 vNormalW;in vec3 vColor;in vec4 vMat;in vec3 vKnit;
out vec4 outColor;
void main(){
  vec3 N=normalize(vNormalW);if(!gl_FrontFacing)N=-N;
  vec3 V=normalize(cameraPosition-vWorldPos);
  float ndv=clamp(dot(N,V),0.0,1.0),ed=1.0-ndv,mid=mod(floor(vMat.x+0.5),16.0),pat=vMat.y,ao=vMat.z,alpha=vMat.w;
  vec3 L1=normalize(vec3(-0.540,0.720,0.436)),L2=normalize(vec3(0.640,0.685,0.346));
  vec3 base=vColor;float rough=0.65,metal=0.0,sheen=0.0,isWool=0.0;
  float angP=atan(vLocalPos.x,vLocalPos.z);
  if(mid<0.5){
    float kLen=dot(vKnit.xy,vKnit.xy);
    if(kLen>0.60){
      isWool=1.0;rough=0.98;sheen=0.50;
      float c=vKnit.x,s=vKnit.y,vv=vKnit.z;
      float invR2=1.0/max(kLen,1e-4);
      float kScale=64.0/6.2831853;
      float duX=(c*dFdx(s)-s*dFdx(c))*invR2*kScale;
      float duY=(c*dFdy(s)-s*dFdy(c))*invR2*kScale;
      float dvX=dFdx(vv),dvY=dFdy(vv);
      float fwU=length(vec2(duX,duY)),fwV=length(vec2(dvX,dvY)),fw=max(fwU,fwV);
      float fadeV=1.0-smoothstep(0.26,0.52,fw);
      float fadeW=1.0-smoothstep(0.36,0.72,fwV);
      float u=atan(s,c)*kScale;
      float fv=fract(vv),x=fv*2.0-1.0,ax=abs(x),sx=x>=0.0?1.0:-1.0;
      float sShift=0.48*(0.5-0.5*cos(3.14159265*ax));
      float dShift=0.24*3.14159265*sin(3.14159265*ax);
      float lu=fract(u+sShift);
      float ts=sin(3.14159265*ax),tl=sin(3.14159265*lu);
      float leg=ts*(1.70-0.70*ts),loop=tl*(1.62-0.62*tl);
      float dLeg=(1.70-1.40*ts)*3.14159265*cos(3.14159265*ax);
      float dLoop=(1.62-1.24*tl)*3.14159265*cos(3.14159265*lu);
      float dhDu=fadeV*leg*dLoop;
      float dhDv=fadeV*(dLeg*loop+leg*dLoop*dShift)*(2.0*sx)+fadeW*0.32*(3.14159265*sin(6.2831853*fv));
      float dHx=dhDu*duX+dhDv*dvX,dHy=dhDu*duY+dhDv*dvY;
      vec3 dPdx=dFdx(vWorldPos),dPdy=dFdy(vWorldPos);
      vec3 r1=cross(dPdy,N),r2=cross(N,dPdx);
      float det=dot(dPdx,r1);
      if(abs(det)>1e-10){
        vec3 sg=sign(det)*(dHx*r1+dHy*r2);
        N=normalize(abs(det)*N-0.0031*sg);
      }
      float wale=0.5-0.5*cos(6.2831853*fv);
      float kOcc=mix(1.0,0.72+0.33*(leg*loop),fadeV)*mix(1.0,0.88+0.15*wale,fadeW);
      base*=kOcc;
    }else if(kLen>0.16){
      isWool=1.0;rough=0.98;sheen=0.52;
      float fv=vKnit.z,fw=fwidth(fv);
      float fadeF=1.0-smoothstep(0.28,0.62,fw);
      float tw=sin(fv*6.2831853);
      float dTw=fadeF*6.2831853*cos(fv*6.2831853);
      vec3 dPdx=dFdx(vWorldPos),dPdy=dFdy(vWorldPos);
      vec3 r1=cross(dPdy,N),r2=cross(N,dPdx);
      float det=dot(dPdx,r1);
      if(abs(det)>1e-10){
        vec3 sg=sign(det)*(dTw*dFdx(fv)*r1+dTw*dFdy(fv)*r2);
        N=normalize(abs(det)*N-0.00085*sg);
      }
      base*=mix(1.0,0.95+0.06*(0.5+0.5*tw),fadeF);
    }else{
      float row=sin(vLocalPos.y*225.0+sin(angP*48.0)*0.75);
      float wale=sin(angP*64.0);
      base*=0.945+0.036*row+0.022*wale;rough=0.90;sheen=0.38;
    }
  }else if(mid<1.5){
    base*=0.975+0.022*sin(vLocalPos.x*115.0+vLocalPos.z*95.0)*sin(vLocalPos.y*115.0);rough=0.82;sheen=0.26;
  }else if(mid<2.5){
    float br=sin(angP*56.0+length(vLocalPos.xz)*130.0)*0.5+0.5;
    float rg=sin(length(vLocalPos.xz)*220.0);
    base*=0.955+0.026*br+0.018*rg;rough=0.68;sheen=0.12;
  }else if(mid<3.5){rough=0.18;metal=0.88;sheen=0.06;}
  else if(mid<4.5){rough=0.22;metal=0.04;sheen=0.06;}
  else{
    float lx=(abs(vLocalPos.x)-0.155),ly=(vLocalPos.y-0.530);
    float dDiag=lx*0.72-ly*0.69;
    float band1=exp(-pow((dDiag+0.025)/0.017,2.0))*0.30;
    float band2=exp(-pow((dDiag-0.019)/0.008,2.0))*0.15;
    float topSheen=smoothstep(-0.07,0.09,ly)*0.11;
    float rimGlint=pow(ed,2.2)*0.18;
    vec3 R0=reflect(-V,N);float skyH0=clamp(R0.y*0.5+0.5,0.0,1.0);
    vec3 env0=mix(mix(vec3(0.87,0.87,0.89),vec3(0.99,0.99,0.99),skyH0),mix(vec3(0.24,0.26,0.34),vec3(0.76,0.77,0.84),skyH0),uDark);
    vec3 tintL=mix(vec3(0.003,0.004,0.009),base*0.12,0.20);
    vec3 refl=(env0*(0.03+rimGlint)+vec3(0.96,0.98,1.0)*(band1+band2+topSheen))*mix(1.0,0.82,uDark);
    vec3 lc=max((tintL+refl)*1.04,0.0);
    float lAlpha=clamp(alpha+band1*0.20+ed*ed*0.10-uDark*0.05,0.56,0.84);
    outColor=vec4((lc*(2.51*lc+0.03))/(lc*(2.43*lc+0.59)+0.14),lAlpha);return;
  }
  vec3 H1=normalize(L1+V),H2=normalize(L2+V),R=reflect(-V,N);
  float skyH=clamp(R.y*0.5+0.5,0.0,1.0);
  vec3 env=mix(mix(vec3(0.87,0.87,0.89),vec3(0.99,0.99,0.99),skyH),mix(vec3(0.24,0.26,0.34),vec3(0.76,0.77,0.84),skyH),uDark);
  float nl1=clamp((dot(N,L1)+0.36)/1.36,0.0,1.0),nl2=clamp((dot(N,L2)+0.28)/1.28,0.0,1.0),hemi=0.5+0.5*N.y;
  vec3 amb=mix(mix(vec3(0.49,0.48,0.52),vec3(0.86,0.86,0.88),hemi),mix(vec3(0.32,0.34,0.42),vec3(0.72,0.72,0.80),hemi),uDark);
  vec3 col=base*(1.0-metal*0.52)*(amb*mix(0.68,0.76,uDark)+vec3(1.03,1.00,0.97)*nl1*mix(0.68,0.72,uDark)+vec3(0.92,0.94,1.02)*nl2*0.30);
  if(isWool>0.5){
    col*=1.04;
    col+=(base*0.92+vec3(0.16,0.15,0.15))*pow(ed,2.4)*sheen*mix(0.82,1.02,uDark);
  }else{
    float sExp=mix(56.0,7.0,rough),sp1=pow(max(dot(N,H1),0.0),sExp),sp2=pow(max(dot(N,H2),0.0),sExp*0.75);
    vec3 L3=normalize(vec3(0.08,0.32,0.94)),H3=normalize(L3+V);
    float sp3=pow(max(dot(N,H3),0.0),18.0);
    col+=mix(vec3(1.0,0.99,0.99),base*1.45+vec3(0.32),metal)*(sp1*0.92+sp2*0.48+sp3*0.32*metal)*mix(0.80,0.06,rough);
    float mBand=smoothstep(-0.35,0.65,R.y)*0.72+0.48+0.32*pow(clamp(1.0-abs(R.y-0.18)*2.4,0.0,1.0),2.0);
    vec3 metalRef=mix(vec3(0.92,0.90,0.88),vec3(1.18,1.15,1.08),skyH)*mBand*mix(1.0,0.88,uDark);
    col+=mix(env*vec3(0.06)*(0.15+0.85*ed*ed*ed),metalRef*base*(0.48+0.52*ed*ed),metal)*mix(0.92,0.14,rough);
    col+=(base*0.70+vec3(0.28,0.28,0.30))*pow(ed,2.2)*sheen*mix(0.76,0.96,uDark);
  }
  col+=(base*0.42+vec3(0.18,0.18,0.22))*smoothstep(0.56,0.95,ed)*uDark*0.36;
  col*=mix(mix(vec3(0.28,0.28,0.32),vec3(0.15,0.16,0.21),uDark),vec3(1.0),ao);
  col=max(col*1.04,0.0);
  outColor=vec4((col*(2.51*col+0.03))/(col*(2.43*col+0.59)+0.14),alpha);
}`;

// ---------------------------------------------------------------------------
// Quantized Binary Part Decoder ('DRPP' v1)
// ---------------------------------------------------------------------------

function toUint8(input) {
  if (input instanceof Uint8Array) return input;
  if (input instanceof ArrayBuffer) return new Uint8Array(input);
  if (ArrayBuffer.isView(input)) return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
  throw new Error('Expected ArrayBuffer or Uint8Array for baked part');
}

export function decodePartBinary(input) {
  const u8 = toUint8(input);
  if (u8.byteLength < 44 || u8[0] !== 0x44 || u8[1] !== 0x52 || u8[2] !== 0x50 || u8[3] !== 0x50) {
    throw new Error('Invalid Drop part binary header (expected DRPP)');
  }
  const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  if (dv.getUint16(4, true) !== 1) throw new Error('Unsupported Drop part binary version');
  const flags = dv.getUint16(6, true);
  const vCount = dv.getUint32(8, true);
  const iCount = dv.getUint32(12, true);
  const idxByteLen = dv.getUint32(16, true);
  const minX = dv.getFloat32(20, true), minY = dv.getFloat32(24, true), minZ = dv.getFloat32(28, true);
  const scX = dv.getFloat32(32, true), scY = dv.getFloat32(36, true), scZ = dv.getFloat32(40, true);

  const hasKnitUv = (flags & 1) !== 0;
  const expectedLen = 44 + vCount * 14 + idxByteLen + (hasKnitUv ? vCount * 6 : 0);
  if (u8.byteLength < expectedLen) throw new Error('Truncated Drop part binary');

  const pos = new Float32Array(vCount * 3);
  const norm = new Float32Array(vCount * 3);
  const attrs = new Uint8Array(vCount * 4);

  const inv65535 = 1 / 65535, inv32767 = 1 / 32767;
  const kx = scX * inv65535, ky = scY * inv65535, kz = scZ * inv65535;
  let po = 44;
  let no = po + vCount * 6;
  const aoOff = no + vCount * 4;
  const idxOff = aoOff + vCount * 4;

  for (let i = 0, i3 = 0; i < vCount; i++, i3 += 3) {
    pos[i3] = minX + (u8[po] | (u8[po + 1] << 8)) * kx;
    pos[i3 + 1] = minY + (u8[po + 2] | (u8[po + 3] << 8)) * ky;
    pos[i3 + 2] = minZ + (u8[po + 4] | (u8[po + 5] << 8)) * kz;
    po += 6;

    let ox = u8[no] | (u8[no + 1] << 8);
    let oy = u8[no + 2] | (u8[no + 3] << 8);
    if (ox >= 32768) ox -= 65536;
    if (oy >= 32768) oy -= 65536;
    let x = ox * inv32767, y = oy * inv32767, z = 1.0 - Math.abs(x) - Math.abs(y);
    if (z < 0) {
      const nx = (1.0 - Math.abs(y)) * (x >= 0 ? 1 : -1);
      const ny = (1.0 - Math.abs(x)) * (y >= 0 ? 1 : -1);
      x = nx; y = ny;
    }
    const invL = 1.0 / (Math.sqrt(x * x + y * y + z * z) || 1);
    norm[i3] = x * invL; norm[i3 + 1] = y * invL; norm[i3 + 2] = z * invL;
    no += 4;
  }
  attrs.set(u8.subarray(aoOff, aoOff + vCount * 4));

  const indices = vCount > 65535 ? new Uint32Array(iCount) : new Uint16Array(iCount);
  let p = idxOff, end = idxOff + idxByteLen, prev = 0;
  for (let i = 0; i < iCount && p < end; i++) {
    let shift = 0, zz = 0;
    while (p < end) {
      const b = u8[p++];
      zz |= (b & 0x7f) << shift;
      if ((b & 0x80) === 0) break;
      shift += 7;
    }
    prev += (zz & 1) ? -((zz + 1) >>> 1) : (zz >>> 1);
    indices[i] = prev;
  }

  let knitUv = null;
  if (hasKnitUv) {
    knitUv = new Float32Array(vCount * 3);
    let ko = idxOff + idxByteLen;
    const vScale = 32.0 * inv32767;
    for (let i = 0, i3 = 0; i < vCount; i++, i3 += 3, ko += 6) {
      let a = u8[ko] | (u8[ko + 1] << 8);
      let b = u8[ko + 2] | (u8[ko + 3] << 8);
      let c = u8[ko + 4] | (u8[ko + 5] << 8);
      if (a >= 32768) a -= 65536;
      if (b >= 32768) b -= 65536;
      if (c >= 32768) c -= 65536;
      knitUv[i3] = a * inv32767;
      knitUv[i3 + 1] = b * inv32767;
      knitUv[i3 + 2] = c * vScale;
    }
  }

  return { vCount, pos, norm, attrs, knitUv, indices };
}

function materializeBakedPart(decoded, partKey, pal) {
  const { vCount, pos, norm, attrs, knitUv, indices } = decoded;
  const { pri, sec, acc } = resolveBakedRoles(partKey, pal);
  const col = new Float32Array(vCount * 3);
  const mat = new Float32Array(vCount * 4);
  const inv255 = 1 / 255, inv15 = 1 / 15;
  const scarfFlag = partKey.startsWith('scarf_') ? 16 : 0;
  let hasAlpha = false;

  for (let i = 0, i3 = 0, i4 = 0; i < vCount; i++, i3 += 3, i4 += 4) {
    const ao = attrs[i4] * inv255;
    const wS = attrs[i4 + 1] * inv255;
    const wA = attrs[i4 + 2] * inv255;
    const wP = Math.max(0, 1 - wS - wA);
    const pm = attrs[i4 + 3];
    const mId = pm & 0x0f;
    const isLens = mId === 5;
    if (isLens) hasAlpha = true;
    col[i3] = pri[0] * wP + sec[0] * wS + acc[0] * wA;
    col[i3 + 1] = pri[1] * wP + sec[1] * wS + acc[1] * wA;
    col[i3 + 2] = pri[2] * wP + sec[2] * wS + acc[2] * wA;
    mat[i4] = mId + scarfFlag;
    mat[i4 + 1] = ((pm >> 4) & 0x0f) * inv15;
    mat[i4 + 2] = ao;
    mat[i4 + 3] = isLens ? 0.66 : 1.0;
  }

  if (!hasAlpha) {
    return { pos, norm, col, mat, knitUv, idx: indices, idxA: [] };
  }
  const idx = [], idxA = [];
  for (let t = 0; t < indices.length; t += 3) {
    const a = indices[t], b = indices[t + 1], c = indices[t + 2];
    if ((attrs[a * 4 + 3] & 0x0f) === 5) idxA.push(a, b, c);
    else idx.push(a, b, c);
  }
  return { pos, norm, col, mat, knitUv, idx, idxA };
}

// ---------------------------------------------------------------------------
// Success-Only Fetch Cache & Merged Single-Mesh Loader
// ---------------------------------------------------------------------------

const decodedCache = new Map();

function defaultPartUrl(name) {
  return new URL('argyle_parts/' + name, import.meta.url).href;
}

async function fetchDecodedPart(name, urlFn) {
  const addr = urlFn(name);
  if (decodedCache.has(addr)) return decodedCache.get(addr);
  const res = await fetch(addr);
  if (!res || !res.ok) {
    throw new Error(`Failed to fetch Drop part ${name} (${res ? res.status : 'network error'}): ${addr}`);
  }
  const buf = await res.arrayBuffer();
  const decoded = decodePartBinary(buf);
  decodedCache.set(addr, decoded);
  return decoded;
}

function normSlot(slot, kind) {
  if (!slot || typeof slot !== 'object') return null;
  const id = typeof slot.id === 'string' ? slot.id.trim() : '';
  const defs = DEFAULT_COLORS[kind];
  return id && Object.prototype.hasOwnProperty.call(defs, id) ? { kind, id, color: slot.color, fallback: defs[id] } : null;
}

function mergePartsToMesh(THREE, pieces) {
  let totalV = 0, totalOpaqueI = 0, totalAlphaI = 0;
  for (const p of pieces) {
    totalV += p.pos.length / 3;
    totalOpaqueI += p.idx.length;
    totalAlphaI += p.idxA.length;
  }
  const pos = new Float32Array(totalV * 3);
  const norm = new Float32Array(totalV * 3);
  const col = new Float32Array(totalV * 3);
  const mat = new Float32Array(totalV * 4);
  const knit = new Float32Array(totalV * 3);
  const totalI = totalOpaqueI + totalAlphaI;
  const idx = totalV > 65535 ? new Uint32Array(totalI) : new Uint16Array(totalI);

  let vOff = 0, oOff = 0, aOff = totalOpaqueI;
  for (const p of pieces) {
    const vc = p.pos.length / 3;
    pos.set(p.pos, vOff * 3);
    norm.set(p.norm, vOff * 3);
    col.set(p.col, vOff * 3);
    mat.set(p.mat, vOff * 4);
    if (p.knitUv) knit.set(p.knitUv, vOff * 3);
    for (let i = 0; i < p.idx.length; i++) idx[oOff++] = p.idx[i] + vOff;
    for (let i = 0; i < p.idxA.length; i++) idx[aOff++] = p.idxA[i] + vOff;
    vOff += vc;
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
  geo.setAttribute('aColor', new THREE.BufferAttribute(col, 3));
  geo.setAttribute('aMat', new THREE.BufferAttribute(mat, 4));
  geo.setAttribute('aKnit', new THREE.BufferAttribute(knit, 3));
  geo.setIndex(new THREE.BufferAttribute(idx, 1));
  geo.computeBoundingBox();
  geo.computeBoundingSphere();

  const shaderMat = new THREE.RawShaderMaterial({
    glslVersion: THREE.GLSL3,
    transparent: true,
    depthTest: true,
    depthWrite: true,
    side: THREE.FrontSide,
    uniforms: {
      uDark: { value: 0 },
      uArmPose: { value: new THREE.Vector4(0, 0, 0, 0) },
    },
    vertexShader: PARTS_VERT,
    fragmentShader: PARTS_FRAG,
  });
  const mesh = new THREE.Mesh(geo, shaderMat);
  mesh.name = 'argyle_parts';
  mesh.renderOrder = 1;
  return { mesh, geo, mat: shaderMat, triangles: totalI / 3 };
}

export function hatHidesTip(id) {
  return Boolean(id && Object.prototype.hasOwnProperty.call(DEFAULT_COLORS.hat, id) && !HAT_KEEPS_TIP.has(id));
}

export function clearPartsCache() {
  decodedCache.clear();
}

export async function loadParts(THREE, selection = {}, _metaInput = null, opts = {}) {
  const sel = selection && typeof selection === 'object' ? selection : {};
  const urlFn = opts && typeof opts.url === 'function' ? opts.url : defaultPartUrl;

  const slots = [
    normSlot(sel.hat, 'hat'),
    normSlot(sel.scarf, 'scarf'),
    normSlot(sel.glasses, 'glasses'),
  ].filter(Boolean);

  if (slots.length === 0) {
    return { mesh: null, triangles: 0, hidesTip: false, setDark() {}, setArmPose() {}, dispose() {} };
  }

  // Fetch all required baked binaries BEFORE allocating any GPU objects
  const entries = slots.map((s) => ({ slot: s, key: `${s.kind}_${s.id}`, file: `${s.kind}_${s.id}.bin` }));
  const decodedList = await Promise.all(entries.map((e) => fetchDecodedPart(e.file, urlFn)));

  const pieces = [];
  const slotMeta = [];
  let vOff = 0;
  for (let i = 0; i < entries.length; i++) {
    const s = entries[i].slot;
    const dec = decodedList[i];
    const normHex = typeof s.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(s.color.trim())
      ? s.color.trim().toLowerCase()
      : s.fallback.toLowerCase();
    const pal = makePalette(normHex, s.fallback);
    pieces.push(materializeBakedPart(dec, entries[i].key, pal));
    slotMeta.push({
      kind: s.kind,
      id: s.id,
      key: entries[i].key,
      fallback: s.fallback,
      color: normHex,
      decoded: dec,
      vOff,
    });
    vOff += dec.vCount;
  }

  const { mesh, geo, mat, triangles } = mergePartsToMesh(THREE, pieces);
  const hatSlot = slots.find((s) => s.kind === 'hat');
  let disposed = false;
  return {
    mesh,
    triangles,
    hidesTip: Boolean(hatSlot && !HAT_KEEPS_TIP.has(hatSlot.id)),
    recolor(nextSel) {
      if (disposed || !nextSel || typeof nextSel !== 'object') return false;
      const nextSlots = [
        normSlot(nextSel.hat, 'hat'),
        normSlot(nextSel.scarf, 'scarf'),
        normSlot(nextSel.glasses, 'glasses'),
      ].filter(Boolean);
      if (nextSlots.length !== slotMeta.length) return false;
      for (let i = 0; i < slotMeta.length; i++) {
        if (nextSlots[i].kind !== slotMeta[i].kind || nextSlots[i].id !== slotMeta[i].id) return false;
      }
      const colAttr = geo.attributes.aColor;
      if (!colAttr || !colAttr.array) return false;
      const colArr = colAttr.array;
      const inv255 = 1 / 255;
      let changed = false;
      for (let i = 0; i < slotMeta.length; i++) {
        const sm = slotMeta[i];
        const nextHex = typeof nextSlots[i].color === 'string' && /^#[0-9a-fA-F]{6}$/.test(nextSlots[i].color.trim())
          ? nextSlots[i].color.trim().toLowerCase()
          : sm.fallback.toLowerCase();
        if (nextHex === sm.color) continue;
        sm.color = nextHex;
        changed = true;
        const pal = makePalette(nextHex, sm.fallback);
        const { pri, sec, acc } = resolveBakedRoles(sm.key, pal);
        const { vCount, attrs } = sm.decoded;
        let out3 = sm.vOff * 3;
        for (let v = 0, v4 = 0; v < vCount; v++, out3 += 3, v4 += 4) {
          const wS = attrs[v4 + 1] * inv255;
          const wA = attrs[v4 + 2] * inv255;
          const wP = Math.max(0, 1 - wS - wA);
          colArr[out3] = pri[0] * wP + sec[0] * wS + acc[0] * wA;
          colArr[out3 + 1] = pri[1] * wP + sec[1] * wS + acc[1] * wA;
          colArr[out3 + 2] = pri[2] * wP + sec[2] * wS + acc[2] * wA;
        }
      }
      if (changed) colAttr.needsUpdate = true;
      return true;
    },
    setDark(d) { if (!disposed) mat.uniforms.uDark.value = d ? 1 : 0; },
    setArmPose(aL = 0, aR = 0, fL = 0, fR = 0) { if (!disposed) mat.uniforms.uArmPose.value.set(aL, aR, fL, fR); },
    dispose() { if (disposed) return; disposed = true; geo.dispose(); mat.dispose(); },
  };
}
