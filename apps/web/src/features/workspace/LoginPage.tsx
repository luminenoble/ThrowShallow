import {
  ApartmentOutlined,
  FileSearchOutlined,
  LockOutlined,
  MailOutlined,
  ReadOutlined,
  SafetyCertificateOutlined,
  UserOutlined,
} from '@ant-design/icons';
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
  const showDemoAccount = import.meta.env.MODE === 'mock';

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
    <div className="ra-auth-page">
      <section className="ra-auth-story" aria-label="ReviewAgent 产品介绍">
        <div className="ra-auth-brand">
          <span className="ra-auth-brand-mark">
            <ReadOutlined />
          </span>
          <span>ReviewAgent</span>
        </div>

        <div className="ra-auth-story-content">
          <span className="ra-eyebrow">AI-ASSISTED REVIEW</span>
          <Typography.Title className="ra-auth-title">
            把零散资料，整理成一张
            <span>会回答问题的知识图谱。</span>
          </Typography.Title>
          <Typography.Paragraph className="ra-auth-lead">
            从讲义到章节脉络，从知识点到原文证据，让每一次复习都有路径，也有出处。
          </Typography.Paragraph>

          <div className="ra-auth-feature-list">
            <div className="ra-auth-feature ra-auth-feature-lavender">
              <ApartmentOutlined />
              <div>
                <strong>知识图谱</strong>
                <span>把章节、概念和考点连接起来</span>
              </div>
            </div>
            <div className="ra-auth-feature ra-auth-feature-mint">
              <FileSearchOutlined />
              <div>
                <strong>原文溯源</strong>
                <span>每条结论都能回到资料页</span>
              </div>
            </div>
            <div className="ra-auth-feature ra-auth-feature-yellow">
              <SafetyCertificateOutlined />
              <div>
                <strong>可信问答</strong>
                <span>围绕知识库提问并沉淀结果</span>
              </div>
            </div>
          </div>
        </div>

        <div className="ra-auth-decor" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
      </section>

      <main className="ra-auth-panel">
        <Card className="ra-auth-card" bordered={false}>
          <div className="ra-auth-card-header">
            <span className="ra-eyebrow">YOUR STUDY SPACE</span>
            <Typography.Title level={2}>进入知识空间</Typography.Title>
            <Typography.Text type="secondary">继续整理资料、探索图谱和向 AI 提问。</Typography.Text>
          </div>
          <Tabs
            className="ra-auth-tabs"
            items={[
              {
                key: 'login',
                label: '登录',
                children: (
                  <Form
                    className="ra-auth-form"
                    layout="vertical"
                    requiredMark={false}
                    onFinish={(v) => submit('/auth/login', v)}
                  >
                    <Form.Item
                      name="email"
                      label="邮箱"
                      normalize={(value: string) => value.trim()}
                      rules={[
                        { required: true, message: '请输入邮箱' },
                        { type: 'email', message: '请输入有效的邮箱地址' },
                      ]}
                    >
                      <Input
                        prefix={<MailOutlined />}
                        placeholder="owner@demo.dev"
                        autoComplete="email"
                      />
                    </Form.Item>
                    <Form.Item
                      name="password"
                      label="密码"
                      rules={[{ required: true, message: '请输入密码' }]}
                    >
                      <Input.Password
                        prefix={<LockOutlined />}
                        placeholder="demo12345"
                        autoComplete="current-password"
                      />
                    </Form.Item>
                    <Button
                      className="ra-auth-submit"
                      type="primary"
                      htmlType="submit"
                      block
                      loading={loading}
                    >
                      登录
                    </Button>
                    {showDemoAccount && (
                      <div className="ra-demo-account">
                        <span>演示账号</span>
                        <code>owner@demo.dev</code>
                        <code>demo12345</code>
                      </div>
                    )}
                  </Form>
                ),
              },
              {
                key: 'register',
                label: '注册',
                children: (
                  <Form
                    className="ra-auth-form"
                    layout="vertical"
                    requiredMark={false}
                    onFinish={(v) => submit('/auth/register', v)}
                  >
                    <Form.Item
                      name="email"
                      label="邮箱"
                      normalize={(value: string) => value.trim()}
                      rules={[
                        { required: true, message: '请输入邮箱' },
                        { type: 'email', message: '请输入有效的邮箱地址' },
                      ]}
                    >
                      <Input prefix={<MailOutlined />} autoComplete="email" />
                    </Form.Item>
                    <Form.Item
                      name="display_name"
                      label="昵称"
                      rules={[{ max: 50, message: '昵称不能超过 50 个字符' }]}
                    >
                      <Input prefix={<UserOutlined />} maxLength={50} showCount />
                    </Form.Item>
                    <Form.Item
                      name="password"
                      label="密码"
                      rules={[
                        { required: true, message: '请输入密码' },
                        { min: 6, message: '密码至少需要 6 个字符' },
                      ]}
                    >
                      <Input.Password prefix={<LockOutlined />} autoComplete="new-password" />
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
                      <Input.Password prefix={<LockOutlined />} autoComplete="new-password" />
                    </Form.Item>
                    <Button
                      className="ra-auth-submit"
                      type="primary"
                      htmlType="submit"
                      block
                      loading={loading}
                    >
                      注册并登录
                    </Button>
                  </Form>
                ),
              },
            ]}
          />
        </Card>
        <Typography.Text className="ra-auth-footnote">
          登录即表示你正在进入一个仅属于团队的学习工作区。
        </Typography.Text>
      </main>
    </div>
  );
}
