/** This display never assumes live, or infers mode from the client environment. */
export function providerModeLabel(mode: unknown) {
  if (mode === "mock") return "Local mock";
  if (mode === "live") return "Live AI";
  return "AI mode not verified";
}
