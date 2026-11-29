const {build} = require("esbuild");
const {copyFile, mkdir} = require("node:fs/promises");
const {join} = require("node:path");

module.exports = async function buildPilotOcr(chat, pilot) {
  const output = join(pilot, "ocr-assets", "v1");
  const modules = join(chat, "node_modules");
  const core = join(modules, "tesseract.js-core");
  await mkdir(output, {recursive:true});
  const files = [
    [join(modules, "tesseract.js", "dist", "worker.min.js"), "worker.min.js"],
    [join(modules, "tesseract.js", "LICENSE.md"), "tesseract-LICENSE.md"],
    [join(core, "LICENSE"), "tesseract-core-LICENSE"],
    ...["tesseract-core-lstm", "tesseract-core-simd-lstm", "tesseract-core-relaxedsimd-lstm"].flatMap(name =>
      [".wasm.js", ".wasm"].map(ext => [join(core, name + ext), name + ext])),
    ...["eng", "msa", "ara"].map(lang => [
      join(modules, "@tesseract.js-data", lang, "4.0.0_best_int", lang + ".traineddata.gz"),
      lang + ".traineddata.gz",
    ]),
  ];
  await Promise.all([
    ...files.map(([from,to])=>copyFile(from,join(output,to))),
    build({absWorkingDir:chat,entryPoints:["src/pilot/BrowserImageOCR.ts"],
           bundle:true, minify:true, format:"esm", legalComments:"linked", outfile:join(output,"ocr-image.js")}),
  ]);
};
