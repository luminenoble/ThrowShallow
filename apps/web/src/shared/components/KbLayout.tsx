import {
  ApartmentOutlined,
  FileTextOutlined,
  LogoutOutlined,
  MessageOutlined,
  SettingOutlined,
} from '@ant-design/icons';
import { Button, Layout, Menu, Space, Tag, Typography } from 'antd';
import { Link, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom';

import { ApiError } from '@/shared/api/client';
import { useAuth, useKbRole } from '@/shared/hooks';
import { ROLE_COLORS, ROLE_LABELS } from '@/shared/theme';

import { ErrorState, ForbiddenState, LoadingState, NotFoundState } from './States';

const { Header, Content } = Layout;

const NAV = [
  { key: 'documents', icon: <FileTextOutlined />, label: '资料' },
  { key: 'map', icon: <ApartmentOutlined />, label: '导图' },
  { key: 'qa', icon: <MessageOutlined />, label: '问答' },
  { key: 'settings', icon: <SettingOutlined />, label: '设置' },
];

export function KbLayout() {
  const { id } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const user = useAuth((s) => s.user);
  const logout = useAuth((s) => s.logout);
  const { role, loading, error, reload } = useKbRole(id);

  if (loading) return <LoadingState tip="正在加载知识库…" />;
  if (error instanceof ApiError && error.status === 403) {
    return <ForbiddenState onBack={() => navigate('/kbs')} />;
  }
  if (error instanceof ApiError && error.status === 404) {
    return <NotFoundState onBack={() => navigate('/kbs')} />;
  }
  if (error) {
    return <ErrorState message="知识库加载失败" onRetry={reload} />;
  }

  const active = NAV.find((n) => location.pathname.includes(`/${n.key}`))?.key ?? 'map';

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Header style={{ display: 'flex', alignItems: 'center', gap: 16, paddingInline: 16 }}>
        <Typography.Title level={5} style={{ color: '#fff', margin: 0, whiteSpace: 'nowrap' }}>
          <Link to="/kbs" style={{ color: '#fff' }}>
            ReviewAgent
          </Link>
        </Typography.Title>
        <Menu
          theme="dark"
          mode="horizontal"
          selectedKeys={[active]}
          style={{ flex: 1, minWidth: 0 }}
          items={NAV.map((n) => ({
            key: n.key,
            icon: n.icon,
            label: <Link to={`/kb/${id}/${n.key}`}>{n.label}</Link>,
          }))}
        />
        <Space>
          {role && <Tag color={ROLE_COLORS[role]}>{ROLE_LABELS[role]}</Tag>}
          <span style={{ color: '#fff' }}>{user?.display_name}</span>
          <Button
            size="small"
            icon={<LogoutOutlined />}
            onClick={() => {
              logout();
              navigate('/login');
            }}
          >
            退出
          </Button>
        </Space>
      </Header>
      <Content style={{ padding: 0 }}>
        <Outlet />
      </Content>
    </Layout>
  );
}
