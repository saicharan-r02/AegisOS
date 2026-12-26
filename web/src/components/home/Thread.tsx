import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { parseDiff } from '../../lib/diff.ts'
import { prefersReducedMotion } from '../../lib/motion.ts'
import { SAMPLE_RUN } from '../../lib/sample.ts'
import { DiffView } from '../DiffView.tsx'

const sample = SAMPLE_RUN.response
const analysis = sample.analysis!

const STEPS: { name: string; title: string; text: string; proof: ReactNode }[] = [
  {
    name: 'Issue',
    title: 'Start with what hurts.',
    text: 'Paste a GitHub issue link. PR Pilot reads the issue, plus any code or logs you add.',
    proof: (
      <div className="slip">
        <code>
          {sample.owner}/{sample.repo} #{sample.issue_number}
        </code>
        <p>{String(analysis.summary)}</p>
      </div>
    ),
  },
  {
    name: 'Cause',
    title: 'Follow it to the loose end.',
    text: 'The model names the likely cause and files. Treat it as a lead to check, not a verdict.',
    proof: (
      <div className="slip">
        <p>{String(analysis.rootCause)}</p>
        <code>{(analysis.affected as string[]).join('  ·  ')}</code>
      </div>
    ),
  },
  {
    name: 'Patch',
    title: 'See every stitch before it is made.',
    text: 'The fix arrives as a diff to read, download and apply. Reading it pushes nothing.',
    proof: <DiffView files={parseDiff(String(analysis.patch))} />,
  },
  {
    name: 'Test',
    title: 'Pull on the seam.',
    text: 'A regression test is drafted with the fix. Run it yourself: the server only checks that changed Python files parse.',
    proof: (
      <pre className="slip">
        <code>{String(analysis.tests)}</code>
      </pre>
    ),
  },
  {
    name: 'Pull request',
    title: 'Sign it with your own name.',
    text: 'Branch, commit, title and description are ready to edit. Follow the git checklist to open it yourself.',
    proof: (
      <dl className="slip">
        <dt>Branch</dt>
        <dd>{sample.branch}</dd>
        <dt>Commit</dt>
        <dd>{sample.commit}</dd>
        <dt>Title</dt>
        <dd>{sample.pr_title}</dd>
      </dl>
    ),
  },
]

/** Five steps joined by one thread that draws itself as you scroll. */
export function Thread() {
  const box = useRef<HTMLDivElement>(null)
  const path = useRef<SVGPathElement>(null)
  const [shape, setShape] = useState({ d: '', width: 0, height: 0 })

  useEffect(() => {
    const element = box.current!
    const measure = () => {
      const width = element.clientWidth
      const narrow = width < 760
      const first = element.querySelector<HTMLElement>('[data-knot]')!
      const x = narrow ? first.offsetLeft + 14 : width / 2
      const swing = narrow ? 9 : 110
      let from = 0
      let d = `M${x} 0`
      element.querySelectorAll<HTMLElement>('[data-knot]').forEach((knot, i) => {
        const to = knot.offsetTop + 22
        const side = i % 2 ? -swing : swing
        d += ` C${x + side} ${from + (to - from) * 0.35}, ${x - side} ${from + (to - from) * 0.65}, ${x} ${to}`
        from = to
      })
      d += ` L${x} ${element.clientHeight}`
      setShape({ d, width, height: element.clientHeight })
    }
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const line = path.current
    if (!line || !shape.d) return
    const length = line.getTotalLength()
    line.style.strokeDasharray = `${length}`
    const draw = () => {
      const top = box.current!.getBoundingClientRect().top
      const share = prefersReducedMotion() ? 1 : Math.min(1, Math.max(0, (window.innerHeight * 0.75 - top) / shape.height))
      line.style.strokeDashoffset = `${length * (1 - share)}`
    }
    draw()
    window.addEventListener('scroll', draw, { passive: true })
    return () => window.removeEventListener('scroll', draw)
  }, [shape])

  return (
    <div className="thread" ref={box}>
      <svg width={shape.width} height={shape.height} aria-hidden="true">
        <path d={shape.d} className="thread-ghost" />
        <path ref={path} d={shape.d} className="thread-line" />
      </svg>
      <ol>
        {STEPS.map((step, i) => (
          <li key={step.name} data-knot>
            <span className="knot" aria-hidden="true">
              {i + 1}
            </span>
            <div className="thread-words">
              <p className="kicker">{step.name}</p>
              <h2>{step.title}</h2>
              <p>{step.text}</p>
            </div>
            <div className="thread-proof">{step.proof}</div>
          </li>
        ))}
      </ol>
    </div>
  )
}
