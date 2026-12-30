/** Resilient WebSocket client with exponential backoff reconnection & Browser Notifications. */

import {useEffect,useState} from "react";

export type LiveStatus = "connected" | "connecting" | "offline";

export interface RealtimeEvent {
  type: string;
  channel?: string;
  payload?: Record<string, unknown>;
  timestamp?: string;
}

type Listener = (event: RealtimeEvent) => void;

const listeners = new Set<Listener>();
export function onRealtimeEvent(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function showBrowserNotification(title: string, body: string): void {
  if (typeof Notification === "undefined" || Notification.permission !== "granted") return;
  try {
    new Notification(title, { body, tag: "vellamai-live-alert" });
  } catch {
    // Some browsers require ServiceWorkerRegistration.showNotification.
  }
}

export async function requestNotificationPermission(): Promise<string> {
  if (typeof Notification === "undefined") return "unsupported";
  try {
    return await Notification.requestPermission();
  } catch {
    return "denied";
  }
}

export function useRealtime(): { status: LiveStatus; lastEvent: RealtimeEvent | null } {
  const [status, setStatus] = useState<LiveStatus>(navigator.onLine ? "connecting" : "offline");
  const [lastEvent, setLastEvent] = useState<RealtimeEvent | null>(null);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let attempt = 0;
    let timer: number | undefined;
    let heartbeat: number | undefined;

    function connect() {
      if (closed) return;
      if (!navigator.onLine) {
        setStatus("offline");
        return;
      }
      setStatus("connecting");
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      ws = new WebSocket(`${proto}//${location.host}/api/v1/ws`);

      ws.onopen = () => {
        attempt = 0;
        setStatus("connected");
        heartbeat = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 25000);
      };

      ws.onmessage = (msg) => {
        try {
          const parsed = JSON.parse(String(msg.data)) as RealtimeEvent;
          if (parsed.type === "pong") return;
          setLastEvent(parsed);
          listeners.forEach((fn) => fn(parsed));
          if (parsed.type === "alert.published") {
            const title = String(parsed.payload?.title || "AQUASENTINAL Flood Alert");
            showBrowserNotification(title, "New flood advisory published. Open Alerts to view details.");
          }
        } catch {
          // Ignore malformed frames.
        }
      };

      ws.onclose = () => {
        if (heartbeat) window.clearInterval(heartbeat);
        if (closed) return;
        setStatus(navigator.onLine ? "connecting" : "offline");
        const delay = Math.min(15000, 1000 * 2 ** attempt);
        attempt += 1;
        timer = window.setTimeout(connect, delay);
      };

      ws.onerror = () => {
        ws?.close();
      };
    }

    const onOnline = () => {
      attempt = 0;
      connect();
    };
    const onOffline = () => {
      setStatus("offline");
      ws?.close();
    };

    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    connect();

    return () => {
      closed = true;
      if (timer) window.clearTimeout(timer);
      if (heartbeat) window.clearInterval(heartbeat);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
      ws?.close();
    };
  }, []);

  return { status, lastEvent };
}
