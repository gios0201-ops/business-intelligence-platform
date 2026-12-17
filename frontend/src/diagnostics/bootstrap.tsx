import { ConfigProvider } from 'antd';
import ruRU from 'antd/locale/ru_RU';
import { createRoot } from 'react-dom/client';

import { appTheme } from '../theme';
import { DiagnosticsPage } from './DiagnosticsPage';
import type { DiagnosticSnapshot } from './presentation';
import './diagnostics.css';

const root = document.getElementById('diagnostics-root');
const payload = document.getElementById('diagnostics-data');
const nonce = document.currentScript?.nonce;
if (root && payload) {
  const snapshot = JSON.parse(payload.textContent ?? '{}') as DiagnosticSnapshot;
  createRoot(root).render(
    <ConfigProvider locale={ruRU} theme={appTheme} csp={{ nonce }} getPopupContainer={(trigger) => trigger?.parentElement ?? document.body}>
      <DiagnosticsPage snapshot={snapshot} />
    </ConfigProvider>,
  );
}
