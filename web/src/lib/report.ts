import type { Run } from '../types.ts'
import type { PrDraft } from './draft.ts'
import { asItems, asText, itemText } from './format.ts'

const list = (title: string, value: unknown) => {
  const items = asItems(value)
  return items.length ? `## ${title}\n${items.map((i) => `- ${itemText(i)}`).join('\n')}\n\n` : ''
}

export function toMarkdown(run: Run, draft: PrDraft): string {
  const { response } = run
  const a = response.analysis ?? {}
  const patch = asText(a.patch)
  const tests = asText(a.tests)
  return (
    `# ${response.owner}/${response.repo} #${response.issue_number}\n\n${response.issue_url}\n\n` +
    list('Check before you send this', response.warnings) +
    `## Summary\n${asText(a.summary)}\n\n## Root cause\n${asText(a.rootCause)}\n\n` +
    list('Affected files', a.affected) +
    list('Plan', a.plan) +
    list('Risks', a.risks) +
    list('Questions for maintainers', a.questions) +
    (patch ? `## Patch\n\`\`\`diff\n${patch}\n\`\`\`\n\n` : '') +
    (tests ? `## Tests\n\`\`\`\n${tests}\n\`\`\`\n\n` : '') +
    `## Pull request\n**${draft.title}**\n\n${draft.body}\n`
  )
}

export function downloadText(filename: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
