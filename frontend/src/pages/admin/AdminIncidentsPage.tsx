import { Alert, Button, Card, Descriptions, Drawer, Flex, Input, Select, Table, Tag, Typography } from 'antd';
import { useEffect, useMemo, useState } from 'react';

import { getJson, isAbortError } from '../../api/client';

interface Incident {
  id: string;
  component: string;
  category: string;
  severity: string;
  status: string;
  short_message: string;
  request_id: string | null;
  error_code?: string | null;
  first_seen: number;
  last_seen: number;
  occurrence_count: number;
  recovered_at: number | null;
}
interface Details extends Incident { copy_payload: string }
interface History { items: Incident[]; history_available: boolean }
interface MailHealth { state: string; failure_count: number | null; last_failure: number | null; last_success: number | null; last_probe: number | null; probe_result: string; safe_reason?: string | null; stage?: string | null }

const date = (value: number | null) => value == null ? '—' : new Date(value * 1000).toLocaleString('ru-RU');
const states: Record<string, string> = { AVAILABLE: 'Работает', UNAVAILABLE: 'Недоступен', UNKNOWN: 'Неизвестно' };

export function AdminIncidentsPage() {
  const [history, setHistory] = useState<History>({ items: [], history_available: true });
  const [health, setHealth] = useState<Record<string, string>>({});
  const [mailHealth, setMailHealth] = useState<MailHealth | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('');
  const [severity, setSeverity] = useState('');
  const [category, setCategory] = useState('');
  const [days, setDays] = useState(30);
  const [details, setDetails] = useState<Details | null>(null);
  const [copyFailed, setCopyFailed] = useState(false);

  useEffect(() => {
    const abort = new AbortController();
    setBusy(true);
    setError(false);
    void Promise.all([
      getJson<History>('/api/v1/admin/incidents', {}, abort.signal),
      getJson<Record<string, string>>('/api/v1/admin/system-health', {}, abort.signal),
      getJson<MailHealth>('/api/v1/admin/mail-health', {}, abort.signal),
    ]).then(([nextHistory, nextHealth, nextMail]) => {
      setHistory(nextHistory);
      setHealth(nextHealth);
      setMailHealth(nextMail);
    }).catch((failure: unknown) => {
      if (!isAbortError(failure)) setError(true);
    }).finally(() => { if (!abort.signal.aborted) setBusy(false); });
    return () => abort.abort();
  }, [refresh]);

  const rows = useMemo(() => history.items.filter((row) =>
    (!status || row.status === status)
    && (!severity || row.severity === severity)
    && (!category || row.category === category)
    && row.last_seen >= Date.now() / 1000 - days * 86400
    && (!query || [row.request_id, row.error_code, row.short_message, row.component].join(' ').toLowerCase().includes(query.toLowerCase())),
  ), [history, status, severity, category, query, days]);

  async function open(row: Incident) {
    try {
      setCopyFailed(false);
      setDetails(await getJson<Details>('/api/v1/admin/incidents/' + encodeURIComponent(row.id), {}));
    } catch { setError(true); }
  }

  return (
    <Flex vertical gap="middle">
      <Typography.Title level={4}>Диагностика</Typography.Title>
      {error && <Alert type="error" showIcon title="Сервис временно недоступен" description="Не удалось выполнить операцию. Попробуйте ещё раз позже." />}
      <Button loading={busy} onClick={() => setRefresh((value) => value + 1)}>Обновить</Button>
      <Typography.Title level={5}>Состояние сервисов</Typography.Title>
      <Flex wrap gap="small">
        {Object.entries(health).map(([name, state]) => (
          <Card key={name} size="small" title={name}>
            <Tag color={state === 'AVAILABLE' ? 'green' : state === 'UNAVAILABLE' ? 'red' : undefined}>{states[state] ?? 'Неизвестно'}</Tag>
          </Card>
        ))}
      </Flex>
      {mailHealth && <Card size="small" title="Почтовый сервис / circuit">
        <Descriptions column={1} items={[
          { key: 'failures', label: 'Ошибок', children: mailHealth.failure_count ?? '—' },
          { key: 'failure', label: 'Последняя ошибка', children: date(mailHealth.last_failure) },
          { key: 'success', label: 'Последний успех', children: date(mailHealth.last_success) },
          { key: 'probe', label: 'Последний recovery probe', children: date(mailHealth.last_probe) },
          { key: 'result', label: 'Результат probe', children: mailHealth.probe_result },
          { key: 'reason', label: 'Безопасная причина', children: mailHealth.safe_reason ?? '—' },
          { key: 'stage', label: 'Стадия', children: mailHealth.stage ?? '—' },
        ]} />
      </Card>}
      {!history.history_available && <Alert type="warning" showIcon title="Хранилище истории недоступно, показан текущий статус" />}
      <Typography.Title level={5}>Последние ошибки</Typography.Title>
      <Flex wrap gap="small">
        <Input aria-label="Поиск инцидентов" placeholder="Request ID / сообщение" value={query} onChange={(event) => setQuery(event.target.value)} style={{ maxWidth: 340 }} />
        <Select aria-label="Статус инцидента" value={status} onChange={setStatus} options={['', 'ACTIVE', 'RECOVERED'].map((value) => ({ value, label: value || 'Все статусы' }))} style={{ minWidth: 150 }} />
        <Select aria-label="Severity" value={severity} onChange={setSeverity} options={['', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'].map((value) => ({ value, label: value || 'Все уровни' }))} style={{ minWidth: 150 }} />
        <Select aria-label="Категория" value={category} onChange={setCategory} options={['', ...new Set(history.items.map((row) => row.category))].map((value) => ({ value, label: value || 'Все категории' }))} style={{ minWidth: 150 }} />
        <Select aria-label="Период" value={days} onChange={setDays} options={[1, 7, 30].map((value) => ({ value, label: value + ' дней' }))} style={{ minWidth: 120 }} />
      </Flex>
      <Table<Incident> rowKey="id" dataSource={rows} loading={busy} scroll={{ x: 850 }} pagination={{ pageSize: 20 }}
        locale={{ emptyText: 'Нет доступных инцидентов' }}
        columns={[
          { title: 'Дата', key: 'date', render: (_, row) => date(row.last_seen) },
          { title: 'Severity', dataIndex: 'severity' },
          { title: 'Компонент', dataIndex: 'component' },
          { title: 'Ошибка', key: 'message', render: (_, row) => <Button type="link" style={{ whiteSpace: 'normal', height: 'auto', textAlign: 'left' }} onClick={() => { void open(row); }}>{row.short_message}</Button> },
          { title: 'Повторов', dataIndex: 'occurrence_count' },
          { title: 'Статус', dataIndex: 'status' },
        ]} />
      <Drawer title="Детали инцидента" open={details != null} onClose={() => setDetails(null)} size="large">
        {details && <>
          <Descriptions column={1} items={[
            { key: 'component', label: 'Компонент', children: details.component },
            { key: 'category', label: 'Категория', children: details.category },
            { key: 'request', label: 'Request ID', children: details.request_id || '—' },
            { key: 'first', label: 'First seen', children: date(details.first_seen) },
            { key: 'last', label: 'Last seen', children: date(details.last_seen) },
            { key: 'recovered', label: 'Recovered at', children: date(details.recovered_at) },
          ]} />
          <Button onClick={() => { void navigator.clipboard.writeText(details.copy_payload).catch(() => setCopyFailed(true)); }}>Скопировать диагностику</Button>
          {copyFailed && <Alert type="warning" title="Выделите диагностику ниже и скопируйте вручную" />}
          <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{details.copy_payload}</pre>
        </>}
      </Drawer>
    </Flex>
  );
}
