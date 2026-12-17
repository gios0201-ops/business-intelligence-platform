/**
 * Фразы для утверждений backend (`insights`, `alerts`).
 *
 * Backend присылает только код и машинные значения — готового текста в ответе нет (D-аналитика).
 * Текст собирается здесь по словарю: так суммы и проценты форматируются тем же кодом, что и
 * остальные значения экрана, и не расходятся с таблицами.
 *
 * Словарь закрытый: код, которого здесь нет, пропускается молча. Показать сырой код или сырые
 * значения нельзя — это внутренняя кухня, а не сообщение пользователю.
 */

import type { Statement, StatementSeverity } from '../../api/types';
import { absDecimal, formatCompactMoney, formatPercent } from '../../utils/formatters';
import {
  formatPeriod,
  formatPeriodDative,
  formatPeriodIn,
  formatQuarter,
  formatQuarterDative,
  formatQuarterIn,
} from '../../utils/periods';

type Values = Statement['values'];

const METRIC_NAME: Record<string, string> = {
  income: 'Доходы',
  expenses: 'Расходы',
  net_cashflow: 'Денежный результат',
};

const METRIC_GENITIVE: Record<string, string> = {
  income: 'доходов',
  expenses: 'расходов',
  net_cashflow: 'денежного результата',
};

const METRIC_DATIVE: Record<string, string> = {
  income: 'доходам',
  expenses: 'расходам',
  net_cashflow: 'денежному результату',
};

const COMPARISON_REASON_TEXT: Record<string, string> = {
  NOT_APPLICABLE_FOR_YTD: 'Для режима «Весь год» сопоставимого периода нет',
  NO_PREVIOUS_PERIOD_IN_YEAR: 'Нет предыдущего периода в этом году',
  PREVIOUS_PERIOD_NO_FACT: 'Нет данных для сравнения: в предыдущем периоде нет факта',
  CURRENT_PERIOD_NO_FACT: 'Нет данных для сравнения: в выбранном периоде нет факта',
  COMPARISON_PERIOD_NO_FACT: 'Нет данных для сравнения: в периоде сравнения нет факта',
  COMPARISON_PERIOD_NOT_AVAILABLE: 'Выбранного периода сравнения нет в календаре',
};

const DRIVER_REASON_TEXT: Record<string, string> = {
  NO_FACT_IN_PERIOD: 'За выбранный период нет факта — раскладывать нечего',
  NO_PLAN_FOR_PERIOD: 'За выбранный период нет плана — отклонение не считается',
  NO_COMPARABLE_PERIOD: 'Сопоставимого периода для сравнения нет',
  NO_FACT_IN_COMPARISON_PERIOD: 'В периоде сравнения нет факта — раскладывать нечего',
};

const UNKNOWN_REASON = 'Расчёт за этот период недоступен';

/** Причина недоступности сравнения; неизвестный код не показывается как код. */
export function comparisonReasonText(reason: string | null): string {
  return (reason && COMPARISON_REASON_TEXT[reason]) || UNKNOWN_REASON;
}

/** Причина недоступности разложения по драйверам. */
export function driverReasonText(reason: string | null): string {
  return (reason && DRIVER_REASON_TEXT[reason]) || UNKNOWN_REASON;
}

function text(values: Values, key: string): string | null {
  const value = values[key];
  return typeof value === 'string' && value !== '' ? value : null;
}

function count(values: Values, key: string): number | null {
  const value = values[key];
  return typeof value === 'number' ? value : null;
}

function capitalize(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

/** Название периода из значений утверждения: квартал важнее месяца, как в самом ответе. */
function periodLabel(values: Values, periodKey = 'period', quarterKey = 'quarter'): string | null {
  const quarter = count(values, quarterKey);
  if (quarter !== null) {
    return formatQuarter(quarter);
  }
  const period = text(values, periodKey);
  return period === null ? null : formatPeriod(period);
}

/** Тот же период в предложном падеже: «в августе 2026», «во II квартале». */
function periodInLabel(
  values: Values,
  periodKey: string,
  quarterKey: string,
  yearKey?: string,
): string | null {
  const quarter = count(values, quarterKey);
  if (quarter !== null) {
    return formatQuarterIn(quarter, yearKey ? count(values, yearKey) : null);
  }
  const period = text(values, periodKey);
  return period === null ? null : formatPeriodIn(period);
}

/**
 * База сравнения в дательном падеже: «марту 2026», «II кварталу 2026». Без значений о
 * периоде (старый ответ) — `null`, и фраза говорит «к предыдущему периоду».
 */
function comparedToLabel(values: Values): string | null {
  const quarter = count(values, 'previous_quarter');
  if (quarter !== null) {
    return formatQuarterDative(quarter, count(values, 'previous_year'));
  }
  const period = text(values, 'previous_period');
  return period === null ? null : formatPeriodDative(period);
}

/** Сумма без знака: направление уже сказано словами, минус в тексте выглядел бы двойным. */
function magnitude(values: Values, key: string): string | null {
  const value = text(values, key);
  return value === null ? null : formatCompactMoney(absDecimal(value));
}

function signedMoney(values: Values, key: string): string | null {
  const value = text(values, key);
  return value === null ? null : formatCompactMoney(value, { signed: true });
}

function percentMagnitude(values: Values, key: string): string | null {
  const value = text(values, key);
  return value === null ? null : formatPercent(absDecimal(value));
}

/** Название строки разложения: категория точнее группы, но группа бывает единственным уровнем. */
function driverName(values: Values): string | null {
  return text(values, 'category_name') ?? text(values, 'group_name');
}

function planVariance(values: Values): string | null {
  const metric = text(values, 'metric');
  const name = metric === null ? null : METRIC_NAME[metric];
  const amount = magnitude(values, 'amount');
  if (!name || amount === null) {
    return null;
  }
  if (values.direction === 'FLAT') {
    return `${name} совпадают с планом`;
  }
  const side = values.direction === 'UP' ? 'выше' : 'ниже';
  const pct = percentMagnitude(values, 'pct');
  return `${name} ${side} плана на ${amount}${pct === null ? '' : ` (${pct})`}`;
}

/**
 * «Расходы в августе 2026 больше, чем в марте 2026, на …» — называются оба периода: база
 * может быть несоседней и из другого года, поэтому «за месяц» здесь не говорится.
 */
function comparisonChange(values: Values): string | null {
  const metric = text(values, 'metric');
  const name = metric === null ? null : METRIC_NAME[metric];
  const current = periodInLabel(values, 'current_period', 'current_quarter', 'current_year');
  const previous = periodInLabel(values, 'previous_period', 'previous_quarter', 'previous_year');
  const amount = magnitude(values, 'amount');
  if (!name || previous === null) {
    return null;
  }
  const subject = current === null ? name : `${name} ${current}`;
  if (values.direction === 'FLAT' || amount === null) {
    // «Такие же» не согласуется с «Денежный результат»: формулировка без согласования по числу.
    return `${subject} — как ${previous}, без изменений`;
  }
  const side = values.direction === 'UP' ? 'больше' : 'меньше';
  const pct = percentMagnitude(values, 'pct');
  return `${subject} ${side}, чем ${previous}, на ${amount}${pct === null ? '' : ` (${pct})`}`;
}

function driverPhrase(values: Values, prefix: string): string | null {
  const name = driverName(values);
  const amount = signedMoney(values, 'amount');
  if (name === null || amount === null) {
    return null;
  }
  const share = percentMagnitude(values, 'share_pct');
  return `${prefix} — ${name} (${amount}${share === null ? '' : `, ${share} итога`})`;
}

function thresholdPhrase(values: Values, lead: (metric: string) => string): string | null {
  const metric = text(values, 'metric');
  const pct = percentMagnitude(values, 'pct');
  if (metric === null || pct === null || !METRIC_GENITIVE[metric]) {
    return null;
  }
  const threshold = percentMagnitude(values, 'threshold_pct');
  return `${lead(METRIC_GENITIVE[metric])} — ${pct}${threshold === null ? '' : ` (порог внимания — ${threshold})`}`;
}

/** Код → фраза. `null` означает «этому утверждению нечего сказать»: строка не выводится. */
const PHRASES: Record<string, (values: Values) => string | null> = {
  PERIOD_NO_FACT: (values) => {
    const period = periodLabel(values);
    return period === null
      ? 'За выбранный период фактических данных нет'
      : `За ${period} фактических данных нет`;
  },
  PERIOD_PRELIMINARY: (values) => {
    const period = periodLabel(values);
    return period === null
      ? 'Период открыт, данные предварительные'
      : `${capitalize(period)}: период открыт, данные предварительные`;
  },
  PLAN_VARIANCE: planVariance,
  PLAN_MISSING: (values) => {
    const metric = text(values, 'metric');
    const dative = metric === null ? null : METRIC_DATIVE[metric];
    if (!dative) {
      return null;
    }
    const period = periodLabel(values);
    return `Плана по ${dative}${period === null ? '' : ` за ${period}`} нет: отклонение не считается`;
  },
  COMPARISON_CHANGE: comparisonChange,
  COMPARISON_UNAVAILABLE: (values) => comparisonReasonText(text(values, 'reason')),
  TOP_VARIANCE_DRIVER: (values) => driverPhrase(values, 'Наибольший вклад в отклонение от плана'),
  TOP_GROWTH_DRIVER: (values) =>
    driverPhrase(values, `Наибольший рост к ${comparedToLabel(values) ?? 'предыдущему периоду'}`),
  TOP_DECLINE_DRIVER: (values) =>
    driverPhrase(values, `Наибольшее снижение к ${comparedToLabel(values) ?? 'предыдущему периоду'}`),
  VARIANCE_UNATTRIBUTED: (values) => {
    const amount = signedMoney(values, 'amount');
    return amount === null
      ? null
      : `Часть отклонения не раскладывается по категориям: ${amount} — у этих статей нет плана`;
  },
  OPENING_BALANCE_UNCONFIRMED: () => 'Начальный остаток года не подтверждён бизнесом',
  LARGE_PLAN_VARIANCE: (values) =>
    thresholdPhrase(values, (metric) => `Отклонение ${metric} от плана`),
  LARGE_COMPARISON_CHANGE: (values) =>
    thresholdPhrase(
      values,
      (metric) => `Изменение ${metric} к ${comparedToLabel(values) ?? 'предыдущему периоду'}`,
    ),
};

export interface StatementPhrase {
  key: string;
  code: string;
  severity: StatementSeverity;
  text: string;
}

/** Фраза утверждения или `null`, если код неизвестен либо значений не хватает. */
export function statementText(statement: Statement): string | null {
  return PHRASES[statement.code]?.(statement.values) ?? null;
}

/** Утверждения с понятным текстом; неизвестные коды выпадают молча. */
export function statementPhrases(statements: readonly Statement[]): StatementPhrase[] {
  return statements.flatMap((statement, index) => {
    const phrase = statementText(statement);
    return phrase === null
      ? []
      : [
          {
            key: `${statement.code}-${index}`,
            code: statement.code,
            severity: statement.severity,
            text: phrase,
          },
        ];
  });
}
