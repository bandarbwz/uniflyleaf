document.querySelector("form").onsubmit = (e) => {
  e.preventDefault();
  const form = e.currentTarget;
  document.querySelector("#message").textContent =
    "Preview: " +
    form.elements.name.value +
    " · " +
    form.elements.pdf.files[0].name +
    ". No request has been sent.";
};
const heading = document.querySelector(".uf-head"),
  bar = document.querySelector(".glassnav"),
  toggle = bar.querySelector("button");
function menu(open) {
  bar.classList.toggle("menu", open);
  toggle.setAttribute("aria-expanded", String(open));
  toggle.setAttribute(
    "aria-label",
    open ? "Close navigation" : "Open navigation",
  );
}
toggle.onclick = () => menu(!bar.classList.contains("menu"));
bar
  .querySelectorAll("a")
  .forEach((a) => a.addEventListener("click", () => menu(false)));
document.addEventListener("pointerdown", (e) => {
  if (!bar.contains(e.target)) menu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && bar.classList.contains("menu")) {
    menu(false);
    toggle.focus();
  }
});
const sectionLinks = [...bar.querySelectorAll(".links a")];
function markSection() {
  const line = Math.min(innerHeight * 0.38, 240);
  for (const link of sectionLinks) {
    const bounds = document.querySelector(link.hash).getBoundingClientRect();
    if (bounds.top <= line && bounds.bottom > line)
      link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}
window.addEventListener("scroll", markSection, { passive: true });
window.addEventListener("resize", markSection);
markSection();
let lastY = window.scrollY,
  lastTime = performance.now(),
  restore;
window.addEventListener(
  "scroll",
  () => {
    const y = window.scrollY,
      now = performance.now(),
      dy = y - lastY,
      dt = Math.min(100, Math.max(8, now - lastTime));
    if (y < 64 || dy < 0 || bar.classList.contains("menu"))
      heading.classList.remove("tucked");
    else if (dy > 5 && dy / dt > 0.55) heading.classList.add("tucked");
    lastY = y;
    lastTime = now;
    clearTimeout(restore);
    restore = setTimeout(() => heading.classList.remove("tucked"), 520);
  },
  { passive: true },
);

const pointer = document.querySelector("#sitePointer"),
  frame = document.querySelector("#library"),
  fine = matchMedia("(pointer:fine)"),
  motion = matchMedia("(prefers-reduced-motion:reduce)");
let x = 0,
  y = 0,
  px = 0,
  py = 0,
  pending = 0;
function follow() {
  pending = 0;
  const k = motion.matches ? 1 : 0.4;
  px += (x - px) * k;
  py += (y - py) * k;
  pointer.style.transform =
    "translate3d(" + (px - 29) + "px," + (py - 29) + "px,0)";
  if (Math.abs(px - x) + Math.abs(py - y) > 0.25)
    pending = requestAnimationFrame(follow);
}
window.uniPointer = (lx, ly, kind = "", inside = false) => {
  if (!fine.matches) return;
  const box = inside ? frame.getBoundingClientRect() : { left: 0, top: 0 };
  x = lx + box.left;
  y = ly + box.top;
  if (!document.body.classList.contains("tracking")) {
    px = x;
    py = y;
  }
  document.body.classList.add("tracking");
  pointer.className = kind;
  if (!pending) follow();
};
document.addEventListener("pointermove", (e) => {
  if (e.pointerType === "mouse")
    uniPointer(
      e.clientX,
      e.clientY,
      e.target.closest("button,a,input,label,summary") ? "btn" : "",
    );
});
window.addEventListener("blur", () =>
  document.body.classList.remove("tracking"),
);
document.addEventListener("pointerout", (e) => {
  if (!e.relatedTarget) document.body.classList.remove("tracking");
});
const revealObserver = new IntersectionObserver(
  (entries) => {
    for (const entry of entries)
      if (entry.isIntersecting) {
        entry.target.classList.remove("waiting");
        revealObserver.unobserve(entry.target);
      }
  },
  { threshold: 0.03 },
);
const revealTargets =
  "#how h2,#how .sub,#how .tilt-slot,#request h2,#request form,#about h2,#about .lead,#about .tilt-slot,#faq h2,#faq .qa,.uf-invite,.uf-footer .uf-columns";
function registerReveals() {
  document.querySelectorAll(revealTargets).forEach((el) => {
    if (el.classList.contains("reveal")) return;
    el.classList.add("reveal", "waiting");
    const siblings = Array.from(el.parentElement.children);
    const grouped = el.matches(".tilt-slot,.qa");
    el.style.setProperty(
      "--lag",
      grouped
        ? (siblings
            .filter((node) => node.matches(".tilt-slot,.qa"))
            .indexOf(el) %
            3) *
            55 +
            "ms"
        : "0ms",
    );
    revealObserver.observe(el);
  });
}
registerReveals();
window.addEventListener("load", registerReveals);
document.addEventListener("focusin", (e) =>
  e.target.closest(".waiting")?.classList.remove("waiting"),
);
function showRequest(name) {
  const input = document.querySelector("input[name=name]");
  if (name) input.value = name;
  document
    .querySelector("#request")
    .scrollIntoView({
      behavior: matchMedia("(prefers-reduced-motion:reduce)").matches
        ? "instant"
        : "smooth",
    });
  input.focus({ preventScroll: true });
};
document.querySelectorAll(".auth").forEach(button => {
  button.onclick = () => {
    menu(false);
    window.accountAction("chat", button.classList.contains("signup") ? "signup" : "signin");
  };
});
const heroIntro = document.querySelector(".intro");
function centerIntro() {
  const shelfDoc = frame.contentDocument;
  const cover = shelfDoc?.querySelector('.tape[tabindex="0"] .cv');
  if (!cover) return;
  const coverTop = cover.getBoundingClientRect().top + frame.offsetTop;
  const navBottom = document.querySelector(".library-paper").offsetTop;
  heroIntro.style.top =
    (navBottom + coverTop - heroIntro.offsetHeight) / 2 + "px";
}
function scheduleCenter() {
  requestAnimationFrame(() => requestAnimationFrame(centerIntro));
}
frame.addEventListener("load", scheduleCenter);
window.addEventListener("resize", scheduleCenter);
const introObserver = new ResizeObserver(scheduleCenter);
[bar, frame, heroIntro].forEach((el) => introObserver.observe(el));
document.fonts.ready.then(scheduleCenter);
scheduleCenter();
(function installPaperWaves() {
  const canvas = document.querySelector(".library-paper canvas");
  const ctx = canvas.getContext("2d");
  let width,
    height,
    scheduled = 0,
    previousTime = 0,
    mouseX = 0,
    mouseY = 0,
    active = false;
  let dots = [];
  let followUntil = 0;
  function followShelf() {
    followUntil = performance.now() + 1800;
    queue();
  }
  function createDots() {
    dots = [];
    const spacing = Math.max(10, Math.sqrt((width * height) / 6900));
    for (let row = -3; row * spacing < height + 3 * spacing; row++) {
      for (let column = -2; column * spacing < width + 2 * spacing; column++) {
        const u = column * spacing,
          v = row * spacing;
        const phase = u / 140 + v / 95;
        const depth = 0.5 + 0.5 * Math.sin(row * 0.51 + column * 0.08);
        dots.push({
          x: u + 4 * Math.sin(phase),
          y: v + 15 * Math.sin(phase) + 7 * Math.sin(u / 240 - v / 109),
          dx: 0,
          dy: 0,
          depth,
          radius: 0.52 + 0.26 * depth,
          color:
            row % 5 === 0
              ? "rgba(148,178,208,.46)"
              : "rgba(38,60,101," + (0.22 + 0.2 * depth) + ")",
        });
      }
    }
  }
  // Sample the projected faces into narrow columns so the clear area follows the stepped shelf.
  function shelfMask() {
    const count = Math.ceil(width / 4) + 1;
    const top = new Float32Array(count).fill(Infinity);
    const bottom = new Float32Array(count).fill(-Infinity);
    const box = canvas.getBoundingClientRect(),
      origin = frame.getBoundingClientRect();
    const offsetX = origin.left - box.left,
      offsetY = origin.top - box.top;
    const margin = Math.max(12, Math.min(26, width * 0.019));
    for (const face of frame.contentDocument?.querySelectorAll(
      ".tape:not([hidden]) > .sp,.tape:not([hidden]) > .cv",
    ) || []) {
      const r = face.getBoundingClientRect();
      const left = r.left + offsetX,
        right = r.right + offsetX;
      const feather = margin + 24;
      for (
        let i = Math.max(0, Math.floor((left - feather) / 4));
        i < Math.min(count, (right + feather) / 4);
        i++
      ) {
        const gap = Math.max(left - i * 4, i * 4 - right, 0);
        const dilation = Math.sqrt(Math.max(0, feather * feather - gap * gap));
        top[i] = Math.min(top[i], r.top + offsetY - dilation);
        bottom[i] = Math.max(bottom[i], r.bottom + offsetY + dilation);
      }
    }
    return { top, bottom };
  }
  function paint(now) {
    scheduled = 0;
    const dt = Math.min(0.05, (now - previousTime) / 1000);
    previousTime = now;
    const reach = Math.max(85, Math.min(185, width * 0.19));
    let settling = false;
    ctx.clearRect(0, 0, width, height);
    const mask = shelfMask();
    for (const dot of dots) {
      const vx = dot.x - mouseX,
        vy = dot.y - mouseY;
      const distance = Math.hypot(vx, vy);
      const weight =
        active && !motion.matches ? Math.max(0, 1 - distance / reach) ** 2 : 0;
      const push = (weight * (16 + 22 * dot.depth)) / Math.max(7, distance);
      const targetX = vx * push,
        targetY = vy * push;
      const ease = motion.matches
        ? 1
        : 1 - Math.exp(-dt * (10 + 7 * dot.depth));
      dot.dx += (targetX - dot.dx) * ease;
      dot.dy += (targetY - dot.dy) * ease;
      if (Math.abs(targetX - dot.dx) + Math.abs(targetY - dot.dy) > 0.025)
        settling = true;
      else {
        dot.dx = targetX;
        dot.dy = targetY;
      }
      const px = dot.x + dot.dx,
        py = dot.y + dot.dy;
      const column = Math.round(px / 4);
      if (column < 0 || column >= mask.top.length) continue;
      const distanceToMask = Math.max(
        mask.top[column] - py,
        py - mask.bottom[column],
      );
      const fade = Math.max(0, Math.min(1, 1 + distanceToMask / 24));
      if (!fade) continue;
      ctx.globalAlpha = fade * fade * (3 - 2 * fade);
      ctx.fillStyle = dot.color;
      ctx.beginPath();
      ctx.arc(dot.x + dot.dx, dot.y + dot.dy, dot.radius, 0, Math.PI * 2);
      ctx.fill();
    }
    if (settling || now < followUntil) queue();
  }
  function queue() {
    if (!scheduled) scheduled = requestAnimationFrame(paint);
  }
  function reset() {
    active = false;
    queue();
  }
  motion.addEventListener("change", reset);
  window.addEventListener("blur", reset);
  function track(e) {
    if (e.pointerType !== "mouse" || motion.matches) return;
    const box = canvas.getBoundingClientRect(),
      origin = frame.getBoundingClientRect();
    mouseX = origin.left + e.clientX - box.left;
    mouseY = origin.top + e.clientY - box.top;
    active = mouseX >= 0 && mouseY >= 0 && mouseX <= width && mouseY <= height;
    queue();
  }
  function bind() {
    const doc = frame.contentDocument;
    if (!doc?.body || doc.body.dataset.paperReady) return;
    doc.body.dataset.paperReady = "true";
    doc.body.style.background = "transparent";
    doc.addEventListener("pointermove", track, { passive: true });
    doc.documentElement.addEventListener("pointerleave", reset);
    for (const event of [
      "pointerdown",
      "pointerup",
      "click",
      "keydown",
      "wheel",
    ])
      doc.addEventListener(event, followShelf, { passive: true });
    followShelf();
  }
  frame.addEventListener("load", bind);
  bind();
  new ResizeObserver(() => {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    const ratio = Math.min(devicePixelRatio, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    createDots();
    followShelf();
  }).observe(canvas);
})();
