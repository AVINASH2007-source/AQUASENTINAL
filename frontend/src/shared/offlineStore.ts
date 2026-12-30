/** IndexedDB offline storage for pending actions and public read snapshots. */

export type OfflineActionKind = "submit_report" | "team_position";
export type OfflineActionStatus = "pending" | "conflict" | "error";

export interface OfflineActionRecord {
  client_id: string;
  owner: string | null;
  kind: OfflineActionKind;
  payload: Record<string, unknown>;
  client_timestamp: string;
  attempts: number;
  status: OfflineActionStatus;
  detail?: string;
}

export interface SnapshotRecord<T = unknown> {
  key: string;
  data: T;
  cached_at: string;
}

const DB_NAME = "vellamai-offline-db";
const DB_VERSION = 1;
const STORE_QUEUE = "pending_actions";
const STORE_CACHE = "cached_snapshots";

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("IndexedDB unavailable"));
      return;
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_QUEUE)) {
        db.createObjectStore(STORE_QUEUE, { keyPath: "client_id" });
      }
      if (!db.objectStoreNames.contains(STORE_CACHE)) {
        db.createObjectStore(STORE_CACHE, { keyPath: "key" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("Failed to open IndexedDB"));
  });
}

export async function enqueueAction(record: OfflineActionRecord): Promise<void> {
  const db = await openDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_QUEUE, "readwrite");
    tx.objectStore(STORE_QUEUE).put(record);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error || new Error("Enqueue failed"));
  });
  db.close();
}

export async function listPendingActions(owner: string | null): Promise<OfflineActionRecord[]> {
  const db = await openDb();
  const rows = await new Promise<OfflineActionRecord[]>((resolve, reject) => {
    const tx = db.transaction(STORE_QUEUE, "readonly");
    const req = tx.objectStore(STORE_QUEUE).getAll();
    req.onsuccess = () => resolve((req.result as OfflineActionRecord[]) || []);
    req.onerror = () => reject(req.error || new Error("Read queue failed"));
  });
  db.close();
  return rows.filter((r) => r.owner === owner);
}

export async function removeAction(clientId: string): Promise<void> {
  const db = await openDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_QUEUE, "readwrite");
    tx.objectStore(STORE_QUEUE).delete(clientId);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error || new Error("Delete failed"));
  });
  db.close();
}

export async function updateActionStatus(
  clientId: string,
  status: OfflineActionStatus,
  detail?: string
): Promise<void> {
  const db = await openDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_QUEUE, "readwrite");
    const store = tx.objectStore(STORE_QUEUE);
    const getReq = store.get(clientId);
    getReq.onsuccess = () => {
      const existing = getReq.result as OfflineActionRecord | undefined;
      if (existing) {
        store.put({ ...existing, status, detail, attempts: existing.attempts + 1 });
      }
    };
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error || new Error("Update failed"));
  });
  db.close();
}

export async function saveSnapshot<T>(key: string, data: T): Promise<void> {
  try {
    const db = await openDb();
    const record: SnapshotRecord<T> = { key, data, cached_at: new Date().toISOString() };
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE_CACHE, "readwrite");
      tx.objectStore(STORE_CACHE).put(record);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  } catch {
    // Non-fatal in private browsing / restricted environments.
  }
}

export async function loadSnapshot<T>(key: string): Promise<SnapshotRecord<T> | null> {
  try {
    const db = await openDb();
    const result = await new Promise<SnapshotRecord<T> | null>((resolve, reject) => {
      const tx = db.transaction(STORE_CACHE, "readonly");
      const req = tx.objectStore(STORE_CACHE).get(key);
      req.onsuccess = () => resolve((req.result as SnapshotRecord<T>) || null);
      req.onerror = () => reject(req.error);
    });
    db.close();
    return result;
  } catch {
    return null;
  }
}

export async function registerBackgroundSync(): Promise<void> {
  try {
    if ("serviceWorker" in navigator) {
      const reg = await navigator.serviceWorker.ready;
      const syncManager = (reg as ServiceWorkerRegistration & { sync?: { register(tag: string): Promise<void> } }).sync;
      if (syncManager) {
        await syncManager.register("vellamai-offline-sync");
      }
    }
  } catch {
    // Background Sync API is unsupported in some browsers; online listener handles retry.
  }
}

/** Pure conflict-resolution summary helper (also unit-tested in Node). */
export function classifySyncOutcome(status: string): "remove" | "conflict" | "retry" {
  if (status === "synced" || status === "already_synced" || status === "stale_skipped") {
    return "remove";
  }
  if (status === "conflict") {
    return "conflict";
  }
  return "retry";
}
