const visual = document.querySelector(".visual");
visual.onpointermove = (e) => {
  if (e.pointerType !== "mouse") return;
  const r = visual.getBoundingClientRect();
  visual.style.setProperty(
    "--x",
    ((e.clientX - r.left) / r.width - 0.5) * 46 + "px",
  );
  visual.style.setProperty(
    "--y",
    ((e.clientY - r.top) / r.height - 0.5) * 38 + "px",
  );
};
visual.onpointerleave = () => {
  visual.style.setProperty("--x", "0px");
  visual.style.setProperty("--y", "0px");
};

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

// Track the full card independently of the decorative waves.
const shell = document.querySelector(".shell");
function settleCard() {
  shell.classList.remove("is-tracking");
  shell.style.removeProperty("--rx");
  shell.style.removeProperty("--ry");
}
shell.addEventListener("pointermove", (event) => {
  if (event.pointerType !== "mouse") return settleCard();
  const bounds = shell.getBoundingClientRect();
  const horizontal = Math.max(
    0,
    Math.min(1, (event.clientX - bounds.left) / bounds.width),
  );
  const vertical = Math.max(
    0,
    Math.min(1, (event.clientY - bounds.top) / bounds.height),
  );
  shell.style.setProperty("--mx", horizontal * 100 + "%");
  shell.style.setProperty("--my", vertical * 100 + "%");
  shell.style.setProperty("--rx", (0.5 - vertical) * 4 + "deg");
  shell.style.setProperty("--ry", (horizontal - 0.5) * 4 + "deg");
  shell.classList.add("is-tracking");
});
shell.addEventListener("pointerleave", settleCard);
window.addEventListener("blur", settleCard);

// Morph the curves themselves. CSS supplies the additional cursor-driven parallax.
const curves = [
  [
    "M-90 800 Q110 480 264 257 Q350 111 505 -65 L780 -60 V900 H-90Z",
    "M-90 800 Q165 540 310 267 Q390 95 505 -65 L780 -60 V900 H-90Z",
  ],
  [
    "M-90 830 Q203 287 750 62 L795 900 H-90Z",
    "M-90 830 Q278 390 750 62 L795 900 H-90Z",
  ],
  [
    "M-80 803 Q350 292 765 283 L770 900 H-80Z",
    "M-80 803 Q280 390 765 283 L770 900 H-80Z",
  ],
  [
    "M-85 848 Q330 467 756 433 L790 900 H-85Z",
    "M-85 848 Q245 565 756 433 L790 900 H-85Z",
  ],
];
visual.querySelectorAll(".layer path").forEach((path, index) => {
  const [start, end] = curves[index];
  const frames = [start, end].map((curve) => ({ d: 'path("' + curve + '")' }));
  const animation = path.animate(frames, {
    duration: 4500 + index * 600,
    delay: -index * 700,
    direction: "alternate",
    easing: "ease-in-out",
    iterations: Infinity,
  });
  function syncMotion() {
    if (reducedMotion.matches) animation.cancel();
    else animation.play();
  }
  syncMotion();
  reducedMotion.addEventListener("change", syncMotion);
});
