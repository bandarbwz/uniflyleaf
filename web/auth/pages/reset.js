import { email, field, primary, google } from "../fields.js";
export const details = [
  "Reset Password",
  "Enter your email address and we’ll send you a link to reset your password.",
  "Check Your Email",
  "We’ll send you a secure link to reset your password.",
  "mail",
];
export const fields =
  email +
  primary("Send Reset Link") +
  '<button type="button" class="link verify-link">Enter a recovery code</button>';
