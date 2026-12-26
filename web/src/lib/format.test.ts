import { describe, expect, it } from 'vitest'
import { asItems, parseIssueForm, PLACEHOLDER_USERNAME, timeAgo, usernameForApi } from './format.ts'

describe('parseIssueForm', () => {
  it('accepts issue and pull request links', () => {
    expect(parseIssueForm(' https://github.com/a/b.js/issues/7 ', '', '')).toMatchObject({ owner: 'a', repo: 'b.js', number: '7' })
    expect(parseIssueForm('https://github.com/a/b/pull/9', 'me', '')?.username).toBe('me')
  })

  it('rejects other links', () => {
    expect(parseIssueForm('https://github.com/a/b', '', '')).toBeNull()
  })

  it('never sends the placeholder username to the server', () => {
    expect(usernameForApi(PLACEHOLDER_USERNAME)).toBe('')
  })
})

describe('model output helpers', () => {
  it('turns a lone string into a list', () => {
    expect(asItems('one')).toEqual(['one'])
    expect(asItems({})).toEqual([])
  })

  it('describes elapsed time', () => {
    expect(timeAgo(0, 30_000)).toBe('just now')
    expect(timeAgo(0, 3 * 3_600_000)).toBe('3 h ago')
  })
})
