import { useState } from 'react'
import { PLACEHOLDER_USERNAME } from '../../lib/format.ts'
import type { Run } from '../../types.ts'
import { CodeBlock } from '../CodeBlock.tsx'

export function GuidePane({ run, branch }: { run: Run; branch: string }) {
  const { response } = run
  const [done, setDone] = useState<number[]>([])

  const toggle = (step: number) => {
    setDone(done.includes(step) ? done.filter((n) => n !== step) : [...done, step])
  }
  // Keep the commands in step with a branch name edited on the Pull request tab.
  const withBranch = (command: string) =>
    response.branch && branch && branch !== response.branch ? command.replaceAll(response.branch, branch) : command

  const total = response.guide.length
  return (
    <div className="stack">
      {response.github_username === PLACEHOLDER_USERNAME && (
        <p className="alert info">Add your GitHub username and analyze again to fill it into every command.</p>
      )}
      <div className="meter-row">
        <div className="meter" aria-hidden="true">
          <span style={{ width: `${total ? (done.length / total) * 100 : 0}%` }} />
        </div>
        <span>
          {done.length} of {total} done
        </span>
      </div>
      <ol className="checklist">
        {response.guide.map((step) => (
          <li key={step.step_number} className={done.includes(step.step_number) ? 'done' : undefined}>
            <input type="checkbox" id={`step-${step.step_number}`} checked={done.includes(step.step_number)} onChange={() => toggle(step.step_number)} />
            <div>
              <label htmlFor={`step-${step.step_number}`}>
                {step.step_number}. {step.title}
              </label>
              <p>{step.description}</p>
              <CodeBlock title={step.command.startsWith('http') ? 'Link' : 'Terminal'} text={withBranch(step.command)} />
            </div>
          </li>
        ))}
      </ol>
    </div>
  )
}
