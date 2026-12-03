import { field, primary, google } from "../fields.js";
export const details = [
  "Welcome",
  "Access your account and continue your journey with us.",
  "Student",
  "A helpful and easy way to get answers from my university handbook anytime!",
  "user",
];
export const fields =
  field("email", "Email or City username", "Enter your email or City username", "text", "username") +
  field("password", "Password", "Enter your password", "password") +
  '<div class="row"><label class="check"><input type="checkbox">Keep me signed in</label><a href="../reset-password/">Reset password</a></div>' +
  primary("Sign In") +
  '<div class="divider">Or continue with</div><button class="google" type="button">' +
  google +
  'Continue with Google</button>';
