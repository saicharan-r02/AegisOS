import { ArrowRight, GitPullRequestArrow } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import type { FormValues } from '../hooks/useAnalysis.ts'
import { parseIssueForm } from '../lib/format.ts'
import { load, save } from '../lib/storage.ts'

interface Props {
  loading: boolean
  error: string
  initialUrl: string
  onSubmit: (values: FormValues) => void
}

const USERNAME_KEY = 'prpilot.username'
const TEXT_LIMIT = 100_000

export function IssueForm({ loading, error, initialUrl, onSubmit }: Props) {
  const [url, setUrl] = useState(initialUrl)
  const [username, setUsername] = useState(() => load(USERNAME_KEY, ''))
  const [issueText, setIssueText] = useState('')
  const parsed = parseIssueForm(url, username, '')

  const submit = (event?: FormEvent) => {
    event?.preventDefault()
    if (loading) return
    save(USERNAME_KEY, username.trim())
    onSubmit({ url, username, issueText })
  }
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) submit()
  }

  return (
    <form className="form" onSubmit={submit} onKeyDown={onKeyDown} noValidate>
      <div className="field">
        <label htmlFor="url">GitHub issue link</label>
        <input id="url" type="url" placeholder="https://github.com/owner/repo/issues/123" autoComplete="off" spellCheck={false} value={url} maxLength={500} onChange={(e) => setUrl(e.target.value)} aria-describedby="url-preview" />
        <p id="url-preview" className="preview" aria-live="polite">
          {parsed ? (
            <>
              <GitPullRequestArrow size={13} aria-hidden="true" />
              <code>
                {parsed.owner}/{parsed.repo} #{parsed.number}
              </code>
            </>
          ) : url.trim() ? (
            'Not an issue or pull request link yet.'
          ) : (
            'Issue and pull request links both work.'
          )}
        </p>
      </div>

      <div className="field">
        <label htmlFor="me">
          Your GitHub username <span className="optional">optional</span>
        </label>
        <input id="me" placeholder="octocat" autoComplete="username" spellCheck={false} value={username} maxLength={39} onChange={(e) => setUsername(e.target.value)} />
      </div>

      <div className="field">
        <label htmlFor="txt">
          Code, logs or issue text <span className="optional">optional</span>
        </label>
        <textarea id="txt" rows={7} spellCheck={false} maxLength={TEXT_LIMIT} placeholder="Paste the file where the bug lives for a more accurate patch. Leave empty to read the issue from GitHub." value={issueText} onChange={(e) => setIssueText(e.target.value)} />
        {issueText.length > 0 && (
          <p className="count">
            {issueText.length.toLocaleString()} characters
            {issueText.length > 24_000 && '. Only the first 24,000 are sent to the model.'}
          </p>
        )}
      </div>

      {error && (
        <p className="alert bad" role="alert">
          {error}
        </p>
      )}

      <button className="btn btn-primary btn-block" type="submit" disabled={loading}>
        {loading ? 'Analyzing…' : 'Analyze issue'}
        {!loading && <ArrowRight size={15} aria-hidden="true" />}
      </button>
      <p className="kbd-hint">
        <kbd>Ctrl</kbd> / <kbd>⌘</kbd> + <kbd>Enter</kbd>
      </p>
    </form>
  )
}
