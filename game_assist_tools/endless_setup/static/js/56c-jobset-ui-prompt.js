// 可脱离仓库使用。文件规范和命令签名从实际导入器和操作表生成。
function jobUiPrompt() {
    return `请为 MaaPvz 无尽挑战作业集编辑器开发一整套可以直接导入的交互式前端，交付可运行的成品包。
我会把完整 ZIP 交给「界面 → 导入扩展」。我的需求、风格描述和参考图优先。没有参考时请自行设计一套适合长时间编排的中文工作区。你可以自由设计页面结构、导航、棋盘、卡槽、链条视图、快捷操作和动效。请实际编写 HTML、CSS 和 JavaScript。只提供配色参数、设计说明或静态展示无法完成任务。

一、交付格式
${jobUiPackage.description()}
请直接提供可下载的文件。如果运行环境可以写文件，请创建四个源文件、打包、重新解压并核对，确保下载的是成品包。无法生成附件时，输出完整的 v2 JSON 原文，便于我保存。不要生成 v1 主题。

二、运行环境
页面离线运行在独立的沙箱 iframe 内。宿主会放入 HTML 和 CSS，注入 window.MaaPvz，然后立即运行 app.js。此时 DOM 已就绪，直接初始化，不要等待 DOMContentLoaded 或 load。使用原生浏览器 API，所有依赖必须预先打入这三个源文件。不要依赖 import、网络请求、地址跳转、外部文件、Cookie、localStorage、父页面 DOM 或 eval。不要使用内联 onclick。动态数据使用 textContent 或 DOM API 渲染。
宿主操作条始终提供「打开作业」「保存」「内置编辑器」「界面」。打开作业和保存共用原有的校验、确认和草稿机制。内置弹窗会显示在你的界面之上，无需仿制。不要直接请求后端、修改作业文件或维护独立的作业副本。

三、window.MaaPvz 接口
- const state = MaaPvz.getState() 同步读取最新快照。
- const unsubscribe = MaaPvz.subscribe(render) 立即执行 render(state)，状态变化时再次调用。状态完全由宿主管理。不要在渲染函数或初始化时触发写操作。
- await MaaPvz.run(action, args) 在点击、键盘等用户操作中调用，返回命令执行后的状态快照。args 为精确的参数对象，无参数时可省略。遇到无效参数或已打开弹窗会拒绝 Promise，请 catch 并向用户显示错误。打开弹窗的命令不等待弹窗关闭，最终结果由订阅推送。
- MaaPvz.native() 切到内置完整编辑器。用户点「返回扩展界面」即可继续，编辑进度共享。

${jobUiActions.description()}

四、交互示例（请结合自己的设计重写）
const sdk = window.MaaPvz;
const feedback = document.createElement('p');
document.body.append(feedback);
function command(action, args) {
    sdk.run(action, args).catch(error => { feedback.textContent = error.message; });
}
const order = document.createElement('button');
order.addEventListener('click', () => command('open', { id: 'chains' }));
document.body.append(order);
sdk.subscribe(state => {
    order.textContent = '种植顺序 · ' + state.chains.length + ' 条链';
});
// 在槽位按钮的点击回调中使用 command('arm', { slot: 1 })，空槽使用 command('pick', { slot: 1 })。
// 格子点击调用 command('place', { row: 0, col: 0 })，同格排序用 command('queue', { row: 0, col: 0 })。
// 已有两步时可将多选带入内置编排器，例如 command('multi', { selection: [{chain:0, step:0}, {chain:0, step:1}] })。

五、验收
1. 第一屏能操作真实棋盘和槽位，能切换阵容表及普通关、Boss 关，清楚显示选中槽位、落子去向和同格多动作。支持撤销重做。
2. 保留链条内多选、批量调参和拖动排序的入口。可以通过 open 的 chains 面板直接使用原有编排器，也可以自绘选择区并用 multi 传入选区。面板入口按 state.panels 动态生成。
3. 设置、补给、开局动作等使用宿主实际提供的命令。未覆盖的原生功能都要能通过内置编辑器使用。不要伪造成功消息、空按钮或假数据。
4. 核对空作业、多次操作后刷新、手机触控、横竖屏和桌面键盘操作。保证名称可读、焦点可见、按钮容易点。请检查 JavaScript 语法、清单版本和 ZIP 内容，再交付。`;
}
