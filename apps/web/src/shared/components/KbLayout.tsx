import {
  ApartmentOutlined,
  FileTextOutlined,
  LogoutOutlined,
  MenuOutlined,
  MessageOutlined,
  SettingOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { Avatar, Button, Drawer, Dropdown, Layout, Menu, Space, Tag, Typography } from 'antd';
import type { MenuProps } from 'antd';
import { useState } from 'react';
import { Link, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom';

import { ApiError } from '@/shared/api/client';
import { useAuth, useKbRole, useMediaQuery } from '@/shared/hooks';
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
  const user = useAuth((state) => state.user);
  const logout = useAuth((state) => state.logout);
  const { kb, role, loading, error, reload } = useKbRole(id);
  const showDesktopNav = useMediaQuery('(min-width: 960px)');
  const [navOpen, setNavOpen] = useState(false);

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

  const active = NAV.find((item) => location.pathname.includes(`/${item.key}`))?.key ?? 'map';
  const navItems = NAV.map((item) => ({
    key: item.key,
    icon: item.icon,
    label: <Link to={`/kb/${id}/${item.key}`}>{item.label}</Link>,
  }));
  const userItems: MenuProps['items'] = [
    {
      key: 'identity',
      disabled: true,
      label: (
        <div className="ra-user-summary">
          <Typography.Text strong>{user?.display_name ?? '当前用户'}</Typography.Text>
          <Typography.Text type="secondary">{user?.email}</Typography.Text>
        </div>
      ),
    },
    { type: 'divider' },
    { key: 'logout', danger: true, icon: <LogoutOutlined />, label: '退出登录' },
  ];

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <Layout className="ra-app-layout">
      <Header className="ra-app-header">
        <Link to="/kbs" className="ra-brand" aria-label="返回知识库列表">
          <span className="ra-brand-mark">
            <ApartmentOutlined />
          </span>
          <span className="ra-brand-name">ReviewAgent</span>
        </Link>

        {!showDesktopNav && (
          <Button
            type="text"
            className="ra-header-icon-button"
            icon={<MenuOutlined />}
            aria-label="打开知识库导航"
            onClick={() => setNavOpen(true)}
          />
        )}

        <div className="ra-kb-identity" title={kb?.name}>
          <span className="ra-kb-identity-dot" />
          <Typography.Text className="ra-kb-name" ellipsis>
            {kb?.name ?? '知识库'}
          </Typography.Text>
        </div>

        {showDesktopNav && (
          <Menu
            className="ra-main-nav"
            theme="dark"
            mode="horizontal"
            selectedKeys={[active]}
            items={navItems}
          />
        )}

        <Space className="ra-header-actions" size={8}>
          {role && (
            <Tag className="ra-role-tag" color={ROLE_COLORS[role]}>
              {ROLE_LABELS[role]}
            </Tag>
          )}
          <Dropdown
            trigger={['click']}
            placement="bottomRight"
            menu={{
              items: userItems,
              onClick: ({ key }) => {
                if (key === 'logout') handleLogout();
              },
            }}
          >
            <Button type="text" className="ra-user-trigger" aria-label="打开用户菜单">
              <Avatar size={30} icon={<UserOutlined />}>
                {user?.display_name?.slice(0, 1)}
              </Avatar>
              <span className="ra-user-name">{user?.display_name}</span>
            </Button>
          </Dropdown>
        </Space>
      </Header>

      <Drawer
        title={kb?.name ?? '知识库导航'}
        placement="left"
        width={288}
        open={!showDesktopNav && navOpen}
        onClose={() => setNavOpen(false)}
        styles={{ body: { padding: 12 } }}
      >
        <Menu
          mode="inline"
          selectedKeys={[active]}
          items={navItems}
          onClick={() => setNavOpen(false)}
        />
      </Drawer>

      <Content className="ra-kb-content">
        <Outlet />
      </Content>
    </Layout>
  );
}
