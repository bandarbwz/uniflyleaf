import { email, field, primary, google } from "../fields.js";
export const details = [
  "Create Account",
  "Create your UniFlyleaf account.",
  "Welcome to UniFlyleaf",
  "Ask questions and check the handbook source.",
  "user",
];
export const fields =
  email +
  field("new", "Password", "Create a password", "password") +
  primary("Create Account");
