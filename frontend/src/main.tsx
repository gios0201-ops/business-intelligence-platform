import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { ConfigProvider } from 'antd';
import ruRU from 'antd/locale/ru_RU';

import App from './App';
import { appTheme } from './theme';
import { installChunkRecovery } from './app/chunkRecovery';
import './index.css';

// Устаревшие chunks после выката: одна контролируемая перезагрузка за новой версией (этап 13C).
installChunkRecovery();

const container = document.getElementById('root');
if (!container) {
  throw new Error('Root element #root not found');
}

createRoot(container).render(
  <StrictMode>
    <ConfigProvider locale={ruRU} theme={appTheme}>
      <App />
    </ConfigProvider>
  </StrictMode>,
);
