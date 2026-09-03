import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';


const backendPort = process.env.BACKEND_PORT || '4320';

export default defineConfig({
  publicDir: false,
  plugins: [react()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/api': `http://127.0.0.1:${backendPort}`,
      '/health': `http://127.0.0.1:${backendPort}`,
    },
  },
});
