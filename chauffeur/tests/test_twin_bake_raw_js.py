"""Run the real baker with a fake GPU, lossless pages and recoverable raw saves."""
import sys

import test_twin_baker_js as fixture


CHECKS = r"""
function rawServer() {
  const server = fakeServer({leaseRequired: true}), raw = new Map(), calls = [];
  const request = server.api;
  server.api = async (path, init = {}) => {
    const method = init.method || 'GET';
    calls.push({method, path});
    if (path.includes('/raw/')) {
      assert.match(path, /\/raw\/[0-9a-f]{16,64}\.bin$/);
      const failure = server.fail?.(method, path);
      if (failure) return new Response(null, {status: failure});
      if (method === 'POST') {
        assert.equal(new Headers(init.headers).get('X-Bake-Owner'), server.lease.holder);
        raw.set(path, await bytesOf(init.body));
        return new Response('{}');
      }
      return raw.has(path) ? new Response(raw.get(path)) : new Response(null, {status: 404});
    }
    const r = await request(path, init);
    if (method === 'PUT' && r.ok && JSON.parse(init.body).complete) raw.clear();
    return r;
  };
  return Object.assign(server, {raw, trace: calls});
}

function lossless(size) {
  const area = size * size;
  return {
    count: 0,
    active: 0,
    peak: 0,
    async encode({channels}) {
      this.count++;
      this.peak = Math.max(this.peak, ++this.active);
      await sleep(3);
      this.active--;
      const bytes = new Uint8Array(2 * area);
      channels.forEach((c, i) => bytes.set(c, i * area));
      return bytes;
    },
    async decode(bytes) {
      assert.equal(bytes.length, 2 * area);
      return {width: size, height: size, channels: [bytes.slice(0, area), bytes.slice(area)]};
    }
  };
}

check('batch matches editor', async () => {
  const {bakeLights} = await import(file('static/twin/bake/runtime.js'));
  const sum = bakeLights({markers: [], light_fixtures: {
    'light.sum': [k1, k2].map((point, i) => ({id: 'point' + i, shape: 'point', ref: 'absolute', at: point.at}))
  }}, null, job.plan)[0];
  assert.equal(sum.kind, 3);
  const lights = [k1, sum, h1, c1];
  const results = [];
  for (const unattended of [true, false]) {
    const ctx = await setup(), server = rawServer(), codec = lossless(LAYOUT.room.page);
    const packed = B.bakeLayout(ctx.atlas, LAYOUT, lights);
    const assignments = Object.values(packed.slots).map(slot => slot.assignments);
    assert.deepEqual([...new Set(assignments.flat().map(a => a.channel))].sort(), [0, 1]);
    assert.ok(assignments.some(rows => new Set(rows.map(a => ctx.atlas.room.charts[a.chart].room)).size > 1),
      'at least one lamp reaches a second room');
    const baker = makeBaker(ctx, server, lights, {unattended, codec});
    if (unattended) {
      assert.equal(await baker.bakeNext(), k1.device);
      assert.equal(baker.progress().done, 1);
      assert.equal(server.raw.size, 1);
      assert.equal(server.pages.size, 0);
      assert.equal(server.manifests.size, 0);
    }
    await bakeAll(baker);
    const manifest = server.manifests.get(ctx.atlas.key);
    assert.equal(manifest.complete, true);
    assert.ok(manifest.lights[sum.device].scale > 0);
    assert.ok(manifest.lights.h1.gridLayout);
    if (unattended) {
      assert.equal(server.trace.filter(c => c.method === 'PUT').length, 1);
      const touched = new Set(Object.values(manifest.lights).flatMap(entry => entry.pages));
      assert.equal(codec.count, touched.size + Number(server.pages.size > touched.size));
      assert.equal(server.raw.size, 0);
    }
    assert.ok(codec.peak > 1 && codec.peak <= 4);
    results.push([manifest, server.pages]);
  }
  const [[batch, batchPages], [editor, editorPages]] = results;
  assert.deepEqual(batch.lights, editor.lights);
  assert.deepEqual(batchPages, editorPages);
});

check('resume after failed manifest', async () => {
  const server = rawServer(), first = await setup(), codec = lossless(LAYOUT.room.page);
  const lamps = [k1, h1];
  await bakeAll(makeBaker(first, server, lamps, {codec}));
  const forceRound = 'job-one';
  const options = {codec, unattended: true, forceRound};
  const baker = makeBaker(first, server, lamps, options);
  assert.equal(await baker.bakeNext(), k1.device);
  baker.cancel();
  assert.equal(server.raw.size, 1);
  server.fail = method => method === 'PUT' ? 500 : null;
  await assert.rejects(bakeAll(makeBaker(first, server, lamps, options)), /manifest/);
  assert.equal(server.raw.size, 2);
  const restarted = await setup();
  server.fail = null;
  assert.deepEqual(await bakeAll(makeBaker(restarted, server, lamps, options)), [k1.device, h1.device]);
  assert.equal(restarted.renderer.log.renders, 0);
  assert.equal(server.manifests.get(first.atlas.key).complete, true);
});

check('raw refusal flushes finished lamps', async () => {
  const ctx = await setup(), server = rawServer(), codec = lossless(LAYOUT.room.page);
  const baker = makeBaker(ctx, server, [k1, h1, c1], {codec, unattended: true});
  assert.equal(await baker.bakeNext(), k1.device);
  server.fail = (method, path) => method === 'POST' && path.includes('/raw/') ? 413 : null;
  assert.equal(await baker.bakeNext(), h1.device);
  assert.deepEqual(Object.keys(server.manifests.get(ctx.atlas.key).lights), [k1.device, h1.device]);
  assert.equal(server.manifests.get(ctx.atlas.key).complete, false);
  server.fail = null;
  assert.deepEqual(await bakeAll(baker), [c1.device]);
});

check('raw freshness and transport', async () => {
  for (const reason of ['changed', 'force', 'missing grid', 'truncated', 'corrupt gzip', '401', '409']) {
    const server = rawServer(), ctx = await setup(), codec = lossless(LAYOUT.room.page);
    const options = {codec, unattended: true};
    const first = makeBaker(ctx, server, [k1], options);
    assert.equal(await first.bakeNext(), k1.device);
    first.cancel();
    const [url, bytes] = [...server.raw][0];
    if (reason === 'missing grid') server.grids.clear();
    if (reason === 'truncated') server.raw.set(url, bytes.slice(0, -1));
    if (reason === 'corrupt gzip') bytes[bytes.length - 5] ^= 255;
    if (reason === '401' || reason === '409') server.fail = (method, path) => path === url ? Number(reason) : null;
    const lamp = reason === 'changed' ? {...k1, at: [k1.at[0] + 1, ...k1.at.slice(1)]} : k1;
    const next = makeBaker(ctx, server, [lamp], {...options, ...(reason === 'force' ? {forceRound: 'next-job'} : {})});
    const before = ctx.renderer.log.renders;
    if (server.fail) {
      await assert.rejects(next.bakeNext(), {status: Number(reason)});
      assert.equal(ctx.renderer.log.renders, before);
    } else {
      assert.equal(await next.bakeNext(), lamp.device);
      assert.ok(ctx.renderer.log.renders > before, reason);
    }
  }
  for (const status of [401, 409]) {
    const server = rawServer(), ctx = await setup(), codec = lossless(LAYOUT.room.page);
    server.fail = (method, path) => method === 'POST' && path.includes('/raw/') ? status : null;
    await assert.rejects(makeBaker(ctx, server, [k1], {codec, unattended: true}).bakeNext(), {status});
    assert.equal(server.manifests.size, 0);
    assert.equal(server.pages.size, 0);
  }
});

check('cancel while saving', async () => {
  const server = rawServer(), ctx = await setup(), codec = lossless(LAYOUT.room.page);
  const options = {codec, unattended: true};
  let first;
  const api = async (path, init) => {
    const r = await server.api(path, init);
    if (init?.method === 'POST' && path.endsWith('.png')) first.cancel();
    return r;
  };
  const phases = [];
  first = makeBaker(ctx, server, [k1], {...options, api, onPhase: phase => phases.push(phase)});
  assert.equal(await first.bakeNext(), k1.device);
  assert.equal(await first.bakeNext(), null);
  assert.ok(phases.includes('Saving'));
  assert.ok(server.pages.size > 0 && !server.manifests.size && server.raw.size === 1);
  const resumed = await setup();
  assert.deepEqual(await bakeAll(makeBaker(resumed, server, [k1], options)), [k1.device]);
  assert.equal(resumed.renderer.log.renders, 0);
});

check('a competing ownership change invalidates held charts', async () => {
  const {encodeSlots} = await import(file('static/twin/bake/slots.js'));
  const server = rawServer(), ctx = await setup(), codec = lossless(LAYOUT.room.page);
  const baker = makeBaker(ctx, server, [k1], {codec, unattended: true});
  assert.equal(await baker.bakeNext(), k1.device);
  const packed = B.bakeLayout(ctx.atlas, LAYOUT, [k1]);
  const reassigned = packed.slots[k1.device].assignments.map(a => ({...a, channel: 1 - a.channel}));
  const ownership = encodeSlots({[k1.device]: {assignments: reassigned}}, ctx.atlas.room.charts.length);
  const changed = B.bakeLayout(ctx.atlas, LAYOUT, [k1], ownership);
  assert.notEqual(changed.entries[k1.device].key, packed.entries[k1.device].key);
  server.manifests.set(ctx.atlas.key, {pages: packed.pages, lights: {}, ownership, complete: false});
  const before = ctx.renderer.log.renders;
  assert.equal(await baker.bakeNext(), k1.device);
  assert.ok(ctx.renderer.log.renders > before);
  assert.equal(server.raw.size, 1, 'the new raw record replaces the old one');
  assert.equal(await baker.bakeNext(), null);
  assert.equal(server.manifests.get(ctx.atlas.key).lights[k1.device].key, changed.entries[k1.device].key);
});

check('moved pages supply the merged base', async () => {
  for (const unattended of [true, false]) {
    const server = rawServer(), ctx = await setup(), codec = lossless(LAYOUT.room.page);
    const lights = [k1, h1], key = ctx.atlas.key, path = `api/house/bakes/${key}`;
    FILL.value = .08;
    await bakeAll(makeBaker(ctx, server, lights, {codec}));
    const old = server.manifests.get(key), history = old.ownership;
    const expected = B.bakeLayout(ctx.atlas, LAYOUT, lights, history);
    const chart = expected.slots[k1.device].assignments.find(a => expected.slots[h1.device].assignments
      .some(other => a.chart === other.chart && a.bank === other.bank && a.channel !== other.channel));
    assert.ok(chart, 'both lamps own the same chart in separate channels');
    const area = LAYOUT.room.page ** 2;
    const rect = expected.banks[chart.bank].charts.find(c => c.id === chart.chart);
    const target = expected.offsets[chart.bank] + rect.page;
    const pixel = (rect.rect.y + 1) * LAYOUT.room.page + rect.rect.x + 1;
    const otherChannel = 1 - chart.channel;
    const untouched = Array.from({length: area}, (_, index) => index).find(index => {
      const x = index % LAYOUT.room.page, y = Math.floor(index / LAYOUT.room.page);
      return expected.banks[chart.bank].charts.filter(c => c.page === rect.page).every(({rect: r}) =>
        x < r.x - 2 || y < r.y - 2 || x >= r.x + r.w + 2 || y >= r.y + r.h + 2);
    });
    assert.notEqual(untouched, undefined);
    const entry = old.lights[h1.device], oldPages = [...entry.pages];
    const moved = new Map(oldPages.map((page, i) => [page, old.pages + i]));
    await server.api(path + '/lease', {method: 'POST', body: JSON.stringify({owner: 'other-desk', action: 'acquire'})});
    const headers = {'X-Bake-Owner': 'other-desk'};
    for (const [page, source] of moved) {
      const data = server.pages.get(`${key}/${page}`).slice();
      if (page === target) {
        data[otherChannel * area + pixel] = 177;
        data[otherChannel * area + untouched] = 123;
      }
      const saved = await (await server.api(`${path}/${source}.png`, {method: 'POST', headers, body: data})).json();
      old.pageIntegrity[source] = {size: data.length, digest: saved.digest};
    }
    old.pages += oldPages.length;
    entry.pages = oldPages.map(page => moved.get(page)); entry.page = entry.pages[0];
    delete old.lights[k1.device];
    await server.api(path + '/lease', {method: 'POST', body: JSON.stringify({owner: 'other-desk', action: 'release'})});
    FILL.value = .35;
    const start = server.calls.length, baker = makeBaker(ctx, server, lights, {codec, unattended});
    assert.equal(await baker.bakeNext(), k1.device);
    if (unattended) await bakeAll(baker);
    const bytes = server.pages.get(`${key}/${target}`);
    assert.ok(bytes[chart.channel * area + pixel] > 40, "the new lamp's channel survives the move");
    assert.equal(bytes[otherChannel * area + untouched], 123, 'the base comes from the moved source');
    if (!unattended) assert.equal(bytes[otherChannel * area + pixel], 177, "the untouched channel came from the moved source");
    const calls = server.calls.slice(start);
    const firstUpload = calls.findIndex(call => call.method === 'POST' && call.path.endsWith('.png'));
    for (const source of moved.values())
      assert.ok(calls.slice(0, firstUpload).some(call => call.full && call.path === `${path}/${source}.png`));
  }
});

check('encoder pool replaces a crashed worker', async () => {
  const {workerCodec} = await import(file('static/twin/bake/worker_codec.js'));
  const workers = [];
  Object.defineProperty(globalThis, 'navigator', {configurable: true, value: {hardwareConcurrency: 8}});
  globalThis.Worker = class {
    constructor() { workers.push(this); this.messages = []; }
    postMessage(data) { this.messages.push(data); }
    terminate() { this.terminated = true; }
    reply() {
      for (const {id, kind} of this.messages.splice(0)) this.onmessage({data: {id, result: kind}});
    }
  };
  const codec = workerCodec();
  const reading = [codec.decode(new Uint8Array()), codec.transcode(new Uint8Array(), 'rgba')];
  assert.equal(workers.length, 1);
  const pending = Array.from({length: 4}, () => codec.encode({}));
  assert.equal(workers.length, 5);
  const died = assert.rejects(pending[0], /crashed/);
  workers[1].onerror({message: 'crashed'});
  await died;
  const next = codec.encode({});
  assert.equal(workers.length, 6);
  for (const worker of workers) if (!worker.terminated) worker.reply();
  assert.deepEqual(await Promise.all(reading), ['decode', 'transcode']);
  assert.deepEqual(await Promise.all([...pending.slice(1), next]), Array(4).fill('encode'));
  codec.stopEncoders();
  assert.equal(workers[0].terminated, undefined);
  assert.ok(workers.slice(1).every(worker => worker.terminated));
  codec.stop();
  assert.ok(workers.every(worker => worker.terminated));
});
"""


if __name__ == '__main__':
    start, remaining = fixture.DRIVER.split("check(", 1)
    _, finish = remaining.split("const only =", 1)
    fixture.DRIVER = start + CHECKS + "\nconst only =" + finish.replace(
        "String(error && error.message || error).split('\\n')[0].slice(0, 600)", "String(error.stack || error).slice(0, 1800)")
    sys.exit(fixture.run(sys.argv[1] if len(sys.argv) > 1 else None))
