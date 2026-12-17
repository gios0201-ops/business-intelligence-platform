// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Единая палитра и типовые настройки ECharts: один корпоративный набор цветов вместо
 * случайных. Данные и состав series не меняются — только оформление.
 */

import { BRAND } from '../../theme';

export const CHART_COLORS = {
  income: BRAND.blue,
  expenses: BRAND.cyan,
  net: BRAND.ink,
  balance: BRAND.deepBlue,
  plan: '#93A8C6',
} as const;

/** Спокойный ряд для структур и категорий: оттенки синего и голубого, без «кислотных» цветов. */
export const CATEGORICAL_COLORS = [
  '#344BC0',
  '#13ABA7',
  '#26336C',
  '#6FA0DD',
  '#7FCBE8',
  '#3E6FA8',
  '#A9C4E6',
  '#2E7E9E',
  '#8FB3D9',
  '#4C86C6',
  '#5FC0D8',
  '#274C86',
] as const;

const AXIS_LINE_COLOR = '#D8E1EE';

export const CHART_TEXT_STYLE = { color: BRAND.muted, fontSize: 13 } as const;

export const AXIS_LABEL_STYLE = { color: BRAND.muted, fontSize: 13 } as const;

export const SPLIT_LINE = { lineStyle: { color: AXIS_LINE_COLOR, type: 'dashed' as const } };

export const AXIS_LINE = { lineStyle: { color: AXIS_LINE_COLOR } };

export const LEGEND_STYLE = {
  type: 'scroll' as const,
  bottom: 0,
  icon: 'roundRect',
  itemWidth: 12,
  itemHeight: 12,
  itemGap: 16,
  textStyle: CHART_TEXT_STYLE,
};

export const TOOLTIP_STYLE = {
  backgroundColor: '#FFFFFF',
  borderColor: BRAND.border,
  borderWidth: 1,
  padding: 12,
  textStyle: { color: BRAND.ink, fontSize: 13 },
  extraCssText: 'box-shadow: 0 6px 20px rgba(22, 35, 61, 0.12); border-radius: 8px;',
};
