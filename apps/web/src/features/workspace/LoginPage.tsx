import { Button, Card, Form, Input, Tabs, Typography, message } from 'antd';
import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import { ApiError, apiFetch } from '@/shared/api/client';
import type { TokenResponse } from '@/shared/api/types';
import { useAuth } from '@/shared/hooks';

export function LoginPage() {
  const setAuth = useAuth((s) => s.setAuth);
  const navigate = useNavigate();
  const location = useLocation();
  const [loading, setLoading] = useState(false);
  const redirect = (location.state as { from?: string } | null)?.from ?? '/kbs';

  const submit = async (path: '/auth/login' | '/auth/register', values: Record<string, string>) => {
    setLoading(true);
    try {
      const res = await apiFetch<TokenResponse>(path, { method: 'POST', body: values });
      setAuth(res.access_token, res.user);
      navigate(redirect, { replace: true });
    } catch (e) {
      message.error(e instanceof ApiError ? e.message : '请求失败');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 96 }}>
      <Card style={{ width: 400 }}>
        <Typography.Title level={3} style={{ textAlign: 'center' }}>
          ReviewAgent
        </Typography.Title>
        <Tabs
          centered
          items={[
            {
              key: 'login',
              label: '登录',
              children: (
                <Form layout="vertical" onFinish={(v) => submit('/auth/login', v)}>
                  <Form.Item name="email" label="邮箱" rules={[{ required: true }]}>
                    <Input placeholder="owner@demo.dev" autoComplete="email" />
                  </Form.Item>
                  <Form.Item name="password" label="密码" rules={[{ required: true }]}>
                    <Input.Password placeholder="demo12345" autoComplete="current-password" />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" block loading={loading}>
                    登录
                  </Button>
                </Form>
              ),
            },
            {
              key: 'register',
              label: '注册',
              children: (
                <Form layout="vertical" onFinish={(v) => submit('/auth/register', v)}>
                  <Form.Item name="email" label="邮箱" rules={[{ required: true }]}>
                    <Input autoComplete="email" />
                  </Form.Item>
                  <Form.Item name="display_name" label="昵称">
                    <Input />
                  </Form.Item>
                  <Form.Item name="password" label="密码" rules={[{ required: true, min: 6 }]}>
                    <Input.Password autoComplete="new-password" />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" block loading={loading}>
                    注册并登录
                  </Button>
                </Form>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}
