/** Синтетические ответы `GET /api/v1/admin/opening-balance` (фаза 2.2A). Суммы — не корпоративные. */

import type { ActiveOpeningBalance, OpeningBalanceConfirmResult, OpeningBalanceOverview } from '../../api/types';

export const UNCONFIRMED_BALANCE: ActiveOpeningBalance = {
  year: 2026,
  balance_date: '2026-01-01',
  amount: '1500000.00',
  is_confirmed: false,
  source_ref: null,
  batch_id: 5,
  version_no: 1,
  original_filename: 'Остаток 2026.xlsx',
  applied_at: '2026-09-14T06:47:53+00:00',
  applied_by: 'admin@example.test',
  items: [{ site_code: null, site_name: null, amount: '1500000.00' }],
  confirmation: null,
  can_confirm: true,
  confirm_block_reason: null,
};

export const CONFIRMED_BALANCE: ActiveOpeningBalance = {
  ...UNCONFIRMED_BALANCE,
  is_confirmed: true,
  confirmation: {
    confirmed_at: '2026-09-21T10:00:00+00:00',
    confirmed_by: 'admin@example.test',
    reason: 'Сверено с файлом экономистов',
  },
  can_confirm: false,
  confirm_block_reason: 'ALREADY_CONFIRMED',
};

export function balanceOverview(
  balance: ActiveOpeningBalance | null,
  year = 2026,
): OpeningBalanceOverview {
  return { year, years: [2025, 2026, 2027], balance };
}

export function confirmResult(balance: ActiveOpeningBalance, changed = true): OpeningBalanceConfirmResult {
  return { ...balanceOverview(balance), changed };
}
