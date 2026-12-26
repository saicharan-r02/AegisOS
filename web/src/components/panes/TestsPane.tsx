import { CodeBlock } from '../CodeBlock.tsx'

export function TestsPane({ tests }: { tests: string }) {
  if (!tests) return <p className="alert warn">No test was generated for this issue.</p>
  return (
    <div className="stack">
      <p className="muted">The model wrote this and it has not been run. Read it first, then run it: it should fail before the patch and pass after.</p>
      <CodeBlock title="Regression test" text={tests} />
    </div>
  )
}
