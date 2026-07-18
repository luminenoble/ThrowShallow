import type { ThemeConfig } from 'antd';

export * from './semantic';

export const themeConfig: ThemeConfig = {
  token: {
    colorPrimary: '#465fd8',
    colorInfo: '#2f80ed',
    colorSuccess: '#0f9f8f',
    colorWarning: '#f59e0b',
    colorError: '#e5484d',
    colorText: '#172033',
    colorTextSecondary: '#667085',
    colorBorderSecondary: '#dce3ef',
    colorBgLayout: '#f3f6fb',
    colorBgContainer: '#ffffff',
    borderRadius: 10,
    borderRadiusLG: 14,
    fontSize: 14,
    controlHeight: 36,
    boxShadowSecondary: '0 12px 36px rgba(21, 39, 77, 0.12)',
  },
  components: {
    Layout: {
      headerBg: '#10213f',
      bodyBg: '#f3f6fb',
      headerHeight: 64,
      headerPadding: '0 20px',
    },
    Menu: {
      darkItemBg: 'transparent',
      darkItemColor: 'rgba(255, 255, 255, 0.72)',
      darkItemHoverBg: 'rgba(255, 255, 255, 0.08)',
      darkItemSelectedBg: 'rgba(124, 145, 255, 0.2)',
      darkItemSelectedColor: '#ffffff',
      itemBorderRadius: 8,
    },
    Card: {
      headerBg: '#ffffff',
    },
    Segmented: {
      trackBg: '#eef2f8',
      itemSelectedBg: '#ffffff',
    },
  },
};
