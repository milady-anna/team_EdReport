import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': { target: process.env.GATEWAY_URL ?? 'http://127.0.0.1:8000', proxyTimeout: 1_830_000 } } },
});
