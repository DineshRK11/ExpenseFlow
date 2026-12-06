import type {
  ApprovalAction,
  ClaimSubmitPayload,
  ExpenseClaim,
  LoginResponse,
  User,
} from "./types";

const API_BASE: string = import.meta.env.VITE_API_URL || "http://localhost:8000";

export function getToken(): string | null {
  return localStorage.getItem("expense_token");
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem("expense_token", token);
  else localStorage.removeItem("expense_token");
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    const err = (await res
      .json()
      .catch(() => ({ detail: res.statusText }))) as { detail?: string };
    throw new Error(err.detail || "Request failed");
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  login: (email: string, password: string): Promise<LoginResponse> =>
    request<LoginResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: (): Promise<User> => request<User>("/api/auth/me"),
  categories: (): Promise<string[]> => request<string[]>("/api/meta/categories"),
  listClaims: (): Promise<ExpenseClaim[]> =>
    request<ExpenseClaim[]>("/api/claims"),
  uploadReceipt: (file: File): Promise<ExpenseClaim> => {
    const fd = new FormData();
    fd.append("file", file);
    return request<ExpenseClaim>("/api/claims/upload", {
      method: "POST",
      body: fd,
    });
  },
  deleteClaim: (claimId: number): Promise<void> =>
    request<void>(`/api/claims/${claimId}`, {
      method: "DELETE",
    }),
  submitClaim: (
    claimId: number,
    payload: ClaimSubmitPayload,
  ): Promise<ExpenseClaim> =>
    request<ExpenseClaim>(`/api/claims/${claimId}/submit`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  decideClaim: (
    claimId: number,
    action: ApprovalAction,
    reason?: string,
  ): Promise<ExpenseClaim> =>
    request<ExpenseClaim>(`/api/claims/${claimId}/decision`, {
      method: "POST",
      body: JSON.stringify({ action, reason }),
    }),
  receiptUrl: (claimId: number): string =>
    `${API_BASE}/api/claims/${claimId}/receipt`,
};
