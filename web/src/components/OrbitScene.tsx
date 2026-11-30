import { useEffect, useRef } from 'react'
import type { SceneController } from '../scene/createScene.ts'

interface Props {
  onReady: (controller: SceneController | null) => void
}

// Lazy-load three.js so the form paints before WebGL initializes.
export function OrbitScene({ onReady }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return

    let cancelled = false
    let controller: SceneController | null = null

    import('../scene/createScene.ts')
      .then(({ createScene }) => {
        if (cancelled) return
        controller = createScene(canvas)
        onReady(controller)
      })
      .catch(() => {
        // The background is decorative; the page works without it.
        canvas.hidden = true
      })

    return () => {
      cancelled = true
      controller?.dispose()
      onReady(null)
    }
  }, [onReady])

  return <canvas id="bg" ref={canvasRef} aria-hidden="true" />
}
