import production from "./production-defaults.js";
const fields=["environment","supabaseUrl","publishableKey","apiOrigin","siteOrigin","allowedOrigins","authRedirectUrls","storageKey"];
function origin(value){const u=new URL(value);if(u.username||u.password||u.origin!==value||!(u.protocol==="https:"||(u.protocol==="http:"&&["localhost","127.0.0.1","[::1]"].includes(u.hostname))))throw Error("Invalid deployment origin.");return u.origin}
export function validateRuntimeConfig(config,currentOrigin){
 if(!config||Object.keys(config).sort().join()!==[...fields].sort().join())throw Error("Incomplete deployment configuration.");
 if(!["production","staging"].includes(config.environment)||fields.filter(k=>!["allowedOrigins","authRedirectUrls"].includes(k)).some(k=>typeof config[k]!=="string"||!config[k]||/[<>]/.test(config[k])))throw Error("Unresolved deployment configuration.");
 const database=new URL(config.supabaseUrl),project=/^([a-z0-9]{20})\.supabase\.co$/.exec(database.hostname)?.[1];
 if(database.protocol!=="https:"||database.origin!==config.supabaseUrl||!project||database.username||database.password)throw Error("Invalid Supabase project origin.");
 if(config.storageKey!==`sb-${project}-auth-token`)throw Error("Mixed SDK storage namespace.");
 if(!/^sb_publishable_[A-Za-z0-9_-]{10,}$/.test(config.publishableKey)){
  try{const body=JSON.parse(atob(config.publishableKey.split('.')[1].replace(/-/g,'+').replace(/_/g,'/')));if(body.role!=="anon"||body.ref!==project)throw Error()}catch{throw Error("Only a matching public publishable/anon key is permitted.")}
 }
 origin(config.siteOrigin);origin(config.apiOrigin);
 if(!Array.isArray(config.allowedOrigins)||!Array.isArray(config.authRedirectUrls)||!config.allowedOrigins.length||!config.allowedOrigins.includes(config.siteOrigin))throw Error("Missing allowed origins.");
 config.allowedOrigins.forEach(origin);
 const expected=config.allowedOrigins.flatMap(o=>[o+'/auth/',o+'/auth/?flow=recovery']).sort();
 if([...config.authRedirectUrls].sort().join()!==expected.join())throw Error("Mixed OAuth callback allowlist.");
 if(config.environment==="production"){
  if(JSON.stringify(Object.fromEntries(fields.map(k=>[k,config[k]])))!==JSON.stringify(production))throw Error("Production configuration must remain unchanged.");
 }else{
  const reserved=new Set([...production.allowedOrigins,production.apiOrigin,production.supabaseUrl]);
  if(config.allowedOrigins.length!==1||[config.siteOrigin,config.apiOrigin,config.supabaseUrl].some(o=>reserved.has(o))||config.publishableKey===production.publishableKey)throw Error("Staging cannot use production destinations or credentials.");
 }
 if(currentOrigin!==undefined&&!config.allowedOrigins.includes(currentOrigin))throw Error("This deployment is not approved for this origin. No Auth client was started.");
 return Object.freeze({...config,allowedOrigins:Object.freeze([...config.allowedOrigins]),authRedirectUrls:Object.freeze([...config.authRedirectUrls])});
}
export function validateAuthRedirect(config,value){if(typeof value!=="string"||!config.authRedirectUrls.includes(value))throw Error("Authentication redirect is outside this deployment.");return value}
export function guardAuthRedirects(auth,config){
 for(const [method,get] of [["signInWithOAuth",args=>args.options?.redirectTo],["signUp",args=>args.options?.emailRedirectTo],["resend",args=>args.options?.emailRedirectTo],["resetPasswordForEmail",(_email,opts)=>opts?.redirectTo]]){
  const original=auth[method].bind(auth);
  auth[method]=(...args)=>{const target=get(...args);if(target!==undefined||config.environment==="staging")validateAuthRedirect(config,target);return original(...args)};
 }
 return auth;
}

// Read-only handshake binds the proxy destination to the expected staging project BEFORE Auth.
export async function verifyStagingBackend(config,fetcher=globalThis.fetch){
 if(config.environment!=="staging")return;
 const response=await fetcher('/api/deployment',{method:'GET',credentials:'omit',cache:'no-store',signal:AbortSignal.timeout(10000)});
 if(!response.ok)throw Error('Staging backend identity could not be verified. No Auth client was started.');
 const value=await response.json(),expected=new URL(config.supabaseUrl).hostname.split('.')[0];
 if(value.environment!=='staging'||value.project_ref!==expected)throw Error('Mixed staging backend identity. No Auth client was started.');
}
