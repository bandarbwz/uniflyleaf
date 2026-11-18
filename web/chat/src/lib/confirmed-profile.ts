import type {Profile} from "./account-data";
type Entry={version:number;profile?:Profile;read?:Promise<Profile>;write?:Promise<Profile>};
// Only server-confirmed values are cached; identities never share entries.
export class ConfirmedProfiles {
 private entries=new Map<string,Entry>();
 private entry(owner:string){let entry=this.entries.get(owner);if(!entry){entry={version:0};this.entries.set(owner,entry)}return entry}
 get(owner:string){return this.entries.get(owner)?.profile}
 clear(){this.entries.clear()}
 read(owner:string,fetchProfile:()=>Promise<Profile>):Promise<Profile>{
  const entry=this.entry(owner),version=entry.version;
  if(entry.write)return entry.write;
  if(entry.read)return entry.read;
  const pending=fetchProfile().then(result=>{
   if(version===entry.version){entry.profile=result;return result}
   return entry.write??entry.profile??Promise.reject(Error("Profile changed. Reload your account."));
  }).finally(()=>{if(entry.read===pending)entry.read=undefined});
  entry.read=pending;return pending;
 }
 save(owner:string,writeProfile:()=>Promise<Profile>):Promise<Profile>{
  const entry=this.entry(owner);++entry.version;entry.read=undefined;
  const version=entry.version;
  const pending=writeProfile().then(result=>{if(version===entry.version)entry.profile=result;return result}).finally(()=>{if(entry.write===pending)entry.write=undefined});
  entry.write=pending;return pending;
 }
}
