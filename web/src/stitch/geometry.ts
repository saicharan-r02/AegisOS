// The maths of the torn code on the front page, kept apart from drawing so it can be tested.

export const TORN_LINE = 3

/** The sample bug: a byte order mark ends up inside the first CSV column name. */
export const CODE = [
  'def read_rows(path):',
  '    with path.open(',
  '        newline="",',
  '        encoding="utf-8",',
  '    ) as handle:',
  '        yield from csv.DictReader(handle)',
]

export const FIXED_LINE = '        encoding="utf-8-sig",'

export const clamp = (v: number) => Math.min(1, Math.max(0, v))

/** How far the cloth is parted at `x`, from 0 (sewn) to 1, when the needle is at `needle`. */
export function openAt(x: number, needle: number, feather = 90) {
  const open = clamp((x - needle) / feather)
  return open * open * (3 - 2 * open)
}

/** The same with a ragged edge, for drawing the torn cloth itself. */
export function gapAt(x: number, needle: number) {
  return openAt(x, needle) * (1 + 0.22 * Math.sin(x * 0.045) + 0.12 * Math.sin(x * 0.131 + 2))
}

/** The torn line reads as the fix up to the needle's column and as the bug after it. */
export function tornChar(column: number, stitchedColumns: number) {
  return (column < stitchedColumns ? FIXED_LINE : CODE[TORN_LINE])[column] ?? ''
}

export type Kind = 'keyword' | 'string' | 'plain'

export function colours(line: string): Kind[] {
  const kinds: Kind[] = Array.from(line, () => 'plain')
  for (const [pattern, kind] of [
    [/\b(def|with|as|yield|from)\b/g, 'keyword'],
    [/"[^"]*"/g, 'string'],
  ] as const) {
    for (const match of line.matchAll(pattern)) kinds.fill(kind, match.index, match.index + match[0].length)
  }
  return kinds
}
