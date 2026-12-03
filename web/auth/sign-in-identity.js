/** Human-readable shortcuts for the already provisioned City pilot accounts. */
export function signInEmail(input, cityPilot) {
  const value = input?.trim() ?? "";
  if (cityPilot) {
    if (/^ctu1$/i.test(value)) return "city-owner@uniflyleaf.com";
    const student = /^ct[ -]*international[ -]*(0[1-9]|1[0-5])$/i.exec(value);
    if (student) return "city-international" + student[1] + "@uniflyleaf.com";
  }
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) return value;
  throw new Error(cityPilot ? "Enter a valid email address or City username." : "Enter a valid email address.");
}
