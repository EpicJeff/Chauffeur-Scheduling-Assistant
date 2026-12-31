import * as THREE from 'three';

// Borrow references, never reparent. The helper visits only this batch; world
// matrices belong to the original scene and have already been computed.
export async function uploadDraws({renderer, scene, camera, rows, textures = [],
    check = () => {}, now = () => performance.now(),
    yieldTurn = () => new Promise(resolve => setTimeout(resolve, 0)), record = () => {}}) {
    scene.updateMatrixWorld(true);
    const helper = new THREE.Scene();
    helper.matrixWorldAutoUpdate = false;
    helper.fog = scene.fog;
    const jobs = [], seen = new Set(), states = new Map();
    for (const row of rows) {
        for (const variant of row.variants) if (variant && !seen.has(variant.geometry)) {
            seen.add(variant.geometry); jobs.push({mesh:row.mesh, ...variant});
        }
    }
    scene.traverse(mesh => {
        if (!(mesh.isMesh || mesh.isLine || mesh.isPoints) || rows.some(r => r.mesh === mesh)) return;
        if (mesh.visible) jobs.push({mesh, geometry:mesh.geometry, material:mesh.material});
    });
    for (const {mesh} of jobs) if (!states.has(mesh)) states.set(mesh, {
        geometry:mesh.geometry, material:mesh.material, visible:mesh.visible,
        frustumCulled:mesh.frustumCulled, matrixWorldAutoUpdate:mesh.matrixWorldAutoUpdate});
    const scissorTest = renderer.getScissorTest?.(), scissor = renderer.getScissor?.(new THREE.Vector4());
    let batchSize = 4, turnAt = now();
    try {
        for (const texture of new Set(textures)) {
            check(); const at = now(); renderer.initTexture?.(texture); record(now()-at, 'texture upload');
            if (now()-turnAt >= 12) {await yieldTurn(); check(); turnAt=now();}
        }
        renderer.setScissor?.(0, 0, 1, 1); renderer.setScissorTest?.(true);
        for (let i=0; i<jobs.length;) {
            check(); const at = now(), batch = [], meshes = new Set();
            while (i<jobs.length && batch.length<batchSize && !meshes.has(jobs[i].mesh)) {
                const job=jobs[i++]; batch.push(job); meshes.add(job.mesh);
                Object.assign(job.mesh, {geometry:job.geometry, material:job.material,
                    visible:true, frustumCulled:false, matrixWorldAutoUpdate:false});
            }
            helper.children = batch.map(job => job.mesh);
            renderer.render(helper, camera);
            const cost=now()-at; record(cost, 'buffer upload');
            batchSize = Math.max(1, Math.min(64, Math.floor(batch.length*10/Math.max(.1,cost))));
            if (now()-turnAt + cost >= 12 && i<jobs.length) {await yieldTurn(); check(); turnAt=now();}
        }
    } finally {
        helper.children=[];
        for (const [mesh,state] of states) Object.assign(mesh,state);
        if (scissor) renderer.setScissor(scissor);
        if (scissorTest !== undefined) renderer.setScissorTest(scissorTest);
    }
}
