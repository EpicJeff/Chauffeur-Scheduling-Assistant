import {authoredMaterialIds, fingerprint, isRenderMetadata, plantRevisions} from '../bake/geometry_key.js';
import {resolveSite} from '../sky/look.js';

// The export's full input hash also covers rasterised alpha masks and packed
// triangles. At display time compare the published source without exporting it.
export function sourceKey(plan, site, {materials: finishes, manifest} = {}) {
    if (!finishes || !manifest) throw new Error('The bake source needs the house style and its material catalogue.');
    const {lat, lon, front_bearing_deg} = resolveSite(site, new Date(Date.UTC(2026, 2, 20, 12)));
    const ids = authoredMaterialIds(plan);
    for (const ref of Object.values(finishes)) {
        const id = ref?.id || ref?.asset;
        if (id) ids.add(id);
    }
    const revisions = [...ids].sort().map(id => {
        const record = manifest[id];
        return [id, record?.revision ?? null, record?.recipe_revision ?? null];
    });
    const hash = fingerprint();
    const canonical = (value, stripMetadata) => {
        if (Array.isArray(value)) return value.map(entry => canonical(entry, stripMetadata));
        if (!value || typeof value !== 'object') return value;
        return Object.fromEntries(Object.keys(value).sort().filter(key => !stripMetadata || !isRenderMetadata(key))
            .map(key => [key, canonical(value[key], stripMetadata)]));
    };
    hash.add(JSON.stringify([canonical(plan, true), lat, lon, front_bearing_deg, canonical(finishes, false),
        revisions, canonical(plantRevisions(plan), false)]));
    return hash.key();
}

export function viewSourceKey(view, plan = view.plan, site = view.site) {
    return sourceKey(plan, site, {materials: view.kitMaterials, manifest: view.materialManifest});
}
