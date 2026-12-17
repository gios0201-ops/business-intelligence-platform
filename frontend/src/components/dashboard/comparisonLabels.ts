/**
 * Подписи базы сравнения — одни и те же в блоке сравнения, драйверах, рейтингах и KPI.
 *
 * База B — это `comparison.previous`: предыдущий период по умолчанию или период, выбранный
 * пользователем. Термин MoM/QoQ уместен только для непосредственно предыдущего периода
 * (`adjacent`); для несоседнего — «изменение к выбранному периоду».
 */

import type { Comparison } from '../../api/types';
import { formatComparedTo, formatPeriodRef } from '../../utils/periods';

const PREVIOUS_PERIOD = 'Предыдущий период';

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** «Март 2026» — название базы в подсказках графиков; без базы — «Предыдущий период». */
export function comparisonBaseLabel(comparison: Comparison | null | undefined): string {
  return comparison?.previous ? capitalize(formatPeriodRef(comparison.previous)) : PREVIOUS_PERIOD;
}

/** «к марту 2026» — строчными, для вставки во фразу; без базы — «к предыдущему периоду». */
export function comparedToText(comparison: Comparison | null | undefined): string {
  const label = formatComparedTo(comparison?.previous ?? null);
  return label.charAt(0).toLowerCase() + label.slice(1);
}

/** Какое это изменение: MoM/QoQ только для соседнего периода, иначе — к выбранному периоду. */
export function changeKindText(comparison: Comparison): string {
  if (comparison.adjacent && comparison.current.mode === 'MONTH') {
    return 'изменение к предыдущему месяцу (MoM)';
  }
  if (comparison.adjacent && comparison.current.mode === 'QUARTER') {
    return 'изменение к предыдущему кварталу (QoQ)';
  }
  return 'изменение к выбранному периоду';
}

export { capitalize };
