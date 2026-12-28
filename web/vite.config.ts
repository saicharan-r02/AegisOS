import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Keep build output in the directory served by FastAPI.
// Proxy API calls to a local Aegis server.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../aegis_os/static',
    emptyOutDir: true,
    // CSP blocks data: fonts, so keep font assets external.
    assetsInlineLimit: 0,
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
