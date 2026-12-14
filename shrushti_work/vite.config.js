import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      // All /api/* and backend routes → AI backend on port 5000
      '/api': { target: 'http://127.0.0.1:5000', changeOrigin: true },
      '/tasks': { target: 'http://127.0.0.1:5000', changeOrigin: true },
      '/messages': { target: 'http://127.0.0.1:5000', changeOrigin: true },
      '/upload': { target: 'http://127.0.0.1:5000', changeOrigin: true },
      '/uploads': { target: 'http://127.0.0.1:5000', changeOrigin: true },
    },
  },
})
