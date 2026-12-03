// Email token hashes work across tabs; OAuth retains its PKCE exchange.
export async function verifyAuthCallback(auth, params, recoveryRequested = false) {
  let result, recovery;
  if (params.has("token_hash")) {
    const token = params.get("token_hash");
    const type = params.get("type");
    if (params.has("code") || !token || token.length > 512 ||
        !["email", "recovery"].includes(type)) {
      throw Error("Invalid verification link. Request a new email.");
    }
    result = await auth.verifyOtp({ token_hash: token, type });
    recovery = type === "recovery";
  } else {
    const code = params.get("code");
    if (!code) throw Error("Missing verification code. Request a new email.");
    result = await auth.exchangeCodeForSession(code);
    recovery = params.get("flow") === "recovery" || recoveryRequested;
  }
  if (result.error) throw result.error;
  return recovery;
}
