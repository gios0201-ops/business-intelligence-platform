import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ConfigProvider } from 'antd';
import { describe, expect, it, vi } from 'vitest';

import { DiagnosticsPage } from './DiagnosticsPage';
import { formatTime, overallHealth } from './presentation';
import type { DiagnosticSnapshot } from './presentation';

const snapshot: DiagnosticSnapshot = {
  health: { API: 'AVAILABLE', Database: 'AVAILABLE', Mail: 'AVAILABLE' },
  incidents: [], history_available: true, mail: { state: 'AVAILABLE', failure_count: 0, last_failure: null },
  updated_at: 1791888000, filters: { q: '', status: '', severity: '', category: '', days: '30' },
};
const row = {
  id: 'safe-id', component: 'Mail', category: 'MAIL', severity: 'ERROR', status: 'ACTIVE',
  short_message: 'Dependency timeout', safe_details: 'Dependency timeout', exception_type: 'TimeoutError',
  error_code: 'MAIL_UNAVAILABLE', first_seen: 1791888000, last_seen: 1791888000, occurrence_count: 4,
  request_id: 'request_42', traceback_safe: null, copy_payload: 'request_id: request_42\nerror_code: MAIL_UNAVAILABLE',
};
function show(value = snapshot, onNavigate = vi.fn(async (_params: URLSearchParams): Promise<void> => undefined)) {
  render(<ConfigProvider csp={{ nonce: 'test-nonce' }}><DiagnosticsPage snapshot={value} onNavigate={onNavigate} /></ConfigProvider>);
  return onNavigate;
}

describe('Standalone diagnostics presentation', () => {
  it('maps health and mail to Russian without raw JSON/null', () => {
    show();
    expect(screen.getByRole('heading', { name: 'Аварийная диагностика' })).toBeInTheDocument();
    expect(screen.getByText('Все системы работают')).toBeInTheDocument();
    expect(screen.getByText('База данных')).toBeInTheDocument();
    expect(screen.getAllByText('Работает')).toHaveLength(3);
    expect(screen.getByText('Доступен')).toBeInTheDocument();
    expect(screen.queryByText('AVAILABLE')).not.toBeInTheDocument();
    expect(screen.queryByText('null')).not.toBeInTheDocument();
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(4);
    expect(screen.getByText('Инцидентов не обнаружено')).toBeInTheDocument();
  });
  it('all existing health states have presentation-only summary', () => {
    expect(overallHealth({ Mail: 'UNAVAILABLE' }).text).toBe('Есть проблемы');
    expect(overallHealth({ API: 'AVAILABLE', Mail: 'UNKNOWN' }).text).toBe('Есть предупреждения');
    expect(overallHealth({ Mail: 'UNKNOWN' }).text).toBe('Состояние неизвестно');
    expect(overallHealth({}).text).toBe('Состояние неизвестно');
    expect(overallHealth({ API: 'AVAILABLE' }).text).toBe('Есть предупреждения');
    expect(formatTime(null)).toBe('—'); expect(formatTime(10 ** 12)).toBe('—');
  });
  it('shows unknown health and separate history error, not false empty success', () => {
    show({ ...snapshot, health: { Mail: 'UNKNOWN' }, history_available: false });
    expect(screen.getByText('Хранилище истории недоступно')).toBeInTheDocument();
    expect(screen.getAllByText('Не удалось получить состояние сервиса').length).toBeGreaterThan(0);
    expect(screen.queryByText('Инцидентов не обнаружено')).not.toBeInTheDocument();
  });
  it('preserves filters and submits the existing GET parameters; resets them', async () => {
    const go = show({ ...snapshot, filters: { ...snapshot.filters, q: 'saved', status: 'ACTIVE' } });
    expect(screen.getByLabelText('Поиск')).toHaveValue('saved');
    fireEvent.change(screen.getByLabelText('Поиск'), { target: { value: 'request_42' } });
    fireEvent.click(screen.getByRole('button', { name: 'Применить' }));
    await waitFor(() => expect(go).toHaveBeenCalledTimes(1));
    expect(go.mock.calls[0][0].get('q')).toBe('request_42');
    expect(go.mock.calls[0][0].get('status')).toBe('ACTIVE');
    fireEvent.click(screen.getByRole('button', { name: 'Сбросить' }));
    await waitFor(() => expect(go).toHaveBeenCalledTimes(2));
    expect(go.mock.calls[1][0].get('q')).toBe('');
  });
  it('disables refresh while pending, handles failure safely and allows retry', async () => {
    let reject!: (error: Error) => void;
    const go = vi.fn(() => new Promise<void>((_, fail) => { reject = fail; }));
    show(snapshot, go);
    const button = screen.getByRole('button', { name: 'Обновить' });
    fireEvent.click(button);
    expect(button).toBeDisabled();
    expect(screen.getByText('Обновляем диагностику…')).toBeInTheDocument();
    await act(async () => reject(new Error('private internal details')));
    expect(button).not.toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent('Не удалось обновить диагностику');
    expect(screen.queryByText('private internal details')).not.toBeInTheDocument();
    fireEvent.click(button); expect(go).toHaveBeenCalledTimes(2);
  });
  it('renders incident columns, Russian badges and a collapsed technical drawer', async () => {
    show({ ...snapshot, incidents: [row] });
    for (const title of ['Время', 'Статус', 'Уровень', 'Категория', 'Компонент', 'Сообщение', 'Количество', 'Request ID', 'Действие']) {
      expect(within(screen.getByRole('table')).getAllByRole('columnheader', { name: title }).length).toBeGreaterThan(0);
    }
    expect(screen.getByText('Сервис не ответил вовремя')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }));
    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText('Первое событие')).toBeInTheDocument();
    expect(within(drawer).queryByText('Устранён', { exact: true })).not.toBeInTheDocument();
    expect(within(drawer).getByText('Технические данные')).toBeInTheDocument();
    expect(within(drawer).queryByText('MAIL_UNAVAILABLE')).not.toBeInTheDocument();
  });
  it('supports clipboard and safe HTTP manual-copy fallback', async () => {
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
    show({ ...snapshot, incidents: [row] });
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Копировать диагностику' }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(row.copy_payload));
    writeText.mockRejectedValueOnce(new Error('clipboard unavailable'));
    fireEvent.click(screen.getByRole('button', { name: 'Копировать диагностику' }));
    expect(await screen.findByText('Выделите текст ниже и скопируйте')).toBeInTheDocument();
    expect(screen.getByLabelText('Диагностика для ручного копирования')).toHaveValue(row.copy_payload);
  });
  it('uses responsive incident cards at 390 px', () => {
    const previous = window.innerWidth;
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 });
    show({ ...snapshot, incidents: [row] });
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.getByText('Количество: 4')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Подробнее' })).toBeInTheDocument();
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: previous });
  });
});
