import {writeCookedScene} from './writer.js';
import {writeCookedLight} from './light_writer.js';
import {loadingPause} from '../loading_budget.js';

export async function cookHouse({viewer, views, pause = loadingPause(), readTexture, onStep = () => {}}) {
    if (typeof CompressionStream !== 'function') throw new Error('This browser cannot gzip a cooked house.');
    const release = viewer.holdLight();
    try {
        onStep('source');
        const source = viewer.cookSource();
        if (!source) throw new Error('Baked is not finished and settled; wait for finished light before cooking.');
        // The real viewer's cookSource requires both sum and reflections to be
        // settled. Other adapters must provide the same promise, or settle here.
        const deadline = performance.now() + 120000;
        while (viewer.settled && !await viewer.settled()) {
            if (performance.now() >= deadline) throw new Error('Baked light did not settle within 120 s.');
            await pause();
        }
        if (source.current && !source.current()) throw new Error('Baked source changed before cooking.');
        onStep('scene');
        const {scene, packer} = await writeCookedScene({source, views, pause, readTexture});
        onStep('light');
        await writeCookedLight({scene, packer, source, pause});
        onStep('finish');
        const files = await packer.finish(scene, {baked:source.baked, round:source.round});
        return {scene, packer, files};
    } finally {release();}
}
