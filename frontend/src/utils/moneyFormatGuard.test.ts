// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Страж единого денежного формата (2.5P).
 *
 * Деньги в интерфейсе показываются одним каноническим форматтером. Локальная реализация —
 * ручное деление на 1 000 / 1 000 000, свой `Intl.NumberFormat` с валютой или собственная
 * склейка «млн ₽» — снова разведёт разделы: в карточке будет «640,3 млн ₽», а в подсказке
 * «640 265 432,24 ₽». Этот тест ищет такие реализации по исходникам.
 *
 * Расчёты backend страж не трогает: он смотрит только на код frontend.
 */

import { readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

/** Корень исходников frontend: путь берётся от самого теста, а не от каталога запуска. */
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..') + '/';
/** Канонический формат живёт здесь; остальным файлам делить деньги руками нельзя. */
const CANONICAL = ['utils/formatters.ts', 'utils/chartNumbers.ts'];
/** Фикстуры — это данные тестов (названия колонок шаблона), а не код показа. */
const NOT_UI = /^test\//u;
/** Строка про деньги: деление секунд на 1000 в таймере к формату отношения не имеет. */
const MONEY_HINT = /₽|руб|rub|amount|money|сумм|budget|бюджет|fact|план|plan/iu;

function sources(directory: string, found: string[] = []): string[] {
  for (const entry of readdirSync(directory)) {
    const path = join(directory, entry);
    if (statSync(path).isDirectory()) {
      sources(path, found);
    } else if (/\.tsx?$/u.test(entry) && !/\.test\.tsx?$/u.test(entry)) {
      found.push(path);
    }
  }
  return found;
}

function offenders(pattern: RegExp): string[] {
  return sources(ROOT)
    .map((path) => ({ path: path.slice(ROOT.length), text: readFileSync(path, 'utf8') }))
    .filter(({ path }) => !CANONICAL.includes(path) && !NOT_UI.test(path))
    .flatMap(({ path, text }) =>
      text
        .split('\n')
        .map((line, index) => ({ line, number: index + 1 }))
        .filter(({ line }) => pattern.test(line))
        .map(({ number, line }) => `${path}:${number} ${line.trim()}`),
    );
}

describe('единый денежный формат', () => {
  it('деньги не делятся на разряды вручную', () => {
    // 1_000_000, 1000000, 1e6 и подобное рядом с делением — признак своего форматтера.
    // Деление на 1000 вне денежного контекста (секунды таймера) стражем не считается.
    const manual = offenders(/\/\s*(1_000|1_?0{3,}|1e[369])\b/u).filter((line) =>
      MONEY_HINT.test(line),
    );
    expect(manual).toEqual([]);
  });

  it('своего денежного Intl.NumberFormat нет', () => {
    expect(offenders(/Intl\.NumberFormat[^)]*(currency|RUB|notation)/u)).toEqual([]);
  });

  it('единицы «млн»/«млрд»/«тыс.» не склеиваются в обход форматтера', () => {
    expect(offenders(/['"`][^'"`]*(млн|млрд|тыс\.)\s*₽/u)).toEqual([]);
  });

  it('подписи и подсказки графиков не показывают точную сумму как основную', () => {
    // Точная сумма остаётся рядом — в подсказке `CompactMoney`, в строке детализации и в
    // предпросмотре загрузки. В самих графиках основной формат только канонический.
    const charts = [
      'components/dashboard/StructureChart.tsx',
      'components/dashboard/TopExpensesChart.tsx',
      'components/dashboard/DriverList.tsx',
      'components/dashboard/CashflowChart.tsx',
      'components/dashboard/MonthlyDynamicsChart.tsx',
    ];
    const withExact = charts.filter((path) =>
      /\bformatMoney\(/u.test(readFileSync(join(ROOT, path), 'utf8')),
    );
    expect(withExact).toEqual([]);
  });
});
