export function load<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : fallback
  } catch {
    return fallback
  }
}

export function save(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    /* Storage may be full or disabled. */
  }
}

export function forgetOldRuns(): void {
  try {
    for (const key of Object.keys(localStorage)) {
      if (key === 'prpilot.history.v1' || key.startsWith('prpilot.done.')) localStorage.removeItem(key)
    }
    sessionStorage.removeItem('prpilot.token')
  } catch {
    /* Storage may be blocked. */
  }
}
