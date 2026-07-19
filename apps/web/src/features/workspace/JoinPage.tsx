import { ReadOutlined } from '@ant-design/icons';
import { useMutation } from '@tanstack/react-query';
import { Button, Card, Result } from 'antd';
import { useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';

import type { Kb } from '@/shared/api/types';
import { useApiClient, useAuth } from '@/shared/hooks';

export function JoinPage() {
  const { inviteToken } = useParams();
  const client = useApiClient();
  const token = useAuth((s) => s.token);
  const navigate = useNavigate();

  const accept = useMutation({
    mutationFn: () =>
      client.request<Kb>('/invites/accept', { method: 'POST', body: { token: inviteToken } }),
    onSuccess: (kb) => navigate(`/kb/${kb.id}/map`, { replace: true }),
  });

  useEffect(() => {
    if (!token) {
      navigate('/login', { state: { from: `/join/${inviteToken}` } });
    }
  }, [token, inviteToken, navigate]);

  return (
    <div className="ra-join-page">
      <div className="ra-join-brand">
        <span className="ra-auth-brand-mark">
          <ReadOutlined />
        </span>
        <span>ReviewAgent</span>
      </div>
      <Card className="ra-join-card" bordered={false}>
        {accept.isError ? (
          <Result status="error" title="邀请无效或已过期" />
        ) : (
          <Result
            status="info"
            title="加入共享知识库"
            subTitle="接受邀请后即可按角色访问该库的资料、导图与问答"
            extra={
              <Button
                className="ra-ink-button"
                type="primary"
                loading={accept.isPending}
                onClick={() => accept.mutate()}
              >
                接受邀请
              </Button>
            }
          />
        )}
      </Card>
    </div>
  );
}
