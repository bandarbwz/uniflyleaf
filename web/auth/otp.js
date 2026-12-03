export function wireDigits(form) {
  const cells = [...form.querySelectorAll(".otp input")];
  function distribute(i, text) {
    const nums = text.replace(/\D/g, "").slice(0, cells.length - i);
    cells[i].value = "";
    [...nums].forEach((n, j) => (cells[i + j].value = n));
    cells[Math.min(cells.length - 1, i + nums.length)].focus();
  }
  cells.forEach((cell, i) => {
    cell.oninput = () => distribute(i, cell.value);
    cell.onpaste = (e) => {
      e.preventDefault();
      distribute(i, e.clipboardData.getData("text"));
    };
    cell.onkeydown = (e) => {
      if (e.key === "Backspace" && !cell.value && i) {
        e.preventDefault();
        cells[i - 1].value = "";
        cells[i - 1].focus();
      }
    };
  });
  cells[0].focus({ preventScroll: true });
}
