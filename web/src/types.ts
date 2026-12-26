// The backend passes model JSON through as dict[str, Any], so every value is unknown
// and must go through the lib/format.ts helpers before rendering.
export interface Analysis {
  kind?: unknown
  difficulty?: unknown
  summary?: unknown
  rootCause?: unknown
  affected?: unknown
  plan?: unknown
  patch?: unknown
  tests?: unknown
  risks?: unknown
  questions?: unknown
}

export interface GuideStep {
  step_number: number
  title: string
  description: string
  command: string
}

export interface AnalyzeRequest {
  issue_url: string
  github_username: string
  issue_text: string
  provider: 'nvidia'
}

export interface AnalyzeResponse {
  owner: string
  repo: string
  issue_number: number
  issue_url: string
  github_username: string
  analysis: Analysis | null
  guide: GuideStep[]
  branch: string
  commit: string
  pr_title: string
  pr_body: string
  ai_error: string
  fetched_from_github: boolean
  default_branch?: string
  files_read?: string[]
  warnings?: string[]
}

export interface ServerConfig {
  llm_configured: boolean
  github_token_configured: boolean
  execute: 'token' | 'local' | 'disabled'
}

export interface ExecuteRequest {
  issue_url: string
  github_username: string
  branch: string
  commit_message: string
  pr_title: string
  pr_body: string
  patch: string
  tests: string
  summary: string
  root_cause: string
  affected_files: string[]
}

export interface ExecuteResponse {
  status: string
  workspace_path: string
  branch: string
  commit_sha: string
  changed_files: string[]
  tests_output: string
  pr_url: string | null
  message: string
}

export interface IssueContext {
  owner: string
  repo: string
  number: string
  username: string
  url: string
  issueText: string
}

/** One analysis as shown on screen. */
export interface Run {
  id: string
  at: number
  response: AnalyzeResponse
  context: IssueContext
  sample?: boolean
}
