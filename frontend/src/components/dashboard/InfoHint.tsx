/**
 * Короткое пояснение к названию показателя: значок «i» с подсказкой.
 * Тексты — деловым языком, без внутренних терминов и кодов решений.
 */

import { Tooltip, Typography } from 'antd';

export const HINTS = {
  openingBalance: 'Начальный остаток — сумма денежных средств на начало периода.',
  openingBalanceUnconfirmed:
    'Текущее значение перенесено из исходных данных и ожидает подтверждения бизнесом.',
  limits:
    'Лимиты — предельные суммы расходов по статьям на год. Остаток и превышение считаются по закрытым месяцам (официально) и отдельно с открытыми месяцами (предварительно). Если лимиты года не загружены, значений нет — это не нулевые лимиты.',
  preliminary:
    'Месяц ещё не закрыт: данные могут измениться и не входят в накопленный итог года.',
  noData: 'За этот период фактических данных нет. Это не ноль, а отсутствие данных.',
  closedFact: 'До этого месяца включительно данные закрыты и считаются окончательными.',
} as const;

/**
 * Пояснение к начальному остатку. Пока значение не подтверждено бизнесом (`opening_balance_confirmed`
 * с backend), к определению добавляется оговорка о происхождении значения.
 */
export function openingBalanceHint(confirmed: boolean | null | undefined): string {
  return confirmed === false
    ? `${HINTS.openingBalance} ${HINTS.openingBalanceUnconfirmed}`
    : HINTS.openingBalance;
}

export function InfoHint({ text, label }: { text: string; label?: string }) {
  return (
    <Tooltip title={text}>
      <Typography.Text
        type="secondary"
        aria-label={label ?? 'Пояснение'}
        style={{
          cursor: 'help',
          border: '1px solid currentColor',
          borderRadius: '50%',
          width: 16,
          height: 16,
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: 11,
          lineHeight: 1,
          flex: '0 0 auto',
        }}
      >
        i
      </Typography.Text>
    </Tooltip>
  );
}
