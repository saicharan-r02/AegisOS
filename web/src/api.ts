import type { AnalyzeRequest, AnalyzeResponse, ExecuteRequest, ExecuteResponse, ServerConfig } from './types.ts'

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

// FastAPI sends `detail` as a string or as a list of 422 validation errors.
export function detailMessage(body: unknown): string | undefined {
  if (typeof body !== 'object' || body === null || !('detail' in body)) return undefined
  const { detail } = body
  if (typeof detail === 'string') return detail || undefined
  if (Array.isArray(detail)) {
    const messages = detail.map((item) =>
      typeof item === 'object' && item !== null && 'msg' in item ? String(item.msg) : String(item),
    )
    return messages.join('; ') || undefined
  }
  return undefined
}

async function request<T>(path: string, fallback: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      ...init,
      headers: init.body ? { 'Content-Type': 'application/json' } : {},
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('Cannot reach the PR Pilot server. Check that it is running.', 0)
  }
  // Proxies answer timeouts with HTML, so never assume the body is JSON.
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(detailMessage(body) ?? `${fallback} (HTTP ${response.status})`, response.status)
  return body as T
}

export function getConfig(signal?: AbortSignal): Promise<ServerConfig> {
  return request('/api/pr-pilot/config', 'Could not read the server status', { signal })
}

export function analyzeIssue(payload: AnalyzeRequest, signal?: AbortSignal): Promise<AnalyzeResponse> {
  return request('/api/pr-pilot/analyze', 'Analysis failed', { method: 'POST', body: JSON.stringify(payload), signal })
}

export function executeFix(payload: ExecuteRequest): Promise<ExecuteResponse> {
  return request('/api/pr-pilot/execute', 'Running the fix failed', { method: 'POST', body: JSON.stringify(payload) })
}
