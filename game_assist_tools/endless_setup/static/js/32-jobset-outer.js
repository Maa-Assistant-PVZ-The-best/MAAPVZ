// 模型：gpt-6.3-astra，思考强度：ultra
// 局外只排序阵容表里的黄框植物。实际进入选卡界面后，按游戏里的次序补齐空位。
let jobOuterPick = { mode: 'auto', order: [] };
let outerReorder = { active: false, pool: [], seq: [] };

// ---- 局外选卡专用收藏（与槽位选择器的局内收藏【分开算】，互不影响）----
const OUTER_FAV_KEY = 'maapvz_plant_favs_outer_v1';
let outerFavs = new Set();

function jobOuterLoadFavs() {
    try {
        const raw = localStorage.getItem(OUTER_FAV_KEY);
        if (raw) outerFavs = new Set(JSON.parse(raw));
    } catch (e) { outerFavs = new Set(); }
}
function jobOuterSaveFavs() {
    try { localStorage.setItem(OUTER_FAV_KEY, JSON.stringify(Array.from(outerFavs))); } catch (e) {}
}
// 主键规则与局内一致：英文名优先，无英文名退回中文名
function jobOuterIsFav(p) { return outerFavs.has(jobFavKey(p)); }
function jobOuterToggleFav(p) {
    const k = jobFavKey(p);
    const nowFav = !outerFavs.has(k);
    if (nowFav) outerFavs.add(k);
    else outerFavs.delete(k);
    jobOuterSaveFavs();
    setStatus(nowFav ? ('♥ 已收藏「' + p.name + '」（局外）') : ('已取消收藏「' + p.name + '」（局外）'));
    return nowFav;
}

const OUTER_MODE_CONFIRM = {
    oneclick: '确定你已在游戏内收藏好要配置的植物',
    confirm: '确定当前在游戏内已经配置好80个植物，且严格对应作业集'
};

// ---- 模式门禁：一键选取/复用当前配置 时局内不读植物列表 -> 选择区封锁 ----
function jobOuterBlockedMode() {
    return jobOuterPick.mode !== 'auto';
}

// 模型：gpt-6.3-astra，思考强度：ultra
// 逐表、逐槽收集普通关和首领关植物，沿用同一槽位时只计一次。
function jobOuterLockedPlants() {
    const out = new Set();
    (jobTables || []).forEach(function (t) {
        if (!t || !t.slots) return;
        for (let slot = 1; slot <= 8; slot++) {
            for (const name of [t.slots[slot], jobSlotNameCtx(t, slot, true)]) {
                if (typeof name === 'string' && name.trim()) out.add(name);
            }
        }
    });
    return [...out];
}

const OUTER_PICK_LIMIT = 80;

function jobOuterLimitError(count) {
    return '普通关和首领关合计需要 ' + count + ' 种植物，局外最多选 ' + OUTER_PICK_LIMIT
        + ' 种。请从阵容表中至少减少 ' + (count - OUTER_PICK_LIMIT) + ' 种。';
}

// 旧名单只贡献顺序。删掉的植物不再占位，新加入的植物按阵容表和槽位顺序排在末尾。
function jobOuterEffective(preferred = jobOuterPick.order) {
    const remaining = new Set(jobOuterLockedPlants());
    const order = preferred.filter(name => remaining.delete(name));
    return order.concat([...remaining]);
}

function jobOuterToggleReorder() {
    if (jobOuterBlockedMode()) return;
    const finishing = outerReorder.active;
    if (finishing) {
        const { seq, pool } = outerReorder;
        jobOuterPick.order = seq.concat(pool.filter(name => !seq.includes(name)));
        outerReorder = { active: false, pool: [], seq: [] };
    } else {
        outerReorder = { active: true, pool: jobOuterEffective(), seq: [] };
    }
    jobOuterRenderGrid();
    if (finishing) jobSaveLocal();
}

function jobOuterToggle(p) {
    if (!outerReorder.active || !outerReorder.pool.includes(p.name)) return;
    const index = outerReorder.seq.indexOf(p.name);
    if (index < 0) outerReorder.seq.push(p.name);
    else outerReorder.seq.splice(index, 1);
    jobOuterRenderGrid();
}

// ---- 面板开关 ----
async function jobOpenOuterPicker() {
    const modal = document.getElementById('outerPicker');
    if (!modal) return;
    jobSaveCurrentBoard();
    await jobLoadPlants();
    jobOuterRefreshModeBtn();
    jobOuterCloseModeMenu();
    jobOuterRenderGrid();
    jobOuterRefreshBadge();
    modal.style.display = 'flex';
}

function jobCloseOuterPicker() {
    // 关闭弹层时也提交已点的顺序，保留所有未点的黄框。
    if (outerReorder.active) jobOuterToggleReorder();
    jobOuterCloseModeMenu();
    const modal = document.getElementById('outerPicker');
    if (modal) modal.style.display = 'none';
}

// 模型：gpt-6.3-astra，思考强度：ultra
function jobOuterRenderGrid() {
    const grid = document.getElementById('outerGrid');
    if (!grid) return;
    const blocked = jobOuterBlockedMode();
    const { active, pool, seq } = outerReorder;
    const names = active ? pool : jobOuterEffective();
    const count = document.getElementById('outerPickCountText');
    const reorder = document.getElementById('outerReorderBtn');
    reorder.textContent = active ? '完成排序' : '调整排序';
    reorder.setAttribute('aria-pressed', String(active));
    reorder.hidden = blocked || names.length < 2;
    document.getElementById('outerModeBtn').disabled = active;

    const overflow = names.length > OUTER_PICK_LIMIT;
    count.classList.toggle('outer-warning', !blocked && overflow);
    count.textContent = blocked ? '' : overflow ? jobOuterLimitError(names.length)
        : active ? '已排 ' + seq.length + ' / ' + names.length + ' 株，未点的按原顺序接在最后'
        : '黄框 ' + names.length + ' 株，游戏内补齐 ' + (OUTER_PICK_LIMIT - names.length) + ' 株';
    const scroll = grid.scrollTop;
    const focus = grid.contains(document.activeElement) ? document.activeElement.dataset.name : null;
    grid.replaceChildren();
    if (blocked || !names.length) {
        const hint = document.createElement('p');
        hint.className = 'outer-empty';
        hint.textContent = blocked ? jobOuterModeMeta(jobOuterPick.mode).desc
            : '还没有黄框植物，将按游戏内顺序选满 80 株。可在阵容表中配置优先植物。';
        grid.appendChild(hint);
        return;
    }

    let missing = 0;
    names.forEach(function (name, index) {
        // 即使图鉴缺失也显示黄框和名字，不让必需植物从排序里消失。
        const plant = jobFindPlant(name);
        const p = plant || { name };
        const available = !!plant && p.has_img_endless !== false;
        if (!available) missing++;
        const position = active ? seq.indexOf(name) : index;
        const cell = document.createElement('button');
        cell.type = 'button';
        cell.className = 'outer-plant';
        cell.dataset.name = name;
        cell.setAttribute('aria-disabled', String(!active));
        if (active) cell.setAttribute('aria-pressed', String(position >= 0));

        const card = document.createElement('span');
        card.className = 'outer-art';
        if (plant) card.style.backgroundImage = 'url(' + jobCardBgPath(jobPlantRare(p)) + ')';
        if (p.img) {
            const img = document.createElement('img');
            img.src = p.img;
            img.alt = '';
            img.onerror = function () { this.hidden = true; };
            card.appendChild(img);
        }
        if (position >= 0) {
            const badge = document.createElement('span');
            badge.className = 'outer-rank';
            badge.textContent = position + 1;
            card.appendChild(badge);
        }
        if (!available) {
            const mark = document.createElement('span');
            mark.className = 'outer-missing';
            mark.textContent = '缺图';
            card.appendChild(mark);
        }
        if (jobOuterIsFav(p)) {
            const heart = jobBuildHeart();
            heart.classList.add('job-fav-heart-outer', 'job-heart-static');
            card.appendChild(heart);
        }
        const label = document.createElement('span');
        label.className = 'outer-name';
        label.textContent = name;
        cell.append(card, label);
        cell.setAttribute('data-tooltip', name + (available ? '' : '（缺少局外图片）') + '\n'
            + (active ? (position < 0 ? '点选以指定顺序' : '再点取消本次排序') : '从阵容表自动加入')
            + '\n右键' + (jobOuterIsFav(p) ? '取消收藏' : '收藏'));
        cell.addEventListener('click', function () { jobOuterToggle(p); });
        cell.addEventListener('contextmenu', function (event) {
            event.preventDefault();
            jobOuterToggleFav(p);
            jobOuterRenderGrid();
        });
        grid.appendChild(cell);
        if (name === focus) cell.focus({ preventScroll: true });
    });
    grid.scrollTop = scroll;
    if (missing) {
        count.textContent += '，缺图 ' + missing + ' 株';
        count.classList.add('outer-warning');
    }
}

// 模型：gpt-6.3-astra，思考强度：ultra
// ---- 局内执行方式（auto / oneclick / confirm）：单按钮显示当前模式 + 弹层选择 ----
// 模式元数据表：label = 按钮/菜单显示名；desc = 菜单项副标题 + 按钮旁描述
const OUTER_MODES = [
    { v: 'auto',     label: '黄框优先', desc: '先按序选择黄框植物，剩余名额按游戏内顺序补齐。' },
    { v: 'oneclick', label: '一键选取',       desc: '使用游戏内的一键选取，优先选游戏里收藏的植物。' },
    { v: 'confirm',  label: '复用当前配置',   desc: '直接确认游戏里已配置的 80 株植物。' },
];

function jobOuterModeMeta(v) {
    for (let i = 0; i < OUTER_MODES.length; i++) if (OUTER_MODES[i].v === v) return OUTER_MODES[i];
    return OUTER_MODES[0];
}

// 按钮文字 + 旁侧描述跟着当前模式走
function jobOuterRefreshModeBtn() {
    const meta = jobOuterModeMeta(jobOuterPick.mode);
    const btn = document.getElementById('outerModeBtn');
    if (btn) btn.textContent = meta.label + ' ▾';
    const desc = document.getElementById('outerModeDesc');
    if (desc) desc.textContent = jobOuterBlockedMode() ? '' : meta.desc;
}

function jobOuterCloseModeMenu() {
    const m = document.getElementById('outerModeMenu');
    if (m) m.style.display = 'none';
    const btn = document.getElementById('outerModeBtn');
    if (btn) btn.setAttribute('aria-expanded', 'false');
}

// 弹层内容每次打开重渲染：当前模式高亮 + ✓
function jobOuterRenderModeMenu() {
    const m = document.getElementById('outerModeMenu');
    if (!m) return;
    m.innerHTML = OUTER_MODES.map(function (o, i) {
        const sel = o.v === jobOuterPick.mode;
        return '<button type="button" data-mode="' + o.v + '" style="display:block;width:100%;text-align:left;padding:8px 12px;border:0;'
            + (i < OUTER_MODES.length - 1 ? 'border-bottom:1px solid #f1f5f9;' : '')
            + 'background:' + (sel ? '#eff6ff' : '#fff') + ';cursor:pointer;font-size:13px;">'
            + '<b style="color:' + (sel ? '#2d7aff' : '#1f2937') + ';">' + (sel ? '✓ ' : '') + o.label + '</b><br>'
            + '<span style="font-size:11px;color:#94a3b8;">' + o.desc + '</span></button>';
    }).join('');
    m.querySelectorAll('button[data-mode]').forEach(function (b) {
        b.addEventListener('click', function () { jobOuterSetMode(b.getAttribute('data-mode')); });
    });
}

function jobOuterToggleModeMenu() {
    const m = document.getElementById('outerModeMenu');
    if (!m) return;
    if (m.style.display !== 'none') return jobOuterCloseModeMenu();
    jobOuterRenderModeMenu();
    m.style.display = 'block';
    document.getElementById('outerModeBtn').setAttribute('aria-expanded', 'true');
}

function jobOuterSetMode(v) {
    jobOuterCloseModeMenu();
    if (outerReorder.active || v === jobOuterPick.mode) return;
    const tip = OUTER_MODE_CONFIRM[v];
    if (tip && !window.confirm(tip)) return;    // 用户取消 -> 保持原模式（按钮文字没动过）
    jobOuterPick.mode = v;
    jobOuterRenderGrid();
    jobOuterRefreshBadge();
    jobOuterRefreshModeBtn();
    jobSaveLocal();
    setStatus('✅ 局内执行方式：' + jobOuterModeMeta(v).label);
}

// ---- 入口按钮上的已选数角标 ----
function jobOuterRefreshBadge() {
    const el = document.getElementById('outerPickCount');
    if (!el) return;
    el.textContent = jobOuterBlockedMode() ? '—' : String(jobOuterLockedPlants().length);
}

// ---- 事件绑定（自包含，不动 29 号的初始化）----
document.addEventListener('DOMContentLoaded', function () {
    const btn = document.getElementById('outerPickBtn');
    if (btn) btn.addEventListener('click', jobOpenOuterPicker);
    const close = document.getElementById('outerPickerClose');
    if (close) close.addEventListener('click', jobCloseOuterPicker);
    const reorder = document.getElementById('outerReorderBtn');
    if (reorder) reorder.addEventListener('click', jobOuterToggleReorder);
    // 局内执行方式：按钮开/关弹层；点别处或 Esc 收弹层
    const modeBtn = document.getElementById('outerModeBtn');
    if (modeBtn) modeBtn.addEventListener('click', function (e) {
        e.stopPropagation();
        jobOuterToggleModeMenu();
    });
    const modeMenu = document.getElementById('outerModeMenu');
    if (modeMenu) modeMenu.addEventListener('click', function (e) { e.stopPropagation(); });
    document.addEventListener('click', jobOuterCloseModeMenu);
    const modal = document.getElementById('outerPicker');
    if (modal) {
        modal.addEventListener('click', function (e) {
            if (e.target === modal) jobCloseOuterPicker();
        });
    }
    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Escape') return;
        if (modeMenu && modeMenu.style.display !== 'none') return jobOuterCloseModeMenu();
        const m = document.getElementById('outerPicker');
        if (m && m.style.display !== 'none') jobCloseOuterPicker();
    });
    jobOuterRefreshBadge();
});
