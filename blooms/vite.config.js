import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // In development, send every "/api/..." request to the Flask backend.
    // This keeps website and API on one address, so login cookies just work.
    proxy: {
      '/api': 'http://localhost:5000',
    },
  },
})
