import { createRoot } from "react-dom/client";
import { Mail } from "lucide-react";
import {useRef,useState} from "react";
import GlassmorphismCta from "./ui/glassmorphism-cta";
import footerWordmark from "./footer-wordmark.png";

const demoLink = document.querySelector<HTMLAnchorElement>(".hero-trial")!;
const universityLinks = [
  { label: "How It Works", href: "#how" },
  { label: "Explore the Platform", href: "#experience" },
  { label: "University FAQs", href: "#faq" },
  { label: "Request a Demo", href: demoLink.href },
];
const logo = document.querySelector<HTMLImageElement>(".home img")!.src;
const profiles=[
 {name:"Bandar Bawazir",href:"https://www.linkedin.com/in/bandarbawazir?utm_source=share_via&utm_content=profile&utm_medium=member_ios"},
 {name:"Sharif Ali",href:"https://www.linkedin.com/in/sharifali-dev?utm_source=share_via&utm_content=profile&utm_medium=member_ios"}
];
function ContactLinks(){
 const trigger=useRef<HTMLButtonElement>(null),panel=useRef<HTMLDivElement>(null),[open,setOpen]=useState(false);
 return <div className="uf-contacts">
  <a href="mailto:dev.bandar.k@gmail.com" aria-label="Email dev.bandar.k@gmail.com"><Mail/></a>
  <a href="https://www.instagram.com/_bandarkhaled/" target="_blank" rel="noopener noreferrer" aria-label="Instagram @_bandarkhaled"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor"/></svg></a>
  <div className="uf-linkedin"><button ref={trigger} type="button" popoverTarget="uf-linkedin-profiles" aria-label="LinkedIn profiles" aria-expanded={open} aria-controls="uf-linkedin-profiles"><svg viewBox="0 0 24 24" fill="currentColor"><path d="M4 9h3.5v12H4zM5.75 3a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM10 9h3.5v1.6c.8-1.3 2-2 3.7-2 3.1 0 4.3 2 4.3 5V21H18v-6.8c0-1.7-.5-2.6-1.9-2.6-1.6 0-2.5 1-2.5 3V21H10z"/></svg></button>
  <div id="uf-linkedin-profiles" ref={panel} popover="auto" aria-label="Choose a LinkedIn profile" onToggle={event=>{const opened=(event.nativeEvent as ToggleEvent).newState==='open';setOpen(opened);if(opened&&trigger.current&&panel.current){const box=trigger.current.getBoundingClientRect(),popup=panel.current;popup.style.left=Math.max(8,Math.min(innerWidth-popup.offsetWidth-8,box.left+box.width/2-popup.offsetWidth/2))+'px';popup.style.top=Math.max(8,box.top-popup.offsetHeight-10)+'px'}}}>
   <p>LinkedIn profiles</p>{profiles.map(profile=><a key={profile.name} href={profile.href} target="_blank" rel="noopener noreferrer">{profile.name}<span aria-hidden="true">↗</span></a>)}
  </div></div>
 </div>;
}

function LandingEnding() {
  return <>
    <section className="uf-invite" aria-labelledby="uf-invitation">
      <svg className="uf-art left" viewBox="0 0 300 220" aria-hidden="true" fill="currentColor">
        {[95,53,8].map((y,i)=><g key={y} transform={`translate(${16-i*12} ${y})`}>
          <path d="M-24 55 120 1 260 32 119 89z"/>
          <path d="M-24 55 119 89v36L-24 92z" opacity=".75"/>
          <path d="M119 89 260 32q-7 18 0 34l-141 59q-9-19 0-36" fill="#edf4fc" stroke="currentColor" strokeWidth="3"/>
        </g>)}
      </svg>
      <svg className="uf-art right" viewBox="0 0 350 240" aria-hidden="true" fill="currentColor">
        <path d="M0 210q125-172 247-16Q205 51 350 5v98q-76 13-103 110Q128 95 0 210z" opacity=".65"/>
        <path d="M4 221q129-100 243-8 27-71 103-92v36q-73 12-103 70Q123 156 4 221z"/>
        <path d="M13 235q144-64 234-8 49-47 103-53v29q-63 3-103 31Q143 193 13 235z"/>
      </svg>
      <img className="uf-watermark" src={logo} alt="UniFlyleaf"/>
      <h2 id="uf-invitation">Bring trusted student support to your university</h2>
      <GlassmorphismCta onClick={() => demoLink.click()}>Request a Demo</GlassmorphismCta>
    </section>
    <footer className="uf-footer"><div className="uf-columns">
      <div><h3>Contact Us</h3><p>Get in touch with our team for support or inquiries.</p>
      <ContactLinks/></div>
      <div className="uf-university-links"><h3>For Universities</h3><ul>{universityLinks.map(({label,href})=><li key={href}><a href={href}>{label}</a></li>)}</ul></div>
      <div className="uf-brand"><img src={footerWordmark} alt="UniFlyleaf"/><p>Your university handbook, made easier.</p></div>
    </div><div className="uf-bottom"><span>© 2026 UniFlyleaf. All rights reserved.</span></div></footer>
  </>;
}
createRoot(document.getElementById("uf-ending")!).render(<LandingEnding/>);
