const {build}=require("esbuild");
const {copyFileSync}=require("node:fs");
(async()=>{
 await build({entryPoints:["src/ChatWorkspace.tsx"],bundle:true,minify:true,outfile:"preview-assets/chat.js",jsx:"automatic"});
 await build({entryPoints:["src/lib/pdf-viewer.ts"],bundle:true,minify:true,format:"esm",outfile:"preview-assets/pdf-viewer.js",legalComments:"linked"});
 copyFileSync("node_modules/pdfjs-dist/build/pdf.worker.min.mjs","preview-assets/pdf.worker.min.mjs");
 await build({entryPoints:["../landing/scripts/experience.ts","../landing/scripts/about-shared.ts"],bundle:true,minify:true,outdir:"../landing/scripts/bundles",nodePaths:["node_modules"]});
 copyFileSync("node_modules/pdfjs-dist/LICENSE","preview-assets/pdfjs-LICENSE.txt");
})().catch(error=>{console.error(error);process.exitCode=1});
