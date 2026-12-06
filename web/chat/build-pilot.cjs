const { build } = require("esbuild");
const buildPilotOcr = require("./build-pilot-ocr.cjs");
const { join, resolve } = require("node:path");
const { mkdir, readFile, writeFile, copyFile } = require("node:fs/promises");

const root = resolve(__dirname, "..");
const pilot = join(root, "pilot");
const hosted = join(pilot, "hosted-assets");
const preview = join(root, "chat", "preview-assets");
const sources = join(root, "chat", "src", "pilot");
const accountPages = {
  login: "sign-in", register: "sign-up", "verify-registration": "verify-email",
  recover: "reset-password", "reset-password": "create-new-password",
};

function replaceOnce(template, text, next) {
  if (template.split(text).length !== 2) throw Error("The shared Pilot template changed.");
  return template.replace(text, next);
}

async function main() {
  const demoVendor = join(root, "demo", "vendor");
  const buildDemo = await readFile(join(root,"demo","index.html")).then(()=>true,()=>false);
  await Promise.all([mkdir(hosted, {recursive:true}), mkdir(preview, {recursive:true}),
    ...(buildDemo ? [mkdir(demoVendor,{recursive:true})] : [])]);
  let shell = await readFile(join(sources, "index.html"), "utf8");
  shell = replaceOnce(shell, 'src="/pilot/pilot.js"', 'src="/auth/pilot-hosted-workspace.js"');
  shell = replaceOnce(shell, "<title>UniFlyleaf · Local pilot</title>", "<title>UniFlyleaf · University workspace</title>");
  await writeFile(join(hosted, "workspace.html"), shell);
  for (const [path, template] of Object.entries(accountPages)) {
    let page = await readFile(join(root, "auth", template, "index.html"), "utf8");
    for (const [original, replacement] of Object.entries({
      '<body data-page=': '<body data-pilot-hosted="true" data-page=',
      '../../appearance.css':'/appearance.css', '../auth.css':'/auth/auth.css',
      '../motion.js':'/auth/motion.js', '../account.js':'/auth/account.js',
      '../assets/uniflyleaf-logo.png':'/auth/assets/uniflyleaf-logo.png',
    })) page = replaceOnce(page, original, replacement);
    await writeFile(join(hosted, path + ".html"), page);
  }
  if (buildDemo) {
    const demoShell=replaceOnce(shell,'src="/auth/pilot-hosted-workspace.js"','src="/demo/workspace-entry.mjs"')
      .replace('<title>UniFlyleaf · University workspace</title>',
        '<meta name="robots" content="noindex,nofollow,noarchive"><title>City University demo · UniFlyleaf</title>');
    await writeFile(join(hosted,"demo-workspace.html"),demoShell);
    const pdfBuild = join(__dirname, "node_modules", "pdfjs-dist", "build");
    await Promise.all(["pdf.mjs", "pdf.worker.mjs"].map(name => copyFile(join(pdfBuild,name),join(demoVendor,name))));
  }
  await Promise.all([
    buildPilotOcr(__dirname, pilot),
    copyFile(join(sources, "pilot.css"), join(pilot, "pilot.css")),
    build({absWorkingDir:__dirname, entryPoints:["src/pilot/PilotWorkspace.tsx"],
           bundle:true, jsx:"automatic", minify:true, outfile:join(pilot, "pilot.js")}),
    build({absWorkingDir:__dirname, entryPoints:["src/lib/pdf-viewer.ts"],
           bundle:true, minify:true, format:"esm", legalComments:"linked", outfile:join(preview, "pdf-viewer.js")}),
    copyFile(join(__dirname, "node_modules", "pdfjs-dist", "build", "pdf.worker.min.mjs"),
             join(preview, "pdf.worker.min.mjs")),
    copyFile(join(__dirname, "node_modules", "pdfjs-dist", "LICENSE"), join(preview, "pdfjs-LICENSE.txt")),
  ]);
}

main().catch(error => {console.error(error); process.exitCode = 1;});
