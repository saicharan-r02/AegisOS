import { describe, expect, it } from 'vitest'
import { parseDiff } from './diff.ts'
import { SAMPLE_RUN } from './sample.ts'

describe('parseDiff', () => {
  it('numbers lines and counts changes', () => {
    const [file] = parseDiff(String(SAMPLE_RUN.response.analysis?.patch))
    expect(file.path).toBe('csvtools/reader.py')
    expect([file.additions, file.deletions]).toEqual([2, 1])
    expect(file.lines.find((l) => l.kind === 'del')?.oldNumber).toBe(10)
    expect(file.lines.find((l) => l.kind === 'add')?.newNumber).toBe(10)
  })

  it('separates files without diff --git lines and tolerates bare hunk headers', () => {
    const files = parseDiff('--- a/x.py\n+++ b/x.py\n@@\n-old\n+new\n--- a/y.py\n+++ b/y.py\n@@ -1 +1 @@\n-1\n+2\n')
    expect(files.map((f) => f.path)).toEqual(['x.py', 'y.py'])
  })

  it('keeps a removed line that starts with "-- "', () => {
    const [file] = parseDiff('--- a/q.sql\n+++ b/q.sql\n@@ -1,2 +1 @@\n--- comment\n select 1;\n')
    expect(file.lines[1]).toMatchObject({ kind: 'del', text: '-- comment' })
  })

  it('names deleted files and handles CRLF', () => {
    const [file] = parseDiff('--- a/gone.txt\r\n+++ /dev/null\r\n@@ -1 +0,0 @@\r\n-bye\r\n')
    expect(file.path).toBe('gone.txt')
    expect(file.lines[1].text).toBe('bye')
  })

  it('returns nothing for text that is not a diff', () => {
    expect(parseDiff('def f():\n    return -1\n')).toEqual([])
  })
})
