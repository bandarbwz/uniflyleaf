import {useEffect, useState} from "react";

const maxBytes = 2 * 1024 * 1024;
const maxPixels = 4_000_000;
const maxSide = 4096;
type Bounds = {x: number; y: number; width: number; height: number};

function acceptableSize(width: number, height: number) {
  return width > 0 && height > 0 && width <= maxSide && height <= maxSide && width * height <= maxPixels;
}

export function logoDimensions(bytes: Uint8Array, type: string) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (type === "image/png" && bytes.length >= 33 && view.getUint32(0) === 0x89504e47 &&
      view.getUint32(4) === 0x0d0a1a0a && view.getUint32(8) === 13 && view.getUint32(12) === 0x49484452) {
    return {width: view.getUint32(16), height: view.getUint32(20)};
  }
  if (type !== "image/jpeg" || bytes.length < 4 || view.getUint16(0) !== 0xffd8) return null;
  let offset = 2;
  while (offset + 4 <= bytes.length && bytes[offset++] === 0xff) {
    while (bytes[offset] === 0xff) offset++;
    if (offset + 3 > bytes.length) return null;
    const marker = bytes[offset++];
    if (marker === 0xda || marker === 0xd9 || marker === 0x00) return null;
    const size = view.getUint16(offset);
    if (size < 2 || offset + size > bytes.length) return null;
    if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker) && size >= 8) {
      return {width: view.getUint16(offset + 5), height: view.getUint16(offset + 3)};
    }
    offset += size;
  }
  return null;
}

// Work only on a presentation copy from Canvas. An image with existing transparency
// is already cut out and may contain opaque white artwork right at its silhouette.
export function normalizeLogoPixels(pixels: Uint8ClampedArray, width: number, height: number): Bounds | null {
  if (!Number.isInteger(width) || !Number.isInteger(height) || !acceptableSize(width, height) ||
      pixels.length !== width * height * 4) return null;
  const size = width * height;
  const hasAlpha = pixels.some((value, index) => index % 4 === 3 && value < 255);
  let removed: Uint8Array | undefined;
  if (!hasAlpha && width >= 16 && height >= 16) {
    const white = (point: number) => {
      const offset = point * 4;
      const minimum = Math.min(pixels[offset], pixels[offset + 1], pixels[offset + 2]);
      const maximum = Math.max(pixels[offset], pixels[offset + 1], pixels[offset + 2]);
      return minimum >= 244 && maximum - minimum <= 8;
    };
    // All four edges must be consistently near-white, with clean corners. Images
    // whose artwork reaches an edge or whose enclosure is uncertain keep the original.
    const perimeter = [];
    for (let x = 0; x < width; x++) perimeter.push(x, (height - 1) * width + x);
    for (let y = 1; y < height - 1; y++) perimeter.push(y * width, y * width + width - 1);
    if (perimeter.every(white)) {
      let ink = 0;
      for (let point = 0; point < size; point++) if (!white(point)) ink++;
      if (ink >= size * .01) {
        const marked = new Uint8Array(size);
        const queue = new Uint32Array(size);
        let head = 0, tail = 0;
        function enqueue(point: number) {
          if (marked[point] || !white(point)) return;
          marked[point] = 1;
          queue[tail++] = point;
        }
        perimeter.forEach(enqueue);
        while (head < tail) {
          const point = queue[head++];
          const x = point % width;
          if (x) enqueue(point - 1);
          if (x < width - 1) enqueue(point + 1);
          if (point >= width) enqueue(point - width);
          if (point < size - width) enqueue(point + width);
        }
        // Preserve enclosed white regions. Leave near-solid images and images with
        // little removable area alone rather than guessing at their background.
        if (tail >= size * .15 && tail <= size * .99) removed = marked;
      }
    }
  }
  let left = width, right = -1, top = height, bottom = -1;
  for (let point = 0; point < size; point++) {
    if (removed?.[point] || pixels[point * 4 + 3] === 0) continue;
    const x = point % width;
    const y = Math.floor(point / width);
    left = Math.min(left, x); right = Math.max(right, x);
    top = Math.min(top, y); bottom = Math.max(bottom, y);
  }
  if (right < left || bottom < top || (!removed && left === 0 && top === 0 &&
      right === width - 1 && bottom === height - 1)) return null;
  if (removed) {
    for (let point = 0; point < size; point++) {
      if (removed[point]) pixels[point * 4 + 3] = 0;
    }
  }
  return {x: left, y: top, width: right - left + 1, height: bottom - top + 1};
}

async function presentationBlob(source: string, signal: AbortSignal): Promise<Blob | null> {
  if (typeof createImageBitmap !== "function") return null;
  const blob = await fetch(source, {signal}).then(response => response.blob());
  if (blob.size > maxBytes || signal.aborted) return null;
  const dimensions = logoDimensions(new Uint8Array(await blob.arrayBuffer()), blob.type);
  if (!dimensions || !acceptableSize(dimensions.width, dimensions.height) || signal.aborted) return null;

  const bitmap = await createImageBitmap(blob);
  try {
    const {width, height} = bitmap;
    if (signal.aborted || !acceptableSize(width, height)) return null;
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d", {willReadFrequently: true});
    if (!context) return null;
    context.drawImage(bitmap, 0, 0);
    const data = context.getImageData(0, 0, width, height);
    const crop = normalizeLogoPixels(data.data, width, height);
    if (!crop || signal.aborted) return null;
    canvas.width = crop.width;
    canvas.height = crop.height;
    context.putImageData(data, -crop.x, -crop.y, crop.x, crop.y, crop.width, crop.height);
    return await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
  } finally {
    bitmap.close();
  }
}

export function usePresentedUniversityLogo(source: string | null) {
  const [result, setResult] = useState<{source: string; url: string} | null>(null);
  useEffect(() => {
    if (!source?.startsWith("blob:")) return;
    const controller = new AbortController();
    let derivative: string | undefined;
    async function prepare(original: string) {
      const blob = await presentationBlob(original, controller.signal).catch(() => null);
      if (controller.signal.aborted) return;
      if (blob) derivative = URL.createObjectURL(blob);
      setResult({source: original, url: derivative ?? original});
    }
    void prepare(source);
    return () => {
      controller.abort();
      if (derivative) URL.revokeObjectURL(derivative);
    };
  }, [source]);
  if (!source?.startsWith("blob:")) return source;
  return result?.source === source ? result.url : null;
}
