import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { App as AntdApp, ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';

import { AuthBootstrap, KbLayout, NotFoundState, RequireAuth } from '@/shared/components';
import { themeConfig } from '@/shared/theme';
import { JoinPage, KbListPage, LoginPage, SettingsPage } from '@/features/workspace';

import { DocumentsRoute } from './routes/DocumentsRoute';
import { MapWorkspace } from './routes/MapWorkspace';
import { QaRoute } from './routes/QaRoute';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});

function NotFoundRoute() {
  const navigate = useNavigate();
  return <NotFoundState onBack={() => navigate('/kbs')} />;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ConfigProvider theme={themeConfig} locale={zhCN}>
        <AntdApp>
          <BrowserRouter>
            <AuthBootstrap>
              <Routes>
                <Route path="/login" element={<LoginPage />} />
                <Route path="/join/:inviteToken" element={<JoinPage />} />
                <Route path="/" element={<Navigate to="/kbs" replace />} />
                <Route
                  path="/kbs"
                  element={
                    <RequireAuth>
                      <KbListPage />
                    </RequireAuth>
                  }
                />
                <Route
                  path="/kb/:id"
                  element={
                    <RequireAuth>
                      <KbLayout />
                    </RequireAuth>
                  }
                >
                  <Route index element={<Navigate to="map" replace />} />
                  <Route path="documents" element={<DocumentsRoute />} />
                  <Route path="map" element={<MapWorkspace />} />
                  <Route path="qa" element={<QaRoute />} />
                  <Route path="settings" element={<SettingsPage />} />
                </Route>
                <Route path="*" element={<NotFoundRoute />} />
              </Routes>
            </AuthBootstrap>
          </BrowserRouter>
        </AntdApp>
      </ConfigProvider>
    </QueryClientProvider>
  );
}
