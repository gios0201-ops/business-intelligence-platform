/**
 * Проверка собранного бандла: тема лежит в отдельном chunk без собственных импортов.
 *
 * Палитра графиков читает цвета темы на верхнем уровне модуля (`BRAND.blue` в опциях ECharts).
 * Если тема попадает в один chunk с чем-то ещё, сборщик может поставить её во входной chunk —
 * и тогда общий chunk, который входной импортирует статически, выполняется раньше и читает
 * ещё не объявленный `BRAND`. Приложение падает на старте с «Cannot read properties of
 * undefined», а unit-тесты этого не видят: петля возникает только при разделении сборки.
 *
 * Пока chunk темы — лист графа (сам ничего не импортирует), такая петля невозможна.
 * Запускается после `vite build` (см. package.json).
 */

import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const dist = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'dist');
const assets = join(dist, 'assets');

const themeChunks = readdirSync(assets).filter((name) => /^app-theme-.*\.js$/.test(name));
if (themeChunks.length !== 1) {
  console.error(
    `ожидался ровно один chunk темы app-theme-*.js, найдено: ${themeChunks.length || 'ни одного'}. ` +
      'Группа app-theme в codeSplitting (vite.config.ts) перестала выделять src/theme.ts.',
  );
  process.exit(1);
}

const [name] = themeChunks;
const code = readFileSync(join(assets, name), 'utf8');
const imports = [
  ...code.matchAll(/(?:^|[;}])\s*(?:import|export)\s*(?:[\w${},*\s]*?from\s*)?["']([^"']+)["']/g),
].map((match) => match[1]);

if (imports.length > 0) {
  console.error(
    `chunk темы ${name} импортирует ${imports.join(', ')} — он перестал быть листом графа. ` +
      'Цвета темы читаются на верхнем уровне других модулей: любая зависимость здесь может ' +
      'превратиться в петлю и уронить приложение на старте.',
  );
  process.exit(1);
}

console.log(`bundle: тема выделена в ${name}, импортов нет`);
