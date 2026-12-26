import { useEffect, useState } from 'react'
import { load, save } from '../lib/storage.ts'

export type Theme = 'dark' | 'light'
const KEY = 'prpilot.theme'

export function initialTheme(): Theme {
  const saved = load<Theme | null>(KEY, null)
  if (saved === 'dark' || saved === 'light') return saved
  return window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(initialTheme)
  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])
  const toggle = () =>
    setTheme((value) => {
      const next = value === 'dark' ? 'light' : 'dark'
      save(KEY, next)
      return next
    })
  return { theme, toggle }
}
