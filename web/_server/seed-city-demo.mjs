import {createHash} from "node:crypto";
import {readFile,rm,stat} from "node:fs/promises";
import {join} from "node:path";
import {get,put} from "@vercel/blob";

const folder=join(process.cwd(),"_server","city-demo-seed");
const pathPrefix="city-demo-v1/seed/";
const valid=/^(?:city-(?:local|international)\.pdf|(?:examination-rechecking|foit-add-drop|foit-heads-of-programme|mobile-app-competition)\.(?:jpeg|png))$/;
const digest=blob=>createHash("sha256").update(blob).digest("hex");

async function seed() {
  const exists=await stat(folder).then(s=>s.isDirectory(),()=>false);
  if (!exists) {
    if (process.env.CITY_DEMO_SEED==="required") throw Error("The approved demo copies were not included in the build.");
    return;
  }
  if (process.env.CITY_DEMO_SEED!=="required" || process.env.VERCEL_ENV!=="production")
    throw Error("The approved demo copies must only be deployed in the prepared production build.");
  if (!process.env.BLOB_READ_WRITE_TOKEN) throw Error("The private demo store is not attached to this build.");
  const manifest=await readFile(join(folder,"manifest.json"));
  const rows=JSON.parse(manifest);
  if (!Array.isArray(rows) || rows.length!==6) throw Error("Expected six approved demo sources.");
  const used=new Set();
  for (const row of rows) {
    const url=new URL(row.original,"https://demo.example");
    const name=url.searchParams.get("seed");
    if (url.pathname!=="/api/city-demo" || !name || !valid.test(name) || used.has(name)) throw Error("Unexpected demo source.");
    used.add(name);
    await putIfAbsent("originals/"+name,await readFile(join(folder,"originals",name)),row.mime);
  }
  await putIfAbsent("manifest.json",manifest,"application/json");
  await rm(folder,{recursive:true});
  console.log("Seeded and verified the six approved copies in private City demo storage.");
}

async function putIfAbsent(key,bytes,contentType) {
  const file=pathPrefix+key;
  const before=await get(file,{access:"private",useCache:false});
  if (!before) await put(file,bytes,{access:"private",addRandomSuffix:false,allowOverwrite:false,contentType});
  const after=await get(file,{access:"private",useCache:false});
  if (!after || after.statusCode!==200 || digest(Buffer.from(await new Response(after.stream).arrayBuffer()))!==digest(bytes))
    throw Error("A seeded demo copy could not be verified.");
}

try {await seed();}
catch (error) {
  const message=error instanceof Error && !error.name.startsWith("Blob") ? error.message : "Private demo storage rejected the seed operation.";
  console.error(message);
  process.exitCode=1;
}
