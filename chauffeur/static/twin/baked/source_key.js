import {authoredMaterialIds, fingerprint, plantRevisions} from '../bake/geometry_key.js';
import {resolveSite} from '../sky/look.js';

// The export's full input hash also covers rasterised alpha masks and packed
// triangles. At display time compare the published source without exporting it.
export function sourceKey(plan, site, kit = {}) {
    const {lat, lon, front_bearing_deg} = resolveSite(site, new Date(Date.UTC(2026, 2, 20, 12)));
    const finishes = kit.materials || {};
    const ids = authoredMaterialIds(plan);
    for (const ref of Object.values(finishes)) {
        const id = ref?.id || ref?.asset;
        if (id) ids.add(id);
    }
    const revisions = [...ids].sort().map(id => {
        const record = kit.manifest?.[id];
        return [id, record?.revision ?? null, record?.recipe_revision ?? null];
    });
    const hash = fingerprint();
    hash.add(JSON.stringify([plan, lat, lon, front_bearing_deg, finishes, revisions, plantRevisions(plan)], (_key, value) => {
        if (!value || typeof value !== 'object' || Array.isArray(value)) return value;
        return Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]]));
    }));
    return hash.key();
}
