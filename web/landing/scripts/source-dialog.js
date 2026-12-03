(() => {
  const section = document.currentScript.closest("section"),
    dialog = section.querySelector("dialog");
  section.querySelector(".dismiss").onclick = () => dialog.close();
  section.querySelector(".source").onclick = () => {
    dialog.querySelector("details").open = true;
    dialog.showModal();
  };
})();
