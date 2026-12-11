import * as THREE from 'three';
import { coverageBounds, createCoverage } from './mow_coverage.js';

const ZERO = new THREE.DataTexture(new Uint8Array(2),1,1,THREE.RGFormat,THREE.UnsignedByteType);
ZERO.internalFormat='RG8';ZERO.minFilter=ZERO.magFilter=THREE.NearestFilter;ZERO.needsUpdate=true;

// Shader consumers share these wrappers for the lifetime of the page.
export const mowCutUniforms = {mowCut:{value:ZERO}, mowCutXform:{value:new THREE.Vector4(0,0,1,1)}, mowCutFade:{value:0}};

export function siteCutSize(bounds) {
  const span=Math.max(bounds.maxX-bounds.minX,bounds.maxY-bounds.minY);
  return Math.ceil(Math.max(2,Math.min(1024,Math.ceil(span/.25)))/2)*2;
}

export function createSiteCut(lotPolygon) {
  const bounds=coverageBounds([lotPolygon],2),size=siteCutSize(bounds),coverage=createCoverage(bounds,size);
  let texture=null,dirty=false,lastUpload=-Infinity,disposed=false;
  return {bounds,size,coverage,
    paint(a,b,widthFt){
      if(disposed)return null;
      const rect=coverage.paint(a,b,widthFt);
      if(!rect)return null;
      if(!texture){
        texture=new THREE.DataTexture(coverage.mask,size,size,THREE.RGFormat,THREE.UnsignedByteType);
        texture.internalFormat='RG8';texture.minFilter=texture.magFilter=THREE.LinearFilter;
        texture.generateMipmaps=false;texture.flipY=false;
        mowCutUniforms.mowCut.value=texture;
        mowCutUniforms.mowCutXform.value.set(bounds.minX,bounds.minY,1/(bounds.maxX-bounds.minX),1/(bounds.maxY-bounds.minY));
      }
      dirty=true;return rect;
    },
    clear(){if(disposed)return;coverage.clear();if(texture)dirty=true;},
    setFade(f){if(!disposed)mowCutUniforms.mowCutFade.value=Math.max(0,Math.min(1,f));},
    flush(now=Date.now()){
      if(!disposed && dirty && now-lastUpload>=500){texture.needsUpdate=true;lastUpload=now;dirty=false;}
    },
    dispose(){
      if(disposed)return;disposed=true;
      mowCutUniforms.mowCut.value=ZERO;mowCutUniforms.mowCutFade.value=0;
      mowCutUniforms.mowCutXform.value.set(0,0,1,1);texture?.dispose();
    }
  };
}

export function cutFade(job,nowMs) {
  return !job?0:job.end==null?1:Math.max(0,Math.min(1,1-(nowMs-Date.parse(job.end))/86400000));
}
