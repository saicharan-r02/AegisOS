export type LineKind = 'add' | 'del' | 'context' | 'hunk' | 'note'

export interface DiffLine {
  kind: LineKind
  text: string
  oldNumber?: number
  newNumber?: number
}

export interface DiffFile {
  path: string
  lines: DiffLine[]
  additions: number
  deletions: number
}

const HUNK = /^@@+\s*(?:-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?)?/

const stripPrefix = (path: string) => path.replace(/^[ab]\//, '').split('\t')[0].trim()

/**
 * Reads a unified diff. Model output is often slightly malformed (hunk headers without
 * numbers, no `diff --git` line), so this is forgiving. Returns [] when the text is not
 * a diff at all, for example when the model returned whole files instead.
 */
export function parseDiff(text: string): DiffFile[] {
  const source = text.replace(/\r\n?/g, '\n').split('\n')
  const files: DiffFile[] = []
  let file: DiffFile | null = null
  let oldNumber = 0
  let newNumber = 0
  let inHunk = false

  const open = (path: string) => {
    file = { path, lines: [], additions: 0, deletions: 0 }
    files.push(file)
    inHunk = false
  }

  for (let i = 0; i < source.length; i++) {
    const line = source[i]

    const git = line.match(/^diff --git a\/(.+?) b\/(.+)$/)
    if (git) {
      open(git[2].trim())
      continue
    }
    // "--- " is a header only when "+++ " follows; otherwise it is a removed "-- " line.
    if (line.startsWith('--- ') && source[i + 1]?.startsWith('+++ ')) {
      const next = stripPrefix(source[i + 1].slice(4))
      const path = next === '/dev/null' ? stripPrefix(line.slice(4)) : next
      const current = file as DiffFile | null
      if (!current || current.lines.length > 0) open(path)
      else current.path = path
      i += 1
      continue
    }
    const current = file as DiffFile | null
    if (!current) continue

    const hunk = line.match(HUNK)
    if (hunk) {
      inHunk = true
      oldNumber = Number(hunk[1] ?? 1)
      newNumber = Number(hunk[2] ?? 1)
      current.lines.push({ kind: 'hunk', text: line })
      continue
    }
    if (!inHunk) continue

    if (line.startsWith('+')) {
      current.additions += 1
      current.lines.push({ kind: 'add', text: line.slice(1), newNumber: newNumber++ })
    } else if (line.startsWith('-')) {
      current.deletions += 1
      current.lines.push({ kind: 'del', text: line.slice(1), oldNumber: oldNumber++ })
    } else if (line.startsWith('\\')) {
      current.lines.push({ kind: 'note', text: line.slice(2) })
    } else if (line !== '' || i < source.length - 1) {
      current.lines.push({ kind: 'context', text: line.slice(1), oldNumber: oldNumber++, newNumber: newNumber++ })
    }
  }

  return files.filter((f) => f.lines.some((l) => l.kind === 'add' || l.kind === 'del'))
}
