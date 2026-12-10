
// ============================================================
// 作业集标签（2026-10-26；2026-10-27 加「条件与风险」「失败建议」两组）
//
// 标签 = 这份作业集的「适配条件」：打法开关 + 账号档位 + 条件与风险 + 失败建议。
// 纯标注，只是显示。
//
// 交互（用户定的流程，故意做得最简单）：
//   「📝 配置」弹窗顶部 = 「标签：」+ 已加的标签 + 「＋ 选择标签」按钮；
//   点按钮跳出**另一个弹窗**分组列出全部标签，点哪个就加进「标签」那一行
//   （再点一次摘掉），关掉弹窗即生效。只分组显示，不限个数。
//   ★ 标签不影响植物阶数/挂件标注 —— 标注只有一套（38-jobset-notes.js）。
//
// 数据出口：jobGetTags() / jobSetTags(list)
//   导出字段：tags = ["开僵尸场外加速", "氪佬", "需要月卡"]（作业集级，纯标注、运行时不消费）
//   数据仍是**平铺字符串数组**（不带分组信息）—— 分组只活在界面这一层，
//   老作业集读进来照样按 JOB_TAGS 顺序重排，改名才会影响存档。
// ============================================================

// 分组只影响「选择标签」弹窗的排版；顺序 = 界面顺序，也是导出/洗数据的白名单顺序
//
// ★ 2026-12-10：分组**外置到 static/data/tags.json**（用户要求「用 json 管理资源」）。
//   这里留空数组，由 jobLoadTags() 异步填充；JOB_TAGS（平铺白名单）由它现算，
//   不再在加载时 reduce 一次（那样异步数据到达后永远是空的）。
let JOB_TAG_GROUPS = [];
let JOB_TAGS = [];

// 作业集级状态：已挂上的标签（按 JOB_TAGS 顺序，去重）
//   ★ 提到 jobLoadTags 之前声明：它到达后会就地洗一遍 jobTags，
//     声明若在后面，虽然「调用时已初始化」不会炸，但读代码时容易误判成 TDZ。
let jobTags = [];

// 从 tags.json 的 groups[] 展开成平铺白名单（去重保序）
function _jobTagFlatten(groups) {
    const out = [];
    (Array.isArray(groups) ? groups : []).forEach(function (g) {
        const tags = (g && Array.isArray(g.tags)) ? g.tags : [];
        tags.forEach(function (t) {
            if (typeof t === 'string' && t && out.indexOf(t) === -1) out.push(t);
        });
    });
    return out;
}

// 读 static/data/tags.json；到达后补画标签行与选择弹窗（若正开着）
function jobLoadTags() {
    if (typeof fetch !== 'function') return Promise.resolve(false);
    return fetch('/static/data/tags.json', { cache: 'no-store' })
        .then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        })
        .then(function (raw) {
            const groups = (raw && Array.isArray(raw.groups)) ? raw.groups : [];
            const clean = [];
            groups.forEach(function (g) {
                const title = (g && typeof g.title === 'string') ? g.title : '';
                const tags = (g && Array.isArray(g.tags))
                    ? g.tags.filter(function (t) { return typeof t === 'string' && t; })
                    : [];
                if (!tags.length) { console.warn('[tags] 分组「' + title + '」没有标签，已跳过'); return; }
                clean.push({ title: title, tags: tags });
            });
            JOB_TAG_GROUPS = clean;
            JOB_TAGS = _jobTagFlatten(clean);
            // 已挂的标签按新白名单洗一遍（改 JSON 后老状态不至于留下野标签）
            jobTags = jobTagNormalize(jobTags);
            console.log('[tags] 已加载：' + clean.length + ' 组 / ' + JOB_TAGS.length + ' 个标签');
            // 到达后补画
            if (typeof jobRenderTags === 'function') jobRenderTags();
            if (document.getElementById('tpGrid')) jobRenderTagPicker();
            return true;
        })
        .catch(function (err) {
            console.warn('[tags] 加载 /static/data/tags.json 失败：', err);
            if (typeof setStatus === 'function') {
                setStatus('⚠️ 标签清单没读到（/static/data/tags.json），标签选择弹窗是空的');
            }
            return false;
        });
}

// 作业集级状态：已挂上的标签（按 JOB_TAGS 顺序，去重）
//   ★ 声明已上提到文件顶部（jobLoadTags 之前），这里不再重复声明。

function jobGetTags() { return jobTags.slice(); }

// 洗一遍：只收白名单里的名字、去重、按 JOB_TAGS 顺序
function jobTagNormalize(list) {
    const set = {};
    (Array.isArray(list) ? list : []).forEach(function (t) {
        if (typeof t === 'string' && JOB_TAGS.indexOf(t) !== -1) set[t] = 1;
    });
    return JOB_TAGS.filter(function (t) { return set[t]; });
}

// 设置整份作业集的标签（载入作业集 / 清空时用）
function jobSetTags(list) {
    jobTags = jobTagNormalize(list);
    jobRenderTags();
}

// 点一下 = 加上，再点一下 = 摘掉
function jobTagToggle(name) {
    if (JOB_TAGS.indexOf(name) === -1) return false;
    const at = jobTags.indexOf(name);
    if (at !== -1) {
        jobTags.splice(at, 1);
        setStatus('🏷 已移除标签「' + name + '」');
    } else {
        jobTags.push(name);
        jobTags = jobTagNormalize(jobTags);
        setStatus('🏷 已添加标签「' + name + '」');
    }
    jobRenderTags();
    jobRenderTagPicker();
    if (typeof jobSaveLocal === 'function') jobSaveLocal();
    return true;
}

// ---- 「标签：」那一行（已加的标签 + ＋ 选择标签）----
function jobRenderTags() {
    const bar = document.getElementById('npTagPickBar');
    if (bar) {
        bar.innerHTML = '';
        const lbl = document.createElement('span');
        lbl.className = 'np-tag-label';
        lbl.textContent = '标签：';
        bar.appendChild(lbl);

        if (!jobTags.length) {
            const none = document.createElement('span');
            none.className = 'np-tag-hint';
            none.textContent = '（未选择）';
            bar.appendChild(none);
        }
        jobTags.forEach(function (name) {
            const chip = document.createElement('span');
            chip.className = 'np-tag np-tag-on';
            chip.textContent = name;
            chip.title = '已加上的标签（在「＋ 选择标签」里再点一次可摘掉）';
            bar.appendChild(chip);
        });

        const add = document.createElement('button');
        add.type = 'button';
        add.className = 'np-tag np-tag-add';
        add.textContent = '＋ 选择标签';
        add.title = '打开标签列表，点哪个就加进这一行';
        add.addEventListener('click', jobOpenTagPicker);
        bar.appendChild(add);
    }
}

// ---- 标签选择弹窗（点「＋ 选择标签」跳出，压在上面）----
function jobRenderTagPicker() {
    const grid = document.getElementById('tpGrid');
    if (!grid) return;
    grid.innerHTML = '';
    JOB_TAG_GROUPS.forEach(function (group) {
        const sec = document.createElement('div');
        sec.className = 'tp-group';

        const title = document.createElement('div');
        title.className = 'tp-group-title';
        title.textContent = group.title;
        sec.appendChild(title);

        const items = document.createElement('div');
        items.className = 'tp-items';
        group.tags.forEach(function (name) {
            const on = jobTags.indexOf(name) !== -1;
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'tp-item' + (on ? ' tp-item-on' : '');
            b.textContent = name;
            b.title = on ? '已加上，再点一次摘掉' : '点一下加进「标签」';
            b.addEventListener('click', function () { jobTagToggle(name); });
            items.appendChild(b);
        });
        sec.appendChild(items);
        grid.appendChild(sec);
    });
    const tip = document.getElementById('tpTip');
    if (tip) {
        tip.textContent = jobTags.length ? ('已加 ' + jobTags.length + ' 个：' + jobTags.join(' · ')) : '已加：无';
    }
}

function jobOpenTagPicker() {
    const p = document.getElementById('tagPicker');
    if (!p) return;
    jobRenderTagPicker();
    p.classList.add('sp-open');
}
function jobCloseTagPicker() {
    const p = document.getElementById('tagPicker');
    if (p) p.classList.remove('sp-open');
}

function jobTagInit() {
    const close = document.getElementById('tagPickerClose');
    if (close) close.addEventListener('click', jobCloseTagPicker);
    const done = document.getElementById('tagPickerDone');
    if (done) done.addEventListener('click', jobCloseTagPicker);
    const modal = document.getElementById('tagPicker');
    if (modal) {
        modal.addEventListener('click', function (e) {
            if (e.target === modal) jobCloseTagPicker();   // 点遮罩关闭
        });
    }
    jobRenderTags();
}
