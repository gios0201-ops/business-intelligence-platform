import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// Отдельно от vite.config.ts: dev-сервер в контейнере не зависит от тестовой конфигурации.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
    restoreMocks: true,
  },
});
