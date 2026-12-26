import type { DiffFile } from '../lib/diff.ts'

const SIGN = { add: '+', del: '−', context: ' ', hunk: '', note: '' } as const

export function DiffView({ files }: { files: DiffFile[] }) {
  return (
    <div className="diff-list">
      {files.map((file, index) => (
        <section className="diff" key={`${file.path}-${index}`} aria-label={`Changes to ${file.path}`}>
          <header>
            <code>{file.path}</code>
            <span className="counts">
              <span className="plus">+{file.additions}</span> <span className="minus">−{file.deletions}</span>
            </span>
          </header>
          <div className="diff-scroll" tabIndex={0}>
            <table>
              <tbody>
                {file.lines.map((line, i) => (
                  <tr key={i} className={line.kind}>
                    {line.kind === 'hunk' || line.kind === 'note' ? (
                      <td colSpan={4}>{line.text}</td>
                    ) : (
                      <>
                        <td className="ln">{line.oldNumber}</td>
                        <td className="ln">{line.newNumber}</td>
                        <td className="sign">{SIGN[line.kind]}</td>
                        <td className="src">{line.text}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </div>
  )
}
