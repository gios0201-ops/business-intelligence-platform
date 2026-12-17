import { App as AntApp } from 'antd';
import { BrowserRouter } from 'react-router';

import { AppRoutes } from './app/AppRoutes';
import { AuthProvider, type AuthApi } from './auth/AuthProvider';

/**
 * Приложение: маршрутизация (React Router, D77) → состояние входа (`/me`) → экран по маршруту и
 * ролям. `AntApp` даёт сообщениям и подтверждениям контекст темы. `authApi` подменяется только
 * в тестах.
 */
export default function App({ authApi }: { authApi?: AuthApi }) {
  return (
    <BrowserRouter>
      <AntApp>
        <AuthProvider api={authApi}>
          <AppRoutes />
        </AuthProvider>
      </AntApp>
    </BrowserRouter>
  );
}
