
// ============================================================
// 选择世界弹窗（2026-10-13 初版；2026-10-24 简化）
//
// ★ 简化定稿（用户要求）：
//   · 主世界直接用图库点选（原来的轮播 + 「设为主世界」按钮移除）；
//   · 副世界不再有网页端 UI —— 默认「除主世界外的所有世界」都是副世界，
//     不在页面显示（运行时 _check_world 只拿它做告警级校验）。
// 数据出口（供 27 导出 / 29 缓存恢复调用）：
//   jobGetWorld() / jobGetSubWorlds() / jobSetWorldUI(world, subs)
// 立绘素材：static/worlds/（游戏拆包「选择世界图」，透明底立绘）。
// ============================================================

// 世界名 -> 立绘文件。与 task/endless_ref「选择世界」选项的注入值同名对齐。
// 「地宫无尽」= 无尽专用地图（不是 16 个常规世界之一），立绘取自拆包
// 「选择世界图」的 mausoleum.png；排最后（童话世界之后）。
//
// ★ 2026-12-10：本表**不再是手写常量** —— 由 static/data/worlds.json 的 worlds[].img
//   填充（与 JOB_WORLDS 同源，用户要求「用 json 管理资源」）。
//   jobLoadWorlds()（20-jobset-core.js）读到达后调 jobWorldApplyImgs(list) 填这里，
//   然后重绘弹窗。到达前是空对象 -> 弹窗里没有条目（不报错）。
let JOB_WORLD_IMG = {};
const WORLD_IMG_DIR = '/static/worlds/';

// 由 jobLoadWorlds() 在 JSON 到达后调用：把 worlds[] 摊成「名字 -> 立绘文件名」
function jobWorldApplyImgs(list) {
    const map = {};
    (Array.isArray(list) ? list : []).forEach(function (w) {
        const nm = (w && typeof w.name === 'string') ? w.name.trim() : '';
        const im = (w && typeof w.img === 'string') ? w.img.trim() : '';
        if (nm && im) map[nm] = im;
    });
    JOB_WORLD_IMG = map;
    // 弹窗若已经建好（用户先点了按钮再到达），补画一次
    if (document.getElementById('wpSubGrid')) jobRenderWorldPicker();
}

// 选择状态（作业集级）：只存主世界；副世界 = 派生（见 jobGetSubWorlds）
let jobWorldSel = { main: '' };

function jobGetWorld() { return jobWorldSel.main || ''; }
// ★ 副世界派生：默认「除主世界外的所有世界」（用户定稿：不再手选、不再显示）。
//   没选主世界时没有副世界概念，返回空。
function jobGetSubWorlds() {
    const m = jobGetWorld();
    if (!m) return [];
    return JOB_WORLDS.filter(w => w && w !== m);
}
// subs 参数保留只为兼容旧调用（29 缓存恢复 / 28 读回），值不再使用 ——
// 副世界一律派生。
function jobSetWorldUI(world, subs) {   // eslint-disable-line no-unused-vars
    jobWorldSel.main = (typeof world === 'string') ? world : '';
    jobWorldSyncLabel();
}

// 入口按钮文字：「🌍 冰河世界」/「🌍 未选择」
function jobWorldSyncLabel() {
    const lab = document.getElementById('worldLabel');
    if (!lab) return;
    lab.textContent = jobGetWorld() || '未选择';
    // 主世界变化 -> 地图机制层重绘（40-jobset-mech.js）
    // ★ 2026-12-04：改成全量重绘 —— 机制格挂在两块棋盘上，只刷「当前编辑的那块」
    //   会让另一块的颜色块留成旧世界的值（要等下一次落子/换表才更新）。
    if (document.getElementById('gridEarly') && typeof renderAllBoards === 'function') {
        renderAllBoards();
    } else if (typeof jobRenderCurrentBoard === 'function') {
        jobRenderCurrentBoard();
    }
}

// ---- 弹窗渲染：17 世界图库（16 常规世界 + 地宫无尽），点击即设为主世界 ----
// 模型：GPT-6，思考强度：未知。普通关可用同一图库选择世界，写回自己的关卡配置。
function jobRenderWorldPicker(onPick, imageOf) {
    const grid = document.getElementById('wpSubGrid');
    if (!grid) return;
    grid.innerHTML = '';
    JOB_WORLDS.forEach(function (name) {
        const isMain = jobWorldSel.main === name;
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'wp-item' + (isMain ? ' wp-main' : '');
        item.title = typeof onPick === 'function' ? name : (isMain ? '当前主世界' : '点击设为主世界');

        const im = document.createElement('img');
        im.src = imageOf ? imageOf(name) : WORLD_IMG_DIR + JOB_WORLD_IMG[name];
        im.alt = '';
        im.onerror = function () { this.style.visibility = 'hidden'; };
        item.appendChild(im);

        const nd = document.createElement('div');
        nd.className = 'wp-name';
        nd.textContent = name;
        item.appendChild(nd);

        if (isMain) {
            const tag = document.createElement('span');
            tag.className = 'wp-tag wp-tag-main';
            tag.textContent = typeof onPick === 'function' ? '✓' : '✓ 主';
            item.appendChild(tag);
        }

        item.addEventListener('click', function () {
            if (typeof onPick === 'function') return onPick(name);
            jobWorldSel.main = name;
            jobRenderWorldPicker();
            jobWorldSyncLabel();
            if (typeof jobSaveLocal === 'function') jobSaveLocal();
        });
        grid.appendChild(item);
    });

    const tip = document.getElementById('wpTip');
    if (tip) tip.textContent = '主世界：' + (jobWorldSel.main || '未选');
}

function jobOpenWorldPicker(onPick, imageOf) {
    const p = document.getElementById('worldPicker');
    if (!p) return;
    jobRenderWorldPicker(onPick, imageOf);
    p.classList.add('sp-open');
}
function jobCloseWorldPicker() {
    const p = document.getElementById('worldPicker');
    if (p) p.classList.remove('sp-open');
}

function jobWorldInit() {
    const btn = document.getElementById('worldToggle');
    if (btn) btn.addEventListener('click', jobOpenWorldPicker);

    const close = document.getElementById('worldPickerClose');
    if (close) close.addEventListener('click', jobCloseWorldPicker);
    const done = document.getElementById('worldPickerDone');
    if (done) done.addEventListener('click', jobCloseWorldPicker);

    const clear = document.getElementById('wpClear');
    if (clear) clear.addEventListener('click', function () {
        jobWorldSel = { main: '' };
        jobRenderWorldPicker();
        jobWorldSyncLabel();
        if (typeof jobSaveLocal === 'function') jobSaveLocal();
    });

    jobWorldSyncLabel();
}
