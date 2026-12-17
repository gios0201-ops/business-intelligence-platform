// Modified for the Nova BI demo edition. See NOTICE.
/** Палитра Nova BI. */
import type { ThemeConfig } from 'antd';

export const BRAND = {
  /** Основной цвет логотипа. */
  deepBlue: '#26336C',
  /** Основной интерактивный синий. */
  blue: '#344BC0',
  /** Выделение показателей. */
  cyan: '#13ABA7',
  /** Отрицательные значения. */
  red: '#B42B48',
  ink: '#16233D',
  muted: '#5A6A85',
  layout: '#EEF2F8',
  border: '#DCE4EF',
  surface: '#FFFFFF',
  closed: '#2F8F5B',
  open: '#C77A0B',
} as const;

export const APP_MAX_WIDTH = 1920;

export const appTheme: ThemeConfig = {
  token: {
    colorPrimary: BRAND.blue,
    colorInfo: BRAND.blue,
    colorLink: BRAND.blue,
    colorSuccess: BRAND.closed,
    colorWarning: BRAND.open,
    colorError: BRAND.red,
    colorText: BRAND.ink,
    colorTextSecondary: BRAND.muted,
    colorBgLayout: BRAND.layout,
    colorBorderSecondary: BRAND.border,
    // Демонстрация идёт через проектор: базовый размер крупнее стандартного.
    fontSize: 15,
    borderRadius: 8,
    controlHeight: 36,
    wireframe: false,
  },
  components: {
    Card: { headerFontSize: 16, headerHeight: 48, paddingLG: 20 },
    Table: { headerBg: '#F3F6FB', headerColor: BRAND.ink, rowHoverBg: '#F7FAFD' },
    Statistic: { contentFontSize: 30, titleFontSize: 14 },
    Menu: { itemHeight: 48, horizontalItemSelectedColor: BRAND.blue },
    Tabs: { titleFontSize: 15, itemSelectedColor: BRAND.blue },
    Tag: { defaultBg: '#EEF2F8', defaultColor: BRAND.muted },
    Alert: { withDescriptionPadding: 16 },
  },
};
