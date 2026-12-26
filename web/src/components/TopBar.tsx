import { Moon, Sun } from 'lucide-react'
import type { Theme } from '../hooks/useTheme.ts'
import { Logo } from './Logo.tsx'

interface Props {
  theme: Theme
  onToggleTheme: () => void
  onHome: () => void
}

export function TopBar({ theme, onToggleTheme, onHome }: Props) {
  return (
    <header className="topbar">
      <button type="button" className="home" onClick={onHome} aria-label="PR Pilot, start over">
        <Logo />
      </button>
      <div className="top-actions">
        <button type="button" className="btn btn-sm btn-icon" onClick={onToggleTheme} aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
          {theme === 'dark' ? <Sun size={15} aria-hidden="true" /> : <Moon size={15} aria-hidden="true" />}
        </button>
      </div>
    </header>
  )
}
