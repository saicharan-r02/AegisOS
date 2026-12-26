import { describe, expect, it } from 'vitest'
import { CODE, FIXED_LINE, TORN_LINE, colours, gapAt, tornChar } from './geometry.ts'

describe('the torn line', () => {
  it('reads as the bug before the needle arrives and as the fix after', () => {
    const read = (stitched: number) => Array.from({ length: FIXED_LINE.length }, (_, i) => tornChar(i, stitched)).join('')
    expect(read(0)).toBe(CODE[TORN_LINE])
    expect(read(FIXED_LINE.length)).toBe(FIXED_LINE)
  })

  it('is closed behind the needle and open ahead of it', () => {
    expect(gapAt(100, 400)).toBe(0)
    expect(gapAt(600, 0)).toBeGreaterThan(0.6)
  })

  it('colours keywords and strings without changing the length', () => {
    const kinds = colours('    with path.open("a") as f:')
    expect(kinds).toHaveLength(29)
    expect(kinds[4]).toBe('keyword')
    expect(kinds[19]).toBe('string')
  })
})
