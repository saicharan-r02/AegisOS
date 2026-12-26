import { asItems, asText, itemText } from '../../lib/format.ts'
import type { AnalyzeResponse } from '../../types.ts'

function List({ title, value, ordered }: { title: string; value: unknown; ordered?: boolean }) {
  const items = asItems(value)
  if (items.length === 0) return null
  const Tag = ordered ? 'ol' : 'ul'
  return (
    <section className="block">
      <h2>{title}</h2>
      <Tag className={ordered ? 'steps' : 'plain'}>
        {items.map((item, index) => (
          <li key={index}>{itemText(item)}</li>
        ))}
      </Tag>
    </section>
  )
}

export function AnalysisPane({ response }: { response: AnalyzeResponse }) {
  const analysis = response.analysis
  if (!analysis) {
    return (
      <div className="alert warn">
        <strong>No analysis this time.</strong> {response.ai_error || 'The model did not return a result.'} The checklist and pull request text are still ready to use.
      </div>
    )
  }
  const affected = asItems(analysis.affected)
  return (
    <div className="analysis">
      <div>
        <section className="block">
          <h2>Summary</h2>
          <p>{asText(analysis.summary) || 'Not provided.'}</p>
        </section>
        <section className="block cause">
          <h2>Root cause</h2>
          <p>{asText(analysis.rootCause) || 'Not provided.'}</p>
        </section>
        <List title="Fix plan" value={analysis.plan} ordered />
      </div>
      <aside>
        {affected.length > 0 && (
          <section className="block">
            <h2>Likely affected files</h2>
            <ul className="files">
              {affected.map((file, index) => (
                <li key={index}>
                  <code>{itemText(file)}</code>
                </li>
              ))}
            </ul>
          </section>
        )}
        <List title="Risks" value={analysis.risks} />
        <List title="Ask the maintainers" value={analysis.questions} />
        <p className="fineprint">The model only sees what was provided. Check the patch against the real code before you commit.</p>
      </aside>
    </div>
  )
}
