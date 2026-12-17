import { Alert, AutoComplete, Button, Flex, Form, Input, Select, Typography, Upload } from 'antd';
import type { UploadFile } from 'antd';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { downloadTemplate, uploadImport } from '../../../api/adminImports';
import { ApiError } from '../../../api/client';
import type { ImportCatalog, ImportDetails } from '../../../api/types';
import { accessOutcome } from '../../../auth/useAccessError';
import { importDetailsPath } from '../../../app/returnPath';
import { saveFile } from '../../../utils/download';
import { IMPORT_MESSAGES, importErrorMessage, megabytes, tooLargeMessage } from './importMessages';

const MAX_PLAN_CODE_LENGTH = 64;
const MAX_PLAN_NAME_LENGTH = 200;
const PLAN_CODE_PATTERN = /^[A-Z][A-Z0-9_]*$/;
const PLAN_STATUS_LABELS: Readonly<Record<string, string>> = {
  ACTIVE: 'активная',
  DRAFT: 'черновик',
  ARCHIVED: 'архив',
};

interface Props {
  catalog: ImportCatalog;
  onUploaded: (details: ImportDetails) => void;
  onAccessError: (error: ApiError) => void;
  /** Подпись кнопки отправки: в мастере актуализации шаг называется иначе. */
  submitLabel?: string;
}

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

/**
 * Форма загрузки: тип данных, версия плана (если нужна), файл. Выбор файла ничего не отправляет —
 * запрос уходит только по кнопке «Проверить файл», и backend лишь проверяет файл без применения.
 */
export function ImportUploadForm({
  catalog,
  onUploaded,
  onAccessError,
  submitLabel = 'Проверить файл',
}: Props) {
  const navigate = useNavigate();
  const [datasetType, setDatasetType] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [planCode, setPlanCode] = useState('');
  const [planName, setPlanName] = useState('');
  const [year, setYear] = useState<number | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [fileProblem, setFileProblem] = useState<string | null>(null);

  const dataset = catalog.datasets.find((item) => item.dataset_type === datasetType) ?? null;
  const needsPlan = dataset?.requires_plan_version ?? false;
  // Год загрузки задаёт пользователь: из файла он не выводится (2.5E).
  const needsYear = dataset?.requires_year ?? false;
  const code = planCode.trim();
  const name = planName.trim();
  const planCodeInvalid = code !== '' && !PLAN_CODE_PATTERN.test(code);
  const planReady = !needsPlan || (code !== '' && name !== '' && !planCodeInvalid);
  const yearReady = !needsYear || year !== null;
  const canSubmit = dataset !== null && file !== null && planReady && yearReady && !submitting;

  function fail(reason: unknown) {
    const apiError = asApiError(reason);
    if (accessOutcome(apiError)) {
      onAccessError(apiError);
      return;
    }
    setError(apiError);
  }

  function chooseFile(candidate: File) {
    setError(null);
    if (!candidate.name.toLowerCase().endsWith('.xlsx')) {
      setFile(null);
      setFileProblem(IMPORT_MESSAGES.unsupported);
      return;
    }
    if (candidate.size > catalog.max_file_size_bytes) {
      setFile(null);
      setFileProblem(tooLargeMessage(catalog.max_file_size_bytes));
      return;
    }
    setFileProblem(null);
    setFile(candidate);
  }

  async function submit() {
    if (!dataset || !file || !planReady || !yearReady) {
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const details = await uploadImport({
        datasetType: dataset.dataset_type,
        file,
        ...(needsPlan ? { planVersionCode: code, planVersionName: name } : {}),
        ...(needsYear && year !== null ? { year } : {}),
      });
      onUploaded(details);
    } catch (reason: unknown) {
      fail(reason);
    } finally {
      setSubmitting(false);
    }
  }

  async function template() {
    if (!dataset) {
      return;
    }
    setDownloading(true);
    try {
      const downloaded = await downloadTemplate(dataset.dataset_type);
      saveFile(downloaded.blob, downloaded.fileName ?? `${dataset.dataset_type.toLowerCase()}.xlsx`);
    } catch (reason: unknown) {
      fail(reason);
    } finally {
      setDownloading(false);
    }
  }

  const fileList: UploadFile[] = file
    ? [{ uid: 'selected', name: file.name, status: 'done', size: file.size }]
    : [];

  return (
    <Form layout="vertical" onFinish={() => void submit()} requiredMark={false}>
      <Flex vertical gap={4}>
        <Form.Item label="Тип данных" required style={{ marginBottom: 12 }}>
          <Flex gap="small" wrap>
            <Select<string>
              aria-label="Тип данных"
              placeholder="Выберите тип данных"
              value={datasetType ?? undefined}
              style={{ minWidth: 260, flex: '1 1 260px', maxWidth: 420 }}
              options={catalog.datasets.map((item) => ({
                value: item.dataset_type,
                label: item.title,
              }))}
              onChange={(value) => {
                setDatasetType(value);
                setError(null);
              }}
            />
            <Button disabled={!dataset} loading={downloading} onClick={() => void template()}>
              Скачать шаблон
            </Button>
          </Flex>
        </Form.Item>

        {dataset && !dataset.can_apply && (
          <Alert type="info" showIcon title={IMPORT_MESSAGES.limitsPending} description={IMPORT_MESSAGES.limitsHint} />
        )}

        {needsYear && (
          <Form.Item
            label="Год загрузки"
            required
            style={{ marginBottom: 12 }}
            help={
              'Год задаётся здесь, а не в файле: «Дата актуальности» из шаблона убрана. ' +
              'Дата актуальности для просмотра выбирается в разделе «Лимиты».'
            }
          >
            <Select<number>
              aria-label="Год загрузки"
              placeholder="Выберите год"
              value={year ?? undefined}
              style={{ width: 160 }}
              options={catalog.years.map((value) => ({ value, label: String(value) }))}
              onChange={(value) => setYear(value)}
            />
          </Form.Item>
        )}

        {needsPlan && (
          <Flex gap="middle" wrap>
            <Form.Item
              label="Код версии плана"
              style={{ flex: '1 1 220px', marginBottom: 12 }}
              validateStatus={planCodeInvalid ? 'error' : undefined}
              help={planCodeInvalid ? 'Латинские заглавные буквы, цифры и «_», с буквы' : undefined}
            >
              <AutoComplete
                aria-label="Код версии плана"
                value={planCode}
                maxLength={MAX_PLAN_CODE_LENGTH}
                placeholder="Например, PLAN_2027_V1"
                options={catalog.plan_versions.map((version) => ({
                  value: version.code,
                  label: `${version.code} — ${version.name} (${version.year}, ${
                    PLAN_STATUS_LABELS[version.status] ?? version.status
                  })`,
                }))}
                onChange={(value: string) => setPlanCode(value.toUpperCase())}
                onSelect={(value: string) => {
                  const existing = catalog.plan_versions.find((version) => version.code === value);
                  if (existing) {
                    setPlanName(existing.name);
                  }
                }}
              />
            </Form.Item>
            <Form.Item label="Название версии плана" style={{ flex: '2 1 280px', marginBottom: 12 }}>
              <Input
                aria-label="Название версии плана"
                value={planName}
                maxLength={MAX_PLAN_NAME_LENGTH}
                onChange={(event) => setPlanName(event.target.value)}
              />
            </Form.Item>
          </Flex>
        )}

        <Form.Item label="Файл" required style={{ marginBottom: 12 }}>
          <Upload.Dragger
            accept=".xlsx"
            maxCount={1}
            multiple={false}
            fileList={fileList}
            beforeUpload={(candidate) => {
              chooseFile(candidate);
              // Файл не отправляется при выборе: загрузка — только по кнопке.
              return Upload.LIST_IGNORE;
            }}
            onRemove={() => {
              setFile(null);
              return true;
            }}
          >
            <Typography.Paragraph style={{ margin: 0 }}>
              Перетащите файл .xlsx сюда или нажмите, чтобы выбрать
            </Typography.Paragraph>
            <Typography.Text type="secondary">
              До {megabytes(catalog.max_file_size_bytes)} МБ. Тип данных и период берутся из файла.
            </Typography.Text>
          </Upload.Dragger>
        </Form.Item>

        {fileProblem && <Alert type="error" showIcon title={fileProblem} />}
        {error && <UploadError error={error} maxBytes={catalog.max_file_size_bytes} onOpen={navigate} />}

        <Flex>
          <Button type="primary" htmlType="submit" disabled={!canSubmit} loading={submitting}>
            {submitLabel}
          </Button>
        </Flex>
      </Flex>
    </Form>
  );
}

function UploadError({
  error,
  maxBytes,
  onOpen,
}: {
  error: ApiError;
  maxBytes: number;
  onOpen: (path: string) => void;
}) {
  const existing = error.code === 'IMPORT_DUPLICATE' ? error.batchId : null;
  return (
    <Alert
      type={existing === null ? 'error' : 'warning'}
      showIcon
      title={importErrorMessage(error, maxBytes)}
      description={
        error.issues.length > 0 ? (
          <ul style={{ margin: 0, paddingInlineStart: 20 }}>
            {error.issues.map((issue, index) => (
              <li key={`${issue.code}-${index}`}>
                {[issue.sheet, issue.row === null ? null : `строка ${issue.row}`, issue.column]
                  .filter(Boolean)
                  .join(', ')}
                {issue.sheet || issue.row !== null || issue.column ? ': ' : ''}
                {issue.message}
              </li>
            ))}
          </ul>
        ) : undefined
      }
      action={
        existing === null ? undefined : (
          <Button size="small" onClick={() => onOpen(importDetailsPath(existing))}>
            {IMPORT_MESSAGES.openExisting}
          </Button>
        )
      }
    />
  );
}
