// Load the website's existing Supabase session, including its storage preferences.
type Identity = { email?: string; user_metadata?: { full_name?: string; name?: string } };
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
  const {data,error} = await (await client()).getSession();
  if(error) throw error;
  return data.session;
}
export type Profile = {name:string; university:string; photo?:string|null};
export type Quota = {used:number; limit:number; remaining:number; resets_at:string};
export async function request<T>(path:string, body?:object):Promise<T>{
  const current=await session();
  if(!current) throw Error("Sign in to view your account.");
  const response=await fetch("/api/"+path,{method:body?"POST":"GET",headers:{Authorization:"Bearer "+current.access_token,...(body?{"Content-Type":"application/json"}:{})},body:body?JSON.stringify(body):undefined,cache:"no-store"});
  if(!response.ok || !response.headers.get("content-type")?.includes("application/json"))throw Error("Account service unavailable. Try again later.");
  return response.json();
}
export const readProfile=()=>request<Profile>("profile");
export const saveName=(name:string,university:string)=>request<Profile>("profile",{name,university});
export const readQuota=async ()=>(await request<{quota:Quota}>("quota")).quota;
export async function resetPassword(email:string){
 const redirectTo=new URL("../auth/?flow=recovery",document.baseURI).href;
 const {error}=await (await client()).resetPasswordForEmail(email,{redirectTo});
 if(error)throw error;
 sessionStorage.setItem("uniflyleaf.email",email);
 sessionStorage.setItem("uniflyleaf.flow","recovery");
}

export async function signOut(){
 const {error}=await (await client()).signOut({scope:"local"});
 if(error)throw error;
 sessionStorage.removeItem("uniflyleaf.intent");
 location.replace(new URL("../landing/",document.baseURI).href);
}
