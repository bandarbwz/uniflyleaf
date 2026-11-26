/** An interrupted proxy response must not expose its body or discard the request key. */
export class PilotRequestError extends Error {
  constructor(message: string, readonly code?: string, readonly status?: number) { super(message); }
}

const unavailable = (status?: number) =>
  new PilotRequestError("The connection to the university service was interrupted.", "unavailable", status);

export async function readPilotJson<T>(response: Response): Promise<T> {
  if (!/^(?:application\/json|application\/[a-z0-9.+-]+\+json)(?:\s*;|\s*$)/i.test(
    response.headers.get("Content-Type") ?? "",
  )) throw unavailable(response.status);
  let data: unknown;
  try { data = await response.json(); }
  catch { throw unavailable(response.status); }
  if (typeof data !== "object" || data === null || Array.isArray(data)) throw unavailable(response.status);
  if (!response.ok) {
    const {error, code} = data as {error?: unknown; code?: unknown};
    throw new PilotRequestError(typeof error === "string" ? error : "Request unavailable.",
      typeof code === "string" ? code : "unavailable", response.status);
  }
  return data as T;
}

export async function withPilotDeadline<T>(
  operation: (signal: AbortSignal) => Promise<T>, milliseconds: number,
): Promise<T> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(unavailable());
      controller.abort();
    }, milliseconds);
  });
  try {
    return await Promise.race([operation(controller.signal), timeout]);
  } catch (error) {
    if (error instanceof TypeError || (error instanceof Error && error.name === "AbortError")) throw unavailable();
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
