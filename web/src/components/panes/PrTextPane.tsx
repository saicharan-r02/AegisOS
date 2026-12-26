import type { PrDraft } from '../../lib/draft.ts'
import { CopyButton } from '../CodeBlock.tsx'

interface Props {
  draft: PrDraft
  issueNumber: string
  onChange: (draft: PrDraft) => void
}

const FIELDS: { key: keyof PrDraft; label: string; rows?: number; max: number }[] = [
  { key: 'title', label: 'Pull request title', max: 300 },
  { key: 'body', label: 'Description (Markdown)', rows: 16, max: 60_000 },
  { key: 'commit', label: 'Commit message', max: 2000 },
  { key: 'branch', label: 'Branch name', max: 100 },
]

export function PrTextPane({ draft, issueNumber, onChange }: Props) {
  return (
    <div className="stack">
      <p className="muted">Edit anything here before you copy it. “Run the fix” uses your version.</p>
      {FIELDS.map(({ key, label, rows, max }) => {
        const id = `draft-${key}`
        const text = key === 'commit' ? `${draft.commit}\n\nFixes #${issueNumber}` : draft[key]
        return (
          <div className="field" key={key}>
            <div className="field-head">
              <label htmlFor={id}>{label}</label>
              <CopyButton text={text} />
            </div>
            {rows ? (
              <textarea id={id} rows={rows} maxLength={max} value={draft[key]} onChange={(e) => onChange({ ...draft, [key]: e.target.value })} />
            ) : (
              <input id={id} maxLength={max} spellCheck={key !== 'branch'} value={draft[key]} onChange={(e) => onChange({ ...draft, [key]: e.target.value })} />
            )}
          </div>
        )
      })}
    </div>
  )
}
