// 27b-jobset-stepcfg.js —— 原 27-jobset-board.js 第 1104~1624 行：步骤参数弹窗 + 拖拽接线 + ↑↓移一位 + 棋盘缩放
// ★ 拆分只搬代码、不改逻辑（2026-11-02）。所有文件共享全局作用域，
//   按数字前缀顺序加载；映射表见 HANDOFF §1「作业集编辑器文件结构」。

let _stepCfgCtx = null;   // { which, st } —— 弹窗服务的那一步

// ★ 缺省滑动时长 = 固定常量 80ms（24 的 JOB_SWIPE_MS_DEFAULT）。
//   每个滑动步骤自己的时长存在段上的 ms 里（每步独立），没设置才回落这里。
//   ★ 作业集级「总水阀」（jobMeta.swipeMs）已删除（2026-12-06 用户判定它是
//     错误设计）——不要再读 jobMeta，别再给它开任何入口。
function jobGetSwipeMs() {
    return JOB_SWIPE_MS_DEFAULT;
}

// 这一步的滑动时长（段上 ms 优先；空值/未设置时用缺省值）
//   ★ 2026-12-12：**不夹上限**（用户明确要求「所有要填的都没有上限，下限为 0」）。
//     以前这里 Math.min(5000, ...) 把 6000 变成 5000 —— 块上与块上 chip 两套口径。
//     0 是合法的「瞬滑」，只有 null（没设置）才回落缺省 80。
//   ⚠️ 后端 compile.py / dsl.py 仍在写入端做兜底夹取（那一层不动），前端不再抢先夹。
function jobStepSwipeMsOf(st) {
    const v = (typeof jobMsValue === 'function') ? jobMsValue(st && st.ms) : null;
    return (v === null) ? jobGetSwipeMs() : Math.floor(v);
}

// 一级「调配参数」的说明文字：按这一步**实际**有的参数写。
//   ★ 以前这里是一句固定文案（「修改默认滑动时长 / 动作间隔（作用于整个作业集）」），
//     对「点击格子」说有滑动时长、对「等待」说有连击 —— 用户正在看的那一步
//     根本没有这些项，自然以为「显示不全 / 说了却不给改」。
function jobStepCfgParamsDesc(st) {
    const kind = jobStepCfgKind(st);
    if (st && (st.key === 'ga:wave' || st.key === 'ga:timed_wave')) return '设置普通连击，或按指定频率和时长点波';
    if (kind === 'wait') return '改这一步的等待毫秒（也可以直接在块上改）';
    if (kind === 'form') return '改这一步的槽位 / 次数 / 连击间隔';
    if (kind === 'custom') return '改这一步的类型 / 坐标 / 时长 / 连击';
    if (kind === 'missile') return '改这一步的连击 / 滑飞弹滑动时长';
    if (kind === 'bean') return '改这一步的连击 / 5 指滑动时长';
    if (kind === 'clickish') return '改这一步的连击次数 / 连击间隔（点击没有滑动时长）';
    return '改这一步的连击 / 滑动时长（只影响这一步）';
}

// 这一步的「调配参数」该显示什么
//   form      = 切换形态 -> 槽位 + 次数
//   wait      = 等待节点 -> 等待毫秒（等待是时长不是动作，不给连击）
//   bean      = 捡豆 -> 连击 + **5 指滑动时长**（2026-12-12：原来这 5 指时长写死 100ms）
//   clickish  = 点击类（点波/加速/自定义点击/点击格子）-> 连击次数
//   swipeable = 滑动类（植物/喂豆/铲子/拖拽神器/自定义滑动/长按/多指）
//               -> 连击次数 + **这一步自己的**滑动时长
//   ★ 连击是所有动作通用的（×N = 这个动作连做 N 次）；动作间隔固定 0.1s，不开放调整。
function jobStepCfgKind(st) {
    if (!st) return 'swipeable';
    if (st.kind === 'wait') return 'wait';
    const ga = jobGenericActionOfKey(st.key);
    if (ga) {
        if (ga.id === 'form') return 'form';
        if (ga.id === 'custom') return 'custom';   // 自定义动作：专属参数编辑器（类型/坐标/时长）
        if (ga.id === 'missile') return 'missile'; // 滑飞弹：连击 + 独立滑动时长（默认 10ms）
        if (ga.id === 'bean') return 'bean';       // 捡豆：连击 + 5 指滑动时长（默认 300ms）
        return 'clickish';    // 点波/加速 都是单击
    }
    const act = (typeof jobBoardActionOfKey === 'function') ? jobBoardActionOfKey(st.key) : null;
    if (act && act.dslType === 'tap') return 'clickish';
    return 'swipeable';
}

// 把参数写回那一步（按身份定位，st 的引用可能已过期）
//   replaceKeys：先整袋删掉这些键再 assign —— 自定义动作换类型时
//   旧的 from/to/pairs/ms 不能残留（点击换滑动后 pairs 还在就出鬼了）。
function jobStepCfgSave(patch, replaceKeys) {
    const ctx = _stepCfgCtx;
    const t = jobTables[currentTable];
    if (!ctx || !t) return;
    const board = jobCurrentBoard();
    const steps = jobResolveSteps(t, ctx.which, board);
    let i = steps.indexOf(ctx.st);
    if (i === -1) i = jobFindStepByIdentity(steps, ctx.st);
    if (i === -1) return;
    if (Array.isArray(replaceKeys)) {
        replaceKeys.forEach(function (k) { delete steps[i][k]; });
    }
    Object.keys(patch).forEach(function (k) { if (patch[k] === undefined) delete patch[k]; });
    Object.assign(steps[i], patch);
    _stepCfgCtx.st = steps[i];          // 换成新引用，连续调参不失效
    jobStoreSteps(t, ctx.which, board, steps);
    jobAfterChainChange(t, ctx.which, null);
}

// 手机参数页在手边保留“完成”，修改仍由各字段原有的 change 事件提交。
function jobTouchStepDone(show) {
    const modal = document.getElementById('stepCfgModal');
    if (!modal || !jobActionTouchUI()) return;
    const foot = modal.querySelector('.sc-foot');
    if (!foot) return;
    if (!foot._done && show) {
        const done = document.createElement('button');
        done.type = 'button';
        done.className = 'm-sc-done';
        done.textContent = '完成';
        done.addEventListener('click', jobCloseStepCfg);
        foot.appendChild(done);
        foot._done = done;
    }
    if (foot._done) foot._done.hidden = !show;
}

// 弹窗无参调用；行内传入容器和草稿上下文，写回、撤销均由草稿管理。
function jobRenderStepCfgParams(box, ctx) {
    const inline = !!ctx;
    if (!inline) {
        box = document.getElementById('scParamsBody');
        ctx = _stepCfgCtx;
    }
    if (!box || !ctx) return;
    const save = inline ? (patch, keys) => ctx.save(patch, keys) : jobStepCfgSave;
    if (!inline) jobTouchStepDone(true);
    box.innerHTML = '';
    const kind = jobStepCfgKind(ctx.st);

    const mkRow = function (label, unit) {
        const row = document.createElement('div');
        row.className = 'sc-row';
        const lb = document.createElement('span');
        lb.className = 'sc-row-label';
        lb.textContent = label;
        const inp = document.createElement('input');
        inp.type = 'number';
        inp.className = 'sc-input';
        inp.setAttribute('aria-label', label);
        if (jobActionTouchUI()) {
            inp.inputMode = 'numeric';
            inp.enterKeyHint = 'done';
        }
        const un = document.createElement('span');
        un.className = 'sc-unit';
        un.textContent = unit || '';
        row.appendChild(lb); row.appendChild(inp); row.appendChild(un);
        box.appendChild(row);
        return inp;
    };
    const mkTip = function (text, showInline = false) {
        if (inline && !showInline) return;
        const tip = document.createElement('div');
        tip.className = 'sc-tip';
        tip.textContent = text;
        box.appendChild(tip);
        return tip;
    };
    // max 传 Infinity = **没有上限**（2026-12-12「所有要填的都没有上限」）：
    //   不设 input 的 max 属性（设成 "Infinity" 不是合法数值，浏览器也一样忽略，但别写它）。
    const bindInt = function (inp, min, max, def, apply, msg) {
        inp.min = String(min); inp.step = '1';
        if (Number.isFinite(max)) inp.max = String(max); else inp.removeAttribute('max');
        inp.value = def;
        inp.addEventListener('change', function () {
            let v = parseInt(this.value, 10);
            if (inline && !Number.isFinite(v)) {
                this.value = def;
                return;
            }
            if (!Number.isFinite(v)) v = def;
            // ★ 下限夹到 min；clamp 后再判断 —— 以前 v<min 时回落 def，批量模式的 def
            //   可能是 ''（各步不同），回落成空串就既不是数字也不在区间里。
            if (Number.isFinite(v)) v = Math.max(min, v);
            if (Number.isFinite(max) && v > max) v = max;
            this.value = v;
            if (inline) def = v;
            apply(v);
            if (!inline && msg) setStatus(msg(v));
        });
    };
    // ★ 「连击参与识别」勾选项：默认勾（展开式连击，每个动作都计入识别节奏）；
    //   取消勾 = 原子连击（DSL 原生 *n，整体 1 个动作，中途不被识别打断）。
    //   行尾的 ? 点击展开说明。
    const mkComboWatch = function (st) {
        const row = document.createElement('div');
        row.className = 'sc-row';
        const lb = document.createElement('span');
        lb.className = 'sc-row-label';
        lb.textContent = '连击参与识别';
        const inp = document.createElement('input');
        inp.type = 'checkbox';
        inp.setAttribute('aria-label', lb.textContent);
        inp.checked = st.comboWatch !== false;
        const q = document.createElement('span');
        q.className = 'sc-help';
        q.textContent = '？';
        q.title = '点我看说明';
        row.appendChild(lb); row.appendChild(inp); row.appendChild(q);
        box.appendChild(row);
        const tip = document.createElement('div');
        tip.className = 'sc-tip';
        tip.style.display = 'none';
        tip.textContent = '启用该选项，连击默认参与识别，防止结算时一直卡住，但是执行动作速度会变慢';
        box.appendChild(tip);
        q.addEventListener('click', function () {
            tip.style.display = (tip.style.display === 'none') ? '' : 'none';
        });
        inp.addEventListener('change', function () {
            save({ comboWatch: this.checked ? undefined : false }, ['comboWatch']);
            if (!inline) setStatus(this.checked
                ? '⚙ 连击参与识别 = 开（可被结算/失败识别打断）'
                : '⚙ 连击参与识别 = 关（原子连击，中途不识别）');
        });
    };

    // ★ 批量模式（多选后点工具栏「⚙ 批量参数」）：渲染连击三件套（+ 滑动时长），
    //   改一次统一写到所有勾选的步骤上（每步各自存，不是共用）。
    if (Array.isArray(ctx.bulk)) {
        jobRenderBulkParams(box, mkRow, mkTip, bindInt, inline ? ctx : null);
        return;
    }

    const waveKey = ctx.st.key;
    if (waveKey === 'ga:wave' || waveKey === 'ga:timed_wave') {
        const label = document.createElement('label');
        label.className = 'sc-row';
        const timed = document.createElement('input');
        timed.type = 'checkbox';
        timed.setAttribute('aria-label', '定时点波');
        timed.checked = waveKey === 'ga:timed_wave';
        label.appendChild(timed);
        label.appendChild(document.createTextNode('定时点波'));
        box.appendChild(label);
        timed.addEventListener('change', function () {
            // 运行端优先执行快照。只改 key 会让定时点波仍然只点一次，反向切换同理。
            const patch = { key: this.checked ? 'ga:timed_wave' : 'ga:wave' };
            const ga = jobGenericActionOfKey(patch.key);
            if (this.checked) jobApplyParamsToSeg(patch, ga, ctx.st);
            if (typeof jobActionDslFields === 'function') Object.assign(patch, jobActionDslFields(ga));
            save(patch, typeof JOB_DSL_FIELDS !== 'undefined' ? JOB_DSL_FIELDS : []);
            if (inline) jobRenderStepCfgParams(box, ctx);
            else jobRenderStepCfgParams();
        });
        if (timed.checked) {
            JOB_TIMED_WAVE_ACTION.params.forEach(function (p) {
                // ★ 2026-12-12（第 6 条）：cps / waveMs 不再夹上限 —— 手写 cps:500
                //   一打开弹窗就被改成 100，用户只是「看了看」数据就被改了。
                //   参数声明里的 max 缺省 = 无上限（见 24-jobset-fields.js 的 jobClampParam）。
                const value = jobParamValue(ctx.st, p);
                bindInt(mkRow(p.label, p.suffix.trim()), p.min, Infinity, value, function (v) {
                    save({ [p.key]: v });
                    tip.textContent = hint();
                });
            });
            const hint = () => jobTimedWaveWarning(ctx.st) || '1000 ms = 1 秒。实际频率取决于模拟器响应速度。';
            const tip = mkTip(hint(), true);
            return;
        }
    }

    if (kind === 'custom') {
        // ★ 自定义动作：类型/坐标/时长/手指数 全部可改，改完即时覆盖写回这一步
        const host = document.createElement('div');
        box.appendChild(host);
        if (typeof jobRenderCustomCfgInto === 'function') {
            jobRenderCustomCfgInto(host, ctx.st, function (patch) {
                save(patch, ['act', 'from', 'to', 'pairs', 'ms']);
            });
        }
        // 连击（所有动作通用）
        const st = ctx.st;
        bindInt(mkRow('连击次数', '次'), 1, JOB_TIMES_MAX,
            jobStepTimesValue(st),
            function (v) { save({ times: v }); },
            function (v) { return '⚙ 连击次数 = ' + v; });
        bindInt(mkRow('连击间隔', 'ms'), 0, Infinity,
            jobStepMsValue(st.comboMs, 0),
            function (v) { save({ comboMs: v }); },
            function (v) { return '⚙ 连击间隔 = ' + v + 'ms'; });
        mkComboWatch(st);
        mkTip('类型/坐标/时长改完即时生效（直接覆盖这一步的参数）；连击 1~9999，块上显示 ×N；连击间隔 0 = 紧挨着连做。');
    } else if (kind === 'form') {
        const st = ctx.st;
        // ★ 2026-12-12：槽位不再夹到 8（第 5 条：手写 slot:99 一打开弹窗就被改成 8）。
        //   越界由 agent 端判定（dsl.py form_point 越界返回 None = 不点错位置），
        //   编辑器只照实显示用户的数，不再"偷改"数据。
        bindInt(mkRow('槽位', '槽'), 1, Infinity,
            jobStepTimesValue({ times: st.slot }),
            function (v) { save({ slot: v }); },
            function (v) { return '⚙ 切换形态槽位 = ' + v; });
        bindInt(mkRow('次数', '次'), 1, JOB_TIMES_MAX,
            jobStepTimesValue(st),
            function (v) { save({ times: v }); },
            function (v) { return '⚙ 切换形态次数 = ' + v; });
        bindInt(mkRow('连击间隔', 'ms'), 0, Infinity,
            jobStepMsValue(st.comboMs, 0),
            function (v) { save({ comboMs: v }); },
            function (v) { return '⚙ 连击间隔 = ' + v + 'ms'; });
        mkComboWatch(st);
        mkTip('只作用于这一步；块上会显示「槽N 丨 N次」；连击间隔 0 = 紧挨着连点。');
    } else if (kind === 'bean') {
        // ★ 捡豆：5 根手指同时滑 5 条阳光线，这 5 条的时长是**同一个值**。
        //   2026-12-12 用户要求「捡豆也要能调滑动速度」—— 以前这个值写死在 dsl.py
        //   的 GENERIC_BEAN_MS 里（100ms），前端完全看不到也改不了。
        //   现在存段上的 ms，缺省 300ms（用户指定的默认）。0 合法 = 瞬滑。
        const st = ctx.st;
        bindInt(mkRow('连击次数', '次'), 1, JOB_TIMES_MAX,
            jobStepTimesValue(st),
            function (v) { save({ times: v }); },
            function (v) { return '⚙ 连击次数 = ' + v; });
        bindInt(mkRow('连击间隔', 'ms'), 0, Infinity,
            jobStepMsValue(st.comboMs, 0),
            function (v) { save({ comboMs: v }); },
            function (v) { return '⚙ 连击间隔 = ' + v + 'ms'; });
        bindInt(mkRow('滑动时长', 'ms'), 0, Infinity,
            jobStepMsValue(st.ms, JOB_BEAN_MS_DEFAULT),
            function (v) { save({ ms: v }); },
            function (v) { return '⚙ 捡豆滑动时长 = ' + v + 'ms'; });
        mkComboWatch(st);
        mkTip('5 根手指同时滑动，这个时长对 5 条阳光线一起生效；0 = 瞬滑。');
    } else if (kind === 'missile') {
        // ★ 滑飞弹：连击三件套 + 独立滑动时长（默认 10ms，0 = 瞬滑）。
        //   ★ st.ms 缺省要回落 10，但 0 是合法值（瞬滑）——不能用 || 10 兜底。
        const st = ctx.st;
        bindInt(mkRow('连击次数', '次'), 1, JOB_TIMES_MAX,
            jobStepTimesValue(st, 20),
            function (v) { save({ times: v }); },
            function (v) { return '⚙ 连击次数 = ' + v; });
        bindInt(mkRow('连击间隔', 'ms'), 0, Infinity,
            jobStepMsValue(st.comboMs, 0),
            function (v) { save({ comboMs: v }); },
            function (v) { return '⚙ 连击间隔 = ' + v + 'ms'; });
        mkComboWatch(st);
        // 滑飞弹自己的缺省是 10ms（不是滑动的 80）；空值当「没设置」-> 10，绝不是 0。
        // ★ 2026-12-12：不再夹 5000（时长没有上限）。
        bindInt(mkRow('滑动时长', 'ms'), 0, Infinity,
            jobStepMsValue(st.ms, 10),
            function (v) { save({ ms: v }); },
            function (v) { return '⚙ 滑飞弹滑动时长 = ' + v + 'ms'; });
        mkTip('只作用于这一步；滑飞弹的时长独立于其它滑动，0 = 瞬滑；连击间隔 0 = 紧挨着连做。');
    } else if (kind === 'wait') {
        const st = ctx.st;
        // ★ 2026-12-12：等待时长**没有上限**（用户要求「所有要填的都没有上限，下限为 0」），
        //   所以 max 传 Infinity（= 不给输入框设 max 属性）。
        //   下限仍是 JOB_WAIT_MS_MIN = 1 —— 0ms 等待在 agent 端 _dsl_seconds 里被当成 1 秒
        //   （dsl.py:401「非法 / <=0 / 缺失一律按 1 秒」），所以 0 存进去就是「块上写 0、
        //   实际跑 1 秒」。块上（27c）用同一个换算口 + 同样的 min，两边不再一个显 0 一个显 1000。
        bindInt(mkRow('等待时长', 'ms'), JOB_WAIT_MS_MIN, Infinity,
            jobWaitMsValue(st.ms),
            function (v) { save({ ms: v }); },
            function (v) { return '⚙ 等待 = ' + v + 'ms'; });
        mkTip('只作用于这一个等待节点。');
    } else {
        // ★ 连击是所有动作通用的（点击类/滑动类都有）：这个动作连做 N 次
        const st = ctx.st;
        bindInt(mkRow('连击次数', '次'), 1, JOB_TIMES_MAX,
            jobStepTimesValue(st),
            function (v) { save({ times: v }); },
            function (v) { return '⚙ 连击次数 = ' + v; });
        bindInt(mkRow('连击间隔', 'ms'), 0, Infinity,
            jobStepMsValue(st.comboMs, 0),
            function (v) { save({ comboMs: v }); },
            function (v) { return '⚙ 连击间隔 = ' + v + 'ms'; });
        mkComboWatch(st);
        if (kind === 'swipeable') {
            // ★ 滑动时长只写这一步（段上的 ms）；作业集级「总水阀」已删（2026-12-06）。
            // ★ 2026-12-12：不再夹 5000（第 3 条：块上写 6000ms、弹窗却显示 5000）。
            bindInt(mkRow('滑动时长', 'ms'), 0, Infinity, jobStepSwipeMsOf(st),
                function (v) { save({ ms: v }); },
                function (v) { return '⚙ 滑动时长 = ' + v + 'ms（只作用于这一步）'; });
            mkTip('只作用于这一步（没改过时用缺省 ' + jobGetSwipeMs() + 'ms）；0 = 瞬滑。'
                + '连击也只作用于这一步（块上显示 ×N）；动作间隔固定 0.1s，不可调。');
        } else {
            mkTip('只作用于这一步；块上会显示 ×N。');
        }
    }
}

// label：这一步在链上的显示名（如「槽3：仙人掌」）—— 只用来把标题写清楚，
//        让人一眼确认「改的是哪一步」，不参与任何保存逻辑。
// ============================================================
// ★ 批量调参（2026-12-03）：多选后从「已勾选」工具栏进
// ------------------------------------------------------------
//   勾选本身就是现成的多选入口（勾选框 / Shift 范围选），这里只复用它：
//     · 收集勾选的步骤（等待节点除外：它没有连击 / 滑动）；
//     · 弹窗渲染「连击次数 / 连击间隔 / 连击参与识别」，勾选里含滑动步骤时
//       再加一行「滑动时长」；改一次写回所有勾选步骤（每步各自存，不是共用）；
//     · 只动当前正在编辑的棋盘（与拖动 / 多选语义一致），不碰另一侧的链。
// ============================================================
function jobBulkStepsList() {
    const t = jobTables[currentTable];
    const board = jobCurrentBoard();
    const out = [];
    if (!t) return out;
    ['once', 'loop', 'end'].forEach(function (w) {
        jobResolveSteps(t, w, board).forEach(function (st) {
            if (!st || st.kind === 'wait' || st.key === 'ga:timed_wave') return;
            if (!jobIsPicked(w, st)) return;
            out.push({ which: w, st: st });
        });
    });
    return out;
}

// 批量写一个字段（key: times / comboMs / ms / comboWatch）
//   ms 只给「有滑动」的步骤；comboWatch=undefined 表示删掉字段（恢复默认参与识别）
function jobBulkSetField(key, value) {
    const ctx = _stepCfgCtx;
    if (!ctx || !Array.isArray(ctx.bulk) || !ctx.bulk.length) return 0;
    const t = jobTables[currentTable];
    const board = jobCurrentBoard();
    if (!t) return 0;
    const byWhich = {};
    ctx.bulk.forEach(function (e) {
        if (!e || !e.st) return;
        (byWhich[e.which] = byWhich[e.which] || []).push(e.st);
    });
    let n = 0;
    const remap = [];   // 改参数会让 jobStepId 变（通用动作的 id 含参数）——勾选要跟着搬
    Object.keys(byWhich).forEach(function (w) {
        const steps = jobResolveSteps(t, w, board);
        byWhich[w].forEach(function (src) {
            // ★ 改参数会改 jobStepId，所以必须按「不含参数的身份」定位自己
            const i = jobFindStepByIdentity(steps, src);
            if (i === -1) return;
            const st = steps[i];
            if (key === 'ms' && !jobSegNeedsSwipeMs(st.key)) return;
            const beforeId = jobPickId(w, st);
            if (key === 'comboWatch') {
                if (value === undefined) delete st.comboWatch;
                else st.comboWatch = !!value;
            } else {
                st[key] = value;
            }
            const afterId = jobPickId(w, st);
            if (afterId !== beforeId) remap.push([beforeId, afterId]);
            n++;
        });
        jobStoreSteps(t, w, board, steps);
    });
    if (!n) return 0;
    // ★ 通用动作的 id 含参数（times / comboMs / ms）：批量改完把勾选迁到新 id，
    //   否则重绘后勾选全部消失，想接着调第二项就没了。
    if (remap.length && jobSeqSel) {
        remap.forEach(function (p) {
            if (jobSeqSel[p[0]]) { delete jobSeqSel[p[0]]; jobSeqSel[p[1]] = true; }
        });
    }
    if (remap.length && typeof _jobLastPick !== 'undefined' && _jobLastPick) {
        remap.forEach(function (p) { if (_jobLastPick.id === p[0]) _jobLastPick.id = p[1]; });
    }
    // 刷新上下文里的步骤引用（重新解析后的对象），连续调参不会改到旧对象
    ctx.bulk = jobBulkStepsList();
    ctx.st = ctx.bulk.length ? ctx.bulk[0].st : null;
    jobRenderSeqChains();
    jobSaveLocal();          // 数据 → 重绘 → 最后记录（§10.7-A）
    return n;
}

// 批量模式下的二级内容：连击三件套（+ 有滑动时的滑动时长）
function jobRenderBulkParams(box, mkRow, mkTip, bindInt, inlineCtx) {
    const bulk = (inlineCtx || _stepCfgCtx).bulk || [];
    const setField = inlineCtx ? (key, value) => inlineCtx.setField(key, value) : jobBulkSetField;
    const swipeBulk = bulk.filter(function (e) { return jobSegNeedsSwipeMs(e.st.key); });
    const st0 = bulk.length ? bulk[0].st : null;
    // 行内多选的值不一致时留空，避免把第一步的值误认为共同值。
    let mixed = false;
    const initial = function (input, read) {
        const value = read(st0);
        if (inlineCtx && bulk.some(e => read(e.st) !== value)) {
            mixed = true;
            input.placeholder = '多个值';
            return '';
        }
        return value;
    };

    // 连击次数（所有非等待步骤通用）
    const times = mkRow('连击次数', '次');
    bindInt(times, 1, JOB_TIMES_MAX,
        initial(times, st => jobStepTimesValue(st, inlineCtx && st?.key === 'ga:missile' ? 20 : 1)),
        function (v) { setField('times', v); },
        function (v) { return '⚙ 已把 ' + bulk.length + ' 步的连击次数设为 ' + v; });

    // 连击间隔
    const combo = mkRow('连击间隔', 'ms');
    bindInt(combo, 0, Infinity,
        initial(combo, st => jobStepMsValue(st && st.comboMs, 0)),
        function (v) { setField('comboMs', v); },
        function (v) { return '⚙ 已把 ' + bulk.length + ' 步的连击间隔设为 ' + v + 'ms'; });

    // 连击参与识别（checkbox；全部为开才勾，任一关就不勾）
    const watchAll = bulk.every(function (e) { return e.st.comboWatch !== false; });
    const row = document.createElement('div');
    row.className = 'sc-row';
    const lb = document.createElement('span');
    lb.className = 'sc-row-label';
    lb.textContent = '连击参与识别';
    const inp = document.createElement('input');
    inp.type = 'checkbox';
    inp.setAttribute('aria-label', lb.textContent);
    inp.checked = watchAll;
    if (inlineCtx) inp.indeterminate = !watchAll && bulk.some(e => e.st.comboWatch !== false);
    const q = document.createElement('span');
    q.className = 'sc-help';
    q.textContent = '？';
    q.title = '点我看说明';
    row.appendChild(lb); row.appendChild(inp); row.appendChild(q);
    box.appendChild(row);
    const wTip = document.createElement('div');
    wTip.className = 'sc-tip';
    wTip.style.display = 'none';
    wTip.textContent = '启用该选项，连击默认参与识别，防止结算时一直卡住，但是执行动作速度会变慢';
    box.appendChild(wTip);
    q.addEventListener('click', function () {
        wTip.style.display = (wTip.style.display === 'none') ? '' : 'none';
    });
    inp.addEventListener('change', function () {
        setField('comboWatch', this.checked ? undefined : false);
        if (!inlineCtx) setStatus(this.checked
            ? '⚙ 已把 ' + bulk.length + ' 步设为「连击参与识别」'
            : '⚙ 已把 ' + bulk.length + ' 步设为「原子连击（不识别）」');
    });

    // 滑动时长（只有勾选里含滑动步骤时才出现）
    //   ★ 2026-12-12（第 4 条）：各步原值不同时，输入框显示**输入框是空的**，
    //     placeholder 写真实情况，绝不再拿「缺省 80ms」冒充某一步的值 ——
    //     看到 80 的人会以为三步都是 80，随手动一下就把三步统一了。
    if (swipeBulk.length) {
        const vals = swipeBulk.map(function (e) { return jobStepSwipeMsOf(e.st); });
        const same = vals.every(function (v) { return v === vals[0]; });
        const row = mkRow('滑动时长', 'ms');
        bindInt(row, 0, Infinity, same ? vals[0] : '',
            function (v) { setField('ms', v); },
            function (v) { return '⚙ 已把 ' + swipeBulk.length + ' 步的滑动时长设为 ' + v + 'ms'; });
        if (!same) {
            mixed = true;
            row.value = '';
            row.placeholder = inlineCtx ? '多个值' : '不同（' + vals.join(' / ') + '）';
            // 把「各步当前值不同」写清楚 —— 以前那句提示写的是「按第一步显示」，
            // 而代码显示的是缺省 80，提示语和代码本身就对不上。
            mkTip('滑动时长：这 ' + swipeBulk.length + ' 步现在分别是 '
                + vals.join(' / ') + ' ms，所以框里空着 —— 不改就保持原样。');
        }
    }

    if (inlineCtx) {
        if (mixed) mkTip('“多个值”表示所选动作的参数不同，留空会保留各自原值。', true);
        return;
    }

    mkTip('会同时改这 ' + bulk.length + ' 步（等待和定时点波已排除'
        + (swipeBulk.length < bulk.length ? '；点击格子没有滑动，只吃连击' : '')
        + '）。只有填了数的那几行才会统一写回，没填的保持各步原值。'
        + (swipeBulk.length ? '滑动 0 = 瞬滑。' : ''));

    // ★ 桌面端打开即聚焦并全选第一个输入框：点「⚙ 批量参数」后直接敲数字。
    //   手机端不自动聚焦（会弹软键盘挡住弹窗）。
    const isMobile = document.body && document.body.classList
        && document.body.classList.contains('m-app');
    if (!isMobile && box && typeof box.querySelector === 'function') {
        const first = box.querySelector('.sc-input');
        if (first && typeof first.focus === 'function') {
            try { first.focus(); if (first.select) first.select(); } catch (e) { }
        }
    }
}

// 打开批量弹窗（从「已勾选」工具栏的「⚙ 批量参数」进来）
function jobOpenBulkParams() {
    const bulk = jobBulkStepsList();
    if (!bulk.length) {
        setStatus('⚠️ 勾选里没有可调参数的步骤（等待和定时点波没有连击 / 滑动）');
        return;
    }
    const modal = document.getElementById('stepCfgModal');
    if (!modal) return;
    _stepCfgCtx = { which: bulk[0].which, st: bulk[0].st, bulk: bulk };
    const title = document.getElementById('scTitle');
    if (title) title.textContent = '批量参数 · 已勾选 ' + bulk.length + ' 步';
    const desc = document.getElementById('scOptParamsDesc');
    if (desc) desc.textContent = '一次改完所有勾选的步骤（连击 / 滑动时长）';
    jobRenderStepCfgParams();
    const c = document.getElementById('scChoices'), p = document.getElementById('scParams');
    const b = document.getElementById('scBack');
    if (c) c.style.display = 'none';
    if (p) p.style.display = '';
    if (b) b.style.display = 'none';   // 批量没有一级，用 ✕ / Esc 关闭
    modal.classList.add('sc-open');
    if (p && jobActionTouchUI()) p.scrollTop = 0;
}

function jobOpenStepCfg(which, st, label) {
    const modal = document.getElementById('stepCfgModal');
    if (!modal) return;
    _stepCfgCtx = { which: which, st: st };
    // ★ 标题 / 一级说明按「当前这一步」写（固定文案会写错参数项，见 jobStepCfgParamsDesc）
    const title = document.getElementById('scTitle');
    if (title) title.textContent = label ? ('步骤设置 · ' + label) : '步骤设置';
    const desc = document.getElementById('scOptParamsDesc');
    if (desc) desc.textContent = jobStepCfgParamsDesc(st);
    // 回到一级
    jobTouchStepDone(false);
    const c = document.getElementById('scChoices'), p = document.getElementById('scParams');
    const b = document.getElementById('scBack');
    if (c) c.style.display = '';
    if (p) p.style.display = 'none';
    if (b) b.style.display = 'none';
    modal.classList.add('sc-open');
}

function jobCloseStepCfg() {
    const modal = document.getElementById('stepCfgModal');
    if (modal) modal.classList.remove('sc-open');
    _stepCfgCtx = null;
}

// 安卓键盘弹出后，固定在底部的“确认”可能挡住输入框。只滚动当前编辑区，保留背景位置。
function jobRevealActionInput() {
    const input = document.activeElement;
    if (!jobActionTouchUI() || !input || !input.matches('input[type="number"]')) return;
    const area = input.closest('#seqChains, #stepCfgModal .sc-body, #morePicker .mp-body, #customPicker .cp-body');
    if (!area) return;
    const rect = input.getBoundingClientRect();
    const view = area.getBoundingClientRect();
    const sticky = area.querySelector('.seq-selbar');
    const top = sticky ? Math.max(view.top, sticky.getBoundingClientRect().bottom) : view.top;
    if (rect.top < top || rect.bottom > view.bottom) {
        area.scrollTop += (rect.top + rect.bottom - top - view.bottom) / 2;
    }
}

function jobBindStepCfg() {
    const modal = document.getElementById('stepCfgModal');
    if (!modal) return;
    if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', function () {
            if (jobActionTouchUI()) requestAnimationFrame(jobRevealActionInput);
        });
    }
    const bind = function (id, fn) {
        const el = document.getElementById(id);
        if (el) el.addEventListener('click', fn);
    };
    bind('scClose', jobCloseStepCfg);
    modal.addEventListener('click', function (e) {
        if (e.target === modal) jobCloseStepCfg();
    });
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && modal.classList.contains('sc-open')) jobCloseStepCfg();
    });

    // ① 插入等待节点：立刻执行并关窗
    bind('scOptWait', function () {
        const ctx = _stepCfgCtx;
        const t = jobTables[currentTable];
        if (ctx && t) {
            jobInsertWaitAfter(t, ctx.which, jobCurrentBoard(), ctx.st);
        }
        jobCloseStepCfg();
    });

    // ② 调配参数：按步骤类型渲染后切到二级
    bind('scOptParams', function () {
        jobRenderStepCfgParams();
        const c = document.getElementById('scChoices'), p = document.getElementById('scParams');
        const b = document.getElementById('scBack');
        if (c) c.style.display = 'none';
        if (p) {
            p.style.display = '';
            if (jobActionTouchUI()) p.scrollTop = 0;
        }
        if (b) b.style.display = '';
    });
    bind('scBack', function () {
        jobTouchStepDone(false);
        const c = document.getElementById('scChoices'), p = document.getElementById('scParams');
        const b = document.getElementById('scBack');
        if (c) c.style.display = '';
        if (p) p.style.display = 'none';
        if (b) b.style.display = 'none';
    });
}

// ★ 删除一步：从链里去掉 **并且** 从棋盘上删掉那一株（用户要求的联动）
function jobDeleteStep(t, which, board, st) {
    if (!st) return;

    // ★ 顺序极其重要：先在「删前」解析并钉住落点引用，再动棋盘。
    //   删掉棋盘落点会重排同槽 gidx，事后才解析/按身份查找会撞车 ——
    //   被删落点的 uid 按 key#gidx 继承到「后一位」落点头上，
    //   结果链里删掉的是下一步（fuzz 实锤：删 2-4 实际把 3-4 挤成浮动）。
    const steps = jobResolveSteps(t, which, board);
    let idx = steps.indexOf(st);
    if (idx === -1) {
        const id = jobStepId(st);
        idx = steps.findIndex(function (x) { return jobStepId(x) === id; });
    }
    if (idx === -1) return;
    const unpin = jobPinSteps(steps, board, which);

    // 链里去掉这一步；植物同时从棋盘移除
    const victim = steps[idx];
    if (victim.kind === 'plant') {
        const places = jobPlacementsOf(board, victim.key, which);
        const p = places[victim.gidx];
        if (p) {
            const cell = board[p.r] && board[p.r][p.c];
            if (Array.isArray(cell)) {
                const i2 = cell.indexOf(p.item);
                if (i2 !== -1) cell.splice(i2, 1);
            }
        }
    }

    // 解钉：gidx 刷成删后编号；被删落点引用找不到 -> 剔除
    const alive = unpin();
    const rest = steps.filter(function (s, i) { return alive[i] && i !== idx; });
    jobStoreSteps(t, which, board, rest);

    jobAfterChainChange(t, which, st.kind === 'plant'
        ? '🗑️ 已从链条和棋盘上移除这一株'
        : '🗑️ 已从链里移除这个动作');
}

// 给一个块接上拖放落点。getTarget() 返回 jobApplyDrop 需要的 target（除 after）
function jobWireDropTarget(el, getTarget) {
    // ★ 把「这个块代表哪一步」钉在元素上：容器级落点（缝里/块外）
    //   需要按指针位置找到最近的块，再拿它的步骤做落点。
    const probe = getTarget();
    if (probe) {
        el.__seqStep = probe.step || null;
        if (probe.key !== undefined) el.dataset.key = probe.key;
        if (probe.which !== undefined) el.dataset.which = probe.which;
    }

    el.addEventListener('dragover', function (e) {
        if (!seqDrag) return;
        // ★ 2026-12-06：boss 关也允许收尾链（重开满 N 次触发），不再拦 end
        // 一律 preventDefault：即使只是擦到块边缘，也别让光标闪成禁止
        e.preventDefault();
        try { e.dataTransfer.dropEffect = 'move'; } catch (err) { }
        jobMarkDropTarget(el, jobDropBelow(e, el));
        // 不 stopPropagation：让容器层能按「缝里的中线」纠正落点
    });
    el.addEventListener('dragleave', function (e) {
        if (!seqDrag) return;
        if (el.contains(e.relatedTarget)) return;
        el.classList.remove('seq-over-top', 'seq-over-bottom');
    });
    el.addEventListener('drop', function (e) {
        e.preventDefault();
        if (!seqDrag) return;
        if (e.__seqHandled) return;         // 容器层已处理
        e.__seqHandled = true;
        const below = jobDropBelow(e, el);
        const drag = seqDrag;
        seqDrag = null;
        jobStopAutoScroll();
        jobMarkDragging(false);
        jobClearSeqOver();
        const target = getTarget();
        if (!target) return;
        target.after = below;
        // ★ 跨链：改落点形态（棋盘联动）+ 搬顺序条目；同链：原来的排序逻辑
        if (drag.which !== target.which) {
            jobMoveStepsToChain(target.t, target.board, drag,
                target.which, target.step, below);
            return;
        }
        jobApplyDrop(drag, target);
    });
}

// ★ 链容器落点：按指针位置「就近插入」，绝不无脑丢链尾。
//   块之间的缝、块左右没铺满的地方、链尾空白都能正确落点。
function jobWireChainDropZone(listBox, t, board, which) {
    listBox.addEventListener('dragover', function (e) {
        if (!seqDrag) return;
        // ★ 2026-12-06：boss 关也允许收尾链（重开满 N 次触发），不再拦 end
        e.preventDefault();
        try { e.dataTransfer.dropEffect = 'move'; } catch (err) { }
        // 指针在某块内部时，块的 dragover 已经画好线了，别覆盖
        if (jobBlockUnderPointer(listBox, e.clientY)) return;
        const near = jobNearestBlockInList(listBox, e.clientY);
        // 空链：整条链高亮「落到底部」（CSS 只给 seq-over-bottom 画了线）
        if (!near) { jobMarkDropTarget(listBox, true); return; }
        jobMarkDropTarget(near.el, near.below);
    });
    listBox.addEventListener('dragleave', function (e) {
        if (!seqDrag) return;
        if (listBox.contains(e.relatedTarget)) return;
        jobClearSeqOver();
    });
    listBox.addEventListener('drop', function (e) {
        e.preventDefault();
        if (!seqDrag) return;
        if (e.__seqHandled) return;
        e.__seqHandled = true;
        const drag = seqDrag;
        seqDrag = null;
        jobStopAutoScroll();
        jobMarkDragging(false);
        jobClearSeqOver();

        // ★ 跨链拖放：改落点形态（棋盘联动）+ 搬顺序条目
        if (drag.which !== which) {
            const xBlock = jobBlockUnderPointer(listBox, e.clientY);
            if (xBlock) {
                jobMoveStepsToChain(t, board, drag, which,
                    xBlock.__seqStep || null, jobDropBelow(e, xBlock));
                return;
            }
            const xNear = jobNearestBlockInList(listBox, e.clientY);
            jobMoveStepsToChain(t, board, drag, which,
                (xNear && xNear.step) || null, !!(xNear && xNear.below));
            return;
        }

        const inBlock = jobBlockUnderPointer(listBox, e.clientY);
        if (inBlock) {
            jobApplyDrop(drag, {
                t: t, which: which, board: board,
                step: inBlock.__seqStep || null,
                after: jobDropBelow(e, inBlock)
            });
            return;
        }
        const near = jobNearestBlockInList(listBox, e.clientY);
        if (near && near.step) {
            jobApplyDrop(drag, {
                t: t, which: which, board: board,
                step: near.step, after: near.below
            });
            return;
        }
        // 真没有块（空链）-> 落到链尾
        jobDropAtChainEnd(t, which, board, drag);
    });
}

// 落到链尾（空链时才用得到）
function jobDropAtChainEnd(t, which, board, drag) {
    jobApplyDrop(drag, { t: t, which: which, board: board, step: null, after: true });
}

// ============================================================
// ★★ 链条顺序「↑ / ↓ 移一位」（2026-11-02，手机上没有拖拽）
//
//   为什么要有它：排序原本只有 HTML5 `draggable` 一条路，
//   而**触屏浏览器不支持 draggable** —— 手机上种植顺序根本改不了。
//   这里**复用同一条 drop 出口 `jobApplyDrop()`**，所以语义
//   （摘出→重新插入、勾选多项整组搬、无间隔组跟随）与拖拽**完全一致**，
//   绝不出现第二套排序逻辑（§9.2 那一族 bug 的入口就在这附近，别自己另写一套）。
//
//   作用对象 = 当前勾选项（没勾就不动）：
//     同一条链勾了 N 项 → 整组一起挪一位（与「勾选后拖拽」同语义）；
//     跨链勾选 → 每条链各自在自己链内挪一位（链之间不能混排）。
// ============================================================
function jobNudgeSelected(dir) {
    const t = jobTables[currentTable];
    if (!t) return;
    const board = jobCurrentBoard();
    let moved = 0, edge = 0;
    ['once', 'loop', 'end'].forEach(function (which) {
        const picked = jobSelectedInOrder(which, board);
        if (!picked.length) return;
        const steps = jobResolveSteps(t, which, board);
        // 渲染时的步骤对象 ↔ 刚解析出来的对象：先按引用，再按步骤 id 兜底
        const idxs = [];
        picked.forEach(function (st) {
            let i = steps.indexOf(st);
            if (i === -1) {
                const id = jobStepId(st);
                i = steps.findIndex(function (x) { return jobStepId(x) === id; });
            }
            if (i !== -1 && idxs.indexOf(i) === -1) idxs.push(i);
        });
        if (!idxs.length) return;
        idxs.sort(function (a, b) { return a - b; });
        const first = idxs[0], last = idxs[idxs.length - 1];

        let target;
        if (dir < 0) {
            if (first === 0) { edge++; return; }                  // 已经在最前
            target = { t: t, which: which, board: board, step: steps[first - 1], after: false };
        } else {
            if (last === steps.length - 1) { edge++; return; }     // 已经在最后
            target = { t: t, which: which, board: board, step: steps[last + 1], after: true };
        }
        const drag = (picked.length > 1)
            ? { which: which, kind: 'group', group: picked }
            : { which: which, kind: 'step', step: picked[0] };
        if (jobApplyDrop(drag, target)) moved++;
    });
    if (moved) return;          // jobApplyDrop → jobAfterChainChange 内部已重绘并给提示
    if (edge) setStatus(dir < 0 ? '⚠️ 已经是最前面了' : '⚠️ 已经是最后面了');
}

// ============================================================
// ★ 棋盘缩放「⤢ 放大 / 适应」（2026-11-02，手机专用）
//   手机上 9 列一屏最多 ~38px/格；嫌小就切放大 = 58px/格 + 棋盘自己横滑。
//   按钮只在手机断点里显示（`#boardZoomBtn{display:none}` 桌面不占位），
//   所以这段对桌面行为零影响。选择存 localStorage，刷新后保持。
// ============================================================
const JOB_BOARD_ZOOM_KEY = 'jobBoardZoom';

function jobApplyBoardZoom(on) {
    const btn = document.getElementById('boardZoomBtn');
    document.body.classList.toggle('board-zoom', !!on);
    if (btn) {
        btn.classList.toggle('on', !!on);
        btn.textContent = on ? '⤢ 适应' : '⤢ 放大';
        btn.title = on ? '回到「一屏看全棋盘」' : '放大到 58px/格（放大后左右滑动看整盘）';
    }
}

function jobToggleBoardZoom() {
    const on = !document.body.classList.contains('board-zoom');
    jobApplyBoardZoom(on);
    try { localStorage.setItem(JOB_BOARD_ZOOM_KEY, on ? '1' : '0'); } catch (e) { }
}

function jobRestoreBoardZoom() {
    let on = false;
    try { on = localStorage.getItem(JOB_BOARD_ZOOM_KEY) === '1'; } catch (e) { }
    jobApplyBoardZoom(on);
}

