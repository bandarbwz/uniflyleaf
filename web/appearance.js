(() => {
  function contrast(event) {
    if (event.pointerType !== "mouse") return;
    let white = false;
    for (let el = event.target; el instanceof Element; el = el.parentElement) {
      if (el.matches(".sp,.cv,.tape")) { white = true; break; }
      const css = getComputedStyle(el);
      const rgb = css.backgroundColor.match(/[\d.]+/g)?.map(Number);
      const painted = rgb && (rgb[3] ?? 1) > 0.65;
      const gradient = css.backgroundImage.match(/rgba?\(([^)]+)\)/);
      const color = gradient ? gradient[1].split(",").map(Number) : painted ? rgb : null;
      if (color && (color[3] ?? 1) > .65) {
        white = color[0]*.213 + color[1]*.715 + color[2]*.072 < 130;
        break;
      }
    }
    const pointer = (window.frameElement ? parent.document : document).querySelector("#sitePointer");
    if (pointer) pointer.dataset.contrast = white ? "white" : "navy";
  }
  document.addEventListener("pointerover", contrast, {passive:true});
})();