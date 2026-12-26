export function safeReadStorage(key: string): string | null {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) return null;
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function safeWriteStorage(key: string, value: string): void {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) return;
    window.localStorage.setItem(key, value);
  } catch {
    // Ignore storage write errors in restricted browsing contexts.
  }
}

export function safeRemoveStorage(key: string): void {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) return;
    window.localStorage.removeItem(key);
  } catch {
    // Ignore storage cleanup errors in restricted contexts.
  }
}
