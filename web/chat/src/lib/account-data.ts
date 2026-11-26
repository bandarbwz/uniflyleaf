// Load the website's existing Supabase session, including its storage preferences.
import {localPreview,previewProfile,savePreviewProfile,previewQuota} from "./preview-data";
import {ConfirmedProfiles} from "./confirmed-profile";
const profiles=new ConfirmedProfiles();
type Identity = { id:string; email?: string; user_metadata?: { full_name?: string; name?: string } };
type Session = { access_token: string; user: Identity };
type Auth = {
  signOut(options:{scope:"local"}):Promise<{error:Error|null}>;
  getSession(): Promise<{ data: { session: Session | null }; error: Error | null }>;
  resetPasswordForEmail(email: string, options: {redirectTo:string}): Promise<{error: Error | null}>;
};
async function client(): Promise<Auth> {
  const url = new URL("../auth/session.js", document.baseURI);
  return (await import(url.href)).auth;
}
export async function session() {
  if(localPreview)return {access_token:"preview-only",user:{id:"preview-student",email:"preview@example.test"}};
  const {data,error} = await (await client()).getSession();
  if(error) throw error;
  return data.session;
}
export type Profile = {name:string; university:string; photo?:string|null};
export type Quota = {used:number; limit:number; remaining:number; resets_at:string};
export async function request<T>(path:string, body?:object):Promise<T>{
  const current=await session();
  if(!current) throw Error("Sign in to view your account.");
  return requestAs<T>(current,path,body);
}
async function requestAs<T>(current:Session,path:string,body?:object):Promise<T>{
  const response=await fetch("/api/"+path,{method:body?"POST":"GET",headers:{Authorization:"Bearer "+current.access_token,...(body?{"Content-Type":"application/json"}:{})},body:body?JSON.stringify(body):undefined,cache:"no-store"});
  if(!response.ok || !response.headers.get("content-type")?.includes("application/json"))throw Error("Account service unavailable. Try again later.");
  return response.json();
}
export const cachedProfile=(owner:string)=>profiles.get(owner);
export async function readProfile(){const user=await session();if(!user)throw Error("Sign in again.");return profiles.read(user.user.id,()=>localPreview?Promise.resolve(previewProfile()):requestAs<Profile>(user,"profile"))}
export async function saveName(name:string,university:string){const user=await session();if(!user)throw Error("Sign in again.");return profiles.save(user.user.id,()=>localPreview?Promise.resolve(savePreviewProfile({name,university})):requestAs<Profile>(user,"profile",{name,university}))}
export const readQuota=async ()=>localPreview?previewQuota:(await request<{quota:Quota}>("quota")).quota;
export async function resetPassword(email:string){
 if(localPreview)throw Error("Password recovery is not available in the isolated preview.");
 const redirectTo=new URL("../auth/?flow=recovery",document.baseURI).href;
 const {error}=await (await client()).resetPasswordForEmail(email,{redirectTo});
 if(error)throw error;
 sessionStorage.setItem("uniflyleaf.email",email);
 sessionStorage.setItem("uniflyleaf.flow","recovery");
}

export async function signOut(){
 if(localPreview){profiles.clear();location.replace("../landing/");return}
 const {error}=await (await client()).signOut({scope:"local"});
 if(error)throw error;
 profiles.clear();
 sessionStorage.removeItem("uniflyleaf.deletion.oauth");
 sessionStorage.removeItem("uniflyleaf.deletion.error");
 // Preserve a confirmed deletion receipt so the operation can be recovered after sign-out.
 sessionStorage.removeItem("uniflyleaf.intent");
 sessionStorage.removeItem("uniflyleaf.export.pending");
 sessionStorage.removeItem("uniflyleaf.export.oauth");
 sessionStorage.removeItem("uniflyleaf.export.error");
 sessionStorage.removeItem("uniflyleaf.export.multipart");
 location.replace(new URL("../landing/",document.baseURI).href);
}
