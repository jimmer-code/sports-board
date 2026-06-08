import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';


export default defineConfig({
  publicDir: false,
  plugins: [react()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:4312',
      '/health': 'http://127.0.0.1:4312',
    },
  },
});
