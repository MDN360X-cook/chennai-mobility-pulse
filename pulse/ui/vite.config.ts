import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import {defineConfig} from 'vite';

// `npm run build` writes the finished app to ../ui_dist, which the Python server (app.py) serves at "/".
// `npm run dev` runs a hot-reloading copy on :3000 that talks to the Python server on :8000.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {alias: {'@': path.resolve(__dirname, '.')}},
  build: {outDir: '../ui_dist', emptyOutDir: true, chunkSizeWarningLimit: 900},
  server: {
    proxy: {
      '/incidents': 'http://localhost:8000',
      '/events': 'http://localhost:8000',
      '/report': 'http://localhost:8000',
      '/api': 'http://localhost:8000',
      '/data': 'http://localhost:8000',
      '/review': 'http://localhost:8000',
      '/classic': 'http://localhost:8000',
    },
  },
});
