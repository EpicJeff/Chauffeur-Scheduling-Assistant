import * as THREE from 'three';
const TABLE_STEP = 32;
export function tableCapacityFor(count, maxSlots = Infinity) {
    const limit = Number.isFinite(maxSlots) && maxSlots >= 1 ? Math.floor(maxSlots) : Infinity;
    const wanted = Math.max(1, Math.min(count, limit));
    const stepped = Math.max(TABLE_STEP, Math.ceil(wanted / TABLE_STEP) * TABLE_STEP);
    return Math.min(stepped, limit);
}

export function makePlaceUniformsGroup(cap) {
    const centre = Array.from({length: cap}, () => new THREE.Vector4(0, 0, 0, -1));
    const min = Array.from({length: cap}, () => new THREE.Vector4());
    const max = Array.from({length: cap}, () => new THREE.Vector4());
    const avg = Array.from({length: cap}, () => new THREE.Vector4());
    const group = new THREE.UniformsGroup();
    group.setName('BakedPlaces');
    group.setUsage(THREE.DynamicDrawUsage);
    group.add(new THREE.Uniform(centre));
    group.add(new THREE.Uniform(min));
    group.add(new THREE.Uniform(max));
    group.add(new THREE.Uniform(avg));
    let refs = 1;
    let groupDisposed = false;
    const handle = {
        group, centre, min, max, avg, capacity: cap,
        retain() {
            if (groupDisposed) return null;
            refs++;
            return handle;
        },
        release() {
            if (groupDisposed) return;
            refs--;
            if (refs <= 0) {
                groupDisposed = true;
                group.dispose();
            }
        },
    };
    return handle;
}

