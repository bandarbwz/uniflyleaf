(() => {
  const section = document.currentScript.closest("section"),
    form = section.querySelector("form"),
    state = { pdf: [], extras: [] },
    message = form.querySelector("#message");
  for (const group of form.querySelectorAll(".group")) {
    const kind = group.dataset.kind,
      input = group.querySelector("input"),
      drop = group.querySelector(".drop"),
      list = group.querySelector(".files");
    function render() {
      const dt = new DataTransfer();
      for (const file of state[kind]) dt.items.add(file);
      input.files = dt.files;
      list.replaceChildren();
      for (const [index, file] of state[kind].entries()) {
        const row = document.createElement("div");
        row.className = "file";
        row.innerHTML =
          '<b class="ext"></b><div><strong></strong><small></small></div><button type="button" class="remove">×</button>';
        row.querySelector(".ext").textContent = file.name
          .split(".")
          .pop()
          .toUpperCase();
        row.querySelector("strong").textContent = file.name;
        row.querySelector("small").textContent =
          file.size >= 1e6
            ? (file.size / 1e6).toFixed(1) + " MB"
            : Math.max(1, Math.round(file.size / 1000)) + " KB";
        const remove = row.querySelector("button");
        remove.ariaLabel = "Remove " + file.name;
        remove.onclick = () => {
          state[kind].splice(index, 1);
          message.textContent = "";
          render();
          input.focus();
        };
        list.append(row);
      }
    }
    function accept(files) {
      const allowed = kind === "pdf" ? ["pdf"] : ["pdf", "docx", "xlsx"];
      if (
        (kind === "pdf" && files.length !== 1) ||
        files.some(
          (f) =>
            f.size > 50000000 ||
            !allowed.includes(f.name.split(".").pop().toLowerCase()),
        )
      ) {
        message.textContent =
          "Choose " +
          (kind === "pdf" ? "one PDF" : "PDF, DOCX or XLSX files") +
          " up to 50 MB each.";
        render();
        return;
      }
      message.textContent = "";
      state[kind] = kind === "pdf" ? files : [...state[kind], ...files];
      render();
    }
    input.onchange = () => {
      if (input.files.length) accept([...input.files]);
    };
    drop.ondragover = (e) => {
      e.preventDefault();
      drop.classList.add("over");
    };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = (e) => {
      e.preventDefault();
      drop.classList.remove("over");
      accept([...e.dataTransfer.files]);
    };
  }
  form.addEventListener(
    "submit",
    (e) => {
      e.preventDefault();
      e.stopImmediatePropagation();
      message.textContent =
        "Request preview: " +
        form.elements.name.value +
        " · " +
        [...state.pdf, ...state.extras].map((f) => f.name).join(" · ");
    },
    { capture: true },
  );
})();

(() => {
  const section = document.currentScript.closest("section"),
    card = section.querySelector(".request"),
    form = card.querySelector("form"),
    media = matchMedia(
      "(hover:hover) and (pointer:fine) and (prefers-reduced-motion:no-preference)",
    );
  let x = 0,
    y = 0,
    tx = 0,
    ty = 0,
    frame = 0,
    last = 0,
    drag = false;
  function paint(now) {
    const k = 1 - Math.exp(-15 * Math.min(0.05, (now - last) / 1000));
    last = now;
    x += (tx - x) * k;
    y += (ty - y) * k;
    if (Math.abs(x - tx) + Math.abs(y - ty) < 0.008) {
      x = tx;
      y = ty;
    }
    card.style.setProperty("--rx", y + "deg");
    card.style.setProperty("--ry", x + "deg");
    card.style.setProperty("--sx", -x * 1.5 + "px");
    frame = x !== tx || y !== ty ? requestAnimationFrame(paint) : 0;
  }
  function wake() {
    if (!frame) {
      last = performance.now();
      frame = requestAnimationFrame(paint);
    }
  }
  function rest() {
    tx = ty = 0;
    card.style.setProperty("--lit", 0);
    wake();
  }
  section.addEventListener("pointermove", (e) => {
    if (
      e.pointerType !== "mouse" ||
      !media.matches ||
      drag ||
      form.contains(document.activeElement)
    )
      return rest();
    const r = section.getBoundingClientRect(),
      u = (e.clientX - r.left) / r.width,
      v = (e.clientY - r.top - card.offsetTop) / card.offsetHeight;
    if (v < 0 || v > 1) return rest();
    tx = (2 * u - 1) * 2.8;
    ty = (1 - 2 * v) * 2.2;
    card.style.setProperty("--gx", u * 100 + "%");
    card.style.setProperty("--gy", v * 100 + "%");
    card.style.setProperty("--lit", 1);
    wake();
  });
  section.addEventListener("pointerleave", rest);
  form.addEventListener("focusin", rest);
  media.addEventListener("change", rest);
  card.addEventListener("dragover", () => {
    drag = true;
    rest();
  });
  card.addEventListener("dragleave", (e) => {
    if (!card.contains(e.relatedTarget)) drag = false;
  });
  card.addEventListener("drop", () => (drag = false));
})();
