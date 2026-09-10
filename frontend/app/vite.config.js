import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In production (Docker), nginx serves this build from /static/dist and proxies
// /api + /socket.io to the Flask backend (see ../../nginx.conf). In dev, `npm run
// dev` proxies that same traffic to the Flask backend on :5000 directly, so the
// app talks to real endpoints while React hot-reloads.
export default defineConfig({
  plugins: [react()],
  base: '/static/dist/',
  build: {
    outDir: '../static/dist',
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:5000',
      '/socket.io': { target: 'http://localhost:5000', ws: true },
      '/vad': { target: 'http://localhost:5000', ws: true },
    },
  },
})
