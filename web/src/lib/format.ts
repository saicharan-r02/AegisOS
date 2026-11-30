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

// API expects an empty string rather than the UI placeholder when username is omitted.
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

// LLMs sometimes return a string or object instead of a list; degrade to empty.
export function asItems(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

export function stringsOnly(value: unknown): string[] {
  return asItems(value).filter((item): item is string => typeof item === 'string')
}
