import {createWorker, OEM} from "tesseract.js";

const maxSide = 2304;
const maxText = 16_000;
const files = "/pilot/ocr-assets/v1";

async function scaledImage(image: Blob): Promise<Blob> {
  const decoded = await createImageBitmap(image);
  try {
    if (!decoded.width || !decoded.height) throw Error("The image could not be opened.");
    const scale = Math.min(1, maxSide / Math.max(decoded.width, decoded.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(decoded.width * scale));
    canvas.height = Math.max(1, Math.round(decoded.height * scale));
    const context = canvas.getContext("2d");
    if (!context) throw Error("Image decoding is unavailable in this browser.");
    context.fillStyle = "#fff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(decoded, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve, reject) =>
      canvas.toBlob(data => data ? resolve(data) : reject(Error("The image could not be prepared.")), "image/png"));
  } finally {
    decoded.close();
  }
}

export async function readImageText(image: Blob): Promise<string> {
  if (!["image/png", "image/jpeg"].includes(image.type) || !image.size)
    throw Error("Choose a readable PNG or JPEG image.");
  const input = await scaledImage(image);
  // Only static OCR assets are fetched, all from this site. Input goes to an
  // on-device worker and neither the original nor the resulting text is sent away.
  const worker = await createWorker(["eng", "msa", "ara"], OEM.LSTM_ONLY, {
    workerPath: files + "/worker.min.js",
    corePath: files,
    langPath: files,
    workerBlobURL: false,
    cacheMethod: "none",
    legacyCore: false,
    legacyLang: false,
  });
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const result = await Promise.race([
      worker.recognize(input),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(Error("Image reading took too long. Try a sharper image or enter the text.")), 75_000);
      }),
    ]);
    const text = result.data.text.replaceAll("\0", "").trim();
    if (!text) throw Error("No readable text was found. Enter a verified caption or transcript if needed.");
    if (text.length > maxText) throw Error("The image has too much text for one source. Split it into smaller images.");
    return text;
  } finally {
    if (timer) clearTimeout(timer);
    await worker.terminate();
  }
}
