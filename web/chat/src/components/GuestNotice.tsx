import {guestLimit} from '../lib/guest';
export function GuestNotice({used,error}:{used:boolean;error:string}){
 return <div className="guest-notice" role="status"><p>{error|| (used?guestLimit:'Try UniFlyleaf with one free message. Sign in to save conversations and use your student allowance.')}</p><div><a onClick={()=>sessionStorage.setItem("uniflyleaf.intent","chat")} href="../auth/sign-up/">Sign Up</a><a onClick={()=>sessionStorage.setItem("uniflyleaf.intent","chat")} href="../auth/sign-in/">Sign In</a></div></div>
}
