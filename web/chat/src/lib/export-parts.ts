export const partFormat="uniflyleaf.personal-data.part.v1";
export const manifestFormat="uniflyleaf.personal-data.manifest.v1";
export const sections=["account","profile","guest_trial","conversations","messages","feedback","university_submissions","usage","attachments"] as const;
export type Progress={owner:string;export_id:string;expires_at:string;next_token:string;next_part:number;chain_sha256:string;data_complete:boolean;counts:Record<string,number>};
export async function sha256(text:string){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text)))).map(n=>n.toString(16).padStart(2,"0")).join("")}
export async function acceptPart(data:any,state:Progress){
 if(data.format!==partFormat||data.export_id!==state.export_id||data.part_number!==state.next_part||typeof data.payload_json!=="string"||typeof data.next_token!=="string"||data.next_token.length!==72)throw Error("Unexpected export part. Export is incomplete.");
 const digest=await sha256(data.payload_json),chain=await sha256(state.chain_sha256+data.part_number+":"+digest);
 if(digest!==data.sha256||chain!==data.chain_sha256)throw Error("Export checksum failed. Export is incomplete.");
 const entries=JSON.parse(data.payload_json),counts={...state.counts};
 if(!Array.isArray(entries)||!entries.length||entries.length>64)throw Error("Invalid export part.");
 for(const entry of entries){if(!sections.includes(entry.section)||!Number.isInteger(entry.offset)||entry.offset<0)throw Error("Invalid export entry.");if(entry.offset===0)counts[entry.section]=(counts[entry.section]||0)+1}
 return {...state,next_token:data.next_token,next_part:state.next_part+1,chain_sha256:chain,data_complete:data.data_complete,counts};
}
export function checkManifest(data:any,state:Progress){
 if(!state.data_complete||data.format!==manifestFormat||data.complete!==true||data.export_id!==state.export_id||data.part_count!==state.next_part-1||data.chain_sha256!==state.chain_sha256||sections.some(s=>data.record_counts?.[s]!==state.counts[s]))throw Error("Export is incomplete. Manifest was not downloaded.");
}
// Tokens stay in authenticated browser state, never in exported JSON files.
export function partFile(data:any){return {format:data.format,export_id:data.export_id,part_number:data.part_number,payload_json:data.payload_json,sha256:data.sha256,chain_sha256:data.chain_sha256}}
