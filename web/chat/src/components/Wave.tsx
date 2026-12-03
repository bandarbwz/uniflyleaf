import { useEffect, useRef } from "react";

export function Wave() {
  const layer = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const motion = matchMedia("(prefers-reduced-motion: no-preference)");
    function track(event: PointerEvent) {
      if (event.pointerType !== "mouse" || !motion.matches) return;
      layer.current?.style.setProperty("--bend", ((event.clientY / innerHeight - .5) * 26) + "px");
    }
    window.addEventListener("pointermove", track, { passive: true });
    return () => window.removeEventListener("pointermove", track);
  }, []);
  return <div ref={layer} className="sky" aria-hidden="true"><div className="wave-drift"><div className="arc"/></div></div>;
}
