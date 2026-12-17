// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Замечания проверки: единый список для карточки загрузки и для истории загрузок.
 *
 * Данные приходят из API как есть; здесь к каждому замечанию добавляется объяснение
 * человеческим языком по его коду (`issueExplanation`). Код замечания пользователю не
 * показывается.
 */

import { Alert, Button, Empty, Flex, Modal, Skeleton, Tag, Typography } from 'antd';
import { useEffect, useState } from 'react';

import { getImport } from '../../../api/adminImports';
import type { ImportIssue } from '../../../api/types';
import {
  humanMessage,
  importErrorMessage,
  IMPORT_MESSAGES,
  issueExplanation,
  SEVERITY_VIEW,
} from './importMessages';

function place(issue: ImportIssue): string {
  return (
    [issue.sheet, issue.row === null ? null : `строка ${issue.row}`, issue.column]
      .filter(Boolean)
      .join(', ') || 'весь файл'
  );
}

/** Одно замечание: уровень, где именно, что произошло и что это значит. */
function IssueRow({ issue }: { issue: ImportIssue }) {
  const view = SEVERITY_VIEW[issue.severity];
  const explanation = issueExplanation(issue.code);
  return (
    <Flex
      vertical
      gap={4}
      style={{
        borderInlineStart: `3px solid ${issue.severity === 'ERROR' ? '#B42B48' : '#C77A0B'}`,
        paddingInlineStart: 12,
        paddingBlock: 4,
      }}
    >
      <Flex gap={8} wrap align="center">
        <Tag color={view?.color} style={{ marginInlineEnd: 0 }}>
          {view?.label ?? issue.severity}
        </Tag>
        <Typography.Text type="secondary">{place(issue)}</Typography.Text>
        {issue.value !== null && (
          <Typography.Text type="secondary" style={{ wordBreak: 'break-all' }}>
            значение: {issue.value}
          </Typography.Text>
        )}
      </Flex>
      <Typography.Text strong>{humanMessage(issue.message)}</Typography.Text>
      {explanation && <Typography.Text type="secondary">{explanation}</Typography.Text>}
    </Flex>
  );
}

/** Список замечаний; при отсутствии — явное «Замечаний нет». */
export function IssuesList({ issues }: { issues: readonly ImportIssue[] }) {
  if (issues.length === 0) {
    return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={IMPORT_MESSAGES.noIssues} />;
  }
  return (
    <Flex vertical gap="middle">
      {issues.map((issue, index) => (
        <IssueRow key={`${issue.code}-${issue.row ?? 'x'}-${index}`} issue={issue} />
      ))}
    </Flex>
  );
}

interface IssuesButtonProps {
  batchId: number;
  errors: number;
  warnings: number;
}

/**
 * Кнопка со счётчиками замечаний в истории загрузок: открывает окно и подгружает
 * подробности той же загрузки существующим запросом карточки.
 */
export function IssuesButton({ batchId, errors, warnings }: IssuesButtonProps) {
  const [open, setOpen] = useState(false);
  const [issues, setIssues] = useState<ImportIssue[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const controller = new AbortController();
    setIssues(null);
    setError(null);
    getImport(batchId, controller.signal)
      .then((details) => setIssues(details.issues))
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(importErrorMessage(reason as never));
        }
      });
    return () => controller.abort();
  }, [open, batchId]);

  if (errors === 0 && warnings === 0) {
    return <Typography.Text type="secondary">{IMPORT_MESSAGES.noIssues}</Typography.Text>;
  }

  return (
    <>
      <Button
        size="small"
        onClick={() => setOpen(true)}
        title={IMPORT_MESSAGES.showIssues}
        style={{ paddingInline: 8 }}
      >
        <Flex gap={4} align="center" wrap>
          {errors > 0 && (
            <Tag color="error" style={{ marginInlineEnd: 0 }}>
              ошибок: {errors}
            </Tag>
          )}
          {warnings > 0 && (
            <Tag color="warning" style={{ marginInlineEnd: 0 }}>
              предупреждений: {warnings}
            </Tag>
          )}
        </Flex>
      </Button>
      <Modal
        open={open}
        onCancel={() => setOpen(false)}
        footer={null}
        width={720}
        title={`${IMPORT_MESSAGES.issuesTitle} — загрузка № ${batchId}`}
      >
        {error ? (
          <Alert type="error" showIcon title="Не удалось загрузить замечания" description={error} />
        ) : issues === null ? (
          <Skeleton active paragraph={{ rows: 3 }} />
        ) : (
          <IssuesList issues={issues} />
        )}
      </Modal>
    </>
  );
}
