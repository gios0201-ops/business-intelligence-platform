import { Alert, Badge, Button, Card, Collapse, Drawer, Input, Select, Space, Tag, Typography } from 'antd';
import { useEffect, useState } from 'react';

import { categoryLabels, componentLabels, formatTime, overallHealth, reasonLabel, severityLabels, stateLabels, statusLabels } from './presentation';
import type { DiagnosticIncident, DiagnosticSnapshot } from './presentation';

const statusColor = (state: string) => state === 'AVAILABLE' || state === 'RECOVERED' ? 'success' : state === 'UNAVAILABLE' || state === 'ACTIVE' ? 'error' : 'default';
const severityColor = (value: string) => value === 'CRITICAL' || value === 'ERROR' ? 'error' : value === 'WARNING' ? 'warning' : 'processing';
const options = (labels: Record<string, string>, all: string) => [{ value: '', label: all }, ...Object.entries(labels).map(([value, label]) => ({ value, label }))];

// Refresh/filtering still performs the original same-origin HTML GET, not a new API.
function navigate(params: URLSearchParams) {
  const form = document.createElement('form');
  form.method = 'get';
  form.action = window.location.pathname;
  params.forEach((value, name) => {
    const input = document.createElement('input');
    input.type = 'hidden'; input.name = name; input.value = value;
    form.append(input);
  });
  document.body.append(form);
  form.submit();
}

export function DiagnosticsPage({ snapshot, onNavigate }: {
  snapshot: DiagnosticSnapshot;
  onNavigate?: (params: URLSearchParams) => Promise<void>;
}) {
  const [filters, setFilters] = useState(snapshot.filters);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [selected, setSelected] = useState<DiagnosticIncident | null>(null);
  const [copyMessage, setCopyMessage] = useState('');
  const [manualCopy, setManualCopy] = useState('');
  const [mobile, setMobile] = useState(window.innerWidth < 768);
  useEffect(() => {
    const resize = () => setMobile(window.innerWidth < 768);
    const restore = () => setBusy(false);
    window.addEventListener('resize', resize);
    window.addEventListener('pageshow', restore);
    return () => { window.removeEventListener('resize', resize); window.removeEventListener('pageshow', restore); };
  }, []);

  async function submit(value = filters) {
    if (busy) return;
    setBusy(true); setError(false);
    const params = new URLSearchParams(value);
    try {
      if (onNavigate) { await onNavigate(params); setBusy(false); }
      else navigate(params);
    } catch { setError(true); setBusy(false); }
  }
  async function copy(value: string) {
    setCopyMessage(''); setManualCopy('');
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable');
      await navigator.clipboard.writeText(value);
      setCopyMessage('Скопировано');
    } catch {
      setCopyMessage('Выделите текст ниже и скопируйте');
      setManualCopy(value);
    }
  }
  function open(row: DiagnosticIncident) {
    setSelected(row); setCopyMessage(''); setManualCopy('');
  }
  const summary = overallHealth(snapshot.health);
  const services = [...new Set(['API', 'Database', 'Mail', ...Object.keys(snapshot.health)])];
  const requestId = (row: DiagnosticIncident) => row.request_id ? <div className="diagnostics-copy-id">
    <code className="diagnostics-id">{row.request_id}</code>
    <Button size="small" type="text" aria-label="Копировать Request ID" onClick={() => void copy(row.request_id!)}>⧉</Button>
  </div> : '—';
  // Ant Design's table scrollbar measurement injects unnonced CSS. A semantic styled
  // table avoids that helper while retaining the existing strict CSP and Ant Design controls.
  const columns: Array<{ title: string; width: number; align?: 'center'; render: (_: undefined, row: DiagnosticIncident) => React.ReactNode }> = [
    { title: 'Время', width: 170, render: (_, row) => formatTime(row.last_seen) },
    { title: 'Статус', width: 115, render: (_, row) => <Tag color={statusColor(row.status)}>{statusLabels[row.status] ?? 'Неизвестно'}</Tag> },
    { title: 'Уровень', width: 145, render: (_, row) => <Tag color={severityColor(row.severity)}>{severityLabels[row.severity] ?? 'Неизвестно'}</Tag> },
    { title: 'Категория', width: 150, render: (_, row) => <Tag>{categoryLabels[row.category] ?? 'Неизвестно'}</Tag> },
    { title: 'Компонент', width: 150, render: (_, row) => componentLabels[row.component] ?? 'Неизвестно' },
    { title: 'Сообщение', width: 240, render: (_, row) => <span className="diagnostics-message" title={reasonLabel(row.short_message)}>{reasonLabel(row.short_message)}</span> },
    { title: 'Количество', width: 110, align: 'center', render: (_, row) => <Tag>{row.occurrence_count}</Tag> },
    { title: 'Request ID', width: 185, render: (_, row) => requestId(row) },
    { title: 'Действие', width: 125, render: (_, row) => <Button size="small" onClick={() => open(row)}>Подробнее</Button> },
  ];
  const tableWidth = columns.reduce((total, column) => total + column.width, 0);
  const change = (name: keyof typeof filters, value: string) => setFilters((previous) => ({ ...previous, [name]: value }));
  const field = (label: string, value: React.ReactNode) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>;
  return <div className="diagnostics-page" aria-busy={busy}>
    <header className="diagnostics-header">
      <div><Typography.Title level={1} className="diagnostics-title">Аварийная диагностика</Typography.Title>
        <p>Состояние сервисов и последние системные инциденты</p></div>
      <div className="diagnostics-actions"><Button type="primary" loading={busy} disabled={busy} onClick={() => void submit(snapshot.filters)}>Обновить</Button>
        <Typography.Text type="secondary">Обновлено: {formatTime(snapshot.updated_at, true)}</Typography.Text></div>
    </header>
    {busy && <Alert type="info" title="Обновляем диагностику…" role="status" />}
    {error && <Alert type="error" title="Не удалось обновить диагностику. Попробуйте ещё раз." role="alert" />}
    <div className={busy ? 'diagnostics-busy' : undefined}>
      <Card className="diagnostics-summary"><h2>Общее состояние системы</h2><Tag color={summary.color}>{summary.text}</Tag></Card>
      <section className="diagnostics-services" aria-label="Состояние сервисов">
        {services.map((service) => {
          const state = snapshot.health[service] ?? 'UNKNOWN';
          return <Card key={service}><div className="diagnostics-service-name">{componentLabels[service] ?? 'Неизвестно'}</div>
            <div className="diagnostics-service-status"><Badge status={statusColor(state)} />{stateLabels[state] ?? 'Неизвестно'}</div>
            {state === 'UNKNOWN' && <Typography.Text type="secondary">Не удалось получить состояние сервиса</Typography.Text>}
          </Card>;
        })}
      </section>
      <Card title="Почтовый сервис" className="diagnostics-mail"><dl className="diagnostics-fields">
        {field('Состояние', snapshot.mail.state === 'AVAILABLE' ? 'Доступен' : snapshot.mail.state === 'UNAVAILABLE' ? 'Недоступен' : 'Неизвестно')}
        {field('Ошибок подряд', typeof snapshot.mail.failure_count === 'number' ? snapshot.mail.failure_count : '—')}
        {field('Последняя ошибка', formatTime(snapshot.mail.last_failure))}
        {field('Последний успешный ответ', formatTime(snapshot.mail.last_success))}
        {field('Последняя проверка', formatTime(snapshot.mail.last_probe))}
        {field('Причина', reasonLabel(snapshot.mail.safe_reason))}
      </dl></Card>
      <Card title="Последние инциденты" className="diagnostics-incidents">
        <form className="diagnostics-filters" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
          <div className="diagnostics-filter"><label htmlFor="diagnostics-search">Поиск</label>
            <Input id="diagnostics-search" placeholder="Request ID, код ошибки, компонент..." maxLength={128} value={filters.q} disabled={busy} onChange={(event) => change('q', event.target.value)} /></div>
          <div className="diagnostics-filter"><label id="status-label">Статус</label><Select aria-labelledby="status-label" value={filters.status} options={options(statusLabels, 'Все статусы')} disabled={busy} onChange={(value) => change('status', value)} /></div>
          <div className="diagnostics-filter"><label id="severity-label">Уровень</label><Select aria-labelledby="severity-label" value={filters.severity} options={options(severityLabels, 'Все уровни')} disabled={busy} onChange={(value) => change('severity', value)} /></div>
          <div className="diagnostics-filter"><label id="category-label">Категория</label><Select aria-labelledby="category-label" value={filters.category} options={options(categoryLabels, 'Все категории')} disabled={busy} onChange={(value) => change('category', value)} /></div>
          <div className="diagnostics-filter"><label id="days-label">Период</label><Select aria-labelledby="days-label" value={filters.days} disabled={busy} options={[{ value: '30', label: '30 дней' }, { value: '7', label: '7 дней' }, { value: '1', label: '1 день' }]} onChange={(value) => change('days', value)} /></div>
          <div className="diagnostics-filter-actions"><Button type="primary" htmlType="submit" disabled={busy}>Применить</Button>
            <Button disabled={busy} onClick={() => { const reset = { q: '', status: '', severity: '', category: '', days: '30' }; setFilters(reset); void submit(reset); }}>Сбросить</Button></div>
        </form>
        {!snapshot.history_available && <Alert type="warning" role="alert" title="Хранилище истории недоступно" description="Показаны доступные события текущего процесса. Полную историю инцидентов получить не удалось." />}
        {!snapshot.incidents.length ? <div className="diagnostics-empty"><div className="diagnostics-empty-icon" aria-hidden="true">✓</div>
          <h3>{snapshot.history_available ? 'Инцидентов не обнаружено' : 'Нет доступных событий'}</h3>
          <p>{snapshot.history_available ? 'За выбранный период системных инцидентов нет.' : 'История временно недоступна. Попробуйте обновить страницу позже.'}</p></div>
          : mobile ? snapshot.incidents.map((row, index) => <Card key={row.id ?? index} size="small" className="diagnostics-mobile-row">
            <div className="diagnostics-mobile-heading"><strong>{componentLabels[row.component] ?? 'Неизвестно'}</strong><Typography.Text type="secondary">{formatTime(row.last_seen)}</Typography.Text></div>
            <div className="diagnostics-mobile-meta"><Tag color={statusColor(row.status)}>{statusLabels[row.status]}</Tag><Tag color={severityColor(row.severity)}>{severityLabels[row.severity]}</Tag><Tag>{categoryLabels[row.category] ?? 'Неизвестно'}</Tag><Tag>Количество: {row.occurrence_count}</Tag></div>
            <p>{reasonLabel(row.short_message)}</p>{requestId(row)}<Button onClick={() => open(row)}>Подробнее</Button>
          </Card>) : <div className="diagnostics-table" tabIndex={0} aria-label="Таблица инцидентов — прокрутка по горизонтали">
            <table className="diagnostics-safe-table"><colgroup>{columns.map((column) => <col key={column.title} style={{ width: `${column.width / tableWidth * 100}%` }} />)}</colgroup>
              <thead><tr>{columns.map((column) => <th scope="col" key={column.title}>{column.title}</th>)}</tr></thead>
              <tbody>{snapshot.incidents.map((row, index) => <tr key={row.id ?? index}>{columns.map((column) => <td key={column.title} style={{ textAlign: column.align ?? 'left' }}>{column.render(undefined, row)}</td>)}</tr>)}</tbody>
            </table></div>}
      </Card>
    </div>
    {copyMessage && !selected && <div className="diagnostics-copy-result" role="status">{copyMessage}{manualCopy && <Input.TextArea aria-label="Текст для ручного копирования" value={manualCopy} readOnly onFocus={(event) => event.target.select()} />}</div>}
    <Drawer className="diagnostics-drawer" title="Подробности инцидента" closable={{ 'aria-label': 'Закрыть' }} open={!!selected} onClose={() => { setSelected(null); setManualCopy(''); setCopyMessage(''); }} getContainer={false} size={mobile ? '100%' : 560}>
      {selected && <>
        <dl className="diagnostics-fields diagnostics-details-grid">
          {field('Первое событие', formatTime(selected.first_seen))}{field('Последнее событие', formatTime(selected.last_seen))}
          {field('Статус', statusLabels[selected.status])}{field('Уровень', severityLabels[selected.severity])}
          {field('Категория', categoryLabels[selected.category] ?? 'Неизвестно')}{field('Компонент', componentLabels[selected.component] ?? 'Неизвестно')}
          {field('Количество', selected.occurrence_count)}{field('Request ID', <code className="diagnostics-id">{selected.request_id ?? '—'}</code>)}
        </dl><Typography.Paragraph>{reasonLabel(selected.safe_details)}</Typography.Paragraph>
        <Collapse className="diagnostics-technical" items={[{ key: 'technical', label: 'Технические данные', children: <>
          <dl className="diagnostics-fields diagnostics-details-grid">{field('Тип исключения', selected.exception_type)}{field('Код ошибки', selected.error_code)}</dl>
          <Typography.Text strong>Безопасная трассировка</Typography.Text><pre>{selected.traceback_safe ?? '—'}</pre>
          <Typography.Text strong>Безопасная диагностика</Typography.Text><pre>{selected.copy_payload}</pre>
        </> }]} />
        <Space direction="vertical" style={{ width: '100%', marginTop: 20 }}><Button type="primary" onClick={() => void copy(selected.copy_payload)}>Копировать диагностику</Button>
          {copyMessage && <Typography.Text role="status">{copyMessage}</Typography.Text>}
          {manualCopy && <Input.TextArea aria-label="Диагностика для ручного копирования" value={manualCopy} readOnly rows={8} onFocus={(event) => event.target.select()} />}
        </Space>
      </>}
    </Drawer>
  </div>;
}
