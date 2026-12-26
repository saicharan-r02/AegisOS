import { Play } from 'lucide-react'
import { DiffView } from './DiffView.tsx'
import { parseDiff } from '../lib/diff.ts'
import { SAMPLE_RUN } from '../lib/sample.ts'

const OUTPUTS = [
  ['Root cause', 'What breaks, why, and which files are involved.'],
  ['Patch', 'A diff you can read, download and apply.'],
  ['Tests', 'A regression test for the bug.'],
  ['Checklist', 'Fork to merged: every git command, filled in.'],
  ['Pull request text', 'Title, description, commit message and branch, editable.'],
]

export function Welcome({ onSample }: { onSample: () => void }) {
  return (
    <div className="welcome">
      <h1>Read the issue. Review the fix. Open the pull request.</h1>
      <p className="lede">Paste an issue link and PR Pilot drafts the work of a first pull request. You stay in charge of every line that gets pushed.</p>
      <button type="button" className="btn" onClick={onSample}>
        <Play size={14} aria-hidden="true" /> Explore a sample result
      </button>

      <div className="welcome-grid">
        <dl className="outputs">
          {OUTPUTS.map(([term, text]) => (
            <div key={term}>
              <dt>{term}</dt>
              <dd>{text}</dd>
            </div>
          ))}
        </dl>
        <figure className="peek">
          <figcaption>Sample patch</figcaption>
          <DiffView files={parseDiff(String(SAMPLE_RUN.response.analysis?.patch))} />
        </figure>
      </div>
    </div>
  )
}
