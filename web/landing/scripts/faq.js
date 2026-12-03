document.querySelectorAll("#faq .qa").forEach((card) => {
  const button = card.querySelector("button"),
    answer = card.querySelector(".answer");
  card.addEventListener("click", () => {
    const open = card.classList.toggle("open");
    button.setAttribute("aria-expanded", String(open));
    answer.inert = !open;
  });
});
