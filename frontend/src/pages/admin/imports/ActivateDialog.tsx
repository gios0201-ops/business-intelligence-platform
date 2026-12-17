import { Alert, Descriptions, Flex, Modal, Segmented, Select, Typography } from 'antd';
import type { DescriptionsProps } from 'antd';
import { useMemo, useState } from 'react';
import { Link } from 'react-router';

import { activateImport, getActivationPreview, getImport } from '../../../api/adminImports';
import { ApiError } from '../../../api/client';
import type {
  ActivationPreview,
  ActivationPreviewPeriod,
  ActivationResult,
  ImportCatalog,
  ImportDetails,
  PeriodString,
} from '../../../api/types';
import { ROUTES } from '../../../app/returnPath';
import { useApiResource } from '../../../hooks/useApiResource';
import { formatPeriod } from '../../../utils/periods';
import { activationBlockText, importErrorMessage } from './importMessages';
import { DATE_FORMAT, datasetTitle, periodList, periodText } from './importView';
import {
  expandSelection,
  monthOptions,
  quarterOptions,
  SELECTION_MODE_OPTIONS,
  selectionText,
  wholeScope,
  type PeriodSelection,
  type SelectionMode,
} from './periodSelection';

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

function dateTime(value: string | null, who?: string | null): string {
  if (value === null) {
    return '—';
  }
  const at = DATE_FORMAT.format(new Date(value));
  return who ? `${at} · ${who}` : at;
}

/** «Апрель 2026 — заменит загрузку № 7 (версия 2)», «уже активна» или «период закрыт». */
function switchText(item: ActivationPreviewPeriod): string {
  const period = capitalize(formatPeriod(item.period));
  if (item.closed) {
    return `${period} — период закрыт, переключение запрещено`;
  }
  if (item.already_active) {
    return `${period} — версия уже активна, без изменений`;
  }
  if (item.current === null) {
    return `${period} — активной версии сейчас нет`;
  }
  const file = item.current.original_filename ? `, файл ${item.current.original_filename}` : '';
  return `${period} — заменит загрузку № ${item.current.batch_id} (версия ${item.current.version_no}${file})`;
}

interface ActivateDialogProps {
  /** Какую версию активируем; `null` — окно закрыто. */
  batchId: number | null;
  catalog: ImportCatalog | null;
  onClose: () => void;
  onActivated: (result: ActivationResult) => void;
  onFailed: (error: ApiError) => void;
}

/**
 * «Сделать версию активной?» — окно истории версий (2.5B) с выбором периодов (2.5C).
 *
 * Активация не загружает файл заново и ничего не удаляет: строки всех версий остаются в базе,
 * переключаются только указатели активных версий, и только в выбранных месяцах. Что именно
 * переключится, берётся из предпросмотра backend — той же логики, по которой действует сама
 * активация.
 */
export function ActivateDialog({ batchId, ...props }: ActivateDialogProps) {
  if (batchId === null) {
    return null;
  }
  return <ActivateModal key={batchId} batchId={batchId} {...props} />;
}

function ActivateModal({
  batchId,
  catalog,
  onClose,
  onActivated,
  onFailed,
}: ActivateDialogProps & { batchId: number }) {
  const [busy, setBusy] = useState(false);
  const [selection, setSelection] = useState<PeriodSelection | null>(null);

  const loaded = useApiResource(`activation:${batchId}`, (signal) =>
    Promise.all([getImport(batchId, signal), getActivationPreview(batchId, undefined, signal)]),
  );
  const [details, scopePreview]: [ImportDetails | null, ActivationPreview | null] =
    loaded.data ?? [null, null];
  const scope = scopePreview?.scope_periods ?? [];
  const partial = scopePreview?.supports_partial === true && scope.length > 1;

  const chosen = selection ?? (scope.length > 0 ? wholeScope(scope) : null);
  const selected = useMemo<PeriodString[]>(
    () => (chosen === null ? [] : expandSelection(chosen, scope)),
    [chosen, scope],
  );
  // Предпросмотр перезапрашивается на каждый частичный выбор: что именно переключится, решает
  // backend. Выбор всего scope — это уже загруженный предпросмотр, второй запрос не нужен.
  const wholeScopeSelected = scope.length > 0 && selected.length === scope.length;
  const key = `activation:${batchId}:${selected.join(',')}`;
  const previewed = useApiResource(
    scopePreview === null || selected.length === 0 || wholeScopeSelected ? null : key,
    (signal) => getActivationPreview(batchId, selected, signal),
  );
  const preview = wholeScopeSelected ? scopePreview : previewed.data;

  const allowed = preview?.can_activate === true && selected.length > 0;
  const blocked = preview && !preview.can_activate ? activationBlockText(preview.activation_block_reason) : null;
  const shown = preview?.periods.filter((item) => item.selected) ?? [];

  function update(next: Partial<PeriodSelection>) {
    if (chosen === null) {
      return;
    }
    setSelection({ ...chosen, ...next });
  }

  /**
   * Смена режима начинает выбор заново: «Месяц» и «Квартал» ждут, что пользователь назовёт
   * нужные, а не снимет лишние из двенадцати. «Год» — весь scope, «Диапазон» — его границы.
   */
  function switchMode(mode: SelectionMode) {
    if (chosen === null) {
      return;
    }
    const bounds = wholeScope(scope);
    if (mode === 'MONTH') {
      update({ mode, months: [] });
    } else if (mode === 'QUARTER') {
      update({ mode, quarters: [] });
    } else if (mode === 'RANGE') {
      update({ mode, from: bounds.from, to: bounds.to });
    } else {
      update({ mode });
    }
  }

  async function confirm() {
    if (!allowed) {
      return;
    }
    setBusy(true);
    try {
      // Весь scope отправляется без списка периодов: контракт 2.5B остаётся основным случаем.
      const periods = wholeScopeSelected ? undefined : selected;
      onActivated(await activateImport(batchId, periods));
    } catch (error: unknown) {
      onFailed(asApiError(error));
    } finally {
      setBusy(false);
    }
  }

  const facts: DescriptionsProps['items'] = details
    ? [
        {
          key: 'import',
          label: 'Версия',
          children: `№ ${details.batch_id}, версия ${details.version_no}`,
        },
        { key: 'dataset', label: 'Тип данных', children: datasetTitle(catalog, details.dataset_type) },
        { key: 'file', label: 'Файл', children: details.original_filename ?? '—' },
        { key: 'uploaded', label: 'Загружено', children: dateTime(details.created_at, details.created_by) },
        { key: 'applied', label: 'Применил', children: dateTime(details.applied_at, details.applied_by) },
        { key: 'period', label: 'Период загрузки', children: periodText(details.period_from, details.period_to) },
        {
          key: 'active',
          label: 'Сейчас активна в периодах',
          children: details.active_periods.length > 0 ? periodList(details.active_periods) : '—',
        },
      ]
    : [];

  return (
    <Modal
      open
      title="Сделать версию активной?"
      okText="Сделать активной"
      cancelText="Отмена"
      width={640}
      okButtonProps={{ disabled: !allowed, loading: busy }}
      cancelButtonProps={{ disabled: busy }}
      onOk={() => void confirm()}
      onCancel={onClose}
      mask={{ closable: !busy }}
    >
      <Flex vertical gap="small">
        {loaded.error ? (
          <Alert type="error" showIcon title={importErrorMessage(loaded.error)} />
        ) : !details || !scopePreview || chosen === null ? (
          <Typography.Text type="secondary">Загрузка сведений…</Typography.Text>
        ) : (
          <>
            <Descriptions size="small" column={1} items={facts} />

            {partial && (
              <Flex vertical gap={8}>
                <Typography.Text strong>Какие периоды актуализировать</Typography.Text>
                <Segmented<SelectionMode>
                  value={chosen.mode}
                  options={[...SELECTION_MODE_OPTIONS]}
                  aria-label="Режим выбора периодов"
                  onChange={switchMode}
                />
                {chosen.mode === 'MONTH' && (
                  <Select<number[]>
                    mode="multiple"
                    allowClear
                    aria-label="Месяцы"
                    placeholder="Выберите месяцы"
                    value={chosen.months}
                    options={monthOptions(scope)}
                    style={{ width: '100%' }}
                    onChange={(months) => update({ months })}
                  />
                )}
                {chosen.mode === 'QUARTER' && (
                  <Select<number[]>
                    mode="multiple"
                    allowClear
                    aria-label="Кварталы"
                    placeholder="Выберите кварталы"
                    value={chosen.quarters}
                    options={quarterOptions(scope)}
                    style={{ width: '100%' }}
                    onChange={(quarters) => update({ quarters })}
                  />
                )}
                {chosen.mode === 'RANGE' && (
                  <Flex gap="small" wrap>
                    <Select<PeriodString>
                      aria-label="Начало диапазона"
                      value={chosen.from ?? undefined}
                      options={scope.map((period) => ({
                        label: capitalize(formatPeriod(period)),
                        value: period,
                      }))}
                      style={{ minWidth: 170 }}
                      onChange={(from) => update({ from })}
                    />
                    <Select<PeriodString>
                      aria-label="Конец диапазона"
                      value={chosen.to ?? undefined}
                      options={scope.map((period) => ({
                        label: capitalize(formatPeriod(period)),
                        value: period,
                      }))}
                      style={{ minWidth: 170 }}
                      onChange={(to) => update({ to })}
                    />
                  </Flex>
                )}
                <Typography.Text type="secondary">
                  Выбрано: {selectionText(selected)}. Остальные месяцы останутся на своих версиях.
                </Typography.Text>
              </Flex>
            )}

            {selected.length === 0 ? (
              <Alert
                type="warning"
                showIcon
                title="Период не выбран"
                description="Выберите хотя бы один месяц: активация меняет только выбранные периоды."
              />
            ) : blocked ? (
              <Alert
                type="warning"
                showIcon
                title="Активация недоступна"
                description={
                  preview && preview.closed_periods.length > 0 ? (
                    <Flex vertical gap={4}>
                      <span>{blocked}</span>
                      <span>Закрытые месяцы: {periodList(preview.closed_periods)}.</span>
                      <Link to={ROUTES.adminPeriods}>Перейти к периодам</Link>
                    </Flex>
                  ) : (
                    blocked
                  )
                }
              />
            ) : !preview ? (
              <Typography.Text type="secondary">Пересчёт предпросмотра…</Typography.Text>
            ) : (
              <Flex vertical gap={4}>
                <Typography.Text strong>После активации:</Typography.Text>
                <ul style={{ margin: 0, paddingInlineStart: 20 }}>
                  {shown.map((item) => (
                    <li key={item.period}>{switchText(item)}</li>
                  ))}
                </ul>
                <Typography.Text type="secondary">
                  Данные не удаляются: строки всех версий остаются в базе, меняется только то,
                  какая версия считается активной в выбранных месяцах. Вернуть прежнюю можно тем
                  же действием.
                </Typography.Text>
              </Flex>
            )}
          </>
        )}
      </Flex>
    </Modal>
  );
}
