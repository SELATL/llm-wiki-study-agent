import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// Only expose these public values. Keep the Vite root and its file access inside frontend.
const env = loadEnv('development', '..', ['APP_NAME', 'UNIVERSITY_NAME', 'DASHBOARD_NAME', 'AVATAR_URL', 'STORAGE_NAMESPACE']);

export default defineConfig({
  define: {
    'import.meta.env.VITE_DISPLAY_NAME': JSON.stringify(env.DASHBOARD_NAME || env.UNIVERSITY_NAME || env.APP_NAME || 'Study Agent OS'),
    'import.meta.env.VITE_AVATAR': JSON.stringify(env.AVATAR_URL || '/avatar.svg'),
    'import.meta.env.VITE_STORAGE_NAMESPACE': JSON.stringify(env.STORAGE_NAMESPACE || 'study-agent'),
  },
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    // Tailscale MagicDNS names (*.ts.net); IP addresses are always allowed.
    allowedHosts: ['.ts.net'],
    // The browser calls the API on its own origin, so it works from any host (e.g. an iPad over Tailscale).
    // Object form keeps changeOrigin off: the backend sees the browser's Host and allows writes whose Origin matches it.
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000' },
      '/health': { target: 'http://127.0.0.1:8000' },
    },
  },
});
