import { useMutation, useQuery } from '@tanstack/react-query';
import { Button, Card, Input, Select, Space, Table, Tag, Typography, message } from 'antd';
import { useState } from 'react';
import { useParams } from 'react-router-dom';

import type { Invite, Member, Paginated } from '@/shared/api/types';
import { useApiClient, useKbRole } from '@/shared/hooks';
import { ROLE_COLORS, ROLE_LABELS } from '@/shared/theme';

export function SettingsPage() {
  const { id } = useParams();
  const client = useApiClient();
  const { can } = useKbRole(id);
  const [role, setRole] = useState('viewer');
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);

  const members = useQuery({
    queryKey: ['members', id],
    queryFn: () => client.request<Paginated<Member>>(`/kbs/${id}/members`),
  });

  const createInvite = useMutation({
    mutationFn: () => client.request<Invite>(`/kbs/${id}/invites`, { method: 'POST', body: { role } }),
    onSuccess: (inv) => {
      setInviteUrl(`${window.location.origin}${inv.join_url}`);
      message.success('邀请链接已生成');
    },
    onError: () => message.error('生成失败（需 Owner 权限）'),
  });

  return (
    <div style={{ maxWidth: 880, margin: '0 auto', padding: 24 }}>
      <Typography.Title level={4}>成员与邀请</Typography.Title>

      <Card title="成员" style={{ marginBottom: 16 }}>
        <Table<Member>
          rowKey="user_id"
          loading={members.isLoading}
          pagination={false}
          dataSource={members.data?.items ?? []}
          columns={[
            { title: '昵称', dataIndex: 'display_name' },
            { title: '邮箱', dataIndex: 'email' },
            {
              title: '角色',
              dataIndex: 'role',
              render: (r: string) => <Tag color={ROLE_COLORS[r]}>{ROLE_LABELS[r]}</Tag>,
            },
          ]}
        />
      </Card>

      {can('owner') && (
        <Card title="生成邀请链接">
          <Space direction="vertical" style={{ width: '100%' }}>
            <Space>
              <Select
                value={role}
                onChange={setRole}
                style={{ width: 140 }}
                options={[
                  { value: 'viewer', label: 'Viewer' },
                  { value: 'editor', label: 'Editor' },
                ]}
              />
              <Button type="primary" loading={createInvite.isPending} onClick={() => createInvite.mutate()}>
                生成
              </Button>
            </Space>
            {inviteUrl && <Input readOnly value={inviteUrl} />}
          </Space>
        </Card>
      )}
    </div>
  );
}
