// ============================================================
// 自定义动作（「更多」-> 自定义动作）
//
//   从坐标表（agent/assets/resource/coords.json，经 GET /coords）挑键名，
//   自由组合四种动作：
//     点击  click:键名
//     滑动  swipe:起点,终点,ms
//     长按  swipe:键名,键名,ms   （滑自身，时长 = 长按时间）
//     多指  multi:(f1,t1,ms;f2,t2,ms;…)  （2~5 指，同时按下/移动/抬起）
//
//   段形状（白名单维护点见 24-jobset-fields.js 的 JOB_CUSTOM_ACTION 注释）：
//     { key:'ga:custom', ga:'custom', act, from, to, ms, pairs:[[f,t],…] }
//
//   运行时由 dsl.py generic_dsl 的 'custom' 分支编译成 BatchSwipe DSL。
// ============================================================

// 两个入口共享预加载请求。空表和网络错误不缓存，用户可重试。
let _jobCoordsCache = null;
let _jobCoordsLoading = null;

function jobFetchCoords() {
    if (_jobCoordsCache && Object.keys(_jobCoordsCache).length) return Promise.resolve(_jobCoordsCache);
    if (_jobCoordsLoading) return _jobCoordsLoading;
    _jobCoordsLoading = fetch('/coords')
        .then(function (r) { return r.ok === false ? null : r.json(); })
        .then(function (d) {
            const coords = d && d.coords;
            _jobCoordsCache = coords && typeof coords === 'object' && !Array.isArray(coords)
                && Object.keys(coords).length ? coords : null;
            return _jobCoordsCache;
        })
        .catch(function () { return null; })
        .finally(function () { _jobCoordsLoading = null; });
    return _jobCoordsLoading;
}

function _cpLoadCoords(box, redraw) {
    const tip = document.createElement('div');
    tip.className = 'cp-tip';
    tip.textContent = '坐标表加载中…';
    box.appendChild(tip);
    return jobFetchCoords().then(function (coords) {
        // 加载期间可能换了动作、关闭弹窗或打开了另一步的设置。
        if (box.isConnected === false || box.children[0] !== tip) return;
        if (coords) return redraw();
        tip.textContent = '坐标表为空或加载失败，请检查 agent/assets/resource/coords.json。';
        const retry = document.createElement('button');
        retry.type = 'button';
        retry.className = 'cp-type';
        retry.textContent = '重新加载';
        retry.addEventListener('click', redraw);
        box.appendChild(retry);
    });
}

// ---- 弹窗状态 ----
let jobCustomAct = 'click';        // click / swipe / hold / multi
let _cpFingerCount = 2;            // 多指手指数（2~5）

const JOB_CUSTOM_TYPES = [
    { id: 'click', name: '点击', tip: '' },
    { id: 'swipe', name: '滑动', tip: '' },
    { id: 'hold',  name: '长按', tip: '长按 = 坐标滑到自身，滑动时长即长按时间' },
    { id: 'multi', name: '多指', tip: '多根手指同时按下→滑动→抬起（2~5 指）' },
];

function jobOpenCustomPicker() {
    const modal = document.getElementById('customPicker');
    if (!modal) return;
    jobGenTarget = 'once';                       // 与通用动作弹窗共用目标链状态
    jobCustomAct = 'click';
    _cpFingerCount = 2;
    jobRenderCustomTypes();
    jobRenderCustomFields();
    jobRenderCustomTarget();
    const tip = document.getElementById('cpInserted');
    if (tip) tip.textContent = '';
    modal.classList.add('cp-open');
    if (jobActionTouchUI()) modal.querySelector('.cp-body').scrollTop = 0;
}

function jobCloseCustomPicker() {
    const modal = document.getElementById('customPicker');
    if (modal) modal.classList.remove('cp-open');
    const box = document.getElementById('cpFields');
    if (box) { box.innerHTML = ''; box._rows = []; }
}

function jobRenderCustomTarget() {
    const el = document.getElementById('cpChain');
    if (!el) return;
    const meta = JOB_CHAIN_META[jobGenTarget] || JOB_CHAIN_META.once;
    el.textContent = meta.icon + ' ' + meta.label;
    jobTouchChainTargets('cp', jobGenTarget, function (which) {
        jobGenTarget = which;
        jobRenderCustomTarget();
        const tip = document.getElementById('cpInserted');
        if (tip) tip.textContent = '';
    });
}

function jobRenderCustomTypes() {
    const box = document.getElementById('cpTypes');
    if (!box) return;
    box.innerHTML = '';
    JOB_CUSTOM_TYPES.forEach(function (tp) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'cp-type' + (tp.id === jobCustomAct ? ' on' : '');
        b.textContent = tp.name;
        b.addEventListener('click', function () {
            if (jobCustomAct === tp.id) return;
            jobCustomAct = tp.id;
            jobRenderCustomTypes();
            jobRenderCustomFields();
        });
        box.appendChild(b);
    });
}

// 造一个「键名下拉 + 右侧 [x,y] 预览」的行
//   ★ 不分类：按 coords.json 原顺序平铺（用户要求直接提供坐标表内容）
function _cpCoordRow(labelText, coords, initVal) {
    const row = document.createElement('div');
    row.className = 'cp-row';
    const lb = document.createElement('span');
    lb.className = 'cp-row-label';
    lb.textContent = labelText;
    row.appendChild(lb);

    const sel = document.createElement('select');
    sel.className = 'cp-sel';
    if (jobActionTouchUI()) sel.setAttribute('aria-label', labelText);
    Object.keys(coords || {}).forEach(function (k) {
        const op = document.createElement('option');
        op.value = k;
        op.textContent = k;
        sel.appendChild(op);
    });
    if (initVal && !Object.prototype.hasOwnProperty.call(coords, initVal)) {
        const missing = document.createElement('option');
        missing.value = initVal;
        missing.textContent = initVal + '（坐标缺失）';
        sel.appendChild(missing);
    }
    if (initVal) sel.value = initVal;
    row.appendChild(sel);

    const xy = document.createElement('span');
    xy.className = 'cp-xy';
    const show = function () {
        const v = coords[sel.value];
        xy.textContent = (Array.isArray(v) && v.length >= 2) ? ('[' + v[0] + ',' + v[1] + ']') : '';
    };
    sel.addEventListener('change', show);
    row.appendChild(xy);
    show();
    row._sel = sel;
    return row;
}

function _cpMsRow(labelText, def) {
    const row = document.createElement('div');
    row.className = 'cp-row';
    const lb = document.createElement('span');
    lb.className = 'cp-row-label';
    lb.textContent = labelText;
    row.appendChild(lb);
    const inp = document.createElement('input');
    inp.type = 'number';
    inp.className = 'cp-ms';
    if (jobActionTouchUI()) {
        inp.inputMode = 'numeric';
        inp.setAttribute('aria-label', labelText);
    }
    inp.min = '0'; inp.step = '10';
    // ★ 时长**没有上限**（2026-12-12 用户明确要求「所有要填的都没有上限，下限为 0」），
    //   设 max 会让浏览器把输入框标红，并且暗示一个并不存在的限制。
    inp.value = String(_cpMsOrDefault(def, 600));
    row.appendChild(inp);
    const unit = document.createElement('span');
    unit.className = 'cp-xy';
    unit.textContent = 'ms';
    row.appendChild(unit);
    row._inp = inp;
    return row;
}

function jobRenderCustomFields(keepFingers) {
    const box = document.getElementById('cpFields');
    if (!box) return;
    // 只增减手指数时复用保留的行，包含下拉选项、坐标预览和原始时长输入。
    const kept = new Map(keepFingers === true ? (box._rows || []).map(x => [x.role, x.row]) : []);
    box.innerHTML = '';
    const coords = _jobCoordsCache || {};
    const ready = Object.keys(coords).length > 0;
    const ok = document.getElementById('cpOk');
    if (ok) ok.disabled = !ready;
    if (!ready) {
        box._rows = [];
        return _cpLoadCoords(box, jobRenderCustomFields);
    }

    const rows = [];
    const tp = JOB_CUSTOM_TYPES.filter(function (t) { return t.id === jobCustomAct; })[0];
    if (tp && tp.tip) {
        const tip = document.createElement('div');
        tip.className = 'cp-tip';
        tip.textContent = tp.tip;
        box.appendChild(tip);
    }

    if (jobCustomAct === 'click' || jobCustomAct === 'hold') {
        const r = _cpCoordRow('坐标', coords);
        box.appendChild(r);
        rows.push({ role: 'from', row: r });
        if (jobCustomAct === 'hold') {
            const mr = _cpMsRow('长按时间', 800);
            box.appendChild(mr);
            rows.push({ role: 'ms', row: mr });
        }
    } else if (jobCustomAct === 'swipe') {
        const r1 = _cpCoordRow('起点', coords);
        const r2 = _cpCoordRow('终点', coords);
        box.appendChild(r1); box.appendChild(r2);
        rows.push({ role: 'from', row: r1 }, { role: 'to', row: r2 });
        const mr = _cpMsRow('滑动时长', 600);
        box.appendChild(mr);
        rows.push({ role: 'ms', row: mr });
    } else if (jobCustomAct === 'multi') {
        // 手指数控制（2~5）
        const ctl = document.createElement('div');
        ctl.className = 'cp-finger-ctl';
        const minus = document.createElement('button');
        minus.type = 'button'; minus.className = 'cp-finger-btn'; minus.textContent = '−';
        const num = document.createElement('span');
        num.className = 'cp-finger-n';
        num.textContent = _cpFingerCount + ' 指';
        const plus = document.createElement('button');
        plus.type = 'button'; plus.className = 'cp-finger-btn'; plus.textContent = '＋';
        minus.addEventListener('click', function () {
            if (_cpFingerCount > 2) { _cpFingerCount--; jobRenderCustomFields(true); }
        });
        plus.addEventListener('click', function () {
            if (_cpFingerCount < 5) { _cpFingerCount++; jobRenderCustomFields(true); }
        });
        const lb = document.createElement('span');
        lb.className = 'cp-row-label';
        lb.textContent = '手指数';
        ctl.appendChild(lb); ctl.appendChild(minus); ctl.appendChild(num); ctl.appendChild(plus);
        box.appendChild(ctl);

        for (let i = 0; i < _cpFingerCount; i++) {
            const r1 = kept.get('pair' + i + 'a') || _cpCoordRow('指' + (i + 1) + '起', coords);
            const r2 = kept.get('pair' + i + 'b') || _cpCoordRow('指' + (i + 1) + '终', coords);
            box.appendChild(r1); box.appendChild(r2);
            rows.push({ role: 'pair' + i + 'a', row: r1 }, { role: 'pair' + i + 'b', row: r2 });
        }
        const mr = kept.get('ms') || _cpMsRow('滑动时长', 300);
        box.appendChild(mr);
        rows.push({ role: 'ms', row: mr });
    }
    box._rows = rows;
}

// 自定义动作的时长：只有「没填」才回落缺省，**0 是合法值（瞬滑）**。
//   ★ 病根（2026-12-11 第 7 条）：以前写 `(isFinite(ms) && ms > 0) ? ms : 600`，
//     用户填 0 想存「瞬滑」，被判定成无效 -> 存成 600。dsl.py 明确允许 ms=0。
//     统一走 24 的 jobStepMsValue（0 合法 / 空值才回落 def），两处插入路径共用。
function _cpMsOrDefault(v, def) {
    if (typeof jobStepMsValue === 'function') return jobStepMsValue(v, def);
    const n = (v === undefined || v === null || v === '') ? NaN : Number(v);
    return Number.isFinite(n) ? n : def;
}

// 插入和步骤编辑共用同一套读值规则。多指缺任意一个端点都不能保存成更少的手指。
function _cpReadFields(rows, act, fingers) {
    const val = function (role) {
        const r = rows.filter(function (x) { return x.role === role; })[0];
        return r ? (r.row._sel ? r.row._sel.value : (r.row._inp ? r.row._inp.value : '')) : '';
    };
    const seg = { act: act };
    const ms = val('ms');

    if (act === 'click' || act === 'hold') {
        seg.from = val('from');
        if (!seg.from) return null;
        if (act === 'hold') seg.ms = _cpMsOrDefault(ms, 800);
    } else if (act === 'swipe') {
        seg.from = val('from'); seg.to = val('to');
        seg.ms = _cpMsOrDefault(ms, 600);
        if (!seg.from || !seg.to) return null;
    } else if (act === 'multi') {
        if (fingers < 2 || fingers > 5) return null;
        seg.pairs = [];
        for (let i = 0; i < fingers; i++) {
            const a = val('pair' + i + 'a'), b = val('pair' + i + 'b');
            if (!a || !b) return null;
            seg.pairs.push([a, b]);
        }
        seg.ms = _cpMsOrDefault(ms, 300);
    } else return null;
    return seg;
}

function _cpBuildSeg() {
    const box = document.getElementById('cpFields');
    const patch = _cpReadFields((box && box._rows) || [], jobCustomAct, _cpFingerCount);
    if (!patch) {
        setStatus(jobCustomAct === 'multi' ? '⚠️ 请为每根手指选择起点和终点' : '⚠️ 请选择完整的动作坐标');
        return null;
    }
    const seg = Object.assign({ key: 'ga:custom', ga: 'custom' }, patch);
    if (typeof jobActionDslFields === 'function' && typeof JOB_CUSTOM_ACTION !== 'undefined') {
        Object.assign(seg, jobActionDslFields(JOB_CUSTOM_ACTION));
    }
    return seg;
}

function jobConfirmCustomPicker() {
    const t = jobTables[currentTable];
    if (!t) return;
    const seg = _cpBuildSeg();
    if (!seg) return;

    const board = jobIsBossBoard() ? boardLate : boardEarly;
    const which = jobGenTarget;
    const field = jobChainField(which, board);
    if (!Array.isArray(t[field])) t[field] = [];

    t[field].push(seg);
    // ★ 改数据 -> 重绘 -> 最后记录（§10.8-H）
    if (typeof jobRenderSeqChains === 'function') jobRenderSeqChains();
    jobSaveLocal();

    // 弹窗不关，可连续插入（与通用动作弹窗一致）
    const meta = JOB_CHAIN_META[which] || JOB_CHAIN_META.once;
    const used = t[field].filter(function (s) { return s && s.key === 'ga:custom'; }).length;
    const tip = document.getElementById('cpInserted');
    if (tip) tip.textContent = '✅ 已插入到「' + meta.label + '」（该链现有自定义动作 ' + used + ' 个）';
    setStatus('✅ 已插入「自定义动作·' + jobCustomSummary(seg) + '」-> ' + meta.label);
}

// ---- 事件绑定 ----
document.addEventListener('click', function (e) {
    if (e.target && e.target.id === 'customPicker') jobCloseCustomPicker();   // 点遮罩关
});
document.addEventListener('keydown', function (e) {
    const m = document.getElementById('customPicker');
    if (m && m.classList.contains('cp-open') && e.key === 'Escape') jobCloseCustomPicker();
});
document.addEventListener('DOMContentLoaded', function () {
    const bind = function (id, fn) {
        const el = document.getElementById(id);
        if (el) el.addEventListener('click', fn);
    };
    bind('cpClose', jobCloseCustomPicker);
    bind('cpCancel', jobCloseCustomPicker);
    bind('cpBack', function () {
        jobCloseCustomPicker();
        if (typeof jobOpenMoreList === 'function') jobOpenMoreList();
    });
    bind('cpOk', jobConfirmCustomPicker);
    bind('cpPrev', function () { jobCycleGenTarget(-1); jobRenderCustomTarget(); });
    bind('cpNext', function () { jobCycleGenTarget(1); jobRenderCustomTarget(); });
    const chain = document.getElementById('cpChain');
    if (chain) {
        chain.addEventListener('click', function () { jobCycleGenTarget(1); jobRenderCustomTarget(); });
        chain.addEventListener('contextmenu', function (e) {
            e.preventDefault();
            jobCycleGenTarget(-1); jobRenderCustomTarget();
        });
    }
});

// ============================================================
// ★ 内嵌版自定义动作编辑器（步骤设置 ⚙「调配参数」用）
//
//   jobRenderCustomCfgInto(box, st, onChange)
//     box      容器（#scParamsBody 里的一个 div）
//     st       链上那一步（初始值从它读：act/from/to/ms/pairs）
//     onChange 任何字段变化 -> onChange(patch)，patch = {act,from,to,ms,pairs}
//              （调用方负责整袋覆盖写回那一步 —— 直接改作业集，改完即生效）
//
//   手机沿用新建动作的 cp-* 控件，桌面保留紧凑的内联样式。
// ============================================================
function jobRenderCustomCfgInto(box, st, onChange) {
    if (!box) return;
    box.innerHTML = '';
    const coords = _jobCoordsCache || {};
    if (!Object.keys(coords).length) {
        return _cpLoadCoords(box, function () { return jobRenderCustomCfgInto(box, st, onChange); });
    }

    const touch = jobActionTouchUI();
    const state = {
        act: (st && st.act) || 'click',
        fingers: (st && Array.isArray(st.pairs) && st.pairs.length >= 2)
            ? Math.min(5, st.pairs.length) : 2,
    };

    // ---- 类型按钮行 ----
    const typeBar = document.createElement('div');
    if (touch) typeBar.className = 'cp-types';
    else typeBar.style.cssText = 'display:flex;gap:6px;margin-bottom:10px;';
    JOB_CUSTOM_TYPES.forEach(function (tp) {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = tp.name;
        const paint = function () {
            const on = (tp.id === state.act);
            if (touch) {
                b.className = 'cp-type' + (on ? ' on' : '');
                b.setAttribute('aria-pressed', String(on));
                return;
            }
            b.style.cssText = 'padding:4px 12px;border-radius:8px;font-size:12px;cursor:pointer;font-family:inherit;'
                + 'border:1px solid ' + (on ? '#7c3aed' : '#e2e8f0') + ';'
                + 'background:' + (on ? '#7c3aed' : '#fff') + ';'
                + 'color:' + (on ? '#fff' : '#475569') + ';';
        };
        paint();
        b.addEventListener('click', function () {
            state.act = tp.id;
            Array.prototype.forEach.call(typeBar.children, function (c) { c._repaint && c._repaint(); });
            renderFields();
            emit();
        });
        b._repaint = paint;
        typeBar.appendChild(b);
    });
    box.appendChild(typeBar);

    const fields = document.createElement('div');
    box.appendChild(fields);

    // ---- 行构建器（内联样式）----
    function coordRow(labelText, initVal) {
        if (touch) {
            const row = _cpCoordRow(labelText, coords, initVal);
            row._sel.addEventListener('change', emit);
            return row;
        }
        const row = document.createElement('div');
        row.style.cssText = 'display:flex;align-items:center;gap:8px;margin-bottom:8px;';
        const lb = document.createElement('span');
        lb.style.cssText = 'font-size:11px;color:#64748b;width:52px;flex:none;';
        lb.textContent = labelText;
        const sel = document.createElement('select');
        sel.style.cssText = 'flex:1;padding:4px 6px;border:1px solid #e2e8f0;border-radius:7px;font-size:12px;';
        Object.keys(coords).forEach(function (k) {
            const op = document.createElement('option');
            op.value = k; op.textContent = k;
            sel.appendChild(op);
        });
        if (initVal && !Object.prototype.hasOwnProperty.call(coords, initVal)) {
            // 旧作业集的键名可能已不在坐标表里，调时长时不能悄悄改成第一项。
            const missing = document.createElement('option');
            missing.value = initVal;
            missing.textContent = initVal + '（坐标缺失）';
            sel.appendChild(missing);
        }
        if (initVal) sel.value = initVal;
        const xy = document.createElement('span');
        xy.style.cssText = 'font-size:10px;color:#94a3b8;flex:none;min-width:62px;text-align:right;';
        const show = function () {
            const v = coords[sel.value];
            xy.textContent = (Array.isArray(v) && v.length >= 2) ? ('[' + v[0] + ',' + v[1] + ']') : '';
        };
        sel.addEventListener('change', function () { show(); emit(); });
        row.appendChild(lb); row.appendChild(sel); row.appendChild(xy);
        show();
        row._sel = sel;
        return row;
    }
    function msRow(labelText, initVal) {
        if (touch) {
            const row = _cpMsRow(labelText, _cpMsOrDefault(initVal, 600));
            row._inp.addEventListener('change', emit);
            return row;
        }
        const row = document.createElement('div');
        row.style.cssText = 'display:flex;align-items:center;gap:8px;margin-bottom:8px;';
        const lb = document.createElement('span');
        lb.style.cssText = 'font-size:11px;color:#64748b;width:52px;flex:none;';
        lb.textContent = labelText;
        const inp = document.createElement('input');
        inp.type = 'number'; inp.min = '0'; inp.step = '10';
        inp.style.cssText = 'width:90px;padding:4px 6px;border:1px solid #e2e8f0;border-radius:7px;font-size:12px;';
        // ★ 不设 max：这一步的时长**没有上限**（2026-12-12 用户明确要求）。
        //   以前这里漏了 max（独立弹窗设了 600000）—— 两套规矩，现在统一为「都没有上限」。
        //   ★ 也不能写 `initVal || 600`：0（瞬滑）会被 || 吃成 600。
        inp.value = String(_cpMsOrDefault(initVal, 600));
        inp.addEventListener('change', emit);
        const un = document.createElement('span');
        un.style.cssText = 'font-size:10px;color:#94a3b8;';
        un.textContent = 'ms';
        row.appendChild(lb); row.appendChild(inp); row.appendChild(un);
        row._inp = inp;
        return row;
    }
    function tipRow(text) {
        const d = document.createElement('div');
        if (touch) d.className = 'cp-tip';
        else d.style.cssText = 'font-size:10px;color:#94a3b8;margin:2px 0 8px;';
        d.textContent = text;
        return d;
    }

    let rows = [];
    function renderFields() {
        fields.innerHTML = '';
        rows = [];
        const duration = def => st && st.act === state.act ? jobCustomMsValue(st) : jobStepMsValue(st && st.ms, def);
        const tp = JOB_CUSTOM_TYPES.filter(function (t) { return t.id === state.act; })[0];
        if (tp && tp.tip) fields.appendChild(tipRow(tp.tip));

        if (state.act === 'click' || state.act === 'hold') {
            const r = coordRow('坐标', st && st.from);
            fields.appendChild(r);
            rows.push({ role: 'from', row: r });
            if (state.act === 'hold') {
                const mr = msRow('长按时间', duration(800));
                fields.appendChild(mr);
                rows.push({ role: 'ms', row: mr });
            }
        } else if (state.act === 'swipe') {
            const r1 = coordRow('起点', st && st.from);
            const r2 = coordRow('终点', st && st.to);
            fields.appendChild(r1); fields.appendChild(r2);
            rows.push({ role: 'from', row: r1 }, { role: 'to', row: r2 });
            const mr = msRow('滑动时长', duration(600));
            fields.appendChild(mr);
            rows.push({ role: 'ms', row: mr });
        } else if (state.act === 'multi') {
            const ctl = document.createElement('div');
            if (touch) ctl.className = 'cp-finger-ctl';
            else ctl.style.cssText = 'display:flex;align-items:center;gap:10px;margin-bottom:8px;';
            const lb = document.createElement('span');
            if (touch) lb.className = 'cp-row-label';
            else lb.style.cssText = 'font-size:11px;color:#64748b;width:52px;flex:none;';
            lb.textContent = '手指数';
            const minus = document.createElement('button');
            minus.type = 'button'; minus.textContent = '−';
            const num = document.createElement('span');
            if (touch) num.className = 'cp-finger-n';
            else num.style.cssText = 'font-size:13px;font-weight:700;color:#7c3aed;min-width:40px;text-align:center;';
            const plus = document.createElement('button');
            plus.type = 'button'; plus.textContent = '＋';
            [minus, plus].forEach(function (b) {
                if (touch) b.className = 'cp-finger-btn';
                else b.style.cssText = 'width:24px;height:24px;border:1px solid #e2e8f0;border-radius:6px;background:#fff;cursor:pointer;';
            });
            num.textContent = state.fingers + ' 指';
            minus.addEventListener('click', function () {
                if (state.fingers > 2) { state.fingers--; renderFields(); emit(); }
            });
            plus.addEventListener('click', function () {
                if (state.fingers < 5) { state.fingers++; renderFields(); emit(); }
            });
            ctl.appendChild(lb); ctl.appendChild(minus); ctl.appendChild(num); ctl.appendChild(plus);
            fields.appendChild(ctl);

            for (let i = 0; i < state.fingers; i++) {
                const initP = (st && Array.isArray(st.pairs) && st.pairs[i]) || [];
                const r1 = coordRow('指' + (i + 1) + '起', initP[0]);
                const r2 = coordRow('指' + (i + 1) + '终', initP[1]);
                fields.appendChild(r1); fields.appendChild(r2);
                rows.push({ role: 'pair' + i + 'a', row: r1 }, { role: 'pair' + i + 'b', row: r2 });
            }
            const mr = msRow('滑动时长', duration(300));
            fields.appendChild(mr);
            rows.push({ role: 'ms', row: mr });
        }
    }

    // 缺坐标时不覆盖原来有效的动作。
    function emit() {
        const patch = _cpReadFields(rows, state.act, state.fingers);
        if (!patch) return;
        // 27b 保存后会换步骤对象。后续重绘从本次编辑值读取，不再拿初始快照覆盖。
        st = patch;
        if (typeof onChange === 'function') onChange(patch);
    }

    renderFields();
}
