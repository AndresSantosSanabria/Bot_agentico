import { cpSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const root = dirname(fileURLToPath(import.meta.url))

/**
 * Copia widget-loader.js (script clásico inyectable en portales externos)
 * al build final. Se mantiene sin transpilar para que funcione con
 * <script src=".../widget-loader.js" defer> sin type="module".
 */
function copyWidgetLoader() {
  return {
    name: 'copy-widget-loader',
    closeBundle() {
      const src = resolve(root, 'widget-loader.js')
      const dest = resolve(root, 'dist/widget-loader.js')
      if (existsSync(src)) cpSync(src, dest)
    },
  }
}

export default defineConfig({
  plugins: [react(), copyWidgetLoader()],
  build: {
    // Multi-entry: panel de control (index.html) + widget aislado (widget.html)
    // widget-loader.js se emite como archivo estático (ver plugin de arriba).
    rollupOptions: {
      input: {
        main: resolve(root, 'index.html'),
        widget: resolve(root, 'widget.html'),
      },
    },
    outDir: 'dist',
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      // Desarrollo local: Vite -> FastAPI (uvicorn en :8000)
      '/api': {
        target: process.env.VITE_API_URL || 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
