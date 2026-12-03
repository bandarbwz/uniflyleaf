// Local artifact preparation/verification only: no network, provisioning, credentials or deployment.
import {readFile,writeFile,cp,mkdir,realpath,lstat,readdir} from "node:fs/promises";
import {resolve,dirname,relative,isAbsolute,join} from "node:path";
import {fileURLToPath} from "node:url";
import {validateRuntimeConfig} from "../web/auth/runtime-config.js";
const repository=resolve(dirname(fileURLToPath(import.meta.url)),"..");
async function auditTree(directory){
 for(const entry of await readdir(directory,{withFileTypes:true})){
  if(entry.name.startsWith('.')||['node_modules','tests'].includes(entry.name)||/\.(key|pem|p12|pfx|sqlite|db)$/i.test(entry.name)||entry.isSymbolicLink())throw Error('Unapproved private file, project link or symlink in artifact.');
  if(entry.isDirectory())await auditTree(join(directory,entry.name));
 }
}
async function readArtifact(directory){
 await auditTree(directory);
 const source=await readFile(join(directory,'auth/deployment-config.js'),'utf8');
 if(!source.startsWith('export default ')||!source.trimEnd().endsWith(';'))throw Error('Artifact configuration is missing or executable.');
 const config=validateRuntimeConfig(JSON.parse(source.slice('export default '.length).trim().slice(0,-1)));
 if(config.environment!=='staging')throw Error('Only a staging artifact may be verified.');
 const routing=JSON.parse(await readFile(join(directory,'vercel.json'),'utf8'));
 const api=routing.rewrites?.filter(r=>r.source==='/api/:path*');
 if(api?.length!==1||api[0].destination!==config.apiOrigin+'/api/:path*')throw Error('Mixed staging API rewrite.');
 const meta=JSON.parse(await readFile(join(directory,'STAGING-MANIFEST.json'),'utf8'));
 if(meta.environment!=='staging'||meta.siteOrigin!==config.siteOrigin||meta.supabaseUrl!==config.supabaseUrl||meta.apiOrigin!==config.apiOrigin||meta.storageKey!==config.storageKey)throw Error('Artifact manifest mismatch.');
 return config;
}
export async function verify(directory){return readArtifact(await realpath(directory))}
export async function prepare(configFile,output,{source=join(repository,'web')}={}){
 const config=validateRuntimeConfig(JSON.parse(await readFile(configFile,'utf8')));
 if(config.environment!=='staging')throw Error('Staging configuration is required.');
 const parent=await realpath(dirname(resolve(output))),dest=join(parent,resolve(output).split('/').at(-1));
 const inside=relative(repository,dest);if(!inside||(!inside.startsWith('..')&&!isAbsolute(inside)))throw Error('Output must be outside the project; production files must not be overwritten.');
 try{await lstat(dest);throw Error('Output already exists. Use a new private directory.')}catch(e){if(e.code!=='ENOENT')throw e}
 await mkdir(dest,{mode:0o700});
 await cp(source,dest,{recursive:true,filter:async p=>{const n=p.split('/').at(-1);if(n.startsWith('.')||['node_modules','tests'].includes(n)||/\.(key|pem|p12|pfx|sqlite|db)$/i.test(n))return false;if((await lstat(p)).isSymbolicLink())throw Error('Symlinks cannot enter a staging artifact.');return true}});
 const routing=JSON.parse(await readFile(join(dest,'vercel.json'),'utf8'));
 routing.rewrites=routing.rewrites.map(r=>r.source==='/api/:path*'?{...r,destination:config.apiOrigin+'/api/:path*'}:r);
 routing.headers=[...(routing.headers||[]),{source:'/:path*',headers:[{key:'X-Robots-Tag',value:'noindex, nofollow, noarchive'}]}];
 await writeFile(join(dest,'vercel.json'),JSON.stringify(routing,null,2)+'\n');
 await writeFile(join(dest,'auth/deployment-config.js'),'export default '+JSON.stringify(config,null,2)+';\n');
 const manifest={environment:'staging',siteOrigin:config.siteOrigin,supabaseUrl:config.supabaseUrl,apiOrigin:config.apiOrigin,storageKey:config.storageKey};
 await writeFile(join(dest,'STAGING-MANIFEST.json'),JSON.stringify(manifest,null,2)+'\n');
 await writeFile(join(dest,'STAGING-SETUP.md'),'# Staging only — not provisioned or deployed\n\nSupabase Site URL: '+config.siteOrigin+'\n\nAllowed redirect URLs:\n'+config.authRedirectUrls.map(v=>'- '+v).join('\n')+'\n\nGoogle test-client callback: '+config.supabaseUrl+'/auth/v1/callback\n\nBackend environment names: UNIFLYLEAF_ENVIRONMENT=staging; UNIFLYLEAF_STAGING_PROJECT_REF (matching project); UNIFLYLEAF_STAGING_SITE_ORIGIN; SUPABASE_URL; SUPABASE_PUBLISHABLE_KEY; ACCOUNT_DELETION_ORIGINS and GUEST_ALLOWED_ORIGINS (this staging origin only). ACCOUNT_DELETION_ENABLED remains false. No administrative secret is generated or installed. Database deletion activation remains disabled. Configure only after separate owner approval.\n');
 await verify(dest);return manifest;
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const args=process.argv.slice(2);
 try{
  if(args[0]==='--verify'&&args.length===2){await verify(args[1]);console.log('Staging artifact verified: isolated Auth/API/callback/storage configuration. No network requests made.')}
  else if(args.length===4&&args[0]==='--config'&&args[2]==='--output'){await prepare(args[1],args[3]);console.log('Private local staging artifact prepared and verified. Nothing deployed.')}
  else throw Error('Use --config FILE --output NEW_PRIVATE_DIRECTORY, or --verify DIRECTORY.');
 }catch{console.error('Staging configuration rejected. Check unresolved placeholders, production/mixed destinations, origins, namespace and output path. No deployment performed.');process.exitCode=1}
}
