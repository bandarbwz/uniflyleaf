const pointer = document.getElementById("sitePointer");
const finePointer = matchMedia("(pointer:fine)");
const reducedMotion = matchMedia("(prefers-reduced-motion:reduce)");
let x,
  y,
  px,
  py,
  pending = 0;
function follow() {
  pending = 0;
  const factor = reducedMotion.matches ? 1 : 0.4;
  px += (x - px) * factor;
  py += (y - py) * factor;
  pointer.style.transform =
    "translate3d(" + (px - 29) + "px," + (py - 29) + "px,0)";
  if (Math.abs(x - px) + Math.abs(y - py) > 0.25)
    pending = requestAnimationFrame(follow);
}
function hidePointer() {
  cancelAnimationFrame(pending);
  pending = 0;
  document.body.classList.remove("tracking");
}
document.addEventListener("pointermove", (event) => {
  if (!finePointer.matches || event.pointerType !== "mouse")
    return hidePointer();
  x = event.clientX;
  y = event.clientY;
  if (!document.body.classList.contains("tracking")) {
    px = x;
    py = y;
  }
  document.body.classList.add("tracking");
  // Resolve the surface through transparent child elements (icons and labels).
  let lightCursor = false;
  for (let surface = event.target; surface; surface = surface.parentElement) {
    const color = getComputedStyle(surface).backgroundColor.match(/[\d.]+/g);
    if (!color || (color.length === 4 && Number(color[3]) < 0.6)) continue;
    const [red, green, blue] = color.map(Number);
    lightCursor = 0.2126 * red + 0.7152 * green + 0.0722 * blue < 112;
    break;
  }
  pointer.classList.toggle("light", lightCursor);
  pointer.classList.toggle(
    "btn",
    Boolean(event.target.closest("button,a,input,label")),
  );
  if (!pending) follow();
});
document.documentElement.addEventListener("pointerleave", hidePointer);
window.addEventListener("blur", hidePointer);
