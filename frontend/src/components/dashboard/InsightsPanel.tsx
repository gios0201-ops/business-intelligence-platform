import { Alert, Card, Empty, Flex, Typography } from 'antd';
import { useMemo } from 'react';

import type { Statement } from '../../api/types';
import { BRAND } from '../../theme';
import { SectionTitle } from './SectionTitle';
import { statementPhrases } from './statements';

/**
 * Ключевые изменения и уведомления.
 *
 * Текст собирается по коду утверждения из словаря `statements.ts` — это арифметика, а не вывод
 * о причинах: «расходы ниже плана» говорится только тогда, когда это подтверждено числами.
 * Уровень важности нейтрален: `ATTENTION` значит «посмотрите на число», а не «плохо».
 */
export function InsightsPanel({
  insights,
  alerts,
}: {
  insights: readonly Statement[];
  alerts: readonly Statement[];
}) {
  const facts = useMemo(() => statementPhrases(insights), [insights]);
  // Backend повторяет часть утверждений в обоих списках (например, предварительность периода):
  // на экране одна и та же фраза дважды выглядит ошибкой, поэтому повтор не выводится.
  const notices = useMemo(() => {
    const said = new Set(facts.map((fact) => fact.text));
    return statementPhrases(alerts).filter((notice) => !said.has(notice.text));
  }, [alerts, facts]);

  return (
    <Card title="Ключевые изменения">
      <Flex vertical gap="middle">
        {facts.length === 0 ? (
          <Empty description="Нет утверждений, подтверждённых числами периода" />
        ) : (
          <ul style={{ margin: 0, paddingInlineStart: 20 }}>
            {facts.map((fact) => (
              <li key={fact.key} style={{ marginBottom: 6 }}>
                <Typography.Text>{fact.text}</Typography.Text>
              </li>
            ))}
          </ul>
        )}
        {notices.length > 0 && (
          <Flex vertical gap="small">
            <SectionTitle color={BRAND.open}>На что обратить внимание</SectionTitle>
            {notices.map((notice) => (
              <Alert
                key={notice.key}
                type={notice.severity === 'ATTENTION' ? 'warning' : 'info'}
                showIcon
                title={notice.text}
              />
            ))}
          </Flex>
        )}
      </Flex>
    </Card>
  );
}
