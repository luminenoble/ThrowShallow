import { Empty, Result, Spin } from 'antd';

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
  return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={description} style={{ padding: 48 }} />;
}

export function ErrorState({ message = '出错了', onRetry }: { message?: string; onRetry?: () => void }) {
  return (
    <Result
      status="warning"
      title={message}
      extra={onRetry ? <a onClick={onRetry}>重试</a> : undefined}
    />
  );
}
