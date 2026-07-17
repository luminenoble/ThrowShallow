import { Button, Card, Form, Input, Tabs, Typography, message } from 'antd';
import { useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';

import { apiFetch } from '@/shared/api/client';
import type { TokenResponse } from '@/shared/api/types';
import { useAuth } from '@/shared/hooks';

export function LoginPage() {
  const token = useAuth((s) => s.token);
  const setAuth = useAuth((s) => s.setAuth);
  const navigate = useNavigate();
  const location = useLocation();
  const [loading, setLoading] = useState(false);
  const redirect = (location.state as { from?: string } | null)?.from ?? '/kbs';

  const submit = async (path: '/auth/login' | '/auth/register', values: Record<string, string>) => {
    setLoading(true);
    try {
      const body = { ...values };
      delete body.confirm_password;
      const res = await apiFetch<TokenResponse>(path, { method: 'POST', body });
      setAuth(res.access_token, res.user);
      navigate(redirect, { replace: true });
    } catch (e) {
      message.error(e instanceof Error ? e.message : '请求失败');
    } finally {
      setLoading(false);
    }
  };

  if (token) return <Navigate to={redirect} replace />;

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
                  <Form.Item
                    name="email"
                    label="邮箱"
                    normalize={(value: string) => value.trim()}
                    rules={[
                      { required: true, message: '请输入邮箱' },
                      { type: 'email', message: '请输入有效的邮箱地址' },
                    ]}
                  >
                    <Input placeholder="owner@demo.dev" autoComplete="email" />
                  </Form.Item>
                  <Form.Item
                    name="password"
                    label="密码"
                    rules={[{ required: true, message: '请输入密码' }]}
                  >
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
                  <Form.Item
                    name="email"
                    label="邮箱"
                    normalize={(value: string) => value.trim()}
                    rules={[
                      { required: true, message: '请输入邮箱' },
                      { type: 'email', message: '请输入有效的邮箱地址' },
                    ]}
                  >
                    <Input autoComplete="email" />
                  </Form.Item>
                  <Form.Item
                    name="display_name"
                    label="昵称"
                    rules={[{ max: 50, message: '昵称不能超过 50 个字符' }]}
                  >
                    <Input maxLength={50} showCount />
                  </Form.Item>
                  <Form.Item
                    name="password"
                    label="密码"
                    rules={[
                      { required: true, message: '请输入密码' },
                      { min: 6, message: '密码至少需要 6 个字符' },
                    ]}
                  >
                    <Input.Password autoComplete="new-password" />
                  </Form.Item>
                  <Form.Item
                    name="confirm_password"
                    label="确认密码"
                    dependencies={['password']}
                    rules={[
                      { required: true, message: '请再次输入密码' },
                      ({ getFieldValue }) => ({
                        validator(_, value) {
                          return !value || getFieldValue('password') === value
                            ? Promise.resolve()
                            : Promise.reject(new Error('两次输入的密码不一致'));
                        },
                      }),
                    ]}
                  >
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
