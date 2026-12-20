// Who is signed in to Steam. A device is often shared, and what someone plays,
// and what is suggested to them, is theirs alone.

/** The signed-in account's SteamID64; "" while nobody is (or Steam won't say). */
export function steamUser(): string {
  try {
    const app = (window as unknown as { App?: any }).App;
    const id = String((app?.GetCurrentUser?.() ?? app?.m_CurrentUser)?.strSteamID ?? "");
    return /^[1-9]\d{0,19}$/.test(id) ? id : "";
  } catch {
    return "";
  }
}
