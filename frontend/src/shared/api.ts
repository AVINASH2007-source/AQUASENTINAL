export type Report = { client_id: string; text: string; lat?: number; lon?: number };
export type Incident = {
  id: number; priority: number; status: string; text: string; people: number | null;
  vulnerable: number; lat: number | null; lon: number | null;
  recommended: { id: number; name: string } | null;
};

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("X-Vellamai-Request", "1");
  if (options.body) headers.set("Content-Type", "application/json");
  const response = await fetch("/api/" + path, {
    ...options, headers, signal: options.signal ?? AbortSignal.timeout(12000),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof error?.detail === "string"
      ? error.detail : "Request failed (" + response.status + ")");
  }
  return response.json();
}
