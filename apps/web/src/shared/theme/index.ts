import type { ThemeConfig } from 'antd';

export * from './semantic';

export const themeConfig: ThemeConfig = {
  token: {
    colorPrimary: '#5b55d6',
    colorInfo: '#4876c7',
    colorSuccess: '#267a68',
    colorWarning: '#b77718',
    colorError: '#c64242',
    colorText: '#202124',
    colorTextSecondary: '#77736b',
    colorBorder: '#d4cec2',
    colorBorderSecondary: '#e5e1d8',
    colorBgLayout: '#fbfaf7',
    colorBgContainer: '#ffffff',
    colorBgElevated: '#ffffff',
    colorFillAlter: '#f6f4ef',
    borderRadius: 8,
    borderRadiusLG: 14,
    fontSize: 14,
    controlHeight: 40,
    boxShadow: '0 8px 24px rgba(50, 44, 35, 0.08)',
    boxShadowSecondary: '0 24px 64px rgba(50, 44, 35, 0.14)',
  },
  components: {
    Layout: {
      headerBg: '#ffffff',
      bodyBg: '#fbfaf7',
      headerHeight: 60,
      headerPadding: '0 20px',
    },
    Menu: {
      itemBg: 'transparent',
      itemColor: '#66635d',
      itemHoverBg: '#f6f4ef',
      itemHoverColor: '#202124',
      itemSelectedBg: '#eeebff',
      itemSelectedColor: '#5b55d6',
      horizontalItemSelectedColor: '#5b55d6',
      itemBorderRadius: 8,
    },
    Card: {
      headerBg: '#ffffff',
    },
    Button: {
      primaryShadow: 'none',
      defaultShadow: 'none',
      dangerShadow: 'none',
    },
    Input: {
      activeBorderColor: '#5b55d6',
      hoverBorderColor: '#8a84e5',
      activeShadow: '0 0 0 3px rgba(91, 85, 214, 0.12)',
    },
    Tabs: {
      inkBarColor: '#5b55d6',
      itemSelectedColor: '#202124',
      itemHoverColor: '#5b55d6',
    },
    Segmented: {
      trackBg: '#f1efe9',
      itemSelectedBg: '#ffffff',
    },
  },
};
