export interface DiagnosticIncident {
  id: string | null;
  component: string;
  category: string;
  severity: string;
  status: string;
  short_message: string;
  safe_details: string;
  exception_type: string;
  error_code: string;
  first_seen: number | null;
  last_seen: number | null;
  occurrence_count: number;
  request_id: string | null;
  traceback_safe: string | null;
  copy_payload: string;
}

export interface DiagnosticSnapshot {
  health: Record<string, string>;
  incidents: DiagnosticIncident[];
  history_available: boolean;
  mail: Record<string, string | number | null>;
  updated_at: number;
  filters: { q: string; status: string; severity: string; category: string; days: string };
}

export const stateLabels: Record<string, string> = {
  AVAILABLE: 'Работает', UNAVAILABLE: 'Недоступен', UNKNOWN: 'Неизвестно',
};
export const componentLabels: Record<string, string> = {
  API: 'API', Database: 'База данных', Mail: 'Почта', Redis: 'Redis', Worker: 'Фоновые задачи',
  'Extract worker': 'Извлечение данных', 'Sync worker': 'Синхронизация',
  'Estimate worker': 'Расчёт', Beat: 'Планировщик', OCR: 'Распознавание',
  LLM: 'Языковая модель', VLM: 'Модель изображений', UNKNOWN: 'Неизвестно',
};
export const categoryLabels: Record<string, string> = {
  MAIL: 'Почта', DATABASE: 'База данных', REDIS: 'Redis', HTTP: 'HTTP', AUTH: 'Доступ',
  WORKER: 'Фоновые задачи', OCR: 'Распознавание', LLM: 'Языковая модель', VLM: 'Модель изображений',
  UPSTREAM: 'Внешний сервис', DOCLING: 'Обработка документов', IMPORT: 'Импорт', UPLOAD: 'Загрузка',
  BACKGROUND_TASK: 'Фоновая задача', CONFIG: 'Конфигурация', UNKNOWN: 'Неизвестно',
};
export const severityLabels: Record<string, string> = {
  INFO: 'Информация', WARNING: 'Предупреждение', ERROR: 'Ошибка', CRITICAL: 'Критический',
};
export const statusLabels: Record<string, string> = { ACTIVE: 'Активен', RECOVERED: 'Устранён' };
const reasons: Record<string, string> = {
  'Connection refused': 'Соединение отклонено', 'Dependency timeout': 'Сервис не ответил вовремя',
  'Dependency connection failed': 'Не удалось подключиться к сервису',
  'Unexpected service failure': 'Неожиданная ошибка сервиса',
};
export const reasonLabel = (value: unknown) => typeof value === 'string' ? reasons[value] ?? '—' : '—';

export function formatTime(value: unknown, timeOnly = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  const date = new Date(value * 1000);
  if (!Number.isFinite(date.getTime()) || date.getUTCFullYear() > 9999) return '—';
  return new Intl.DateTimeFormat('ru-RU', {
    timeZone: 'Europe/Moscow', ...(timeOnly ? {} : { day: '2-digit', month: '2-digit', year: 'numeric' }),
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).format(date);
}

export function overallHealth(values: Record<string, string>) {
  const states = Object.values({ API: 'UNKNOWN', Database: 'UNKNOWN', Mail: 'UNKNOWN', ...values });
  if (states.includes('UNAVAILABLE')) return { text: 'Есть проблемы', color: 'error' };
  if (!states.length || states.every((state) => state !== 'AVAILABLE')) {
    return { text: 'Состояние неизвестно', color: 'default' };
  }
  if (states.some((state) => state !== 'AVAILABLE')) return { text: 'Есть предупреждения', color: 'warning' };
  return { text: 'Все системы работают', color: 'success' };
}
