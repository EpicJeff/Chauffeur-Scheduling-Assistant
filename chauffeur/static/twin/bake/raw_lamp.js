// RLS1: magic, little-endian JSON length, JSON, then one gzip member per page.
const MAGIC = [82, 76, 83, 49];
const MAX_BYTES = 16 * 1024 * 1024;

export async function inflatePatch(member, size) {
  const pixels = new Uint8Array(size * size);
  const reader = new Blob([member]).stream().pipeThrough(new DecompressionStream('gzip')).getReader();
  let offset = 0;
  try {
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      pixels.set(value, offset);
      offset += value.length;
    }
    if (offset !== pixels.length) throw new Error('Raw lamp patch has the wrong size.');
    return pixels;
  } finally { await reader.cancel().catch(() => {}); }
}

export async function encodeRawLamp(device, entry, size, rendered, checkpoint) {
  const members = new Map();
  let length = 0;
  for (const {page, bytes} of rendered) {
    await checkpoint();
    const pixels = new Uint8Array(size * size);
    for (let i = 0; i < pixels.length; i++) pixels[i] = bytes[i * 4];
    const member = await new Response(new Blob([pixels]).stream().pipeThrough(new CompressionStream('gzip'))).blob();
    length += member.size;
    if (length > MAX_BYTES) throw new Error('Raw lamp exceeds 16 MiB.');
    members.set(page, member);
  }
  const header = new TextEncoder().encode(JSON.stringify({
    device, entry, size, patches: [...members].map(([page, member]) => ({page, length: member.size}))
  }));
  const prefix = new Uint8Array(8);
  prefix.set(MAGIC);
  new DataView(prefix.buffer).setUint32(4, header.length, true);
  const body = new Blob([prefix, header, ...members.values()], {type: 'application/octet-stream'});
  if (body.size > MAX_BYTES) throw new Error('Raw lamp exceeds 16 MiB.');
  return {body, members};
}

export async function decodeRawLamp(body, device, size, checkpoint) {
  const prefix = new Uint8Array(await body.slice(0, 8).arrayBuffer());
  if (body.size > MAX_BYTES || prefix.length !== 8 || !MAGIC.every((v, i) => prefix[i] === v))
    throw new Error('Invalid raw lamp signature or size.');
  const end = 8 + new DataView(prefix.buffer).getUint32(4, true);
  if (end > body.size) throw new Error('Truncated raw lamp header.');
  const header = JSON.parse(await body.slice(8, end).text());
  if (header.device !== device || header.size !== size || !header.entry || !Array.isArray(header.patches))
    throw new Error('Raw lamp does not match the device or page size.');
  const members = new Map();
  let offset = end;
  for (const {page, length} of header.patches) {
    if (!Number.isInteger(page) || page < 0 || members.has(page) ||
        !Number.isInteger(length) || length <= 0 || offset + length > body.size)
      throw new Error('Invalid raw lamp patch.');
    await checkpoint();
    const member = body.slice(offset, offset + length);
    await inflatePatch(member, size);
    members.set(page, member);
    offset += length;
  }
  if (offset !== body.size) throw new Error('Unexpected bytes after raw lamp patches.');
  return {entry: header.entry, members};
}
