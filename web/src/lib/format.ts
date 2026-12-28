import type { IssueContext } from '../types.ts'

export const PLACEHOLDER_USERNAME = 'YOUR-USERNAME'

const ISSUE_URL = /github\.com\/([\w.-]+)\/([\w.-]+)\/(?:issues|pull)\/(\d+)/i

export function parseIssueForm(rawUrl: string, rawUsername: string, rawIssueText: string): IssueContext | null {
  const url = rawUrl.trim()
  const match = url.match(ISSUE_URL)
  if (!match) return null
  return {
    owner: match[1],
    repo: match[2],
    number: match[3],
    username: rawUsername.trim().replace(/[^\w-]/g, '') || PLACEHOLDER_USERNAME,
    url,
    issueText: rawIssueText.trim(),
  }
}

// Send an empty value instead of the UI placeholder.
export function usernameForApi(username: string): string {
  return username === PLACEHOLDER_USERNAME ? '' : username
}

export function asText(value: unknown): string {
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map(asText).join('\n\n')
  if (value === undefined || value === null) return ''
  return JSON.stringify(value, null, 2)
}

export function itemText(item: unknown): string {
  return typeof item === 'string' ? item : JSON.stringify(item)
}

// Normalize a lone model string as one list item.
export function asItems(value: unknown): unknown[] {
  if (Array.isArray(value)) return value
  return typeof value === 'string' && value.trim() ? [value] : []
}

export function stringsOnly(value: unknown): string[] {
  return asItems(value).filter((item): item is string => typeof item === 'string')
}

export function timeAgo(then: number, now = Date.now()): string {
  const minutes = Math.floor((now - then) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  const days = Math.floor(hours / 24)
  return days === 1 ? 'yesterday' : `${days} days ago`
}
