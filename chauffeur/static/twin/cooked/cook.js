import {writeCookedScene} from './writer.js';
import {writeCookedLight} from './light_writer.js';
import {loadingPause} from '../loading_budget.js';

// round: the house version being cooked. The finished light may be older or name none.
export async function cookHouse({viewer, views, round, pause = loadingPause(), readTexture, onStep = () => {}}) {
    if (typeof CompressionStream !== 'function') throw new Error('This browser cannot gzip a cooked house.');
    const release = viewer.holdLight();
    try {
        onStep('source');
        // Work already under way when the hold began (a sky tick, a lamp fade, a
        // reflection) still finishes, and nothing new starts: wait for it.
        const deadline = performance.now() + 120000;
        let source = viewer.cookSource();
        while (!source || viewer.settled && !await viewer.settled()) {
            if (!viewer.settled) throw new Error('Baked is not finished and settled; wait for finished light before cooking.');
            if (performance.now() >= deadline) throw new Error('Baked light did not settle within 120 s.');
            onStep('source');
            await new Promise(resolve => setTimeout(resolve, 16));
            onStep('source');
            await pause();
            source = viewer.cookSource();
        }
        if (source.current && !source.current()) throw new Error('Baked source changed before cooking.');
        onStep('scene');
        const {scene, packer} = await writeCookedScene({source, views, pause, readTexture});
        onStep('light');
        await writeCookedLight({scene, packer, source, pause});
        onStep('finish');
        const files = await packer.finish(scene, {baked:source.baked, round:round ?? source.round});
        return {scene, packer, files};
    } finally {release();}
}
