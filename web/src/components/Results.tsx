import { Download, ExternalLink } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { parseDiff } from '../lib/diff.ts'
import { buildDraft } from '../lib/draft.ts'
import { asText } from '../lib/format.ts'
import { prefersReducedMotion } from '../lib/motion.ts'
import { downloadText, toMarkdown } from '../lib/report.ts'
import type { Run, ServerConfig } from '../types.ts'
import { AnalysisPane } from './panes/AnalysisPane.tsx'
import { GuidePane } from './panes/GuidePane.tsx'
import { PatchPane } from './panes/PatchPane.tsx'
import { PrTextPane } from './panes/PrTextPane.tsx'
import { TestsPane } from './panes/TestsPane.tsx'

const PARTS = ['Analysis', 'Patch', 'Tests', 'Checklist', 'Pull request'] as const
type Part = (typeof PARTS)[number]
const anchor = (part: Part) => `part-${part.toLowerCase().replace(' ', '-')}`

interface Props {
  run: Run
  config: ServerConfig | null
}

/** Which part of the document is under the reader's eye. */
function useReading() {
  const [active, setActive] = useState<Part>('Analysis')
  useEffect(() => {
    const spy = () => {
      let current: Part = PARTS[0]
      for (const part of PARTS) {
        const top = document.getElementById(anchor(part))?.getBoundingClientRect().top
        if (top !== undefined && top < window.innerHeight * 0.4) current = part
      }
      // the last part may be too short to reach the line above
      if (window.scrollY + window.innerHeight >= document.body.scrollHeight - 4) current = PARTS[PARTS.length - 1]
      setActive(current)
    }
    window.addEventListener('scroll', spy, { passive: true })
    return () => window.removeEventListener('scroll', spy)
  }, [])
  return active
}

export function Results({ run, config }: Props) {
  const { response, context } = run
  const active = useReading()
  const [draft, setDraft] = useState(() => buildDraft(response, context))
  const patch = asText(response.analysis?.patch)
  const files = useMemo(() => parseDiff(patch), [patch])
  const kind = asText(response.analysis?.kind)
  const difficulty = asText(response.analysis?.difficulty)

  const badge: Partial<Record<Part, number>> = {
    Patch: files.length,
    Checklist: response.guide.length,
  }

  const panes: Record<Part, ReactNode> = {
    Analysis: <AnalysisPane response={response} />,
    Patch: <PatchPane run={run} files={files} patch={patch} draft={draft} config={config} />,
    Tests: <TestsPane tests={asText(response.analysis?.tests)} />,
    Checklist: <GuidePane run={run} branch={draft.branch} />,
    'Pull request': <PrTextPane draft={draft} onChange={setDraft} issueNumber={context.number} />,
  }

  return (
    <article className="results">
      {run.sample && <p className="alert info">This is a built-in sample, not a real repository. Run an analysis to get your own.</p>}
      <header className="results-head">
        <div>
          <p className="kicker">
            <code>
              {response.owner}/{response.repo} #{response.issue_number}
            </code>
          </p>
          <h1>{draft.title}</h1>
          <ul className="tags">
            {kind && <li>{kind}</li>}
            {difficulty && <li className={`level-${difficulty.toLowerCase()}`}>{difficulty}</li>}
            {response.fetched_from_github && <li>read from GitHub</li>}
            {response.files_read?.length ? <li title={response.files_read.join(', ')}>code read: {response.files_read.join(', ')}</li> : null}
          </ul>
        </div>
        <div className="head-actions">
          <a className="btn btn-sm" href={response.issue_url} target="_blank" rel="noreferrer noopener">
            <ExternalLink size={13} aria-hidden="true" /> Issue
          </a>
          <button type="button" className="btn btn-sm" onClick={() => downloadText(`${response.repo}-${response.issue_number}.md`, toMarkdown(run, draft))}>
            <Download size={13} aria-hidden="true" /> Report
          </button>
        </div>
      </header>

      {!!response.warnings?.length && (
        <div className="alert warn" role="status">
          <strong>Check before you send this</strong>
          <ul>
            {response.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      <nav className="seam-nav" aria-label="Result sections">
        {PARTS.map((part) => (
          <button
            key={part}
            type="button"
            aria-current={part === active ? 'true' : undefined}
            onClick={() => document.getElementById(anchor(part))?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth' })}
          >
            {part}
            {!!badge[part] && <span>{badge[part]}</span>}
          </button>
        ))}
      </nav>

      <div className="seam">
        {PARTS.map((part) => (
          <section key={part} id={anchor(part)} className="seam-part" aria-label={part}>
            <h2 className="seam-title">{part}</h2>
            {panes[part]}
          </section>
        ))}
      </div>
    </article>
  )
}
