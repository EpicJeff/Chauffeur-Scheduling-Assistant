// The persisted numeric uniforms of the shared live sky materials. Textures are
// deterministic noise or shipped assets, never embedded in a cooked sky.
const cloud = {cloudCoverage:0, cloudType:0, cloudFade:0, cloudOffset:3, cloudSunRadiance:3,
    cloudMoonDir:3, cloudMoonRadiance:3, cloudAmbientTop:3, cloudAmbientBottom:3,
    cloudLightning:4, cloudFog:0, cloudFogColour:3};
export const BODY_UNIFORMS = {...cloud, cloudAttenuate:0, direction:3, right:3, up:3,
    radius:0, flatten:0, extinction:3, lightDirection:3, kind:0, strength:0, enabled:0, daylight:0};
export const STAR_UNIFORMS = {...cloud, cloudAttenuate:0, siderealTime:0, latitudeRad:0,
    bearing:0, opacity:0, enabled:0, twinkleTime:0, moonDirection:3, moonRight:3,
    moonUp:3, moonRadius:0, moonFlatten:0, moonMask:0};
