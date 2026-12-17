import { Alert, Descriptions, Flex, Modal, Segmented, Select, Typography } from 'antd';
import { useMemo, useState } from 'react';

import { setPeriodActualizationDate } from '../../../api/adminPeriods';
import { ApiError } from '../../../api/client';
import type { AdminPeriod, PeriodString } from '../../../api/types';
import { ActualizationDateField } from '../../../components/periods/ActualizationDateField';
import { formatDate } from '../../../utils/formatters';
import { formatPeriod } from '../../../utils/periods';
import {
  expandSelection,
  monthOptions,
  quarterOptions,
  SELECTION_MODE_OPTIONS,
  selectionText,
  type PeriodSelection,
  type SelectionMode,
} from '../imports/periodSelection';
import { adminErrorMessage } from '../messages';

const EMPTY: PeriodSelection = {
  mode: 'MONTH',
  months: [],
  quarters: [],
  from: null,
  to: null,
};

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

interface ActualizationDateDialogProps {
  open: boolean;
  /** Месяцы года со статусами: из них берётся и область выбора, и текущие даты. */
  items: readonly AdminPeriod[];
  onClose: () => void;
  onDone: (changed: boolean) => void;
  onAccessError: (error: ApiError) => void;
}

/**
 * «Установить дату актуализации» — отдельное действие администратора (2.5J).
 *
 * Оно не грузит файл, не применяет данные и не меняет статус периода: меняется только
 * отметка о том, на какую дату данные месяца считаются актуальными. Поэтому закрытый месяц
 * здесь не помеха — переоткрывать его не нужно.
 *
 * Набор данных не выбирается: дата принадлежит месяцу целиком (2.5K). Предпросмотр
 * показывает прежнюю дату каждого выбранного месяца рядом с новой: видно, что именно
 * изменится, до того как это произойдёт.
 */
export function ActualizationDateDialog({
  open,
  items,
  onClose,
  onDone,
  onAccessError,
}: ActualizationDateDialogProps) {
  const [selection, setSelection] = useState<PeriodSelection>(EMPTY);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  // Актуализировать можно только месяцы с данными: в остальных нечего датировать.
  const scope: PeriodString[] = useMemo(
    () =>
      items
        .filter(
          (item) => item.fin_fact.status !== 'NO_DATA' || item.headcount_fact.status !== 'NO_DATA',
        )
        .map((item) => item.period)
        .sort(),
    [items],
  );
  const chosen = useMemo(() => expandSelection(selection, scope), [selection, scope]);
  const previous = useMemo(() => {
    const dates = new Map<PeriodString, string | null>();
    for (const item of items) {
      dates.set(item.period, item.actualization_date);
    }
    return dates;
  }, [items]);

  function close() {
    setSelection(EMPTY);
    setValue('');
    setError(null);
    setBusy(false);
    onClose();
  }

  async function submit() {
    if (chosen.length === 0 || value === '') {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await setPeriodActualizationDate(chosen, value);
      setSelection(EMPTY);
      setValue('');
      setBusy(false);
      onDone(result.changed);
    } catch (reason: unknown) {
      const apiError = asApiError(reason);
      setBusy(false);
      setError(apiError);
      onAccessError(apiError);
    }
  }

  const ready = chosen.length > 0 && value !== '';

  return (
    <Modal
      open={open}
      onCancel={close}
      onOk={() => void submit()}
      title="Установить дату актуализации"
      okText="Установить дату"
      okButtonProps={{ disabled: !ready, loading: busy }}
      cancelText="Отмена"
      width={640}
      destroyOnHidden
    >
      <Flex vertical gap="middle">
        <Typography.Text type="secondary">
          Отметка о том, на какую дату данные месяца считаются актуальными. Одна на весь BI за
          этот месяц: выбирать набор данных не нужно. Данные, версии и статусы месяцев не
          меняются, закрытый месяц переоткрывать не нужно. Обычно дату ставит само применение
          загрузки — здесь её исправляют или проставляют задним числом.
        </Typography.Text>

        {scope.length === 0 ? (
          <Alert
            type="info"
            showIcon
            title="В этом году нет месяцев с данными"
            description="Дата актуализации относится к данным месяца: датировать нечего."
          />
        ) : (
          <>
            <Segmented<SelectionMode>
              value={selection.mode}
              options={[...SELECTION_MODE_OPTIONS]}
              // Смена режима начинает выбор заново: пользователь набирает нужное, а не
              // снимает лишнее из уже выбранного.
              onChange={(mode) => setSelection({ ...EMPTY, mode })}
              aria-label="Режим выбора месяцев"
            />
            {selection.mode === 'MONTH' && (
              <Select<number[]>
                mode="multiple"
                virtual={false}
                aria-label="Месяцы"
                placeholder="Выберите месяцы"
                value={selection.months}
                options={monthOptions(scope)}
                onChange={(months) => setSelection({ ...selection, months })}
              />
            )}
            {selection.mode === 'QUARTER' && (
              <Select<number[]>
                mode="multiple"
                virtual={false}
                aria-label="Кварталы"
                placeholder="Выберите кварталы"
                value={selection.quarters}
                options={quarterOptions(scope)}
                onChange={(quarters) => setSelection({ ...selection, quarters })}
              />
            )}
            {selection.mode === 'RANGE' && (
              <Flex gap="small" wrap>
                <Select<PeriodString>
                  aria-label="Первый месяц диапазона"
                  virtual={false}
                  style={{ minWidth: 180 }}
                  value={selection.from ?? undefined}
                  options={scope.map((period) => ({
                    label: capitalize(formatPeriod(period)),
                    value: period,
                  }))}
                  onChange={(from) => setSelection({ ...selection, from })}
                />
                <Select<PeriodString>
                  aria-label="Последний месяц диапазона"
                  virtual={false}
                  style={{ minWidth: 180 }}
                  value={selection.to ?? undefined}
                  options={scope.map((period) => ({
                    label: capitalize(formatPeriod(period)),
                    value: period,
                  }))}
                  onChange={(to) => setSelection({ ...selection, to })}
                />
              </Flex>
            )}
            <Typography.Text type="secondary">Выбрано: {selectionText(chosen)}</Typography.Text>

            <ActualizationDateField value={value} onChange={setValue} idPrefix="period" />

            {chosen.length > 0 && value !== '' && (
              <Descriptions
                size="small"
                column={1}
                bordered
                title="Что изменится"
                items={chosen.map((period) => ({
                  key: period,
                  label: capitalize(formatPeriod(period)),
                  children: `${dateText(previous.get(period) ?? null)} → ${formatDate(value)}`,
                }))}
              />
            )}
          </>
        )}
        {error && <Alert type="error" showIcon title={adminErrorMessage(error)} />}
      </Flex>
    </Modal>
  );
}

function dateText(value: string | null): string {
  return value === null ? 'не установлена' : formatDate(value);
}
