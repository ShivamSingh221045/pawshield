// Session-scoped auth helper for PawShield volunteer JWTs (cleared on tab/browser close).
const STORAGE_KEY = "pawshield_auth_session";

export function loadAuthSession() {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed?.access_token) return null;
    if (parsed.expires_at && Date.now() >= parsed.expires_at) {
      window.sessionStorage.removeItem(STORAGE_KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function saveAuthSession(authResponse) {
  const ttlMs = Number(authResponse.expires_in_seconds || 86400) * 1000;
  const session = {
    access_token: authResponse.access_token,
    user_id: authResponse.user_id,
    email: authResponse.email,
    name: authResponse.name || null,
    role: authResponse.role || "volunteer",
    expires_at: Date.now() + ttlMs,
  };
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  } catch {
    // Ignore storage quota/privacy-mode errors; caller keeps session in memory.
  }
  return session;
}

export function clearAuthSession() {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage errors.
  }
}

export function getAccessToken() {
  return loadAuthSession()?.access_token || null;
}
