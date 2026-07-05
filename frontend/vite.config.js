import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Frontend dev server. The backend runs separately on :8000 and the app talks
// to it directly over ws://localhost:8000, so no proxy is needed here.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
  },
})
