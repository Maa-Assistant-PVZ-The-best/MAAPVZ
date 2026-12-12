// 离线回归：复用布局事件与作业筛选，不启动服务。
'use strict';
const { mkEl, eq, ok, done } = require('./harness');
const vm = require('vm');
const fs = require('fs');
const path = require('path');
const grid = mkEl('div'), modal = mkEl('div'), body = mkEl('body');
const search = mkEl('input'), jobs = mkEl('div');
const ids = { lzGrid: grid, layoutModal: modal, jpSearch: search, jpBody: jobs };
const table = { cover: { picks: [] }, levels: [] };
const s = vm.createContext({
    jobTables: [table], currentTable: 0,
    document: {
        body, head: mkEl('head'), createElement: tag => mkEl(tag),
        addEventListener() {}, getElementById: id => ids[id] || null,
        elementFromPoint: n => grid.children[n - 1]
    },
    jobNormalizeCover: t => { t.levels = t.cover.picks.slice().sort((a, b) => a - b); },
    jobTableIdentity: t => t, jobLevelOwner: n => table.levels.includes(n) ? 0 : -1,
    jobLevelTableIndices: () => [0], jobSaveLocal() {}
});
const run = code => vm.runInContext(code, s);
for (const f of ['28-jobset-io.js', '34-jobset-layout.js']) {
    run(fs.readFileSync(path.join(__dirname, '..', 'static', 'js', f), 'utf8'));
}
modal.classList.add('lz-open');
for (let i = 1; i <= 15; i++) {
    const el = grid.appendChild(mkEl('button'));
    el.classList.add('lz-cell');
    el.dataset.level = String(i);
    el.offsetTop = Math.floor((i - 1) / 5) * 50;
}
grid.setPointerCapture = () => {};
run('jobRenderLayout = function() {}; jobBindLayoutTouch(document.getElementById("lzGrid"));');
function fire(type, n, pointerId = 1) {
    grid.dispatchEvent({ type, pointerType: 'touch', pointerId, isPrimary: true,
        clientX: n, clientY: 22, target: grid.children[n - 1] });
}
const down = n => fire('pointerdown', n);
const move = n => fire('pointermove', n);
const up = n => fire('pointerup', n);
down(1); up(1);
eq(table.levels, [], '桌面没有触摸副作用');
body.classList.add('m-app');
down(1); move(4); fire('pointercancel', 4); up(4);
eq(table.levels, [], '浏览器接管滚动时放弃预览');
eq(run('_lzUndo.length'), 0, '取消不占撤销');
down(1); move(4); move(2); fire('pointerup', 2, 2);
eq(table.levels, [], '另一根手指抬起不提交');
up(2);
eq(table.levels, [1, 2, 3, 4], '快速横滑补齐中间格，回划不重复反选');
eq(run('_lzUndo.length'), 1, '整笔只记录一次撤销');
run('_lzMulti = true');
down(7); move(12); up(12);
eq(table.levels, [1, 2, 3, 4, 7, 8, 9, 10, 11, 12], '跨行连选包含两端');
run('_lzErase = true');
down(10); move(7); up(7);
eq(table.levels, [1, 2, 3, 4, 11, 12], '反向连选擦除');
grid.children[0].disabled = true;
down(1); up(1);
eq(run('_lzUndo.length'), 3, '禁用格不触发选择');

const items = ['空白模板', '危机海盗 pvz_A 绿色', '未来 pvz_B 低阶'].map(txt => {
    const el = mkEl('button');
    el.textContent = txt;
    return el;
});
jobs.__qsa = { '.jp-item': items };
for (const q of ['海盗', 'pvz_a', '绿色']) {
    search.value = q;
    run('jobFilterPicker()');
    eq(items.map(x => x.hidden), [true, false, true], '可按作业名、代码或标签查找 ' + q);
}
search.value = '查无此项';
run('jobFilterPicker()');
ok(jobs.classList.contains('jp-no-match'), '无结果时有占位提示');
search.value = '';
run('jobFilterPicker()');
ok(items.every(x => !x.hidden) && !jobs.classList.contains('jp-no-match'), '清空查询恢复列表');
done('手机选择器');
