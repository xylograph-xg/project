import { Buffer } from 'node:buffer';
import { expect, it } from 'vitest';
import { withPngDpi } from './export';

// A complete 1 × 1 PNG without a pHYs chunk.
const encoded = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=';

it('inserts physical pixel size before IDAT and replaces it when the DPI changes', async () => {
  const source = Uint8Array.from(Buffer.from(encoded, 'base64'));
  const png = new Blob([source], { type: 'image/png' });
  const first = await withPngDpi(png, 150);
  const second = await withPngDpi(first, 600);
  for (const [result, ppm, crc] of [[first, 5906, 0x679fd252], [second, 23622, 0x14944341]] as const) {
    const bytes = new Uint8Array(await result.arrayBuffer());
    const header = new DataView(bytes.buffer, 33, 21);
    expect(bytes.length).toBe(source.length + 21);
    expect(bytes.slice(0, 33)).toEqual(source.slice(0, 33));
    expect(header.getUint32(0)).toBe(9);
    expect(new TextDecoder().decode(bytes.slice(37, 41))).toBe('pHYs');
    expect([header.getUint32(8), header.getUint32(12), header.getUint8(16)]).toEqual([ppm, ppm, 1]);
    expect(header.getUint32(17)).toBe(crc);
    expect(bytes.slice(54)).toEqual(source.slice(33));
  }
});
