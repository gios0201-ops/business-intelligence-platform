import { Flex, Typography, theme } from 'antd';

import type { Actualization, PeriodString } from '../../api/types';
import { BRAND } from '../../theme';
import { formatDate } from '../../utils/formatters';
import { formatPeriod } from '../../utils/periods';

/**
 * Дата актуализации выбранного периода — деловая отметка перед аналитикой (2.5H).
 *
 * Дата принадлежит периоду, а не приложению: январь и февраль обновляются в разные дни,
 * поэтому одной даты «на весь BI» не существует. Для нескольких месяцев показывается самая
 * старая из их дат: до неё период актуален целиком.
 *
 * Если хотя бы у одного месяца с данными даты нет, общей даты не существует — блок говорит
 * об этом прямо и называет месяцы, вместо того чтобы показать правдоподобный минимум. Если
 * период не актуализировали ни разу, блока нет: система ничего не обещает.
 *
 * Блок один и тот же на Dashboard, в «Справке» и на «Лимитах»: разные формулировки одного
 * и того же факта расходились бы между разделами. `month` — месяц, если выбран ровно один:
 * тогда фраза называет его. Состояние приходит из ответа API, страница его не вычисляет.
 */
export function DataActualizationBanner({
  actualization,
  month = null,
}: {
  actualization: Actualization;
  month?: PeriodString | null;
}) {
  const { token } = theme.useToken();
  const { status, effective_date: effectiveDate, missing_periods: missing } = actualization;

  if (status === 'NONE') {
    return null;
  }

  const complete = status === 'COMPLETE' && effectiveDate !== null;
  const headline = !complete
    ? 'Период актуализирован не полностью'
    : month
      ? `Данные за ${formatPeriod(month)} актуализированы на ${formatDate(effectiveDate)}`
      : `Период актуализирован по состоянию на ${formatDate(effectiveDate)}`;
  const detail =
    complete || missing.length === 0
      ? null
      : `Нет даты актуализации: ${missing.map((period) => formatPeriod(period)).join(', ')}`;

  return (
    <section
      // role="status" читается вспомогательными технологиями как обычный текст блока:
      // это отметка о данных, а не событие, о котором нужно объявлять поверх работы.
      role="status"
      aria-live="off"
      // Имя блока даёт вспомогательным технологиям точку опоры: сам текст всё равно читается.
      aria-label="Актуальность данных"
      style={{
        background: BRAND.surface,
        border: `1px solid ${token.colorBorder}`,
        borderRadius: token.borderRadius,
        padding: `${token.paddingSM}px ${token.padding}px`,
      }}
    >
      <Flex vertical gap={2}>
        <Typography.Text
          strong
          // Чёрным по белому: отметка обязана читаться с первого взгляда, поэтому
          // основной цвет текста и размер крупнее вторичных подписей вокруг.
          style={{ color: BRAND.ink, fontSize: token.fontSizeLG, lineHeight: 1.4 }}
        >
          {headline}
        </Typography.Text>
        {detail && (
          <Typography.Text style={{ color: BRAND.ink }}>{detail}</Typography.Text>
        )}
      </Flex>
    </section>
  );
}
