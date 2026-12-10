// Desktop notifications instead of pop-ups on the page: suggestions, check-ins and feedback appear in the
// system's notification area (and stay in the bell). Each item is shown once; clicking focuses Tempus.
const SEEN = "tempus.notified";

export const canNotify = () => typeof window !== "undefined" && "Notification" in window;
export const notifyPermission = (): NotificationPermission | "unsupported" => (canNotify() ? Notification.permission : "unsupported");
export const askNotifyPermission = () => (canNotify() ? Notification.requestPermission() : Promise.resolve("denied" as NotificationPermission));

function seen(): Set<string> {
  try { return new Set(JSON.parse(localStorage.getItem(SEEN) ?? "[]")); } catch { return new Set(); }
}

export function notifyOnce(key: string, title: string, body: string, onClick?: () => void): void {
  if (!canNotify() || Notification.permission !== "granted") return;
  const s = seen();
  if (s.has(key)) return;
  s.add(key);
  try { localStorage.setItem(SEEN, JSON.stringify([...s].slice(-200))); } catch { /* private window */ }
  const n = new Notification(title, { body, tag: key });
  n.onclick = () => { window.focus(); onClick?.(); n.close(); };
}
