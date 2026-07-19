import { CopyOutlined, DeleteOutlined, UserDeleteOutlined } from '@ant-design/icons';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Form,
  Input,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import type { TableProps } from 'antd';
import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';

import { ApiError } from '@/shared/api/client';
import type { Invite, Kb, Member, Paginated } from '@/shared/api/types';
import { ErrorState, LoadingState } from '@/shared/components';
import { useApiClient, useAuth, useKbRole } from '@/shared/hooks';
import { ROLE_COLORS, ROLE_LABELS } from '@/shared/theme';

type EditableRole = 'viewer' | 'editor';

interface KbFormValues {
  name: string;
  description?: string;
}

function mutationError(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message : fallback;
}

export function SettingsPage() {
  const { id = '' } = useParams();
  const client = useApiClient();
  const currentUser = useAuth((state) => state.user);
  const { can, loading: roleLoading } = useKbRole(id);
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [form] = Form.useForm<KbFormValues>();
  const [inviteRole, setInviteRole] = useState<EditableRole>('viewer');
  const [invite, setInvite] = useState<Invite | null>(null);

  const kb = useQuery({
    queryKey: ['kb', id],
    enabled: Boolean(id),
    queryFn: () => client.request<Kb>(`/kbs/${id}`),
  });

  const members = useQuery({
    queryKey: ['members', id],
    enabled: Boolean(id),
    queryFn: () => client.request<Paginated<Member>>(`/kbs/${id}/members`),
  });

  useEffect(() => {
    if (kb.data) {
      form.setFieldsValue({
        name: kb.data.name,
        description: kb.data.description ?? undefined,
      });
    }
  }, [form, kb.data]);

  const updateKb = useMutation({
    mutationFn: (values: KbFormValues) =>
      client.request<Kb>(`/kbs/${id}`, { method: 'PATCH', body: values }),
    onSuccess: (updated) => {
      queryClient.setQueryData(['kb', id], updated);
      void queryClient.invalidateQueries({ queryKey: ['kbs'] });
      message.success('知识库信息已保存');
    },
    onError: (error) => message.error(mutationError(error, '保存失败')),
  });

  const deleteKb = useMutation({
    mutationFn: () => client.request<void>(`/kbs/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: ['kb', id] });
      void queryClient.invalidateQueries({ queryKey: ['kbs'] });
      message.success('知识库已删除');
      navigate('/kbs', { replace: true });
    },
    onError: (error) => message.error(mutationError(error, '删除失败')),
  });

  const updateRole = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: EditableRole }) =>
      client.request<Member>(`/kbs/${id}/members/${userId}`, {
        method: 'PATCH',
        body: { role },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['members', id] });
      message.success('成员角色已更新');
    },
    onError: (error) => message.error(mutationError(error, '角色更新失败')),
  });

  const removeMember = useMutation({
    mutationFn: (userId: string) =>
      client.request<void>(`/kbs/${id}/members/${userId}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['members', id] });
      message.success('成员已移除');
    },
    onError: (error) => message.error(mutationError(error, '移除失败')),
  });

  const createInvite = useMutation({
    mutationFn: () =>
      client.request<Invite>(`/kbs/${id}/invites`, {
        method: 'POST',
        body: { role: inviteRole },
      }),
    onSuccess: (created) => {
      setInvite(created);
      message.success('邀请链接已生成');
    },
    onError: (error) => message.error(mutationError(error, '邀请链接生成失败')),
  });

  const inviteUrl = invite ? `${window.location.origin}${invite.join_url}` : '';

  const copyInvite = async () => {
    try {
      await navigator.clipboard.writeText(inviteUrl);
      message.success('邀请链接已复制');
    } catch {
      message.error('复制失败，请手动复制链接');
    }
  };

  const columns: TableProps<Member>['columns'] = [
    { title: '昵称', dataIndex: 'display_name' },
    { title: '邮箱', dataIndex: 'email', responsive: ['md'] },
    {
      title: '角色',
      dataIndex: 'role',
      width: 140,
      render: (role: string, member) =>
        can('owner') && role !== 'owner' ? (
          <Select<EditableRole>
            aria-label={`修改 ${member.display_name} 的角色`}
            value={role as EditableRole}
            style={{ width: 110 }}
            disabled={updateRole.isPending || removeMember.isPending}
            onChange={(nextRole) => updateRole.mutate({ userId: member.user_id, role: nextRole })}
            options={[
              { value: 'viewer', label: 'Viewer' },
              { value: 'editor', label: 'Editor' },
            ]}
          />
        ) : (
          <Tag color={ROLE_COLORS[role]}>{ROLE_LABELS[role] ?? role}</Tag>
        ),
    },
    ...(can('owner')
      ? [
          {
            title: '操作',
            key: 'actions',
            width: 96,
            render: (_: unknown, member: Member) =>
              member.role === 'owner' || member.user_id === currentUser?.id ? null : (
                <Popconfirm
                  title="移除成员"
                  description={`确定将 ${member.display_name} 移出知识库吗？`}
                  okText="移除"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => removeMember.mutate(member.user_id)}
                >
                  <Button
                    danger
                    type="text"
                    icon={<UserDeleteOutlined />}
                    loading={removeMember.isPending && removeMember.variables === member.user_id}
                  >
                    移除
                  </Button>
                </Popconfirm>
              ),
          },
        ]
      : []),
  ];

  if (kb.isLoading || members.isLoading || roleLoading) return <LoadingState />;

  if (kb.isError || members.isError || !kb.data) {
    return (
      <ErrorState
        message="知识库设置加载失败"
        onRetry={() => {
          void kb.refetch();
          void members.refetch();
        }}
      />
    );
  }

  return (
    <div className="ra-settings-page">
      <div className="ra-settings-heading">
        <span className="ra-eyebrow">WORKSPACE SETTINGS</span>
        <Typography.Title level={3}>知识库设置</Typography.Title>
        <Typography.Paragraph type="secondary">
          管理知识空间的基本信息、成员权限和邀请链接。
        </Typography.Paragraph>
      </div>

      <Card title="基本信息" style={{ marginBottom: 16 }}>
        {can('owner') ? (
          <Form<KbFormValues>
            form={form}
            layout="vertical"
            onFinish={(values) => updateKb.mutate(values)}
          >
            <Form.Item
              name="name"
              label="知识库名称"
              rules={[
                { required: true, message: '请输入知识库名称' },
                { max: 80, message: '名称不能超过 80 个字符' },
              ]}
            >
              <Input maxLength={80} showCount />
            </Form.Item>
            <Form.Item name="description" label="知识库描述">
              <Input.TextArea rows={3} maxLength={300} showCount />
            </Form.Item>
            <Space wrap>
              <Button type="primary" htmlType="submit" loading={updateKb.isPending}>
                保存修改
              </Button>
              <Popconfirm
                title="删除知识库"
                description="该操作不可撤销，确定删除此知识库吗？"
                okText="确认删除"
                cancelText="取消"
                okButtonProps={{ danger: true }}
                onConfirm={() => deleteKb.mutate()}
              >
                <Button danger icon={<DeleteOutlined />} loading={deleteKb.isPending}>
                  删除知识库
                </Button>
              </Popconfirm>
            </Space>
          </Form>
        ) : (
          <Descriptions column={1} size="small">
            <Descriptions.Item label="名称">{kb.data.name}</Descriptions.Item>
            <Descriptions.Item label="描述">{kb.data.description || '暂无描述'}</Descriptions.Item>
          </Descriptions>
        )}
      </Card>

      <Card title={`成员（${members.data?.total ?? 0}）`} style={{ marginBottom: 16 }}>
        {!can('owner') && (
          <Alert
            type="info"
            showIcon
            message="只有 Owner 可以修改成员角色或移除成员"
            style={{ marginBottom: 16 }}
          />
        )}
        <Table<Member>
          rowKey="user_id"
          pagination={false}
          dataSource={members.data?.items ?? []}
          columns={columns}
          scroll={{ x: 560 }}
        />
      </Card>

      {can('owner') && (
        <Card title="邀请成员">
          <Space direction="vertical" size="middle" style={{ width: '100%' }}>
            <Typography.Text type="secondary">
              选择成员加入后的权限，邀请链接将在 7 天后过期。
            </Typography.Text>
            <Space wrap>
              <Select<EditableRole>
                value={inviteRole}
                onChange={setInviteRole}
                style={{ width: 160 }}
                options={[
                  { value: 'viewer', label: 'Viewer · 只读' },
                  { value: 'editor', label: 'Editor · 可编辑' },
                ]}
              />
              <Button
                type="primary"
                loading={createInvite.isPending}
                onClick={() => createInvite.mutate()}
              >
                生成邀请链接
              </Button>
            </Space>
            {invite && (
              <Space direction="vertical" size={4} style={{ width: '100%' }}>
                <Space.Compact block>
                  <Input readOnly value={inviteUrl} aria-label="邀请链接" />
                  <Button icon={<CopyOutlined />} onClick={() => void copyInvite()}>
                    复制
                  </Button>
                </Space.Compact>
                <Typography.Text type="secondary">
                  有效期至 {new Date(invite.expires_at).toLocaleString('zh-CN')}
                </Typography.Text>
              </Space>
            )}
          </Space>
        </Card>
      )}
    </div>
  );
}
