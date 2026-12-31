import {unpackFile, plainFileLoader} from '../static/twin/cooked/load_core.js';
import {loadCooked} from '../static/twin/cooked/loader.js';
export async function unpackPack(packed) {
    const files = new Map();
    for (const row of packed.cook.files) files.set(row.id, await unpackFile(row, packed.files.get(row.id)));
    return {...packed, files};
}
export function plainLoad(options) {
    return loadCooked({...options, address:p => p, createFileLoader:({signal}) => plainFileLoader({fetch:options.api, signal})});
}
