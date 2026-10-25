import fs from 'node:fs'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// O backend grava o token de acesso neste arquivo ao iniciar.
// Ele é lido a cada requisição porque muda quando o backend reinicia.
const TOKEN_FILE = fileURLToPath(new URL('../.rescueformat_token', import.meta.url))

function readToken() {
  if (process.env.RESCUEFORMAT_TOKEN) return process.env.RESCUEFORMAT_TOKEN
  try {
    return fs.readFileSync(TOKEN_FILE, 'utf-8').trim()
  } catch {
    return ''
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Precisa ser a mesma porta liberada no backend (RESCUEFORMAT_UI_PORT)
    port: Number(process.env.RESCUEFORMAT_UI_PORT || 5173),
    strictPort: true,
    proxy: {
      '/api': {
        // 127.0.0.1 e não "localhost": no Windows o Node pode resolver localhost para ::1
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq) => {
            const token = readToken()
            if (token) proxyReq.setHeader('X-RescueFormat-Token', token)
          })
        },
      },
    },
  },
})
