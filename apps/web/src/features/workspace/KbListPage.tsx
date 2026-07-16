import { PlusOutlined } from '@ant-design/icons';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Card, Col, Form, Input, Modal, Row, Space, Tag, Typography, message } from 'antd';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import type { Kb, Paginated } from '@/shared/api/types';
import { EmptyState, LoadingState } from '@/shared/components';
import { useApiClient, useAuth } from '@/shared/hooks';
import { ROLE_COLORS, ROLE_LABELS } from '@/shared/theme';

export function KbListPage() {
  const client = useApiClient();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const logout = useAuth((s) => s.logout);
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

  return (
    <div style={{ maxWidth: 960, margin: '0 auto', padding: 24 }}>
      <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 16 }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          我的知识库
        </Typography.Title>
        <Space>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>
            新建知识库
          </Button>
          <Button onClick={() => { logout(); navigate('/login'); }}>退出</Button>
        </Space>
      </Space>

      {data && data.items.length === 0 ? (
        <EmptyState description="还没有知识库，点右上角新建一个吧" />
      ) : (
        <Row gutter={[16, 16]}>
          {data?.items.map((kb) => (
            <Col key={kb.id} span={8}>
              <Card hoverable title={kb.name} extra={kb.role && <Tag color={ROLE_COLORS[kb.role]}>{ROLE_LABELS[kb.role]}</Tag>}>
                <Typography.Paragraph type="secondary" ellipsis={{ rows: 2 }}>
                  {kb.description || '暂无描述'}
                </Typography.Paragraph>
                <Link to={`/kb/${kb.id}/map`}>进入工作区 →</Link>
              </Card>
            </Col>
          ))}
        </Row>
      )}

      <Modal title="新建知识库" open={open} onCancel={() => setOpen(false)} footer={null}>
        <Form layout="vertical" onFinish={(v) => createKb.mutate(v)}>
          <Form.Item name="name" label="名称" rules={[{ required: true }]}>
            <Input placeholder="如：操作系统 期末复习" />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={2} />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={createKb.isPending}>
            创建
          </Button>
        </Form>
      </Modal>
    </div>
  );
}
