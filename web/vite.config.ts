import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// SITE_BASE is the public path, e.g. /sg-property-map/. DATA_DIR serves a local data build in development.
export default defineConfig({
  base: process.env.SITE_BASE ?? '/',
  plugins: [react()],
  publicDir: 'public',
  build: { manifest: true, target: 'es2022', chunkSizeWarningLimit: 1200 },
  server: { port: Number(process.env.PORT ?? 5174) },
})
