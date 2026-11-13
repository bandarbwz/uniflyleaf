import { email, field, primary, google } from "../fields.js";
export const details = [
  "Verify Your Email",
  "Enter the 6-digit code we sent to your email address.",
  "Check Your Inbox",
  "We’ve sent a 6-digit verification code to your email address.",
  "mail",
];
export const fields =
  '<div class="otp">' +
  Array.from(
    { length: 6 },
    (_, i) =>
      '<input required type="text" inputmode="numeric" pattern="[0-9]" aria-label="Digit ' +
      (i + 1) +
      '" ' +
      (i === 0 ? 'autocomplete="one-time-code"' : 'autocomplete="off"') +
      ">",
  ).join("") +
  '</div><div class="resend">Didn’t receive the code? <button type="button" class="link" id="resend">Resend Code</button><span id="time"></span></div>' +
  primary("Verify Code");
