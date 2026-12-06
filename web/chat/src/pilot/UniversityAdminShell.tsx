import {useEffect, useId, useLayoutEffect, useRef, useState, type MouseEvent, type ReactNode} from "react";
import {BookOpen, ChartNoAxesColumn, ChevronDown, CircleUserRound, History, House, Layers,
  LogOut, Megaphone, Moon, Palette, Settings, Sun, Users, Workflow} from "lucide-react";
import {usePresentedUniversityLogo} from "./UniversityLogoPresentation";
import {PilotThemeFrame, usePilotAppearance, type PublishedBrand} from "./PilotBranding";
import {allowsModule, universityModules, type AdminAccess, type AdminModule} from "./UniversitySettings";

const navigation = {
  overview: House, "questions-analytics": ChartNoAxesColumn, knowledge: Layers,
  "academic-catalog": BookOpen, announcements: Megaphone, students: Users,
  branding: Palette, audit: History, settings: Settings, onboarding: Workflow,
} as const;
const dock = ["overview", "questions-analytics", "knowledge", "academic-catalog"] as const;

export function adminHref(view: AdminModule) {
  if (/^\/demo\/owner\/?$/.test(location.pathname)) return "/demo/owner/"+(view==="overview"?"":"?view="+view);
  if (view === "overview") return "/pilot/admin/";
  if (view === "onboarding") return "/pilot/onboarding/";
  return "/pilot/admin/?view=" + view;
}

export function adminLocation(url: Pick<Location, "pathname" | "search">) {
  const query = new URLSearchParams(url.search);
  const requested = url.pathname === "/pilot/onboarding/" ? "onboarding" : query.get("view");
  return {requested, view: requested === "events" ? "announcements" : requested ?? "overview", draft: query.get("draft")};
}

export function useAdminNavigation() {
  const [route, setRoute] = useState(() => location.pathname + location.search);
  const focusMain = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const sync = () => {
      focusMain.current = true;
      setRoute(location.pathname + location.search);
    };
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  useLayoutEffect(() => {
    if (!focusMain.current) return;
    focusMain.current = false;
    heading.current?.closest("main")?.scrollTo({top: 0});
    heading.current?.focus({preventScroll: true});
  }, [route]);

  function navigate(event: MouseEvent<HTMLDivElement>) {
    if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
    if (!(link instanceof HTMLAnchorElement) || link.target || link.hasAttribute("download")) return;
    const url = new URL(link.href);
    if (url.origin !== location.origin || url.hash || !["/pilot/admin/", "/pilot/onboarding/", "/demo/owner/"].includes(url.pathname)) return;
    const next = url.pathname + url.search;
    event.preventDefault();
    if (next === route) return;
    history.pushState(null, "", next);
    focusMain.current = true;
    setRoute(next);
  }
  return {route, ...adminLocation(new URL(route, location.origin)), heading, navigate};
}

// Original sign-in curves and their alternate morphs, positioned for the wider workspace.
const curves = [
  ["M-90 800 Q110 480 264 257 Q350 111 505 -65 L780 -60 V900 H-90Z",
   "M-90 800 Q165 540 310 267 Q390 95 505 -65 L780 -60 V900 H-90Z"],
  ["M-90 830 Q203 287 750 62 L795 900 H-90Z", "M-90 830 Q278 390 750 62 L795 900 H-90Z"],
  ["M-80 803 Q350 292 765 283 L770 900 H-80Z", "M-80 803 Q280 390 765 283 L770 900 H-80Z"],
  ["M-85 848 Q330 467 756 433 L790 900 H-85Z", "M-85 848 Q245 565 756 433 L790 900 H-85Z"],
];

function AdminWaves() {
  const ref = useRef<SVGSVGElement>(null);
  const mist = useId(), blue = useId(), fade = useId(), veil = useId();
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const animations: Animation[] = [];
    const stop = () => animations.splice(0).forEach(animation => animation.cancel());
    function sync() {
      stop();
      if (reduced.matches || document.hidden) return;
      ref.current?.querySelectorAll<SVGPathElement>("path[data-curve]").forEach(path => {
        if (typeof path.animate !== "function") return;
        const index = Number(path.dataset.curve);
        animations.push(path.animate(curves[index].map(d => ({d: 'path("' + d + '")'})), {
          duration: 6200 + index * 850, delay: -index * 700, direction: "alternate",
          easing: "ease-in-out", iterations: Infinity,
        }));
      });
    }
    sync();
    reduced.addEventListener("change", sync);
    document.addEventListener("visibilitychange", sync);
    return () => {
      reduced.removeEventListener("change", sync);
      document.removeEventListener("visibilitychange", sync);
      stop();
    };
  }, []);
  const layers = (indices: number[]) => indices.map(index =>
    <path key={index} data-curve={index} d={curves[index][0]} fill={"url(#" + (index % 2 ? blue : mist) + ")"}/>);
  return <svg ref={ref} className="admin-waves" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <defs>
      <linearGradient id={mist} x2=".92" y2=".35">
        <stop className="admin-wave-soft"/><stop offset=".54" className="admin-wave-mid"/>
        <stop offset="1" className="admin-wave-soft"/>
      </linearGradient>
      <linearGradient id={blue} x1="0" y1="1" x2="1" y2=".15">
        <stop className="admin-wave-mid"/><stop offset=".55" className="admin-wave-edge"/>
        <stop offset="1" className="admin-wave-soft"/>
      </linearGradient>
      <linearGradient id={fade} x2="0" y2="1">
        <stop stopColor="white" stopOpacity=".32"/><stop offset=".35" stopColor="white" stopOpacity="0"/>
        <stop offset=".65" stopColor="white" stopOpacity="0"/><stop offset="1" stopColor="white" stopOpacity=".38"/>
      </linearGradient>
      <mask id={veil} maskUnits="userSpaceOnUse"><rect width="1440" height="900" fill={"url(#" + fade + ")"}/></mask>
    </defs>
    <g className="admin-wave-ribbons">
      <path d="M-70 141 C175 215 256 51 478 74 S759 248 975 137 S1223 44 1515 114 L1515 151 C1234 80 1174 103 1006 170 S761 277 541 166 S287 125 118 191 S-25 182 -70 166Z"
        fill={"url(#" + mist + ")"}/>
      <path d="M-65 82 C148 35 296 85 510 150 S774 169 938 93 S1200 29 1510 111 L1510 149 C1229 49 1134 62 966 128 S769 225 534 174 S201 45 -65 116Z"
        fill={"url(#" + blue + ")"}/>
      <path d="M-52 798 C120 650 199 695 397 751 S683 932 911 840 S1164 751 1485 832 L1485 919 H-52Z"
        fill={"url(#" + mist + ")"}/>
      <path d="M-54 842 C138 737 306 775 532 831 S910 938 1147 827 S1403 790 1488 798 L1488 850 C1359 813 1277 824 1163 867 S908 971 629 891 S251 773 -54 895Z"
        fill={"url(#" + blue + ")"}/>
    </g>
    <g mask={"url(#" + veil + ")"}>
    <g transform="matrix(1.43 .17 1 .33 -685 -190)">{layers([0, 1, 2])}</g>
    <g transform="matrix(1.62 -.13 .77 .33 -395 -94)">{layers([1, 3])}</g>
    <g transform="matrix(1.65 .08 -.62 .47 265 496)">{layers([0, 1, 2])}</g>
    <g transform="matrix(1.28 -.15 .58 .40 363 638)">{layers([0, 3])}</g>
    </g>
  </svg>;
}

function AdminNavigation({access, current, setup, compact}: {
  access: AdminAccess | null; current: string; setup: boolean; compact?: boolean;
}) {
  const items = compact ? dock : Object.keys(navigation) as (keyof typeof navigation)[];
  const links = items.filter(item => access && allowsModule(access, item) && (item !== "onboarding" || setup));
  const ref = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const nav = ref.current;
    if (!nav) return;
    function align() {
      if (!nav) return;
      const active = nav.querySelector<HTMLElement>('[aria-current="page"]');
      nav.style.setProperty("--admin-indicator-visible", active ? "1" : "0");
      if (!active) return;
      nav.style.setProperty("--admin-indicator-x", active.offsetLeft + "px");
      nav.style.setProperty("--admin-indicator-y", active.offsetTop + "px");
      nav.style.setProperty("--admin-indicator-width", active.offsetWidth + "px");
      nav.style.setProperty("--admin-indicator-height", active.offsetHeight + "px");
    }
    align();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(align);
    observer.observe(nav);
    nav.querySelectorAll("a").forEach(link => observer.observe(link));
    return () => observer.disconnect();
  });
  if (!links.length) return null;
  return <nav ref={ref} className={"admin-glass " + (compact ? "admin-dock" : "admin-rail")}
    aria-label={compact ? "Dashboard shortcuts" : "University administration"}>
    <span className="admin-nav-indicator" aria-hidden="true"/>
    {links.map(item => {
      const Icon = navigation[item];
      const label = compact && item === "overview" ? "Dashboard" : universityModules[item];
      return <a href={adminHref(item)} key={item} aria-current={current === item ? "page" : undefined}
        aria-label={label} title={compact ? undefined : label}>
        <Icon aria-hidden="true"/><span className={compact ? undefined : "admin-rail-label"} aria-hidden="true">{label}</span>
      </a>;
    })}
  </nav>;
}

function Profile({name, owner, signOut, onSwitch, onStudent}: {
  name: string; owner: boolean | undefined; signOut: () => void;
  onSwitch?: () => void; onStudent?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const panel = useId();
  useEffect(() => {
    if (!open) return;
    const check = (event: Event) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", check);
    document.addEventListener("focusin", check);
    return () => {
      document.removeEventListener("pointerdown", check);
      document.removeEventListener("focusin", check);
    };
  }, [open]);
  return <div ref={root} className="admin-profile" onKeyDown={event => {
    if (open && event.key === "Escape") {
      setOpen(false);
      toggle.current?.focus();
    }
  }}>
    <button ref={toggle} type="button" className="admin-profile-toggle" aria-label={"Account options for " + name}
      aria-expanded={open} aria-controls={panel} onClick={() => setOpen(value => !value)}>
      <CircleUserRound className="admin-avatar" aria-hidden="true"/>
      <span className="admin-profile-name"><strong>{name}</strong>
        {owner !== undefined && <small>{owner ? "University Owner" : "University Admin"}</small>}</span>
      <ChevronDown className="admin-chevron" aria-hidden="true"/>
    </button>
    <div id={panel} className="admin-glass admin-profile-panel" data-open={open} aria-hidden={!open} inert={!open}>
      {onSwitch && <button type="button" onClick={onSwitch}>{location.pathname.startsWith("/demo/")?"Switch demo role":"Switch workspace"}</button>}
      {onStudent && <button type="button" onClick={onStudent}>Open student chat</button>}
      <button type="button" onClick={signOut}><LogOut aria-hidden="true"/>Sign out</button>
    </div>
  </div>;
}

export function UniversityAdminShell({access, view, setup, brand, university, logo, name, navigate, signOut,
  onSwitch, onStudent, children}: {
  access: AdminAccess | null; view: string; setup: boolean; brand: PublishedBrand | null;
  university: string; logo: string | null; name: string; navigate: (event: MouseEvent<HTMLDivElement>) => void;
  signOut: () => void; onSwitch?: () => void; onStudent?: () => void; children: ReactNode;
}) {
  const [mode, setMode] = usePilotAppearance();
  const displayedLogo = usePresentedUniversityLogo(logo);
  const mark = university.trim().split(/\s+/).slice(0, 2).map(word => Array.from(word)[0]?.toUpperCase()).join("") || "U";
  const ThemeIcon = mode === "dark" ? Sun : Moon;
  return <PilotThemeFrame mode={mode} palette={brand?.[mode]} className="admin-design">
    <AdminWaves/>
    <div className="admin-layout" onClick={navigate}>
      <a className="admin-skip" href="#admin-main">Skip to content</a>
      <header className="admin-header admin-glass">
        <div className="admin-university">
          {displayedLogo ? <img src={displayedLogo} alt=""/> : <span aria-hidden="true">{mark}</span>}
          <strong>{university}</strong>
        </div>
        <span className="admin-header-label">University Administration</span>
        <div className="admin-header-tools">
          <button type="button" className="admin-theme-button" onClick={() => setMode(mode === "dark" ? "light" : "dark")}
            aria-label="Dark mode" aria-pressed={mode === "dark"}>
            <ThemeIcon aria-hidden="true"/>
          </button>
          <Profile name={name} owner={access?.owner} signOut={signOut} onSwitch={onSwitch} onStudent={onStudent}/>
        </div>
      </header>
      <AdminNavigation access={access} current={view} setup={setup}/>
      {children}
      <footer className="admin-footer">
        <img src={mode === "dark" ? "/landing/components/footer-wordmark.png" : "/auth/assets/uniflyleaf-logo.png"} alt="UniFlyleaf"/>
        <span>Powered by UniFlyleaf</span>
      </footer>
      <AdminNavigation access={access} current={view} setup={setup} compact/>
    </div>
  </PilotThemeFrame>;
}
