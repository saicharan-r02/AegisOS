import { ArrowRight, Play } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { BAD_URL_MESSAGE } from '../../hooks/useAnalysis.ts'
import type { Theme } from '../../hooks/useTheme.ts'
import { parseIssueForm } from '../../lib/format.ts'
import { StitchStage } from './StitchStage.tsx'
import { Thread } from './Thread.tsx'

interface Props {
  theme: Theme
  onAnalyze: (url: string) => void
  onOpen: () => void
  onSample: () => void
}

export function Home({ theme, onAnalyze, onOpen, onSample }: Props) {
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!parseIssueForm(url, '', '')) setError(BAD_URL_MESSAGE)
    else onAnalyze(url)
  }

  return (
    <div className="home-page">
      <section className="hero">
        <header className="hero-head">
          <h1>
            Every bug is a tear. <em>Stitch it shut.</em>
          </h1>
          <div>
            <p>PR Pilot turns a GitHub issue into a cause, a patch, a test and a pull request you can read first.</p>
            <form className="quick" onSubmit={submit} noValidate>
              <label className="sr-only" htmlFor="quick-url">
                GitHub issue link
              </label>
              <input
                id="quick-url"
                type="url"
                placeholder="https://github.com/owner/repo/issues/123"
                value={url}
                maxLength={500}
                autoComplete="off"
                spellCheck={false}
                onChange={(e) => {
                  setUrl(e.target.value)
                  setError('')
                }}
              />
              <button type="submit" className="btn btn-primary">
                Stitch mine <ArrowRight size={15} aria-hidden="true" />
              </button>
              {error && (
                <p className="alert bad" role="alert">
                  {error}
                </p>
              )}
            </form>
          </div>
        </header>
        <StitchStage theme={theme} />
      </section>

      <Thread />

      <section className="finale">
        <h2>Your repository. Your needle.</h2>
        <div className="finale-actions">
          <button type="button" className="btn btn-primary" onClick={onOpen}>
            Open the workbench <ArrowRight size={15} aria-hidden="true" />
          </button>
          <button type="button" className="btn" onClick={onSample}>
            <Play size={14} aria-hidden="true" /> Explore a sample result
          </button>
        </div>
        <dl className="limits">
          <div>
            <dt>It does</dt>
            <dd>Draft a cause, patch, test, checklist and pull request text from an issue.</dd>
          </div>
          <div>
            <dt>It does not</dt>
            <dd>Guarantee the patch is right, run your test suite, or push anything unless the owner enables it.</dd>
          </div>
        </dl>
      </section>
    </div>
  )
}
