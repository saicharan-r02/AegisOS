import { useEffect, useRef, useState } from 'react'
import { getConfig } from './api.ts'
import { Home } from './components/home/Home.tsx'
import { IssueForm } from './components/IssueForm.tsx'
import { Progress } from './components/Progress.tsx'
import { Results } from './components/Results.tsx'
import { TopBar } from './components/TopBar.tsx'
import { Welcome } from './components/Welcome.tsx'
import { useAnalysis } from './hooks/useAnalysis.ts'
import { useTheme } from './hooks/useTheme.ts'
import { load } from './lib/storage.ts'
import { SAMPLE_RUN } from './lib/sample.ts'
import type { ServerConfig } from './types.ts'

const initialUrl = new URLSearchParams(window.location.search).get('issue') ?? ''

export default function App() {
  const { theme, toggle } = useTheme()
  const [config, setConfig] = useState<ServerConfig | null>(null)
  const { current, loading, error, run, cancel, show } = useAnalysis()

  // Keep navigation in the URL so Back works.
  const [page, setPage] = useState(() => (initialUrl || window.location.hash === '#bench' ? 'bench' : 'home'))
  useEffect(() => {
    const onHash = () => setPage(window.location.hash === '#bench' ? 'bench' : 'home')
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  const open = (next: 'home' | 'bench') => {
    window.location.hash = next === 'bench' ? 'bench' : ''
    setPage(next)
    window.scrollTo({ top: 0 })
  }
  const [quickUrl, setQuickUrl] = useState(initialUrl)
  const analyzeNow = (url: string) => {
    setQuickUrl(url)
    open('bench')
    void run({ url, username: load('prpilot.username', ''), issueText: '' })
  }

  useEffect(() => {
    const abort = new AbortController()
    // Config gates the Run fix section.
    getConfig(abort.signal)
      .then(setConfig)
      .catch(() => {})
    return () => abort.abort()
  }, [])

  // Keep new results in view on narrow screens.
  const main = useRef<HTMLElement>(null)
  const view = loading ? 'loading' : current?.id
  useEffect(() => {
    if (!view) return
    if (window.matchMedia('(max-width: 860px)').matches) main.current?.scrollIntoView({ block: 'start' })
    else window.scrollTo({ top: 0 })
  }, [view])

  return (
    <div className="app">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <TopBar theme={theme} onToggleTheme={toggle} onHome={() => open('home')} />
      {page === 'home' ? (
        <main id="main" ref={main}>
          <Home
            theme={theme}
            onAnalyze={analyzeNow}
            onOpen={() => open('bench')}
            onSample={() => {
              show(SAMPLE_RUN)
              open('bench')
            }}
          />
        </main>
      ) : (
      <div className="layout">
        <aside className="side">
          <IssueForm loading={!!loading} error={error} initialUrl={quickUrl} onSubmit={run} />
        </aside>
        <main id="main" className="main" ref={main}>
          {loading ? (
            <Progress {...loading} onCancel={cancel} />
          ) : current ? (
            <Results key={current.id} run={current} config={config} />
          ) : (
            <Welcome onSample={() => show(SAMPLE_RUN)} />
          )}
        </main>
      </div>
      )}

    </div>
  )
}
