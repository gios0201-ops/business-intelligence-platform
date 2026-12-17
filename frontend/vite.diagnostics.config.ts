import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Self-contained nonce-authorized bundle: no external assets, dynamic imports or API calls.
export default defineConfig({
  plugins: [react()],
  publicDir: false,
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    outDir: 'dist-diagnostics',
    emptyOutDir: true,
    lib: {
      entry: 'src/diagnostics/bootstrap.tsx',
      name: 'BiDiagnostics',
      formats: ['iife'],
      fileName: () => 'diagnostics.js',
      cssFileName: 'diagnostics',
    },
  },
});
