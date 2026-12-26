import { Square } from 'lucide-react'
import { useEffect, useState } from 'react'
import { prefersReducedMotion } from '../lib/motion.ts'

interface Props {
  owner: string
  repo: string
  number: string
  startedAt: number
  onCancel: () => void
}

const SEAM = 'M10 45 C90 5 150 85 230 45 S370 5 450 45 S530 70 590 45'

/** The server answers in one response, so this shows elapsed time, not invented stages. */
export function Progress({ owner, repo, number, startedAt, onCancel }: Props) {
  const [now, setNow] = useState(startedAt)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(timer)
  }, [])
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000))

  return (
    <div className="progress" aria-busy="true">
      <div className="progress-head">
        <div>
          <p className="kicker">Stitching</p>
          <h1>
            <code>
              {owner}/{repo} #{number}
            </code>
          </h1>
        </div>
        <span className="elapsed" role="timer">
          {seconds}s
        </span>
      </div>
      <svg className="sewing" viewBox="0 0 600 90" role="progressbar" aria-label="Analysis in progress">
        <path d={SEAM} />
        <g>
          <path className="sewing-needle" d="M22 0 L-20 -4 Q-26 0 -20 4 Z" />
          {prefersReducedMotion() ? null : <animateMotion dur="3.2s" repeatCount="indefinite" rotate="auto" path={SEAM} />}
        </g>
      </svg>
      <p className="muted">
        The server reads the issue, reads the files it is about, asks the model for a fix, then builds your checklist. This can take a few minutes.
      </p>
      <button type="button" className="btn btn-sm" onClick={onCancel}>
        <Square size={12} aria-hidden="true" /> Stop waiting
      </button>
    </div>
  )
}
