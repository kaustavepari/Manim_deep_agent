import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const BACKEND = 'http://127.0.0.1:8420'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/scenes': BACKEND,
      '/sequences': BACKEND,
      '/merges': BACKEND,
      '/chat': BACKEND,
    },
  },
})
