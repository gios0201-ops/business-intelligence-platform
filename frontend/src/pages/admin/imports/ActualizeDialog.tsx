import { Alert, Button, Descriptions, Flex, Modal, Segmented, Select, Steps, Typography } from 'antd';
import { useMemo, useState } from 'react';

import { applyImport } from '../../../api/adminImports';
import { ApiError } from '../../../api/client';
import type { ImportCatalog, ImportDetails, PeriodString } from '../../../api/types';
import { formatPeriod } from '../../../utils/periods';
import { IMPORT_MESSAGES, importErrorMessage } from './importMessages';
import { ImportUploadForm } from './ImportUploadForm';
import { datasetTitle, periodList } from './importView';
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

const STEPS = ['Файл', 'Проверка', 'Периоды', 'Предпросмотр'] as const;

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

interface ActualizeDialogProps {
  open: boolean;
  catalog: ImportCatalog;
  onClose: () => void;
  /** Данные актуализированы: история перечитывается вызывающим. */
  onDone: (details: ImportDetails) => void;
  onAccessError: (error: ApiError) => void;
}

/**
 * «Актуализировать данные» — один понятный путь вместо двух шагов в разных местах:
 * проверить файл, выбрать месяцы и заменить данные только в них.
 *
 * Своей проверки файла и своего версионирования у мастера нет: файл проверяет та же форма
 * загрузки, а месяцы уходят в то же применение, что и раньше (D150). Остальные месяцы
 * остаются на своих версиях, а закрытый месяц среди выбранных отменяет операцию целиком.
 */
export function ActualizeDialog({
  open,
  catalog,
  onClose,
  onDone,
  onAccessError,
}: ActualizeDialogProps) {
  const [details, setDetails] = useState<ImportDetails | null>(null);
  const [selection, setSelection] = useState<PeriodSelection | null>(null);
  const [step, setStep] = useState(0);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const scope: PeriodString[] = useMemo(
    () => [...(details?.summary?.periods ?? [])].sort(),
    [details],
  );
  // Поддержку выбора месяцев называет backend: список наборов данных во frontend не дублируется.
  const dataset =
    details === null
      ? null
      : (catalog.datasets.find((item) => item.dataset_type === details.dataset_type) ?? null);
  const monthly = dataset?.supports_partial_periods ?? false;
  const chosen = useMemo(
    () => (selection === null || !monthly ? scope : expandSelection(selection, scope)),
    [selection, scope, monthly],
  );
  const closed = useMemo(
    () => details?.closed_periods.filter((period) => chosen.includes(period)) ?? [],
    [details, chosen],
  );
  const replaced = useMemo(
    () => (details?.replaced_versions ?? []).filter((item) => chosen.includes(item.period)),
    [details, chosen],
  );

  function reset() {
    setDetails(null);
    setSelection(null);
    setStep(0);
    setError(null);
    setApplying(false);
  }

  function close() {
    reset();
    onClose();
  }

  function uploaded(next: ImportDetails) {
    setDetails(next);
    setSelection(wholeScope([...(next.summary?.periods ?? [])].sort()));
    setStep(1);
  }

  async function actualize() {
    if (details === null) {
      return;
    }
    setApplying(true);
    setError(null);
    try {
      const applied = await applyImport(details.batch_id, {
        periods: monthly ? chosen : undefined,
      });
      reset();
      onDone(applied);
    } catch (reason: unknown) {
      const apiError = asApiError(reason);
      setError(apiError);
      onAccessError(apiError);
    } finally {
      setApplying(false);
    }
  }

  const hasErrors = details !== null && details.counts.errors > 0;
  const canContinue = !hasErrors && details !== null;
  const canApply = canContinue && chosen.length > 0 && closed.length === 0 && details.can_apply;

  return (
    <Modal
      open={open}
      onCancel={close}
      title="Актуализировать данные"
      width={720}
      destroyOnHidden
      footer={
        <Flex justify="space-between" gap="small">
          <Button onClick={close}>Закрыть</Button>
          <Flex gap="small">
            {step > 0 && (
              <Button onClick={() => setStep((value) => Math.max(0, value - 1))}>Назад</Button>
            )}
            {step > 0 && step < STEPS.length - 1 && (
              <Button type="primary" disabled={!canContinue} onClick={() => setStep(step + 1)}>
                Далее
              </Button>
            )}
            {step === STEPS.length - 1 && (
              <Button type="primary" loading={applying} disabled={!canApply} onClick={actualize}>
                Актуализировать
              </Button>
            )}
          </Flex>
        </Flex>
      }
    >
      <Flex vertical gap="middle">
        <Steps
          size="small"
          current={step}
          items={STEPS.map((title) => ({ title }))}
          responsive={false}
        />

        {step === 0 && (
          <ImportUploadForm
            catalog={catalog}
            onUploaded={uploaded}
            onAccessError={onAccessError}
            submitLabel="Проверить файл"
          />
        )}

        {step === 1 && details !== null && (
          <Flex vertical gap="small">
            <Descriptions
              size="small"
              column={1}
              items={[
                {
                  key: 'dataset',
                  label: 'Набор данных',
                  children: datasetTitle(catalog, details.dataset_type),
                },
                { key: 'file', label: 'Файл', children: details.original_filename ?? '—' },
                {
                  key: 'rows',
                  label: 'Строк принято',
                  children: `${details.counts.accepted_rows} из ${details.counts.source_rows}`,
                },
                {
                  key: 'periods',
                  label: 'Месяцы в файле',
                  children: scope.length > 0 ? periodList(scope) : '—',
                },
              ]}
            />
            {hasErrors ? (
              <Alert
                type="error"
                showIcon
                title={`Ошибок: ${details.counts.errors}`}
                description={IMPORT_MESSAGES.hasErrors}
              />
            ) : (
              <Alert
                type="success"
                showIcon
                title="Файл проверен"
                description={
                  details.counts.warnings > 0
                    ? `Предупреждений: ${details.counts.warnings}. Данные ещё не изменены.`
                    : 'Данные ещё не изменены: выберите месяцы для актуализации.'
                }
              />
            )}
          </Flex>
        )}

        {step === 2 && details !== null && selection !== null && (
          <Flex vertical gap="small">
            {monthly ? (
              <>
                <Typography.Text>
                  Какие месяцы актуализировать этим файлом? Остальные останутся на прежних
                  версиях.
                </Typography.Text>
                <Segmented<SelectionMode>
                  value={selection.mode}
                  options={[...SELECTION_MODE_OPTIONS]}
                  // Смена режима начинает выбор заново: «Год» — весь файл, остальные режимы
                  // пользователь заполняет сам, а не снимает лишнее из уже выбранного.
                  onChange={(mode) =>
                    setSelection(
                      mode === 'YEAR'
                        ? wholeScope(scope)
                        : { mode, months: [], quarters: [], from: null, to: null },
                    )
                  }
                  aria-label="Режим выбора месяцев"
                />
                {selection.mode === 'MONTH' && (
                  <Select<number[]>
                    mode="multiple"
                    virtual={false}
                    aria-label="Месяцы актуализации"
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
                    aria-label="Кварталы актуализации"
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
              </>
            ) : (
              <Alert
                type="info"
                showIcon
                title="Этот набор данных актуализируется целиком"
                description={
                  'Годовые данные не делятся по месяцам: загрузка заменит их полностью.'
                }
              />
            )}
          </Flex>
        )}

        {step === 3 && details !== null && (
          <Flex vertical gap="small">
            <Descriptions
              size="small"
              column={1}
              items={[
                {
                  key: 'chosen',
                  label: 'Актуализируем',
                  children: chosen.length > 0 ? periodList(chosen) : 'период не выбран',
                },
                {
                  key: 'replaced',
                  label: 'Заменяем версии',
                  children:
                    replaced.length > 0
                      ? replaced
                          .map(
                            (item) =>
                              `${capitalize(formatPeriod(item.period))} — загрузка № ${item.batch_id}`,
                          )
                          .join('; ')
                      : 'в выбранных месяцах активных версий нет',
                },
              ]}
            />
            {closed.length > 0 && (
              <Alert
                type="error"
                showIcon
                title="Среди выбранных месяцев есть закрытые"
                description={`${periodList(closed)} — закрыт. Сначала переоткройте период, иначе операция не выполняется целиком.`}
              />
            )}
            {error && (
              <Alert type="error" showIcon title={importErrorMessage(error, 0)} />
            )}
          </Flex>
        )}
      </Flex>
    </Modal>
  );
}
