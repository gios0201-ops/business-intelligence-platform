/**
 * Сборка текста подсказок графиков. Значения берутся из исходных строк API и форматируются
 * `utils/formatters.ts`; числа из ECharts в подсказках не используются.
 */

const HTML_ESCAPES: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

/** Подсказка ECharts — HTML: названия из справочников экранируются. */
export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (char) => HTML_ESCAPES[char]);
}

export interface TooltipLine {
  label: string;
  value: string;
}

export function tooltipHtml(title: string, lines: readonly TooltipLine[]): string {
  const rows = lines
    .map(
      (line) =>
        `<div style="display:flex;justify-content:space-between;gap:16px">` +
        `<span>${escapeHtml(line.label)}</span><strong>${escapeHtml(line.value)}</strong></div>`,
    )
    .join('');
  return `<div style="min-width:180px"><div style="margin-bottom:4px">${escapeHtml(title)}</div>${rows}</div>`;
}

/** `dataIndex` из параметров подсказки ECharts (одиночных или по оси). */
export function tooltipDataIndex(params: unknown): number | null {
  const first: unknown = Array.isArray(params) ? params[0] : params;
  if (typeof first === 'object' && first !== null && 'dataIndex' in first) {
    const index = (first as { dataIndex: unknown }).dataIndex;
    return typeof index === 'number' ? index : null;
  }
  return null;
}
