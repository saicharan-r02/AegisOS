import { CODE, FIXED_LINE, TORN_LINE, clamp, colours, gapAt, openAt, tornChar } from './geometry.ts'

/*
  Code drawn as cloth on a canvas. Each character hangs on a spring, so the pointer
  pushes it aside. One line is torn; dragging the needle across the page sews it up.
*/

interface Glyph {
  line: number
  column: number
  x: number
  y: number
  vx: number
  vy: number
}

interface Options {
  reduced: boolean
  onSewn: (sewn: boolean) => void
  onTouched: () => void
}

const FONT = "'JetBrains Mono Variable', ui-monospace, monospace"

export class Fabric {
  private canvas: HTMLCanvasElement
  private ctx: CanvasRenderingContext2D
  private options: Options
  private glyphs: Glyph[] = []
  private kinds = CODE.map(colours)
  private width = 0
  private height = 0
  private size = 16
  private cell = 10
  private leading = 30
  private left = 0
  private needle = 0 // 0 = torn, 1 = sewn
  private goal: number | null = null
  private dragging = false
  private pointer: { x: number; y: number } | null = null
  private raf = 0
  private last = 0
  private sewn = false
  private ink: Record<string, string> = {}

  constructor(canvas: HTMLCanvasElement, options: Options) {
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('no 2d canvas')
    this.canvas = canvas
    this.ctx = ctx
    this.options = options
    CODE.forEach((text, line) => {
      const length = line === TORN_LINE ? FIXED_LINE.length : text.length
      for (let column = 0; column < length; column++) this.glyphs.push({ line, column, x: -1, y: -1, vx: 0, vy: 0 })
    })
    canvas.addEventListener('pointerdown', this.down)
    canvas.addEventListener('pointermove', this.move)
    canvas.addEventListener('pointerup', this.up)
    canvas.addEventListener('pointercancel', this.up)
    canvas.addEventListener('pointerleave', this.leave)
  }

  /** Read the theme colours from CSS, then redraw. */
  restyle() {
    const style = getComputedStyle(this.canvas)
    for (const name of ['text', 'muted', 'accent', 'ok', 'bad', 'bg-sunken']) this.ink[name] = style.getPropertyValue(`--${name}`).trim()
    this.wake()
  }

  resize() {
    const box = this.canvas.getBoundingClientRect()
    const ratio = Math.min(window.devicePixelRatio || 1, 2)
    const first = this.width === 0
    this.width = box.width
    this.height = box.height
    this.canvas.width = Math.round(box.width * ratio)
    this.canvas.height = Math.round(box.height * ratio)
    this.ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    const longest = Math.max(...CODE.map((l) => l.length))
    this.size = Math.min(24, Math.max(11, (box.width - 40) / (longest * 0.6 + 3)))
    this.ctx.font = `500 ${this.size}px ${FONT}`
    this.cell = this.ctx.measureText('M').width
    this.leading = Math.min(this.size * 2, box.height / (CODE.length + 2.2))
    this.left = Math.max(12 + this.cell * 3, (box.width - this.cell * longest) / 2)
    for (const g of this.glyphs) {
      const home = this.home(g)
      if (first && !this.options.reduced) {
        // the cloth assembles itself on first sight
        g.x = home.x + (Math.random() - 0.5) * box.width * 0.6
        g.y = home.y + (Math.random() - 0.5) * box.height
      } else {
        g.x = home.x
        g.y = home.y
      }
    }
    this.restyle()
  }

  sew() {
    this.animateTo(1)
  }

  tear() {
    this.animateTo(0)
  }

  dispose() {
    cancelAnimationFrame(this.raf)
    this.raf = 0
    this.canvas.removeEventListener('pointerdown', this.down)
    this.canvas.removeEventListener('pointermove', this.move)
    this.canvas.removeEventListener('pointerup', this.up)
    this.canvas.removeEventListener('pointercancel', this.up)
    this.canvas.removeEventListener('pointerleave', this.leave)
  }

  private animateTo(value: number) {
    if (this.options.reduced) {
      this.needle = value
      this.goal = null
      this.report()
    } else this.goal = value
    this.wake()
  }

  private get midline() {
    return this.height / 2
  }

  /** A smaller needle on phones, so it does not cover the code. */
  private get scale() {
    return this.width < 520 ? 0.55 : 1
  }

  private get edge() {
    return 46 * this.scale
  }

  private needleX() {
    return this.edge + this.needle * (this.width - this.edge * 2)
  }

  private opening(x: number, shape = gapAt) {
    if (this.needle >= 1) return 0
    const at = this.needle <= 0 ? -200 : this.needleX()
    return shape(x, at) * this.leading * 0.62
  }

  private home(g: Glyph) {
    const x = this.left + g.column * this.cell
    const shift = g.line === TORN_LINE ? 0 : this.opening(x, openAt) * (g.line < TORN_LINE ? -1 : 1)
    return { x, y: this.midline + (g.line - TORN_LINE) * this.leading + shift }
  }

  private local(e: PointerEvent) {
    const box = this.canvas.getBoundingClientRect()
    return { x: e.clientX - box.left, y: e.clientY - box.top }
  }

  private follow(x: number) {
    this.needle = clamp((x - this.edge) / (this.width - this.edge * 2))
    this.report()
  }

  private down = (e: PointerEvent) => {
    const at = this.local(e)
    if (Math.abs(at.y - this.midline) > this.leading * 1.6 || Math.abs(at.x - this.needleX()) > 70) return
    this.dragging = true
    this.goal = null
    this.canvas.setPointerCapture(e.pointerId)
    this.options.onTouched()
    this.wake()
  }

  private move = (e: PointerEvent) => {
    this.pointer = this.local(e)
    if (this.dragging) this.follow(this.pointer.x)
    const near = Math.abs(this.pointer.y - this.midline) < this.leading * 1.6 && Math.abs(this.pointer.x - this.needleX()) <= 70
    this.canvas.style.cursor = this.dragging ? 'grabbing' : near ? 'grab' : 'default'
    this.wake()
  }

  private up = () => {
    if (this.dragging && this.needle > 0.72) this.sew()
    this.dragging = false
    this.wake()
  }

  private leave = () => {
    this.pointer = null
    this.wake()
  }

  private report() {
    const now = this.needle > 0.985
    if (now !== this.sewn) {
      this.sewn = now
      this.options.onSewn(now)
    }
  }

  private wake() {
    if (this.raf) return
    this.last = performance.now()
    this.raf = requestAnimationFrame(this.tick)
  }

  private tick = (now: number) => {
    this.raf = 0
    // advance by elapsed time, so a slow machine sees the same motion with fewer frames
    const steps = Math.min(6, Math.max(1, Math.round((now - this.last) / 16.7)))
    let busy = false
    for (let i = 0; i < steps; i++) busy = this.step()
    this.draw()
    if (busy) this.wake()
  }

  /** One sixtieth of a second of motion. Returns whether anything is still moving. */
  private step() {
    let busy = this.dragging
    if (this.goal !== null) {
      const step = this.goal > this.needle ? 0.012 : -0.03
      this.needle = clamp(this.needle + step)
      if ((step > 0 && this.needle >= this.goal) || (step < 0 && this.needle <= this.goal)) {
        this.needle = this.goal
        this.goal = null
      }
      this.report()
      busy = true
    }

    for (const g of this.glyphs) {
      const home = this.home(g)
      if (this.options.reduced) {
        g.x = home.x
        g.y = home.y
        continue
      }
      g.vx = (g.vx + (home.x - g.x) * 0.09) * 0.78
      g.vy = (g.vy + (home.y - g.y) * 0.09) * 0.78
      if (this.pointer && !this.dragging) {
        const dx = g.x - this.pointer.x
        const dy = g.y - this.pointer.y
        const distance = Math.hypot(dx, dy)
        if (distance < 70 && distance > 0.1) {
          const push = (1 - distance / 70) * 3.2
          g.vx += (dx / distance) * push
          g.vy += (dy / distance) * push
        }
      }
      g.x += g.vx
      g.y += g.vy
      if (Math.abs(g.vx) + Math.abs(g.vy) > 0.04) busy = true
    }
    return busy
  }

  private draw() {
    const { ctx, ink, width, leading } = this
    const mid = this.midline
    const needleX = this.needleX()
    const half = leading * 0.55
    ctx.clearRect(0, 0, width, this.height)

    // the tear, from edge to edge
    ctx.beginPath()
    for (let x = 0; x <= width; x += 9) ctx.lineTo(x, mid - half - this.opening(x) * 0.8 - (Math.round(x / 9) % 2) * this.opening(x) * 0.18)
    for (let x = width; x >= 0; x -= 9) ctx.lineTo(x, mid + half + this.opening(x) * 0.8 + (Math.round(x / 9) % 3) * this.opening(x) * 0.09)
    ctx.closePath()
    ctx.fillStyle = ink['bg-sunken']
    ctx.fill()
    ctx.lineWidth = 1.2
    ctx.strokeStyle = this.needle >= 1 ? ink.ok : ink.bad
    ctx.globalAlpha = 0.65
    ctx.stroke()
    // loose threads along the unsewn part
    for (let x = needleX + 30; x < width; x += 37) {
      const open = this.opening(x)
      if (open < 3) continue
      ctx.beginPath()
      ctx.moveTo(x, mid - half - open * 0.8)
      ctx.quadraticCurveTo(x + 7, mid - half - open * 0.4, x + 3, mid - half - open * 0.1)
      ctx.moveTo(x + 17, mid + half + open * 0.8)
      ctx.quadraticCurveTo(x + 10, mid + half + open * 0.45, x + 15, mid + half + open * 0.15)
      ctx.stroke()
    }
    ctx.globalAlpha = 1

    // the seam behind the needle
    ctx.strokeStyle = ink.accent
    ctx.lineWidth = 2.4
    ctx.lineCap = 'round'
    if (this.needle > 0) {
      for (let x = 10; x < needleX - 8; x += 19) {
        for (const edge of [-half, half]) {
          ctx.beginPath()
          ctx.moveTo(x, mid + edge - 5)
          ctx.lineTo(x + 7, mid + edge + 5)
          ctx.stroke()
        }
      }
    }

    // characters
    ctx.font = `500 ${this.size}px ${FONT}`
    ctx.textBaseline = 'middle'
    const sewnColumns = Math.floor((needleX - this.left) / this.cell)
    for (const g of this.glyphs) {
      const torn = g.line === TORN_LINE
      const stitched = torn && (this.needle >= 1 || g.column < sewnColumns)
      const char = torn ? tornChar(g.column, stitched ? g.column + 1 : 0) : CODE[g.line][g.column]
      if (char === ' ' || char === '') continue
      const kind = this.kinds[g.line][g.column]
      ctx.fillStyle = torn ? (stitched ? ink.ok : ink.bad) : kind === 'keyword' ? ink.accent : kind === 'string' ? ink.ok : ink.text
      ctx.fillText(char, g.x, g.y)
    }

    ctx.fillStyle = ink.muted
    ctx.globalAlpha = 0.7
    for (let line = 0; line < CODE.length; line++) {
      const y = this.home({ line, column: 0, x: 0, y: 0, vx: 0, vy: 0 }).y
      ctx.fillText(String(line + 7).padStart(2, ' '), this.left - this.cell * 3, y)
    }
    ctx.globalAlpha = 1

    if (this.needle < 1) this.drawNeedle(needleX, mid)
  }

  private drawNeedle(x: number, y: number) {
    const { ctx, ink } = this
    // thread trailing back to the last stitch
    ctx.strokeStyle = ink.accent
    ctx.lineWidth = 2
    ctx.beginPath()
    ctx.moveTo(x - 26, y + 4)
    ctx.bezierCurveTo(x - 60, y + 44, x - 90, y - 4, Math.max(0, x - 130), y + this.leading * 0.55)
    ctx.stroke()
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(-0.16)
    ctx.scale(this.scale, this.scale)
    ctx.fillStyle = ink.text
    ctx.beginPath()
    ctx.moveTo(34, 0)
    ctx.lineTo(-30, -4.5)
    ctx.quadraticCurveTo(-38, 0, -30, 4.5)
    ctx.closePath()
    ctx.fill()
    ctx.fillStyle = ink['bg-sunken']
    ctx.beginPath()
    ctx.ellipse(-24, 0, 5, 1.7, 0, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()
  }
}
