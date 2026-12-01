import type { StreamEvent } from "./types";

export const API_BASE = "/api/v1";

export class ApiError extends Error {
  code: string;
  status: number;
  details: unknown;

  constructor(message: string, code = "request_failed", status = 0, details: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

type RequestOptions = Omit<RequestInit, "body"> & {
  body?: unknown;
  formData?: FormData;
  raw?: boolean;
};

/**
 * The access token lives for 30 minutes; the refresh token for 7 days. Without
 * this, every session would silently die at the 30-minute mark. Concurrent 401s
 * share a single refresh so a page with several in-flight fetches cannot rotate
 * the refresh token more than once (rotation is single-use and reuse revokes the
 * whole family).
 */
let refreshInFlight: Promise<boolean> | null = null;

export function refreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      credentials: "include",
      cache: "no-store",
      headers: { Accept: "application/json" },
    })
      .then((response) => response.ok)
      .catch(() => false)
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

const NO_REFRESH_PATHS = ["/auth/refresh", "/auth/login", "/auth/register"];

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await sendRequest(path, options);

  if (response.status === 401 && !NO_REFRESH_PATHS.some((p) => path.startsWith(p))) {
    if (await refreshSession()) {
      const retried = await sendRequest(path, options);
      return parseResponse<T>(retried, Boolean(options.raw));
    }
  }

  return parseResponse<T>(response, Boolean(options.raw));
}

async function sendRequest(path: string, options: RequestOptions): Promise<Response> {
  const { body, formData, raw: _raw, headers, ...rest } = options;
  const method = (rest.method ?? (body !== undefined || formData ? "POST" : "GET")).toUpperCase();

  const finalHeaders = new Headers(headers);
  let payload: BodyInit | undefined;

  if (formData) {
    payload = formData;
  } else if (body !== undefined) {
    finalHeaders.set("Content-Type", "application/json");
    payload = JSON.stringify(body);
  }

  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = readCookie("aa_csrf");
    if (csrf) finalHeaders.set("x-csrf-token", csrf);
  }

  return fetch(`${API_BASE}${path}`, {
    ...rest,
    method,
    headers: finalHeaders,
    body: payload,
    credentials: "include",
    cache: "no-store",
  });
}

async function parseResponse<T>(response: Response, raw: boolean): Promise<T> {
  if (response.status === 204) {
    return undefined as T;
  }

  if (raw) {
    if (!response.ok) throw await toApiError(response);
    return response as unknown as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  const data = contentType.includes("application/json")
    ? await response.json().catch(() => null)
    : await response.text();

  if (!response.ok) {
    throw toApiErrorFromData(response.status, data);
  }
  return data as T;
}

async function toApiError(response: Response): Promise<ApiError> {
  const contentType = response.headers.get("content-type") ?? "";
  const data = contentType.includes("application/json")
    ? await response.json().catch(() => null)
    : await response.text().catch(() => null);
  return toApiErrorFromData(response.status, data);
}

function toApiErrorFromData(status: number, data: unknown): ApiError {
  if (data && typeof data === "object" && "error" in data) {
    const envelope = (data as { error: { code?: string; message?: string; details?: unknown } })
      .error;
    return new ApiError(
      envelope?.message || "Something went wrong.",
      envelope?.code || "request_failed",
      status,
      envelope?.details ?? null,
    );
  }
  const message =
    typeof data === "string" && data.trim() ? data : `Request failed (${status}).`;
  return new ApiError(message, "request_failed", status, data);
}

/**
 * Stream a chat turn. The server sends SSE frames; browsers deliver them as
 * chunks, so frames are buffered until a blank line terminates them.
 */
export async function streamChat(
  conversationId: string,
  content: string,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const send = () => {
    const csrf = readCookie("aa_csrf");
    return fetch(`${API_BASE}/conversations/${conversationId}/messages`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        ...(csrf ? { "x-csrf-token": csrf } : {}),
      },
      body: JSON.stringify({ content, search: true }),
      signal,
    });
  };

  let response = await send();
  if (response.status === 401 && (await refreshSession())) {
    response = await send();
  }

  if (!response.ok) {
    throw await toApiError(response);
  }
  if (!response.body) {
    throw new ApiError("The assistant did not return a stream.", "stream_unavailable", 500);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    // Some servers use CRLF frame separators.
    while (boundary === -1) {
      const crlf = buffer.indexOf("\r\n\r\n");
      if (crlf === -1) break;
      boundary = crlf + 2;
    }
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary).replace(/\r/g, "");
      buffer = buffer.slice(boundary).replace(/^(\r?\n)+/, "");
      dispatchFrame(frame, onEvent);
      boundary = buffer.indexOf("\n\n");
      if (boundary === -1) {
        const crlf = buffer.indexOf("\r\n\r\n");
        if (crlf !== -1) boundary = crlf + 2;
      }
    }
  }

  if (buffer.trim()) dispatchFrame(buffer.replace(/\r/g, ""), onEvent);
}

function dispatchFrame(frame: string, onEvent: (event: StreamEvent) => void) {
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of frame.split("\n")) {
    if (line.startsWith("event:")) eventName = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  }

  if (!dataLines.length) return;
  const rawData = dataLines.join("\n");
  if (rawData === "[DONE]") return;

  try {
    const parsed = JSON.parse(rawData);
    onEvent({ event: eventName, data: parsed } as StreamEvent);
  } catch {
    // A malformed frame is dropped rather than breaking the whole stream.
  }
}
