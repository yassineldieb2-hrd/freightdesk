import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// The browser never sees the API key: the dev server proxies /api → FastAPI and adds the header.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '..', '')
  const target = env.FREIGHTDESK_API_URL || 'http://127.0.0.1:8800'
  return {
    plugins: [react(), tailwindcss()],
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': {
          target,
          changeOrigin: true,
          rewrite: (p) => p.replace(/^\/api/, ''),
          headers: { 'X-API-Key': env.API_KEY ?? '' },
        },
      },
    },
    preview: {
      port: 4173,
      proxy: {
        '/api': {
          target,
          changeOrigin: true,
          rewrite: (p) => p.replace(/^\/api/, ''),
          headers: { 'X-API-Key': env.API_KEY ?? '' },
        },
      },
    },
  }
})
