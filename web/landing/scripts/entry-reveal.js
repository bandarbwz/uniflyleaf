(() => {
  const overlay = document.querySelector("#landing-entry-reveal");
  if (!overlay) return;

  const clock = overlay.getAnimations?.().find(
    (animation) => animation.animationName === "uf-entry-reveal-life",
  );
  if (!clock || clock.playState === "finished") {
    overlay.remove();
    return;
  }

  const panel = overlay.querySelector(".entry-mask");
  const blue = overlay.querySelector(".entry-blue");
  const light = overlay.querySelector(".entry-light");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const duration = clock.effect.getTiming().duration;
  let reach;
  let frame;

  // Goodmotion Circle Reveal Loader timing: 850 ms waves overlapping by 580 ms.
  function radiusAt(time, start) {
    const progress = Math.max(0, Math.min(1, (time - start) / 850));
    const eased =
      progress < 0.5 ? 8 * progress ** 4 : 1 - 8 * (1 - progress) ** 4;
    return `${(reach * eased).toFixed(2)}px`;
  }

  function measure() {
    reach = Math.ceil(Math.hypot(window.innerWidth, window.innerHeight)) * 1.2;
  }

  function finish() {
    cancelAnimationFrame(frame);
    overlay.remove();
    window.removeEventListener("resize", measure);
    window.removeEventListener("pagehide", finish);
    motion.removeEventListener("change", finish);
  }

  function draw() {
    const time = clock.currentTime ?? 0;
    if (time >= duration || clock.playState === "idle") {
      finish();
      return;
    }
    blue.style.clipPath = `circle(${radiusAt(time, 50)} at 50% 0)`;
    light.style.clipPath = `circle(${radiusAt(time, 320)} at 50% 0)`;
    panel.style.setProperty("--entry-hole", radiusAt(time, 590));
    frame = requestAnimationFrame(draw);
  }

  overlay.addEventListener("animationend", finish, { once: true });
  window.addEventListener("resize", measure);
  window.addEventListener("pagehide", finish);
  motion.addEventListener("change", finish);
  measure();
  draw();
})();
