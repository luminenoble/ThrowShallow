import {
  ArrowRightOutlined,
  BookOutlined,
  LogoutOutlined,
  PlusOutlined,
  ReadOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Avatar,
  Button,
  Card,
  Col,
  Dropdown,
  Form,
  Input,
  Modal,
  Row,
  Tag,
  Typography,
  message,
} from 'antd';
import type { MenuProps } from 'antd';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import type { Kb, Paginated } from '@/shared/api/types';
import { EmptyState, LoadingState } from '@/shared/components';
import { useApiClient, useAuth } from '@/shared/hooks';
import { ROLE_LABELS } from '@/shared/theme';

export function KbListPage() {
  const client = useApiClient();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const logout = useAuth((s) => s.logout);
  const user = useAuth((s) => s.user);
  const [open, setOpen] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ['kbs'],
    queryFn: () => client.request<Paginated<Kb>>('/kbs'),
  });

  const createKb = useMutation({
    mutationFn: (values: { name: string; description?: string }) =>
      client.request<Kb>('/kbs', { method: 'POST', body: values }),
    onSuccess: (kb) => {
      qc.invalidateQueries({ queryKey: ['kbs'] });
      setOpen(false);
      navigate(`/kb/${kb.id}/map`);
    },
    onError: () => message.error('创建失败'),
  });

  if (isLoading) return <LoadingState />;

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

  return (
    <div className="ra-library-page">
      <header className="ra-library-topbar">
        <Link to="/kbs" className="ra-library-brand">
          <span className="ra-library-brand-mark">
            <ReadOutlined />
          </span>
          <span>
            <strong>ReviewAgent</strong>
            <small>KNOWLEDGE LIBRARY</small>
          </span>
        </Link>
        <Dropdown
          trigger={['click']}
          placement="bottomRight"
          menu={{
            items: userItems,
            onClick: ({ key }) => {
              if (key === 'logout') {
                logout();
                navigate('/login');
              }
            },
          }}
        >
          <Button type="text" className="ra-library-user" aria-label="打开用户菜单">
            <Avatar size={30} icon={user?.display_name ? undefined : <UserOutlined />}>
              {user?.display_name?.slice(0, 1)}
            </Avatar>
            <span>{user?.display_name ?? '当前用户'}</span>
          </Button>
        </Dropdown>
      </header>

      <main className="ra-library-content">
        <section className="ra-library-hero">
          <div>
            <span className="ra-eyebrow">YOUR KNOWLEDGE SPACES</span>
            <Typography.Title>你的知识空间</Typography.Title>
            <Typography.Paragraph>
              每个知识库都是一张独立的学习桌面。整理资料、探索概念，并把 AI 回答沉淀为自己的知识。
            </Typography.Paragraph>
          </div>
          <div className="ra-library-hero-actions">
            <span className="ra-library-count">
              <strong>{data?.total ?? data?.items.length ?? 0}</strong>
              <small>个知识库</small>
            </span>
            <Button
              className="ra-ink-button"
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setOpen(true)}
            >
              新建知识库
            </Button>
          </div>
        </section>

        {data && data.items.length === 0 ? (
          <div className="ra-library-empty">
            <EmptyState description="还没有知识库，从一门课程或一次考试开始吧" />
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>
              创建第一个知识库
            </Button>
          </div>
        ) : (
          <Row className="ra-library-grid" gutter={[18, 18]}>
            {data?.items.map((kb, index) => (
              <Col key={kb.id} xs={24} sm={12} lg={8}>
                <Card className={`ra-kb-card ra-kb-card-tone-${index % 5}`} hoverable>
                  <div className="ra-kb-card-heading">
                    <span className="ra-kb-card-icon">
                      <BookOutlined />
                    </span>
                    {kb.role && (
                      <Tag className={`ra-role-tag ra-role-${kb.role}`} bordered={false}>
                        {ROLE_LABELS[kb.role]}
                      </Tag>
                    )}
                  </div>
                  <Typography.Title level={4}>{kb.name}</Typography.Title>
                  <Typography.Paragraph className="ra-kb-card-description" ellipsis={{ rows: 3 }}>
                    {kb.description || '还没有描述，可以进入设置页补充这门课程的学习目标。'}
                  </Typography.Paragraph>
                  <Link className="ra-kb-card-link" to={`/kb/${kb.id}/map`}>
                    进入工作区
                    <ArrowRightOutlined />
                  </Link>
                </Card>
              </Col>
            ))}
          </Row>
        )}
      </main>

      <Modal
        className="ra-create-kb-modal"
        title="创建知识空间"
        open={open}
        onCancel={() => setOpen(false)}
        footer={null}
      >
        <Typography.Paragraph type="secondary">
          建议按一门课程、一本教材或一次考试建立知识库。
        </Typography.Paragraph>
        <Form layout="vertical" requiredMark={false} onFinish={(v) => createKb.mutate(v)}>
          <Form.Item
            name="name"
            label="知识库名称"
            rules={[
              { required: true, message: '请输入知识库名称' },
              { max: 80, message: '名称不能超过 80 个字符' },
            ]}
          >
            <Input placeholder="如：操作系统 期末复习" />
          </Form.Item>
          <Form.Item
            name="description"
            label="学习目标或描述"
            rules={[{ max: 300, message: '描述不能超过 300 个字符' }]}
          >
            <Input.TextArea rows={3} maxLength={300} showCount />
          </Form.Item>
          <Button
            className="ra-ink-button"
            type="primary"
            htmlType="submit"
            block
            loading={createKb.isPending}
          >
            创建并进入
          </Button>
        </Form>
      </Modal>
    </div>
  );
}
