const sheets = {
    sp0: ["assets/books/sp0.jpg", 142, 840],
    cv0: ["assets/books/cv0.jpg", 474, 900],
    sp1: ["assets/books/sp1.jpg", 142, 840],
    cv1: ["assets/books/cv1.jpg", 474, 900],
    sp2: ["assets/books/sp2.jpg", 142, 840],
    cv2: ["assets/books/cv2.jpg", 474, 900],
    sp3: ["assets/books/sp3.jpg", 142, 840],
    cv3: ["assets/books/cv3.jpg", 474, 900],
    sp4: ["assets/books/sp4.jpg", 142, 840],
    cv4: ["assets/books/cv4.jpg", 474, 900],
    sp5: ["assets/books/sp5.jpg", 142, 840],
    cv5: ["assets/books/cv5.jpg", 474, 900],
    sp6: ["assets/books/sp6.jpg", 142, 840],
    cv6: ["assets/books/cv6.jpg", 474, 900],
    sp7: ["assets/books/sp7.jpg", 142, 840],
    cv7: ["assets/books/cv7.jpg", 474, 900],
    sp8: ["assets/books/sp8.jpg", 142, 840],
    cv8: ["assets/books/cv8.jpg", 474, 900],
    sp9: ["assets/books/sp9.jpg", 142, 840],
    cv9: ["assets/books/cv9.jpg", 474, 900],
    sp10: ["assets/books/sp10.jpg", 142, 840],
    cv10: ["assets/books/cv10.jpg", 474, 900],
    sp11: ["assets/books/sp11.jpg", 142, 840],
    cv11: ["assets/books/cv11.jpg", 474, 900],
  },
  films = [
    {
      title: "Al-Madinah International University",
      sp: ["sp0", 0, 0, 142, 840],
      cv: ["cv0", 0, 0, 474, 900],
    },
    {
      title: "ALFA University College",
      sp: ["sp1", 0, 0, 142, 840],
      cv: ["cv1", 0, 0, 474, 900],
    },
    {
      title: "Curtin University Malaysia",
      sp: ["sp2", 0, 0, 142, 840],
      cv: ["cv2", 0, 0, 474, 900],
    },
    {
      title: "Universiti Geomatika Malaysia",
      sp: ["sp3", 0, 0, 142, 840],
      cv: ["cv3", 0, 0, 474, 900],
    },
    {
      title: "HELP University",
      sp: ["sp4", 0, 0, 142, 840],
      cv: ["cv4", 0, 0, 474, 900],
    },
    {
      title: "City University Malaysia",
      sp: ["sp5", 0, 0, 142, 840],
      cv: ["cv5", 0, 0, 474, 900],
    },
    {
      title: "International Islamic University Malaysia",
      sp: ["sp6", 0, 0, 142, 840],
      cv: ["cv6", 0, 0, 474, 900],
    },
    {
      title: "IMU University",
      sp: ["sp7", 0, 0, 142, 840],
      cv: ["cv7", 0, 0, 474, 900],
    },
    {
      title: "Lincoln University College",
      sp: ["sp8", 0, 0, 142, 840],
      cv: ["cv8", 0, 0, 474, 900],
    },
    {
      title: "Nilai University",
      sp: ["sp9", 0, 0, 142, 840],
      cv: ["cv9", 0, 0, 474, 900],
    },
    {
      title: "Kings University College",
      sp: ["sp10", 0, 0, 142, 840],
      cv: ["cv10", 0, 0, 474, 900],
    },
    {
      title: "Multimedia University (Melaka)",
      sp: ["sp11", 0, 0, 142, 840],
      cv: ["cv11", 0, 0, 474, 900],
    },
  ],
  $ = (s) => document.querySelector(s),
  mod = (v, n) => ((v % n) + n) % n,
  smooth = (t) => t * t * (3 - 2 * t),
  ease = "cubic-bezier(.2,.8,.2,1)",
  reduce = matchMedia("(prefers-reduced-motion:reduce)");
const universities = films.map((f) => f.title);
const tapes = [],
  masks = [...document.querySelectorAll(".mask")],
  drops = [
    [150, 330, 0],
    [340, 600, 120],
    [250, 120, 220],
    [90, 760, 300],
    [400, 250, 360],
    [260, 860, 420],
    [230, 470, 180],
  ];
let s = 17,
  T = 17,
  H,
  w,
  d,
  g,
  U,
  X,
  prevTime = 0,
  active = -1,
  year = 1971,
  drag = null,
  dragged = false,
  mx = -500,
  my = -500,
  cx = -500,
  cy = -500,
  tx = 0,
  ty = 0,
  hover = -1,
  opened = false,
  closing = false,
  inkTime = 0,
  timer;
for (const [key, [uri]] of Object.entries(sheets)) {
  const im = new Image();
  im.src = uri;
  document.documentElement.style.setProperty("--" + key, "url(" + uri + ")");
}
function paint(el, [id, x, y, b, h]) {
  const [, W, L] = sheets[id];
  Object.assign(el.style, {
    backgroundImage: "var(--" + id + ")",
    backgroundSize: (W / b) * 100 + "% " + (L / h) * 100 + "%",
    backgroundPosition: "center",
  });
}
for (let v = 0; v < 36; v++) {
  const f = films[v % 12],
    b = document.createElement("button");
  b.className = "tape";
  b.innerHTML = '<i class="sp"></i><i class="cv"></i>';
  b.ariaLabel = f.title;
  paint(b.children[0], f.sp);
  paint(b.children[1], f.cv);
  b.onclick = () => {
    if (dragged) return;
    const r = relative(v);
    if (Math.abs(r) < 0.3) openDetail();
    else T = Math.round(s + r);
  };
  b.onpointerenter = () => (hover = v);
  b.onpointerleave = () => (hover = -1);
  $(".stage").append(b);
  tapes.push({ b, lift: 0 });
}
const dots = drops.map(([x, y]) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  e.setAttribute("cx", x);
  e.setAttribute("cy", y);
  $("#circles").append(e);
  return e;
});
function measure() {
  H = $(".sp").getBoundingClientRect().height;
  const probe = document.createElement("div");
  probe.style.height = "var(--H)";
  document.body.append(probe);
  H = probe.offsetHeight;
  probe.remove();
  w = (H * 142) / 840;
  d = (H * 474) / 900;
  g = H * 0.035;
  U = H * (innerWidth < 768 ? 1.05 : 1.3);
  X = [0];
  for (let u = 2; u <= 3 * U + 4; u += 2)
    X.push(X.at(-1) + 2 / (1 + (u / U) ** 1.6));
  $("#shelf").style.setProperty("--w", w + "px");
  $("#shelf").style.setProperty("--d", d + "px");
}
const relative = (v) => mod(v - s + 18, 36) - 18;
const titleProbe = document.createElement("div");
titleProbe.className = "title title-probe";
titleProbe.setAttribute("aria-hidden", "true");
document.body.append(titleProbe);
function sizeCaption() {
  const box = titleProbe.getBoundingClientRect();
  masks[0].style.setProperty("--caption-width", Math.ceil(box.width) + "px");
  masks[0].style.setProperty(
    "--caption-height",
    Math.ceil(box.height + 2) + "px",
  );
}
window.addEventListener("resize", sizeCaption);
document.fonts.ready.then(sizeCaption);
function caption(f, dir) {
  const arrows = [
    document.getElementById("prev"),
    document.getElementById("next"),
  ];
  const previous = arrows.map((button) => button.getBoundingClientRect().left);
  arrows.forEach((button) =>
    button.getAnimations().forEach((animation) => animation.cancel()),
  );
  titleProbe.textContent = f.title;
  sizeCaption();
  [
    f.title,
    "University handbook",
    f.title === "City University Malaysia"
      ? "Available"
      : "Not available right now",
  ].forEach((text, index) => {
    const mask = masks[index];
    if (mask.textContent === text) return;
    const label = document.createElement("span");
    label.textContent = text;
    mask.replaceChildren(label);
  });
  arrows.forEach((button, index) => {
    const offset = previous[index] - button.getBoundingClientRect().left;
    // Only glide inward across spare space; expanding titles need their full width immediately.
    if (!reduce.matches && (index === 0 ? offset < 0 : offset > 0))
      button.animate(
        [{ transform: "translateX(" + offset + "px)" }, { transform: "none" }],
        { duration: 230, easing: ease },
      );
  });
}
let captionVisibility = 1;
function draw(now) {
  const dt = Math.min(0.05, (now - prevTime) / 1000);
  prevTime = now;
  const rate = (k) => (reduce.matches ? 1 : 1 - Math.exp(-k * dt));
  s += (T - s) * rate(drag ? 18 : 5.2);
  if (Math.abs(s) > 144) {
    const shift = Math.trunc(s / 36) * 36;
    s -= shift;
    T -= shift;
    if (drag) drag.t -= shift;
  }
  const idx = mod(Math.round(s), 12);
  const distance = Math.abs(s - Math.round(s));
  const arriving = idx === mod(Math.round(T), 12) && distance < 0.38;
  if (active < 0 || (idx !== active && arriving)) {
    caption(films[idx], Math.sign(T - s) || 1);
    active = idx;
  }
  // Drive the reveal from the same spring position as the centred cover.
  const targetVisibility = reduce.matches
    ? 1
    : idx === active
      ? smooth(Math.max(0, 1 - distance / 0.43))
      : 0;
  captionVisibility += (targetVisibility - captionVisibility) * rate(8);
  if (Math.abs(targetVisibility - captionVisibility) < 0.002)
    captionVisibility = targetVisibility;
  masks[0].style.opacity = String(captionVisibility);
  masks[0].style.translate = "0 " + (1 - captionVisibility) * 7 + "px";
  masks[2].style.opacity = String(captionVisibility);
  const mid = $("#shelf").getBoundingClientRect(),
    yc = mid.y + mid.height / 2,
    on =
      !opened &&
      Math.abs(T - s) < 0.3 &&
      Math.abs(mx - innerWidth / 2) < 0.55 * d &&
      Math.abs(my - yc) < 0.55 * H;
  tx += ((on ? (-(my - yc) / (H / 2)) * 5 : 0) - tx) * rate(7);
  ty +=
    ((on
      ? ((mx - innerWidth / 2) / (0.55 * d)) * 8
      : ((mx - innerWidth / 2) / innerWidth) * 4) -
      ty) *
    rate(7);
  for (const [v, t] of tapes.entries()) {
    const r = relative(v),
      a = Math.abs(r),
      u =
        r * (w + g) +
        (d - w + 1.4 * g) *
          (a < 1
            ? (r + Math.sin(Math.PI * r) / Math.PI) / 2
            : Math.sign(r) * 0.5),
      o = smooth(Math.max(0, 1 - a));
    t.b.hidden = Math.abs(u) > U * 1.95;
    if (t.b.hidden) continue;
    const k = 1 + (Math.abs(u) / U) ** 1.6,
      sc = 1 / k,
      q = Math.abs(u) / 2,
      i = Math.floor(q),
      x = Math.sign(u) * (X[i] + (X[i + 1] - X[i]) * (q - i)) * k,
      z = 1400 * (1 - k) + o * H * 0.1;
    t.lift += ((hover === v && a > 0.5 ? 1 : 0) - t.lift) * rate(12);
    const y =
        (H * 0.5 * (1 - sc) * 0.42 + o * H * 0.012 - t.lift * H * 0.05) * k,
      angle =
        Math.sign(u) * Math.min(1, Math.abs(u) / U) * 26 * (1 - o) -
        90 * o +
        ty * o;
    t.b.style.transform =
      "translate3d(" +
      x +
      "px," +
      y +
      "px," +
      z +
      "px) rotateX(" +
      tx * o +
      "deg) rotateY(" +
      angle +
      "deg)";
    t.b.style.zIndex = Math.round(3000 + z);
    t.b.tabIndex = a < 0.5 ? 0 : -1;
    t.b.children[0].style.setProperty(
      "--shade",
      Math.min(0.6, o * 0.55 + (1 - sc) * 0.32),
    );
    t.b.children[1].style.setProperty("--shade", (1 - o) * 0.82);
  }
  Object.assign($("#play").style, {
    left: innerWidth / 2 - d / 2 - 6 + "px",
    top: yc + 0.36 * H + "px",
    transform:
      "scale(" +
      (opened ? 0 : smooth(Math.max(0, 1 - Math.abs(T - s) * 3))) +
      ")",
  });
  cx += (mx - cx) * rate(16);
  cy += (my - cy) * rate(16);
  $("#cursor").style.transform =
    "translate(" + (cx - 29) + "px," + (cy - 29) + "px)";
  $("#cursor").className = on
    ? "open"
    : hover >= 0 && !opened
      ? "spine"
      : document.elementFromPoint(mx, my)?.closest("button")
        ? "btn"
        : "";
  if (opened && !closing)
    for (let i = 0; i < 7; i++) {
      const p = reduce.matches
        ? 1
        : Math.min(1, Math.max(0, (now - inkTime - 520 - drops[i][2]) / 1250));
      dots[i].setAttribute("r", 720 * (1 - (1 - p) ** 3));
    }
  requestAnimationFrame(draw);
}
function clip() {
  const b = tapes[mod(Math.round(s), 36)].b.children[1].getBoundingClientRect();
  return (
    "inset(" +
    [b.top, innerWidth - b.right, innerHeight - b.bottom, b.left]
      .map((x) => x + "px")
      .join(" ") +
    " round 3px)"
  );
}
function openDetail() {
  if (opened) return;
  T = s = Math.round(s);
  opened = true;
  parent.document.body.classList.add("reading");
  drag = null;
  const i = mod(T, 12),
    f = films[i],
    [id, x, y, b, h] = f.cv,
    [src, W, L] = sheets[id];
  $("#uni").textContent = universities[i];
  $("#bio").textContent =
    i === 5
      ? "Students can explore this university’s international student handbook and find answers with page references."
      : "Explore the campus and identity of " +
        universities[i] +
        ". Its handbook is not yet in the UniFlyleaf collection.";
  $("#bookNote").textContent = "";
  $("#bookAction").textContent = i === 5 ? "Start" : "Request your university";
  $("#bookAction").onclick = () => {
    if (i === 5) {
      parent.accountAction("chat");
      return;
    }
    closeDetail();
    parent.requestUniversity(universities[i]);
  };
  $("#badge").textContent = i === 5 ? "Available" : "Not available right now";
  for (const [key, val] of Object.entries({
    href: src,
    x: (-x * 474) / b,
    y: (-y * 900) / h,
    width: (W * 474) / b,
    height: (L * 900) / h,
  }))
    $("#art").setAttribute(key, val);
  inkTime = performance.now();
  dots.forEach((c) => c.setAttribute("r", 0));
  $("#detail").hidden = false;
  $("#detail").animate(
    [{ clipPath: clip() }, { clipPath: "inset(0 round 0px)" }],
    {
      duration: reduce.matches ? 1 : 1050,
      easing: "cubic-bezier(.76,0,.18,1)",
    },
  );
  document
    .querySelectorAll("article span")
    .forEach((e, j) =>
      e.animate([{ transform: "translateY(110%)" }, { transform: "none" }], {
        duration: reduce.matches ? 1 : 900,
        delay: reduce.matches ? 0 : 620 + j * 75,
        easing: ease,
        fill: "backwards",
      }),
    );
  $("#close").focus();
}
function closeDetail() {
  if (!opened || closing) return;
  closing = true;
  $("#detail")
    .getAnimations({ subtree: true })
    .forEach((a) => a.cancel());
  $("#detail").animate(
    [{ clipPath: "inset(0 round 0px)" }, { clipPath: clip() }],
    { duration: reduce.matches ? 1 : 850, easing: "cubic-bezier(.76,0,.18,1)" },
  ).onfinish = () => {
    $("#detail").hidden = true;
    opened = closing = false;
    parent.document.body.classList.remove("reading");
    $("#play").focus({ preventScroll: true });
  };
}
$("#play").onclick = openDetail;
$("#close").onclick = closeDetail;
$("#prev").onclick = () => (T = Math.round(T) - 1);
$("#next").onclick = () => (T = Math.round(T) + 1);
window.onkeydown = (e) => {
  if (opened) {
    if (e.key === "Escape") closeDetail();
    if (e.key === "Tab") {
      e.preventDefault();
      (document.activeElement === $("#close")
        ? $("#bookAction")
        : $("#close")
      ).focus();
    }
    return;
  }
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    e.preventDefault();
    T = Math.round(T) + (e.key === "ArrowLeft" ? -1 : 1);
  }
  if (e.key === "Enter" && !e.target.closest("button")) openDetail();
};
$("#shelf").onpointerdown = (e) => {
  dragged = false;
  drag = { x: e.clientX, t: T };
};
window.onpointermove = (e) => {
  mx = e.clientX;
  my = e.clientY;
  if (e.pointerType === "mouse") document.body.classList.add("mouse");
  if (drag && (dragged || Math.abs(mx - drag.x) > 5)) {
    dragged = true;
    T = drag.t - (mx - drag.x) / (w + g);
  }
};
window.onpointerup = window.onpointercancel = () => {
  if (drag) T = Math.round(T);
  drag = null;
};
window.addEventListener(
  "wheel",
  (e) => {
    if (opened || e.ctrlKey) return;
    if (Math.abs(e.deltaY) >= Math.abs(e.deltaX) && !e.shiftKey) {
      e.preventDefault();
      parent.scrollBy({
        top:
          e.deltaY *
          (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? parent.innerHeight : 1),
        behavior: "instant",
      });
      return;
    }
    e.preventDefault();
    T +=
      ((Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY) /
        (w + g)) *
      0.5;
    clearTimeout(timer);
    timer = setTimeout(() => (T = Math.round(T)), 160);
  },
  { passive: false },
);
measure();
window.onresize = measure;
requestAnimationFrame(draw);
let gesture = null;
window.addEventListener(
  "touchstart",
  (e) => {
    if (opened || e.touches.length !== 1) {
      gesture = null;
      return;
    }
    const t = e.touches[0];
    gesture = { x: t.screenX, y: t.screenY, lastY: t.screenY, axis: null };
  },
  { passive: true },
);
window.addEventListener(
  "touchmove",
  (e) => {
    if (opened || !gesture || e.touches.length !== 1) return;
    const t = e.touches[0],
      dx = t.screenX - gesture.x,
      dy = t.screenY - gesture.y;
    if (!gesture.axis && Math.max(Math.abs(dx), Math.abs(dy)) >= 5)
      gesture.axis = Math.abs(dy) >= Math.abs(dx) ? "vertical" : "horizontal";
    if (gesture.axis === "vertical") {
      if (e.cancelable) e.preventDefault();
      if (drag) {
        T = drag.t;
        drag = null;
      }
      dragged = true;
      parent.scrollBy({ top: gesture.lastY - t.screenY, behavior: "instant" });
      gesture.lastY = t.screenY;
    }
  },
  { passive: false },
);
window.addEventListener("touchend", () => (gesture = null));
window.addEventListener("touchcancel", () => (gesture = null));
window.addEventListener("keydown", (e) => {
  if (
    !opened &&
    ["PageDown", "ArrowDown", "PageUp", "ArrowUp"].includes(e.key)
  ) {
    e.preventDefault();
    parent.scrollBy(
      0,
      (e.key.includes("Down") ? 1 : -1) *
        (e.key.startsWith("Page") ? innerHeight * 0.9 : 80),
    );
  }
});
window.addEventListener("pointermove", (e) => {
  if (e.pointerType !== "mouse") return;
  const kind = document.querySelector("#cursor").className;
  parent.uniPointer?.(e.clientX, e.clientY, kind, true);
});
