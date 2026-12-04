import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Панель «Домовой». `/api` проксируется на FastAPI; в режиме mock (vite --mode mock
// или VITE_MOCK=1) запросы не уходят в сеть вовсе.
export default defineConfig({
  base: './',
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
  build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 900 },
});
