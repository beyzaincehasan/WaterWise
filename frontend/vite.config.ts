import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Cloudflare Tunnel (*.trycloudflare.com) üzerinden gelen isteklere izin ver
    allowedHosts: ['.trycloudflare.com'],
    // API isteklerini backend'e aktar; böylece tek adres (tek tünel) yeterli olur
    proxy: {
      '/api': 'http://127.0.0.1:8001',
      '/health': 'http://127.0.0.1:8001',
    },
  },
})
