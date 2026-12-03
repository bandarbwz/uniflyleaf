import { email, field, primary, google } from "../fields.js";
export const details = [
  "Create New Password",
  "Enter a new password for your account.",
  "Keep Your Account Secure",
  "Use a strong and unique password to keep your account safe.",
  "lock",
];
export const fields =
  field("new", "New Password", "Enter your new password", "password") +
  field(
    "confirm",
    "Confirm New Password",
    "Confirm your new password",
    "password",
  ) +
  '<ul class="rules"><li>At least 8 characters</li><li>Includes a letter</li><li>Includes a number</li></ul>' +
  primary("Update Password");
