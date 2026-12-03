// Browser continuity only. The server independently authorizes every deletion operation.
export const deletionKey="uniflyleaf.deletion.pending";
export function readDeletion(storage=sessionStorage,now=Date.now()){
 try{const p=JSON.parse(storage.getItem(deletionKey)||"null");
 if(p&&typeof p.owner==="string"&&typeof p.operation_id==="string"&&Number.isFinite(Date.parse(p.expires_at))&&Date.parse(p.expires_at)>now
  &&(!p.receipt||/^[0-9a-f]{64}$/.test(p.receipt)))return p;
 }catch{}return null;
}
export async function verifyDeletionReturn(auth,pending,now=Date.now()){
 if(!pending||pending.receipt||!pending.operation_id||!Number.isFinite(Date.parse(pending.expires_at))||Date.parse(pending.expires_at)<=now)throw Error("Deletion verification expired. Start again.");
 const {data,error}=await auth.getUser();
 if(error||!data.user||data.user.is_anonymous||data.user.id!==pending.owner)throw Error("Verify the same registered account.");
 return {...pending,verified:true};
}
export async function clearDeletedAccount(auth,stores=[sessionStorage,localStorage],owner=null){
 // Do not sign out a different account that signed in while deletion was finishing.
 if(owner&&owner!=="deleted-account"&&typeof auth.getSession==="function"){
  const {data}=await auth.getSession();
  if(data.session?.user.id&&data.session.user.id!==owner){stores[0].removeItem(deletionKey);return}
 }
 // Transient same-origin signal clears other tabs of this account, not unrelated apps/accounts.
 if(owner&&owner!=="deleted-account")try{localStorage.setItem("uniflyleaf.account.deleted",owner);localStorage.removeItem("uniflyleaf.account.deleted")}catch{}
 // Auth may already be gone. Clear this project's SDK storage even if signOut reports an error.
 try{await auth.signOut({scope:"local"})}catch{}
 for(const store of stores){const keys=[];for(let i=0;i<store.length;i++)keys.push(store.key(i));
  for(const key of keys)if(key?.startsWith("uniflyleaf.")||(typeof auth.storageKey==="string"&&/^sb-[a-z0-9]{20}-auth-token$/.test(auth.storageKey)&&key?.startsWith(auth.storageKey)))store.removeItem(key);
 }
}
export async function renderDeletionRecovery(auth){
 const area=document.querySelector("#form-area");
 area.innerHTML='<h1>Account deletion</h1><p>Deletion is not confirmed until the server verifies completion. This page resumes only the operation you already confirmed.</p><button type="button">Check and resume deletion</button><p role="status"></p><a href="../landing/">Back to UniFlyleaf</a>';
 const status=area.querySelector('[role="status"]'),button=area.querySelector("button");
 async function check(resume){const p=readDeletion();if(!p?.receipt){status.textContent="No active recovery receipt is available. Contact support if deletion was already confirmed.";return}
  button.disabled=true;status.textContent="Checking deletion…";
  try{const response=await fetch("/api/account/delete/"+(resume?"resume":"status"),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({operation_id:p.operation_id,receipt:p.receipt}),cache:"no-store",credentials:"omit"});
   const result=await response.json();
   if(result.status==="completed"&&response.ok){if(p.owner==="deleted-account")sessionStorage.removeItem(deletionKey);else await clearDeletedAccount(auth,undefined,p.owner);status.textContent="Your account deletion has been verified. Provider logs and backups follow their separate retention rules.";return}
   status.textContent=result.status==="blocked"?"Deletion is blocked by a storage or schema dependency. Contact support; completion has not been verified.":"Deletion is pending or could not be verified. Keep this browser tab and retry later. No automatic retries are made.";
  }catch{status.textContent="Deletion could not be verified. Keep this tab and retry later."}
  button.disabled=false;
 }
 button.onclick=()=>check(true);
 if(readDeletion()?.receipt)await check(false);
}
