import { Download, Play } from 'lucide-react'
import { useState } from 'react'
import { executeFix } from '../../api.ts'
import type { DiffFile } from '../../lib/diff.ts'
import type { PrDraft } from '../../lib/draft.ts'
import { asText, stringsOnly, usernameForApi } from '../../lib/format.ts'
import { downloadText } from '../../lib/report.ts'
import type { ExecuteResponse, Run, ServerConfig } from '../../types.ts'
import { CodeBlock, CopyButton } from '../CodeBlock.tsx'
import { Dialog } from '../Dialog.tsx'
import { DiffView } from '../DiffView.tsx'

interface Props {
  run: Run
  files: DiffFile[]
  patch: string
  draft: PrDraft
  config: ServerConfig | null
}

const STATUS_TEXT: Record<string, string> = {
  PR_OPENED: 'Pull request opened',
  COMMITTED_LOCAL: 'Committed on the server',
  NO_CHANGES: 'Nothing was changed',
}

export function PatchPane({ run, files, patch, draft, config }: Props) {
  const { response, context } = run
  const [confirming, setConfirming] = useState(false)
  const [running, setRunning] = useState(false)
  const [outcome, setOutcome] = useState<ExecuteResponse | null>(null)
  const [error, setError] = useState('')

  const username = usernameForApi(context.username)
  const blocked = run.sample ? 'Running is off for the sample.' : !patch ? 'There is no patch to run.' : ''

  const execute = async () => {
    setConfirming(false)
    setRunning(true)
    setError('')
    setOutcome(null)
    try {
      setOutcome(
        await executeFix({
          issue_url: context.url,
          github_username: username,
          branch: draft.branch,
          commit_message: draft.commit,
          pr_title: draft.title,
          pr_body: draft.body,
          patch,
          tests: asText(response.analysis?.tests),
          summary: asText(response.analysis?.summary),
          root_cause: asText(response.analysis?.rootCause),
          affected_files: stringsOnly(response.analysis?.affected),
        }),
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Running the fix failed')
    }
    setRunning(false)
  }

  return (
    <div className="stack">
      {patch ? (
        <>
          <div className="toolbar">
            <p className="muted">
              {files.length > 0
                ? `${files.length} file${files.length === 1 ? '' : 's'}, ${files.reduce((n, f) => n + f.additions, 0)} added, ${files.reduce((n, f) => n + f.deletions, 0)} removed`
                : 'The model returned code rather than a diff. Copy it into the files by hand.'}
            </p>
            <div className="row-actions">
              <CopyButton text={patch} label="Copy patch" />
              <button type="button" className="btn btn-sm" onClick={() => downloadText('fix.patch', patch.endsWith('\n') ? patch : `${patch}\n`)}>
                <Download size={13} aria-hidden="true" /> fix.patch
              </button>
            </div>
          </div>
          {files.length > 0 ? <DiffView files={files} /> : <CodeBlock title="Proposed code" text={patch} />}
        </>
      ) : (
        <p className="alert warn">{response.files_read?.length ? 'The model read the code but did not send a change. Analyze the issue again.' : 'No patch was generated. Paste the relevant code into the form and analyze again.'}</p>
      )}

      {/* The server only allows this from the computer it runs on. */}
      {config?.execute === 'local' && (
        <section className="execute">
          <div>
            <h2>Apply it for me</h2>
            <p className="muted">
              The server clones the repository, applies the patch on <code>{draft.branch}</code> and commits. With a GitHub token and your username it pushes to your fork and opens the pull request.
            </p>
            {blocked && <p className="hint">{blocked}</p>}
          </div>
          <button type="button" className="btn btn-primary" disabled={!!blocked || running} onClick={() => setConfirming(true)}>
            <Play size={14} aria-hidden="true" />
            {running ? 'Running…' : 'Run the fix'}
          </button>
        </section>
      )}

      {error && (
        <p className="alert bad" role="alert">
          {error}
        </p>
      )}
      {outcome && (
        <section className={`alert ${outcome.status === 'NO_CHANGES' ? 'warn' : 'ok'}`} role="status">
          <strong>{STATUS_TEXT[outcome.status] ?? outcome.status}.</strong> {outcome.message}
          {outcome.pr_url && (
            <p>
              <a href={outcome.pr_url} target="_blank" rel="noreferrer noopener">
                {outcome.pr_url}
              </a>
            </p>
          )}
          {outcome.changed_files.length > 0 && <p>Changed: {outcome.changed_files.join(', ')}</p>}
          {outcome.tests_output && <pre>{outcome.tests_output}</pre>}
        </section>
      )}

      {confirming && (
        <Dialog title="Run the fix on the server?" confirmLabel="Run the fix" onConfirm={execute} onClose={() => setConfirming(false)}>
          <ul className="plain">
            <li>
              Clone <code>{`${response.owner}/${response.repo}`}</code>
            </li>
            <li>
              Apply the patch on <code>{draft.branch}</code> and commit it
            </li>
            <li>
              {username && config?.github_token_configured
                ? `Push to ${username}'s fork and open a pull request`
                : 'Keep the commit on the server. No push: a GitHub token and your username are both needed.'}
            </li>
          </ul>
          <p className="muted">Read the diff first. A generated patch can be wrong.</p>
        </Dialog>
      )}
    </div>
  )
}
