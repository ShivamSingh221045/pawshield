const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, "");
export const USE_MOCK_API = import.meta.env.VITE_USE_MOCK_API === "true";

function requestId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  return `pawshield-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

async function apiRequest(path, { method = "GET", body, token, headers = {} } = {}) {
  const requestHeaders = { ...headers };
  if (body !== undefined) requestHeaders["Content-Type"] = "application/json";
  if (token) requestHeaders.Authorization = `Bearer ${token}`;
  requestHeaders["X-Request-ID"] = requestId();

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers: requestHeaders,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const payload = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const message = payload?.error?.message || payload?.detail || `Request failed (${response.status})`;
    const error = new Error(message);
    error.status = response.status;
    error.code = payload?.error?.code;
    throw error;
  }
  return payload;
}

export const api = {
  listReports: (filters = {}) => {
    if (USE_MOCK_API) return import("./demo").then(({ demoReports }) => ({ items: demoReports, next_token: null }));
    const query = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => value && value !== "All" && query.set(key, value));
    const queryString = query.toString();
    const suffix = queryString ? `?${queryString}` : "";
    return apiRequest(`/api/v1/reports${suffix}`);
  },

  getReport: async (id) => {
    if (USE_MOCK_API) {
      const { demoReports } = await import("./demo");
      const report = demoReports.find((item) => item.id === id);
      if (!report) throw new Error("Report not found");
      return report;
    }
    return apiRequest(`/api/v1/reports/${encodeURIComponent(id)}`);
  },

  getHeatmap: (filters = {}) => {
    if (USE_MOCK_API) return Promise.resolve({ points: [], generated_at: new Date().toISOString() });
    const query = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => value && value !== "All" && query.set(key, value));
    const queryString = query.toString();
    const suffix = queryString ? `?${queryString}` : "";
    return apiRequest(`/api/v1/reports/heatmap${suffix}`);
  },

  createReport: (payload) => apiRequest("/api/v1/reports", { method: "POST", body: payload }),

  // Deliberately bypass apiRequest: S3 CORS permits only PUT and Content-Type.
  uploadToPresignedUrl: async (uploadUrl, file) => {
    const response = await fetch(uploadUrl, {
      method: "PUT",
      headers: { "Content-Type": file.type },
      body: file,
    });
    if (!response.ok) throw new Error(`Image upload failed (${response.status})`);
    return true;
  },

  confirmUpload: (reportId) => apiRequest(`/api/v1/reports/${encodeURIComponent(reportId)}/confirm-upload`, { method: "POST" }),

  signup: (payload) => apiRequest("/api/v1/auth/signup", { method: "POST", body: payload }),
  login: (payload) => apiRequest("/api/v1/auth/login", { method: "POST", body: payload }),

  registerVolunteer: (payload, token) => {
    if (!token) throw new Error("Volunteer authentication is not connected yet.");
    return apiRequest("/api/v1/volunteers", { method: "POST", body: payload, token });
  },
  getMyVolunteerProfile: (token) => {
    if (!token) throw new Error("Volunteer authentication is not connected yet.");
    return apiRequest("/api/v1/volunteers/me", { token });
  },
  getNearbyVolunteers: (latitude, longitude, radiusKm, token) => {
    if (!token) throw new Error("Volunteer authentication is not connected yet.");
    const query = new URLSearchParams({ latitude, longitude, radius_km: radiusKm });
    return apiRequest(`/api/v1/volunteers/nearby?${query}`, { token });
  },
  claimReport: (reportId, token) => {
    if (!token) throw new Error("Volunteer authentication is not connected yet.");
    return apiRequest(`/api/v1/reports/${encodeURIComponent(reportId)}/claim`, { method: "POST", token });
  },
  updateReportStatus: (reportId, status, token, note) => {
    if (!token) throw new Error("Authentication is not connected yet.");
    return apiRequest(`/api/v1/reports/${encodeURIComponent(reportId)}/status`, {
      method: "PATCH", token, body: { status, ...(note ? { note } : {}) },
    });
  },
};

// D1 authentication integration should pass its issued access token to protected api methods.
// No token storage, login flow, or credentials are invented in this frontend.
