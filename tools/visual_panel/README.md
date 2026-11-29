# visual_panel 可视化面板

[浏览器 ES 模块](src/panel.js) 从 Plot 的三栏工作区、图表和自由画布中提取，沿用 [MIT 许可](LICENSE)。模块由 Plot 维护，供支持 Custom Elements 和 ResizeObserver 的浏览器与 Electron 使用。

## 使用

在页面或构建入口导入模块。以下示例以相邻业务项目根目录中的 HTML 为基准，浏览器通过本地 HTTP 打开。

```html
<script type="module" src="../tools/visual_panel/src/panel.js"></script>
<visual-workspace style="height:100vh">
  <header slot="toolbar">工作区</header>
  <nav slot="navigation">页面或数据文件</nav>
  <visual-viewport width="800" height="450" controls style="height:100%">
    <canvas width="800" height="450"></canvas>
  </visual-viewport>
  <aside slot="inspector">选中对象的属性</aside>
</visual-workspace>
```

工作区按槽位排布，空侧栏收起。画布宽高为 CSS 像素，必须为正值；未给出有效宽高时等待调用方设置。自动缩放观察容器和画布的大小，适配范围为 20% 至 200%。`controls` 启用手动缩放和适配按钮；`setZoom(null)` 恢复自动适配，手动范围为 20% 至 300%。`overlay` 槽可承载画布提示。可用 `--panel-side`、`--bg-panel`、`--bg-canvas`、`--border` 定制宿主样式。

组件只更新当前 DOM。文件读写、图表计算、选区和导出由宿主实现。实际入口见 [Plot](../../plot/app/src/App.tsx) 和 [Beamer](../../beamer/panel/index.html)。版本与双向关系见[工具登记表](../registry.json)。
