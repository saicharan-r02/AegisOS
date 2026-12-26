import { RotateCcw, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { Theme } from '../../hooks/useTheme.ts'
import { prefersReducedMotion } from '../../lib/motion.ts'
import { Fabric } from '../../stitch/Fabric.ts'

/** The interactive sample bug: drag the needle, or press the button. */
export function StitchStage({ theme }: { theme: Theme }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const fabric = useRef<Fabric | null>(null)
  const [sewn, setSewn] = useState(false)
  const [touched, setTouched] = useState(false)

  useEffect(() => {
    const element = canvas.current!
    let live: Fabric | null = null
    let observer: ResizeObserver | null = null
    let cancelled = false
    // measure characters only once the code font has arrived
    const fonts = document.fonts?.load("500 16px 'JetBrains Mono Variable'") ?? Promise.resolve()
    void fonts
      .catch(() => undefined)
      .then(() => {
        if (cancelled) return
        live = new Fabric(element, { reduced: prefersReducedMotion(), onSewn: setSewn, onTouched: () => setTouched(true) })
        fabric.current = live
        observer = new ResizeObserver(() => live?.resize())
        observer.observe(element)
      })
    return () => {
      cancelled = true
      observer?.disconnect()
      live?.dispose()
      fabric.current = null
    }
  }, [])

  // the theme attribute is set by an effect higher up, so read the colours a frame later
  useEffect(() => {
    const frame = requestAnimationFrame(() => fabric.current?.restyle())
    return () => cancelAnimationFrame(frame)
  }, [theme])

  return (
    <div className="stage">
      <p className="sr-only">
        A sample bug: a Python function opens a CSV file as utf-8, so a byte order mark becomes part of the first column
        name. The fix is to open it as utf-8-sig.
      </p>
      <div className="cloth">
        <canvas ref={canvas} aria-hidden="true" />
        {!touched && !sewn && (
          <span className="drag-hint" aria-hidden="true">
            drag the needle →
          </span>
        )}
      </div>
      <div className="stage-foot">
        <p className={sewn ? 'output good' : 'output bad'} role="status">
          <span>$ python report.py</span>
          <b>{sewn ? "{'id': '1', 'name': 'Ada'}" : "KeyError: 'id'"}</b>
          <small>sample</small>
        </p>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setTouched(true)
            if (sewn) fabric.current?.tear()
            else fabric.current?.sew()
          }}
        >
          {sewn ? <RotateCcw size={14} aria-hidden="true" /> : <Sparkles size={14} aria-hidden="true" />}
          {sewn ? 'Tear it again' : 'Stitch it for me'}
        </button>
      </div>
    </div>
  )
}
