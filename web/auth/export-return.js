// UI continuity only: the backend independently verifies session and authentication time.
export async function verifyExportReturn(auth,pending,now=Date.now()){
 if(!pending||typeof pending.owner!=="string"||typeof pending.challenge_id!=="string"||!Number.isFinite(Date.parse(pending.expires_at))||Date.parse(pending.expires_at)<=now)throw Error("Export verification expired. Start again from Settings.");
 const {data,error}=await auth.getUser();
 if(error||!data.user||data.user.is_anonymous||data.user.id!==pending.owner)throw Error("Export verification must use the same registered account.");
 return true;
}
