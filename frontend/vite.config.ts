import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  // Pages hosts this repository under /truck-weather-routing/, while the
  // existing Render/Django deployment continues to serve from the root.
  base: process.env.GITHUB_PAGES === 'true' ? '/truck-weather-routing/' : '/',
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  build: {
    chunkSizeWarningLimit: 1200,
    rollupOptions: { output: { manualChunks: { maplibre: ['maplibre-gl'] } } },
  },
});
