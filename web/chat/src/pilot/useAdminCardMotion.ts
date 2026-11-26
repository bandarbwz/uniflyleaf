import {useCallback} from "react";

const motionQuery = "(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)";
const cardSelector = '[data-admin-card-motion="tilt"]';
const maximumTilt = 1;

export function cardPointerPosition(box: Pick<DOMRect, "left" | "top" | "width" | "height">, x: number, y: number) {
  if (box.width <= 0 || box.height <= 0) return null;
  const across = Math.min(1, Math.max(0, (x - box.left) / box.width));
  const down = Math.min(1, Math.max(0, (y - box.top) / box.height));
  const horizontal = 2 * across - 1;
  const vertical = 1 - 2 * down;
  const magnitude = Math.max(1, Math.hypot(horizontal, vertical));
  return {
    rotateX: vertical / magnitude * maximumTilt,
    rotateY: horizontal / magnitude * maximumTilt,
  };
}

// As on the landing page, measure the pointer against an untransformed box and
// ease back to rest. One delegated listener keeps card updates outside React.
export function attachAdminCardMotion(scope: HTMLElement) {
  if (typeof window.matchMedia !== "function") return;
  const preference = window.matchMedia(motionQuery);
  let active: HTMLElement | null = null;
  let bounds: DOMRect | null = null;
  let frame = 0;
  let x = 0, y = 0;

  function rest() {
    if (frame) window.cancelAnimationFrame(frame);
    frame = 0;
    if (!active) return;
    active.removeAttribute("data-admin-card-hover");
    active.style.removeProperty("--admin-card-rx");
    active.style.removeProperty("--admin-card-ry");
    active = null;
    bounds = null;
  }

  function paint() {
    frame = 0;
    if (!active || !bounds) return;
    const point = cardPointerPosition(bounds, x, y);
    if (!point) return;
    active.style.setProperty("--admin-card-rx", point.rotateX + "deg");
    active.style.setProperty("--admin-card-ry", point.rotateY + "deg");
    active.setAttribute("data-admin-card-hover", "");
  }

  function track(event: PointerEvent) {
    if (!preference.matches || event.pointerType !== "mouse") { rest(); return; }
    if (event.buttons) return;
    const target = event.target instanceof Element ? event.target.closest<HTMLElement>(cardSelector) : null;
    if (!target || !scope.contains(target)) { rest(); return; }
    if (target !== active) {
      rest();
      active = target;
      bounds = target.getBoundingClientRect();
    }
    x = event.clientX;
    y = event.clientY;
    if (!frame) frame = window.requestAnimationFrame(paint);
  }

  function leave(event: PointerEvent) {
    if (!active || !(event.target instanceof Node) || !active.contains(event.target)) return;
    if (!(event.relatedTarget instanceof Node && active.contains(event.relatedTarget))) rest();
  }

  scope.addEventListener("pointermove", track, {passive: true});
  scope.addEventListener("pointerout", leave, {passive: true});
  scope.addEventListener("pointercancel", rest);
  // Scrolling or resizing changes the cached position. Start a fresh frame on
  // the next mouse movement instead of tracking an obsolete bounding box.
  window.addEventListener("scroll", rest, {capture: true, passive: true});
  window.addEventListener("resize", rest);
  window.addEventListener("blur", rest);
  preference.addEventListener("change", rest);
  return () => {
    rest();
    scope.removeEventListener("pointermove", track);
    scope.removeEventListener("pointerout", leave);
    scope.removeEventListener("pointercancel", rest);
    window.removeEventListener("scroll", rest, true);
    window.removeEventListener("resize", rest);
    window.removeEventListener("blur", rest);
    preference.removeEventListener("change", rest);
  };
}

// The marked element remains stationary. CSS applies motion only to its decorative outline.
export function useAdminCardMotion<T extends HTMLElement>() {
  return useCallback((scope: T | null) => scope ? attachAdminCardMotion(scope) : undefined, []);
}
