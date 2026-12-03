const paths = {
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m3 6 9 7 9-7"/>',
  lock: '<rect x="4" y="10" width="16" height="12" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v3"/>',
  user: '<circle cx="12" cy="7" r="4"/><path d="M3 21c1-9 17-9 18 0Z"/>',
};
const icon = (name) =>
  '<svg aria-hidden="true" class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7">' +
  paths[name] +
  "</svg>";
const google =
  '<svg aria-hidden="true" width="21" height="21" viewBox="0 0 48 48"><path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/><path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/><path fill="#FBBC05" d="M10.53 28.59a14.4 14.4 0 0 1 0-9.18l-7.97-6.19a24 24 0 0 0 0 21.56z"/><path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.91-5.8l-7.73-6c-2.15 1.45-4.92 2.3-8.18 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.97 6.19C6.51 42.62 14.62 48 24 48z"/></svg>';
const field = (id, title, placeholder, type, autocomplete) =>
  '<div class="field"><label for="' +
  id +
  '">' +
  title +
  '</label><div class="entry"><input required id="' +
  id +
  '" type="' +
  type +
  '" placeholder="' +
  placeholder +
  '" autocomplete="' +
  (autocomplete ?? (id === "email"
    ? "email"
    : id === "password"
      ? "current-password"
      : "new-password")) +
  '">' +
  (type === "password"
    ? '<button type="button" class="eye" data-for="' +
      id +
      '" aria-label="Show ' +
      title.toLowerCase() +
      '">' +
      icon("eye") +
      "</button>"
    : "") +
  "</div></div>";
const email = field(
  "email",
  "Email Address",
  "Enter your email address",
  "email",
);
const primary = (t) => '<button class="primary">' + t + "</button>";

export { icon, email, field, primary, google };
