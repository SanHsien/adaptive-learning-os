// Validate and decompress ZIP entries before exposing them to the Word parser.
const MAX_ENTRY = 16 * 1024 * 1024;
const MAX_TOTAL = 32 * 1024 * 1024;
const MAX_ENTRIES = 1024;

export async function openBoundedDocx(buffer, signal) {
  const data = new Uint8Array(buffer);
  const view = new DataView(buffer);
  const u16 = offset => view.getUint16(offset, true);
  const u32 = offset => view.getUint32(offset, true);
  const fail = () => { throw new Error('DOCX ZIP 格式無效或超出安全限制'); };
  let end = data.length - 22;
  while (end >= Math.max(0, data.length - 65557) &&
    (u32(end) !== 0x06054b50 || end + 22 + u16(end + 20) !== data.length)) end--;
  if (end < Math.max(0, data.length - 65557)) fail();
  const count = u16(end + 10);
  const central = u32(end + 16);
  if (u16(end + 4) || u16(end + 6) || u16(end + 8) !== count ||
    !count || count > MAX_ENTRIES || central + u32(end + 12) !== end) fail();
  const entries = new Map();
  const decoder = new TextDecoder('utf-8', {fatal: true});
  let offset = central;
  let total = 0;
  for (let i = 0; i < count; i++) {
    signal?.throwIfAborted();
    if (offset + 46 > end || u32(offset) !== 0x02014b50) fail();
    const flags = u16(offset + 8);
    const method = u16(offset + 10);
    const compressed = u32(offset + 20);
    const size = u32(offset + 24);
    const nameLength = u16(offset + 28);
    const next = offset + 46 + nameLength + u16(offset + 30) + u16(offset + 32);
    const local = u32(offset + 42);
    if (next > end || !nameLength || u16(offset + 34) ||
      flags & ~0x080e || ![0, 8].includes(method) || size > MAX_ENTRY ||
      total + size > MAX_TOTAL || local + 30 > central ||
      u32(local) !== 0x04034b50 || u16(local + 6) !== flags ||
      u16(local + 8) !== method || u16(local + 26) !== nameLength) fail();
    const name = decoder.decode(data.subarray(offset + 46, offset + 46 + nameLength));
    const start = local + 30 + nameLength + u16(local + 28);
    if (start + compressed > central ||
      decoder.decode(data.subarray(local + 30, local + 30 + nameLength)) !== name ||
      name.startsWith('/') || name.includes('\\') || name.includes('\0') ||
      name.split('/').some(part => part === '..' || part === '.') ||
      entries.has(name)) fail();
    if (!(flags & 8) && (u32(local + 18) !== compressed || u32(local + 22) !== size)) fail();
    const input = data.subarray(start, start + compressed);
    let output;
    if (method === 0) {
      if (compressed !== size) fail();
      output = input.slice();
    } else {
      const reader = new Blob([input]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
      const chunks = [];
      let actual = 0;
      const abort = () => { void reader.cancel().catch(() => {}); };
      signal?.addEventListener('abort', abort, {once: true});
      try {
        while (true) {
          signal?.throwIfAborted();
          const {done, value} = await reader.read();
          signal?.throwIfAborted();
          if (done) break;
          actual += value.length;
          if (actual > size || total + actual > MAX_TOTAL) fail();
          chunks.push(value);
        }
        if (actual !== size) fail();
        output = new Uint8Array(actual);
        let position = 0;
        for (const chunk of chunks) { output.set(chunk, position); position += chunk.length; }
      } finally {
        signal?.removeEventListener('abort', abort);
        await reader.cancel();
      }
    }
    if (crc32(output) !== u32(offset + 16)) fail();
    entries.set(name, output);
    total += output.length;
    offset = next;
  }
  if (offset !== end || !entries.has('word/document.xml')) fail();
  return storeZip(entries);
}

// Rebuild a canonical uncompressed ZIP. Mammoth never receives the original
// compressed stream or its untrusted headers.
function storeZip(entries) {
  const encoder = new TextEncoder();
  const files = [...entries].map(([name, bytes]) => ({
    name: encoder.encode(name), bytes, crc: crc32(bytes)
  }));
  const localSize = files.reduce((n, file) => n + 30 + file.name.length + file.bytes.length, 0);
  const centralSize = files.reduce((n, file) => n + 46 + file.name.length, 0);
  const result = new Uint8Array(localSize + centralSize + 22);
  const view = new DataView(result.buffer);
  const u16 = (offset, value) => view.setUint16(offset, value, true);
  const u32 = (offset, value) => view.setUint32(offset, value, true);
  let local = 0;
  let central = localSize;
  for (const file of files) {
    const {name, bytes, crc} = file;
    u32(local, 0x04034b50);
    u16(local + 4, 20);
    u16(local + 6, 0x0800);
    u32(local + 14, crc);
    u32(local + 18, bytes.length);
    u32(local + 22, bytes.length);
    u16(local + 26, name.length);
    result.set(name, local + 30);
    result.set(bytes, local + 30 + name.length);
    u32(central, 0x02014b50);
    u16(central + 4, 20);
    u16(central + 6, 20);
    u16(central + 8, 0x0800);
    u32(central + 16, crc);
    u32(central + 20, bytes.length);
    u32(central + 24, bytes.length);
    u16(central + 28, name.length);
    u32(central + 42, local);
    result.set(name, central + 46);
    local += 30 + name.length + bytes.length;
    central += 46 + name.length;
  }
  u32(central, 0x06054b50);
  u16(central + 8, files.length);
  u16(central + 10, files.length);
  u32(central + 12, centralSize);
  u32(central + 16, localSize);
  return result.buffer;
}

const crcTable = Uint32Array.from({length: 256}, (_, index) => {
  let value = index;
  for (let bit = 0; bit < 8; bit++) value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0);
  return value;
});

function crc32(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) crc = (crc >>> 8) ^ crcTable[(crc ^ byte) & 255];
  return (crc ^ 0xffffffff) >>> 0;
}