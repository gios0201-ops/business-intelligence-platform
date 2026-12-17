import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Дополнительные имена хоста для dev-сервера (localhost и IP разрешены по умолчанию).
const allowedHosts = (process.env.VITE_ALLOWED_HOSTS ?? '')
  .split(',')
  .map((host) => host.trim())
  .filter(Boolean);

// Разделение сборки (этап 13C): страницы грузятся по требованию (src/app/lazyPages.ts), а
// крупные библиотеки выделены в отдельные chunks — их файлы не меняются между релизами
// приложения и остаются в кеше браузера. Ant Design не группируется целиком: экран входа
// получает только нужные ему компоненты, таблицы и формы разделов приходят вместе с разделами.
const VENDOR_REACT = /[\\/]node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/;
const VENDOR_ECHARTS = /[\\/]node_modules[\\/](echarts|zrender|tslib)[\\/]/;
// Код страниц администрирования — одним chunk: вкладки открываются вместе, а по страницам
// получались бы файлы в 1–2 КБ. Оболочка раздела (AdminLayout) остаётся в основном chunk, а
// зависимости страниц (компоненты Ant Design) в группу не втягиваются — их делит сборщик.
const ADMIN_PAGES =
  /[\\/]src[\\/](pages[\\/]admin[\\/](?!AdminLayout\.tsx)|api[\\/]admin[A-Za-z]*\.ts|hooks[\\/]useAdmin[A-Za-z]*\.ts)/;
// Общие утилиты и хуки разделов (форматирование, периоды, загрузка ресурсов) — один небольшой
// chunk вместо нескольких файлов по 1–2 КБ.
const APP_SHARED = /[\\/]src[\\/](hooks|utils)[\\/]/;
// Тема и палитра читаются на верхнем уровне модулей (`BRAND.blue` в опциях графиков), а сам
// файл не зависит ни от чего из приложения. Отдельный chunk делает его листом графа: пока он
// лежал во входном chunk, общий chunk импортировал его обратно, и при такой петле опции
// графиков вычислялись раньше, чем объявлен `BRAND` — приложение падало на старте.
const APP_THEME = /[\\/]src[\\/]theme\.ts$/;

const NAMED_GROUPS = new Set(['vendor-react', 'vendor-echarts', 'admin', 'app-shared', 'app-theme']);

export default defineConfig({
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        // Общие chunks, которые сборщик выделил сам, называются `shared-…`: иначе имя берётся от
        // первого попавшего в них модуля и вводит в заблуждение (например, «NoAccessPage»).
        chunkFileNames: (chunk) =>
          chunk.isDynamicEntry || NAMED_GROUPS.has(chunk.name)
            ? 'assets/[name]-[hash].js'
            : 'assets/shared-[hash].js',
        codeSplitting: {
          groups: [
            { name: 'app-theme', test: APP_THEME, priority: 4 },
            { name: 'vendor-react', test: VENDOR_REACT, priority: 3 },
            { name: 'vendor-echarts', test: VENDOR_ECHARTS, priority: 2 },
            { name: 'admin', test: ADMIN_PAGES, priority: 1, includeDependenciesRecursively: false },
            { name: 'app-shared', test: APP_SHARED, priority: 0, includeDependenciesRecursively: false },
          ],
        },
      },
    },
  },
  server: {
    // Слушаем все интерфейсы контейнера: вход — только через Nginx.
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    allowedHosts,
  },
});
