/**
 * Тексты раздела «Периоды». Правил переходов и итога с начала года здесь нет: допустимость
 * действия и его последствие (`PeriodActionEffect`) присылает backend, frontend их только
 * пересказывает словами. Коды backend пользователю не показываются.
 */

import type { ApiError } from '../../../api/client';
import type { PeriodActionEffect, PeriodDatasetField, PeriodStatus, PeriodString } from '../../../api/types';
import { formatPeriod, formatPeriodGenitive, formatPeriodRange, MONTH_OPTIONS } from '../../../utils/periods';
import { ADMIN_MESSAGES, adminErrorMessage } from '../messages';
import type { PeriodAction } from '../../../api/adminPeriods';

/** Причина закрытия или переоткрытия — от 1 до 500 символов, как в контракте backend. */
export const MAX_PERIOD_REASON_LENGTH = 500;

export const PERIOD_MESSAGES = {
  loadFailed: 'Не удалось загрузить периоды',
  close: 'Закрыть',
  reopen: 'Переоткрыть',
  noDataHint: 'Откроется после применения загрузки',
  dateSet: 'Дата актуализации установлена',
  dateUnchanged: 'Эта дата уже была установлена — ничего не изменилось',
  reasonRequired: 'Укажите причину — без неё действие не выполнится.',
  conflict:
    'Статус периода не позволяет это действие — возможно, его уже изменил другой администратор. Таблица обновлена.',
  notFound: 'Этого периода нет в календаре системы.',
  yearNotAvailable: 'Этого года нет в календаре системы.',
  validation: 'Укажите причину — от 1 до 500 символов.',
  outOfOrderHint: 'Закрыты не все предыдущие месяцы',
} as const;

/** Колонки таблицы — поля строки периода в ответе backend. */
export const DATASET_FIELDS: readonly PeriodDatasetField[] = ['fin_fact', 'headcount_fact'];

export const DATASET_TITLES: Readonly<Record<PeriodDatasetField, string>> = {
  fin_fact: 'Финансовый факт',
  headcount_fact: 'Численность',
};

const DATASET_LOWER: Readonly<Record<PeriodDatasetField, string>> = {
  fin_fact: 'финансовый факт',
  headcount_fact: 'численность',
};

const STATUS_TEXT: Readonly<Record<PeriodStatus, string>> = {
  CLOSED: 'Закрыт',
  OPEN: 'Открыт',
  NO_DATA: 'Нет данных',
};

export function statusText(status: PeriodStatus): string {
  return STATUS_TEXT[status];
}

export function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** `2026, 9` → `"Сентябрь"`: год выбран отдельно над таблицей. */
export function monthName(month: number): string {
  return MONTH_OPTIONS[month - 1]?.label ?? String(month);
}

/** `"2026-09"` → `"Сентябрь 2026"`. */
export function periodTitle(period: PeriodString): string {
  return capitalize(formatPeriod(period));
}

export function datasetLower(dataset: PeriodDatasetField): string {
  return DATASET_LOWER[dataset];
}

/** Январь года — начало итога с начала года. */
function firstMonthOf(period: PeriodString): PeriodString {
  return `${period.slice(0, 4)}-01`;
}

/** Итог до месяца включительно: `"январь–сентябрь 2026"`; `null` — закрытых месяцев подряд нет. */
function chainText(through: PeriodString | null): string | null {
  return through === null ? null : formatPeriodRange([firstMonthOf(through), through]);
}

interface Subject {
  /** «итог с начала года будет включать январь–сентябрь 2026». */
  includes: (range: string) => string;
  /** «итог с начала года не изменится: январь–август 2026». */
  unchanged: (range: string) => string;
  /** Цепочки нет ни до, ни после. */
  stillEmpty: string;
  /** Цепочки после действия не будет. */
  becomesEmpty: string;
  /** Во что входит месяц: «войдёт в итог». */
  target: string;
  /** «выпадут из итога». */
  targetGenitive: string;
  /** Правило D46 одной фразой. */
  rule: string;
}

const SUBJECTS: Readonly<Record<PeriodDatasetField, Subject>> = {
  fin_fact: {
    includes: (range) => `итог с начала года будет включать ${range}`,
    unchanged: (range) => `итог с начала года не изменится: ${range}`,
    stillEmpty: 'итог с начала года останется пустым: закрытых месяцев подряд с января нет',
    becomesEmpty: 'итог с начала года станет пустым: закрытых месяцев подряд с января не останется',
    target: 'итог',
    targetGenitive: 'итога',
    rule: 'итог с начала года считается только по непрерывной цепочке закрытых месяцев с января',
  },
  headcount_fact: {
    includes: (range) => `средняя фактическая численность будет считаться за ${range}`,
    unchanged: (range) => `средняя фактическая численность не изменится: она считается за ${range}`,
    stillEmpty: 'средней фактической численности по-прежнему не будет: закрытых месяцев подряд с января нет',
    becomesEmpty:
      'средней фактической численности не будет: закрытых месяцев подряд с января не останется',
    target: 'расчёт средней численности',
    targetGenitive: 'расчёта средней численности',
    rule: 'средняя численность считается только по непрерывной цепочке закрытых месяцев с января',
  },
};

export interface EffectText {
  /** `warning` — действие не даст ожидаемого результата или уберёт закрытые месяцы из итога. */
  tone: 'info' | 'warning';
  text: string;
}

function now(before: string | null): string {
  return before === null ? 'сейчас закрытых месяцев подряд с января нет' : `сейчас — ${before}`;
}

/**
 * Последствие действия словами — по `effect` из backend (правило D46 то же, что у Dashboard):
 * «После закрытия сентября 2026 итог с начала года будет включать январь–сентябрь 2026».
 */
export function effectText(
  action: PeriodAction,
  dataset: PeriodDatasetField,
  period: PeriodString,
  effect: PeriodActionEffect,
): EffectText {
  const subject = SUBJECTS[dataset];
  const before = chainText(effect.ytd_through_before);
  const after = chainText(effect.ytd_through_after);
  const month = formatPeriodGenitive(period);

  if (action === 'close') {
    if (effect.enters_ytd && after !== null) {
      return {
        tone: 'info',
        text: capitalize(`после закрытия ${month} ${subject.includes(after)} (${now(before)}).`),
      };
    }
    const unchanged = before === null ? subject.stillEmpty : subject.unchanged(before);
    const blocking = effect.blocking_period
      ? ` (первый незакрытый — ${formatPeriod(effect.blocking_period)})`
      : '';
    return {
      tone: 'warning',
      text:
        `${capitalize(unchanged)}. ${periodTitle(period)} войдёт в ${subject.target} только после ` +
        `закрытия всех предыдущих месяцев${blocking}: ${subject.rule}.`,
    };
  }

  if (effect.leaves_ytd.length === 0) {
    const unchanged = before === null ? subject.stillEmpty : subject.unchanged(before);
    return { tone: 'info', text: `${capitalize(unchanged)} — этот месяц в ${subject.target} не входит.` };
  }
  const head = after === null ? subject.becomesEmpty : subject.includes(after);
  const others = effect.leaves_ytd.filter((item) => item !== period);
  const dropped =
    others.length > 0
      ? ` Месяцы ${formatPeriodRange(others)} останутся закрытыми, но выпадут из ${subject.targetGenitive}, пока ${formatPeriod(period)} снова не закроют.`
      : '';
  return {
    tone: 'warning',
    text: capitalize(`после переоткрытия ${month} ${head} (${now(before)}): ${subject.rule}.`) + dropped,
  };
}

export function actionWarning(action: PeriodAction): string {
  return action === 'close'
    ? 'После закрытия данные месяца считаются окончательными: загрузить новые данные за этот месяц можно будет только после переоткрытия.'
    : 'Итоговые показатели могут измениться: месяц перестанет считаться окончательным, и в него снова можно будет загружать данные.';
}

export function doneMessage(
  action: PeriodAction,
  dataset: PeriodDatasetField,
  period: PeriodString,
  changed: boolean,
): string {
  const where = `${periodTitle(period)} · ${datasetLower(dataset)}`;
  if (!changed) {
    return `${where}: статус не изменился — период уже ${action === 'close' ? 'закрыт' : 'открыт'}.`;
  }
  return `${where}: период ${action === 'close' ? 'закрыт' : 'переоткрыт'}.`;
}

export function periodErrorMessage(error: ApiError): string {
  switch (error.code) {
    case 'PERIOD_STATUS_CONFLICT':
      return PERIOD_MESSAGES.conflict;
    case 'PERIOD_NOT_FOUND':
      return PERIOD_MESSAGES.notFound;
    case 'YEAR_NOT_AVAILABLE':
      return PERIOD_MESSAGES.yearNotAvailable;
    case 'CSRF_FAILED':
      return ADMIN_MESSAGES.csrf;
    default:
      return error.kind === 'validation' ? PERIOD_MESSAGES.validation : adminErrorMessage(error);
  }
}
