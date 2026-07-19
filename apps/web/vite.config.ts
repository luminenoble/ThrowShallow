import path from 'node:path';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  define: mode === 'mock' ? { 'import.meta.env.VITE_USE_MSW': JSON.stringify('1') } : undefined,
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src'),
      '@fixtures': path.resolve(__dirname, '../../fixtures/demo-kb'),
    },
  },
  server: {
    port: 5173,
    fs: { allow: [path.resolve(__dirname, '..', '..')] },
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
  build: { outDir: 'dist', sourcemap: true },
}));
