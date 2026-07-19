import { Button, Empty, Result, Spin } from 'antd';

export function LoadingState({ tip = '加载中…' }: { tip?: string }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}>
      <Spin tip={tip}>
        <div style={{ width: 120, height: 40 }} />
      </Spin>
    </div>
  );
}

export function EmptyState({ description = '暂无数据' }: { description?: string }) {
  return (
    <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={description} style={{ padding: 48 }} />
  );
}

export function ErrorState({
  message = '出错了',
  onRetry,
}: {
  message?: string;
  onRetry?: () => void;
}) {
  return (
    <Result
      status="warning"
      title={message}
      extra={onRetry ? <Button onClick={onRetry}>重试</Button> : undefined}
    />
  );
}

export function ForbiddenState({ onBack }: { onBack: () => void }) {
  return (
    <Result
      status="403"
      title="无权访问"
      subTitle="你的账号没有访问该知识库的权限，请联系知识库所有者。"
      extra={
        <Button type="primary" onClick={onBack}>
          返回知识库列表
        </Button>
      }
    />
  );
}

export function NotFoundState({ onBack }: { onBack: () => void }) {
  return (
    <Result
      status="404"
      title="页面不存在"
      subTitle="访问地址可能已失效，或对应内容已经被删除。"
      extra={
        <Button type="primary" onClick={onBack}>
          返回知识库列表
        </Button>
      }
    />
  );
}
