import { useCallback, useEffect, useRef, useState } from 'react'
import { analyzeIssue } from '../api.ts'
import { parseIssueForm, usernameForApi } from '../lib/format.ts'
import { forgetOldRuns } from '../lib/storage.ts'
import type { Run } from '../types.ts'

export interface FormValues {
  url: string
  username: string
  issueText: string
}

export const BAD_URL_MESSAGE = 'Paste a full issue link, for example https://github.com/owner/repo/issues/123'

export function useAnalysis() {
  const [current, setCurrent] = useState<Run | null>(null)
  const [loading, setLoading] = useState<{ owner: string; repo: string; number: string; startedAt: number } | null>(null)
  const [error, setError] = useState('')
  const controller = useRef<AbortController | null>(null)

  useEffect(forgetOldRuns, [])

  const run = useCallback(
    async (values: FormValues) => {
      setError('')
      const context = parseIssueForm(values.url, values.username, values.issueText)
      if (!context) {
        setError(BAD_URL_MESSAGE)
        return
      }
      controller.current?.abort()
      const abort = new AbortController()
      controller.current = abort
      setLoading({ owner: context.owner, repo: context.repo, number: context.number, startedAt: Date.now() })
      try {
        const response = await analyzeIssue(
          {
            issue_url: context.url,
            github_username: usernameForApi(context.username),
            issue_text: context.issueText,
            provider: 'nvidia',
          },
          abort.signal,
        )
        const result: Run = { id: `${Date.now()}`, at: Date.now(), response, context }
        setCurrent(result)
      } catch (err) {
        if (abort.signal.aborted) return
        setError(err instanceof Error ? err.message : 'Analysis failed')
      } finally {
        if (controller.current === abort) setLoading(null)
      }
    },
    [],
  )

  const cancel = useCallback(() => {
    controller.current?.abort()
    setLoading(null)
  }, [])

  const show = useCallback((selected: Run | null) => {
    controller.current?.abort()
    setLoading(null)
    setError('')
    setCurrent(selected)
  }, [])

  return { current, loading, error, run, cancel, show }
}
