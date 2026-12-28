/**
 * Worker thread entrypoint for parallel deterministic wardrobe part baking.
 * Receives `{ ids }` via workerData and posts back `{ results }` where each
 * entry holds `{ id, bytes, stats }` (with Transferable ArrayBuffers).
 */
import { parentPort, workerData } from 'node:worker_threads';
import { getDropBodyField } from './bake.mjs';
import { bakePartBinary } from './bake_parts.mjs';

const field = getDropBodyField();
const { ids } = workerData;
const results = [];
const transfers = [];

for (const id of ids) {
  const res = bakePartBinary(id, field);
  const copy = new Uint8Array(res.bytes);
  results.push({ id: res.id, bytes: copy, stats: res.stats });
  transfers.push(copy.buffer);
}

parentPort.postMessage(results, transfers);
