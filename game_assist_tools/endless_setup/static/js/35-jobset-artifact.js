
// ============================================================
// 35. 神器选择（每张阵容表一件；boss 棋盘可另配，空 = 沿用普通关；不碰 pipe）
// ------------------------------------------------------------
// 数据：
//   t.artifact / t.bossArtifact  = 神器中文名（bossArtifact null = 沿用普通关）
//   t.artifactBody / t.bossArtifactBody = 特殊类体型（葫芦 small/mid/big；boss 空 = 沿用普通关）
// 列表来源：/artifacts（pvz.py 扫 god_vessel 实况注入 has_img / bodytypes）。
//   type: click=点图标 / swipe=滑到格子 / hold=长按 / special=点图标+点第二位置
//   has_img=false -> 弹窗打叉禁选（和植物同一套「没有图片资源」表现）。
// 入口：普通/boss 棋盘的通用动作块右边各一个「神器」板块（同名同样式）；
//   特殊类神器的体型图标 = 「使用神器·体型」的链条插入入口（弹选链窗）；
//   点击类神器的「点击神器」子按钮 = 「使用神器」的链条插入入口（点初始化位置）。
// ============================================================

let artifactCache = null;        // /artifacts 缓存
let jobArtifactInsertBody = null; // 体型按钮 -> gen 弹窗的体型传递（30 读取快照进段）
let jobArtifactPickTarget = 'normal'; // 弹窗目标：'normal' | 'boss'

function jobArtifactOf(name) {
    if (!name) return null;
    return (artifactCache || []).find(function (a) { return a && a.name === name; }) || null;
}

// 当前表携带的拖拽类神器（普通关/boss 任一命中即算）——
// 左侧「神器拖拽」落子按钮的显隐（27）与图标（15->jobBoardActionImg）都靠它。
function jobSwipeArtifactOf() {
    const t = (typeof jobTables !== 'undefined') ? jobTables[currentTable] : null;
    if (!t) return null;
    const a1 = jobArtifactOf(t.artifact);
    if (a1 && a1.type === 'swipe') return a1;
    const a2 = jobArtifactOf(t.bossArtifact);
    if (a2 && a2.type === 'swipe') return a2;
    return null;
}
function jobSwipeArtifactImg() {
    const a = jobSwipeArtifactOf();
    return (a && a.img) ? ('/' + a.img) : '';
}

// 加载神器列表：优先 /artifacts（后端扫 god_vessel 实况注入 has_img / bodytypes），
// 失败退回静态 data/artifact.json（此时全按无图封禁）。
//
// ★ 2026-12-10：清单从 static/artifacts.json 迁到 **static/data/artifact.json**
//   （用户要求数据统一放 data/）。新文件多了 bodies（体型子模式）与 steps（执行步骤），
//   后者会被快照进段（artDsl），由 dsl.py 原样执行 —— 加/改特殊神器不用动 Python。
function jobLoadArtifacts() {
    if (artifactCache) return Promise.resolve(artifactCache);
    return fetch('/artifacts')
        .then(function (r) { return r.json(); })
        .then(function (data) {
            artifactCache = (data && Array.isArray(data.artifacts)) ? data.artifacts : [];
            return artifactCache;
        })
        .catch(function () {
            // 兜底：直接读静态文件（Flask 没起来 / 接口 500 时）
            return fetch('/static/data/artifact.json', { cache: 'no-store' })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    const list = (data && Array.isArray(data.artifacts)) ? data.artifacts
                        : (Array.isArray(data) ? data : []);
                    artifactCache = list;
                    return artifactCache;
                });
        })
        .catch(function (e) {
            console.warn('[artifact] 列表加载失败', e);
            artifactCache = [];
            return artifactCache;
        });
}

// ★ 2026-12-10：神器类型名 / 体型中文名**外置到 static/data/refs.json**
//   （artifactTypes / artifactBodies，用户要求「用 json 管理资源」）。
//   这里留空对象，由 jobLoadArtifactRefs() 异步填充。
//   引用点全在函数里（弹窗渲染时读），到达前读到空对象只会显示成英文 key，不报错。
//   ⚠️ 以前 ART_BODY_CN 在 24-jobset-fields.js 的 jobArtifactSummary 里**还有第二份**，
//      那份已改成走 jobArtBodyCn()，不再各写一份。
let ART_TYPE_CN = {};
let ART_BODY_CN = {};

// 体型/子模式中文名查询（24 的摘要、本文件的按钮都用它，唯一出口）
//   ★ art 可选：给了就优先用 data/artifact.json 里该神器的 bodies[k].label，
//     没给 / 没配才退回 refs.json 的 artifactBodies 通用表。
function jobArtBodyCn(k, art) {
    if (!k) return '';
    if (art && art.bodies && art.bodies[k] && art.bodies[k].label) return art.bodies[k].label;
    return ART_BODY_CN[k] || k;
}
// 神器类型中文名查询（唯一出口）
function jobArtTypeCn(t) { return ART_TYPE_CN[t] || '类型待定'; }

// ------------------------------------------------------------
// ★ 2026-12-10：special 类子模式的数据来源（唯一出口）
//   bodies 形如 { small: {coord, label, steps?}, mid: {...} }
//   界面按钮顺序 = 这个数组顺序；没有 bodies 的老数据退回后端扫的 bodytypes。
// ------------------------------------------------------------
function jobArtifactBodies(art) {
    if (!art) return [];
    if (art.bodies && typeof art.bodies === 'object') {
        return Object.keys(art.bodies);
    }
    // 兜底：后端 /artifacts 扫 god_vessel/<en>/bodytype/ 得到的键列表
    if (Array.isArray(art.bodytypes)) return art.bodytypes.slice();
    return [];
}

// 取某个子模式的**完整 DSL**（字符串）；没配就是 null -> dsl.py 走老的硬编码逻辑
//   ★ 2026-12-10：直接就是可执行的 custom_action_param（如
//     "click:神器_初始化_神器位置;click:神器_初始化_相机粘贴;sleep:0.5;click:…"），
//     不再用 @pos/@body 那种自创 token（用户要求「直接写完整字符串」）。
function jobArtifactDsl(art, bodyKey) {
    if (!art || !art.bodies || !bodyKey) return null;
    const b = art.bodies[bodyKey];
    if (b && typeof b.dsl === 'string' && b.dsl.trim()) return b.dsl.trim();
    return null;
}

// 取某个子模式的**图标路径**（唯一出口）
//   ★ 2026-12-10 晚：优先用 data/artifact.json 的 bodies[k].img（JSON 说了算，
//     换图/换目录不用改 JS）；没写才按老规矩拼 <en>/bodytype/<k>.webp。
//   返回**不带前导斜杠**的路径（调用方统一加 '/'），与神器本体 img 的写法一致。
function jobArtifactBodyImg(art, bodyKey) {
    if (!art || !bodyKey) return '';
    const b = (art.bodies && art.bodies[bodyKey]) ? art.bodies[bodyKey] : null;
    if (b && typeof b.img === 'string' && b.img.trim()) return b.img.trim();
    // 兜底：老路径（<en>/bodytype/<key>.webp）
    if (art.en) return 'static/artifact/' + art.en + '/bodytype/' + bodyKey + '.webp';
    return '';
}

// 取某个子模式要点的坐标键
//   ★ 2026-12-10：现在只作**展示/校验**用（确认 coord 在坐标表里），
//     运行时不再靠它拼动作 —— 执行完全由 dsl 字段那张完整串决定。
function jobArtifactBodyCoord(art, bodyKey) {
    if (!art || !art.bodies || !bodyKey) return null;
    const b = art.bodies[bodyKey];
    return (b && typeof b.coord === 'string' && b.coord) ? b.coord : null;
}

// 读 static/data/refs.json 里的神器对照段；到达后补画神器板块（若弹窗开着）
function jobLoadArtifactRefs() {
    if (typeof fetch !== 'function') return Promise.resolve(false);
    return fetch('/static/data/refs.json', { cache: 'no-store' })
        .then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        })
        .then(function (raw) {
            const r = raw || {};
            if (r.artifactTypes && typeof r.artifactTypes === 'object') ART_TYPE_CN = r.artifactTypes;
            if (r.artifactBodies && typeof r.artifactBodies === 'object') ART_BODY_CN = r.artifactBodies;
            console.log('[artifact] 对照表已加载：类型 ' + Object.keys(ART_TYPE_CN).length
                + ' / 体型 ' + Object.keys(ART_BODY_CN).length);
            return true;
        })
        .catch(function (e) {
            console.warn('[artifact] 对照表加载失败', e);
            return false;
        });
}

const ART_EMPTY_ICON = '/static/artifact/_empty.webp';

// ------------------------------------------------------------
// ★ 神器「核对文本」（2026-11-02）：给 pipe 的「无尽挑战_核对神器」当 OCR expected 用
// ------------------------------------------------------------
//   为什么需要：点开神器卡片后靠 TemplateMatch 命中，可能撞脸点错；
//   所以再 OCR 一次详情页的描述文本，认对才装备。
//
//   ★ 为什么取「中间那句」：游戏里描述是**分行显示**的，OCR 只能稳定读到
//     中间那段（顶/底会被裁切）。例：
//       desc  = 「全场随机扔下10个罐子，罐子里会随机掉出僵尸，植物卡片和阳光。」
//       屏幕  = 三行，OCR 读到的是「罐子里会随机掉出僵尸」
//
//   规则（三条，别改乱）：
//     ① 按中文标点切句，**丢掉短于 4 字的片段**
//        —— 否则「闪电神器」那条（…眩晕，减速，百分比减血…）会算成「减速」，
//        两个字在任何界面都命中，等于没核对。
//     ② 剩 1~2 句：全部当候选（OCR expected 是「任一命中」）；
//        剩 ≥3 句：只取正中那句。
//     ③ 一句都切不出来（desc 缺失/太短）：回退 ['神器']
//        —— 等于「不核对但也不会卡死」，比空数组安全。
//
//   ⚠️ 这里依赖 data/artifact.json 的 desc 与游戏内实际文案一致（未验证）：
//      对不上的神器会一直认不到 -> 走 pipe 的「神器_未找到」兜底（保持原装备）。
//   ⚠️ 超长句（>10 字）若实测被折行切断，再给本函数加一条「追加中心切片」规则。
const ART_VERIFY_MIN_LEN = 4;
const ART_VERIFY_SEP = /[，。、；：,.;:!?！？]/;

function jobArtifactVerifyText(name) {
    const a = jobArtifactOf(name);
    const desc = (a && typeof a.desc === 'string') ? a.desc : '';
    const parts = desc.split(ART_VERIFY_SEP)
        .map(function (s) { return s.trim(); })
        .filter(function (s) { return s.length >= ART_VERIFY_MIN_LEN; });
    if (!parts.length) return ['神器'];
    if (parts.length <= 2) return parts;
    return [parts[Math.floor(parts.length / 2)]];
}

// ---- 字段访问（target = 'normal' | 'boss'；boss 空 = 沿用普通关）----
function jobArtifactField(t, target) {
    return target === 'boss' ? (t.bossArtifact || null) : (t.artifact || null);
}
function jobArtifactEffName(t, target) {
    if (target === 'boss') return t.bossArtifact || t.artifact || null;
    return t.artifact || null;
}
function jobArtifactBodyField(t, target) {
    return target === 'boss' ? 'bossArtifactBody' : 'artifactBody';
}
function jobArtifactEffBody(t, target, bts) {
    const f = jobArtifactBodyField(t, target);
    let v = t[f];
    if (target === 'boss' && !v) v = t.artifactBody;   // boss 体型空 = 沿用普通关
    if (!v || (Array.isArray(bts) && bts.indexOf(v) === -1)) {
        v = (Array.isArray(bts) && bts.indexOf('mid') !== -1) ? 'mid' : (bts || [])[0] || 'mid';
    }
    return v;
}

// ---- 神器板块（普通/boss 各一个，同名「神器」）：卡片 + （特殊类）体型图标 ----
function jobRenderArtifactBlock() {
    _renderArtBlockInto('artifactBlock', 'normal');
    _renderArtBlockInto('artifactBlockBoss', 'boss');
    // ★ 拖拽类神器决定左侧「神器拖拽」落子按钮的显隐 —— 选完神器联动刷左栏
    if (typeof jobRenderSlots === 'function') jobRenderSlots();
}

function _renderArtBlockInto(boxId, target) {
    const box = document.getElementById(boxId);
    if (!box) return;
    box.innerHTML = '';
    const t = jobTables[currentTable];
    if (!t) return;

    const title = document.createElement('div');
    title.className = 'ga-title';
    title.textContent = '神器';
    box.appendChild(title);

    const isBoss = target === 'boss';
    const inherit = isBoss && !t.bossArtifact;          // boss 未单配 -> 沿用普通关
    const effName = jobArtifactEffName(t, target);
    const cur = jobArtifactOf(effName);

    const btn = document.createElement('button');
    btn.className = 'gen-act gen-act-artifact';
    btn.type = 'button';

    const ico = document.createElement('span');
    ico.className = 'ga-ico';
    const curNoImg = !!(cur && !cur.has_img);
    if (curNoImg) btn.classList.add('artp-btn-noimg');
    const im = document.createElement('img');
    im.src = (cur && cur.img) ? ('/' + cur.img) : ART_EMPTY_ICON;
    im.className = 'ga-ico-img';
    im.alt = cur ? cur.name : '未选择神器';
    ico.appendChild(im);
    if (curNoImg) jobCardXMark(ico);
    btn.appendChild(ico);

    const nm = document.createElement('span');
    nm.className = 'ga-name';
    nm.textContent = cur ? (cur.name + (inherit ? '·沿用' : '')) : '神器';
    btn.appendChild(nm);

    btn.title = cur
        ? (cur.name + (curNoImg ? '（⚠️ 无局内识别图，局内切不了）' : '（' + (ART_TYPE_CN[cur.type] || cur.type || '类型待定') + '）')
            + (inherit ? '\nboss 关沿用普通关神器' : '')
            + '\n' + (cur.desc || '') + '\n点击更换')
        : (isBoss
            ? 'boss 关神器（默认沿用普通关；点击单独配置）'
            : '选择这张表携带的神器（每表一件；识别图配好前均不可选）');
    btn.addEventListener('click', function () { jobOpenArtifactPicker(target); });
    box.appendChild(btn);

    // ★ 特殊类神器的子模式按钮（葫芦：小/中/大体型；相机：拍照/打印）：
    //   点击 = 把「使用神器·该子模式」插入当前棋盘的链条（弹选链窗）。
    //
    //   ★ 2026-12-10：**优先用 data/artifact.json 的 bodies**（JSON 说了算），
    //     bodies 里每项带 { coord, label, steps? }：
    //       · 界面显示哪些按钮 = bodies 的键（改 JSON 即可增删，不用动 JS）
    //       · 按钮文字 = label（不再是写死在 refs.json 的 artifactBodies）
    //       · 插入链时 dsl 会快照进段（artDsl），dsl.py 原样执行
    //     老数据/后端扫描兜底：没有 bodies 时才退回 bodytypes（只有键、没有 label）。
    const bts = jobArtifactBodies(cur);
    if (cur && bts.length) {
        const bodyField = jobArtifactBodyField(t, target);
        const selBody = jobArtifactEffBody(t, target, bts);
        if (!isBoss && t[bodyField] !== selBody) t[bodyField] = selBody;
        const sub = document.createElement('div');
        sub.className = 'art-subtypes';
        bts.forEach(function (k) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'gen-act art-subtype' + (selBody === k ? ' art-subtype-cur' : '');
            const i2 = document.createElement('span');
            i2.className = 'ga-ico';
            const im2 = document.createElement('img');
            // ★ 2026-12-10 晚：图标路径由 JSON 的 bodies[k].img 决定（唯一出口），
            //   没写才按老规矩拼 <en>/bodytype/<k>.webp。
            const _bimg = jobArtifactBodyImg(cur, k);
            im2.src = _bimg ? ('/' + _bimg) : ART_EMPTY_ICON;
            im2.className = 'ga-ico-img';
            im2.alt = jobArtBodyCn(k, cur);
            i2.appendChild(im2);
            b.appendChild(i2);
            const n2 = document.createElement('span');
            n2.className = 'ga-name';
            n2.textContent = jobArtBodyCn(k, cur);
            b.appendChild(n2);
            b.title = jobArtBodyCn(k, cur) + '：点击把「使用神器·' + jobArtBodyCn(k, cur)
                + '」插入链条（单次/循环/收尾任选）';
            b.addEventListener('click', function () {
                t[bodyField] = k;
                // ★ 改数据 -> 重绘 -> 最后记录（§10.8-H）
                jobRenderArtifactBlock();
                jobSaveLocal();
                jobArtifactInsertBody = k;
                if (typeof jobOpenGenPicker === 'function') jobOpenGenPicker('artifact');
            });
            sub.appendChild(b);
        });
        box.appendChild(sub);
    } else if (t && t[jobArtifactBodyField(t, target)]) {
        t[jobArtifactBodyField(t, target)] = null;   // 换成非特殊类神器 -> 清掉体型选择
    }

    // ★ 点击类神器的「点击神器」子按钮（如棱镜塔）：
    //   点击 = 把「使用神器」插入当前棋盘的链条（弹选链窗）；
    //   运行时 dsl 编译为点一次「神器_初始化_神器位置」。
    if (cur && cur.type === 'click') {
        const sub = document.createElement('div');
        sub.className = 'art-subtypes';
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'gen-act art-subtype';
        const i2 = document.createElement('span');
        i2.className = 'ga-ico';
        const im2 = document.createElement('img');
        im2.src = '/' + cur.img;                // 用神器自己的展示图当按钮图标
        im2.className = 'ga-ico-img';
        im2.alt = '点击神器';
        i2.appendChild(im2);
        b.appendChild(i2);
        const n2 = document.createElement('span');
        n2.className = 'ga-name';
        n2.textContent = '点击神器';
        b.appendChild(n2);
        b.title = '点击类神器：点击把「使用神器」插入链条（单次/循环/收尾任选）\n'
            + '局内 = 点一次神器图标（初始化位置）';
        b.addEventListener('click', function () {
            jobArtifactInsertBody = null;       // 点击类无体型快照
            if (typeof jobOpenGenPicker === 'function') jobOpenGenPicker('artifact');
        });
        sub.appendChild(b);
        box.appendChild(sub);
    }
}

// ---- 选择弹窗 ----
function jobOpenArtifactPicker(target) {
    jobArtifactPickTarget = (target === 'boss') ? 'boss' : 'normal';
    const m = document.getElementById('artifactPicker');
    if (!m) return;
    // 「清空」按钮文案随目标变：普通关 = 不带神器；boss = 沿用普通关
    const clear = document.getElementById('artClear');
    if (clear) clear.textContent = (jobArtifactPickTarget === 'boss') ? '↩ 沿用普通关' : '🚫 不携带神器';
    const ttl = m.querySelector('.artp-title');
    if (ttl) ttl.textContent = (jobArtifactPickTarget === 'boss') ? '选择神器（boss 棋盘）' : '选择神器';
    jobLoadArtifacts().then(function () {
        jobRenderArtifactGrid('');
        m.classList.add('artp-open');
        const s = document.getElementById('artSearch');
        if (s) {
            s.value = '';
            if (!document.body.classList.contains('m-app')) s.focus();
        }
    });
}
function jobCloseArtifactPicker() {
    const m = document.getElementById('artifactPicker');
    if (m) m.classList.remove('artp-open');
}

function jobRenderArtifactGrid(kw) {
    const grid = document.getElementById('artGrid');
    if (!grid) return;
    grid.innerHTML = '';
    const mobile = document.body && document.body.classList && document.body.classList.contains('m-app');
    if (mobile) grid.scrollTop = 0;
    const t = jobTables[currentTable];
    const list = artifactCache || [];
    if (!list.length) {
        const empty = document.createElement('div');
        empty.className = 'artp-empty';
        empty.textContent = '（神器列表未加载——确认 static/data/artifact.json 存在后刷新）';
        grid.appendChild(empty);
        return;
    }
    const curName = t ? jobArtifactField(t, jobArtifactPickTarget) : null;
    list.forEach(function (a) {
        if (!a) return;
        if (kw && String(a.name || '').indexOf(kw) === -1
            && String(a.en || '').toLowerCase().indexOf(kw.toLowerCase()) === -1) return;
        // ★ 运行时识别图（god_vessel）实况：has_img=false -> 灰化 + 叉叉 + 禁选
        const avail = !!a.has_img;
        const cell = document.createElement('button');
        cell.type = 'button';
        const isCur = curName === a.name;
        cell.className = 'artp-cell' + (isCur ? ' artp-cur' : '') + (avail ? '' : ' artp-noimg');
        const imWrap = document.createElement('span');
        imWrap.className = 'artp-imgwrap';
        const im = document.createElement('img');
        im.src = '/' + a.img;
        im.alt = a.name;
        imWrap.appendChild(im);
        if (!avail) jobCardXMark(imWrap);
        cell.appendChild(imWrap);
        const nm = document.createElement('span');
        nm.className = 'artp-name';
        nm.textContent = a.name;
        cell.appendChild(nm);
        const tp = document.createElement('span');
        tp.className = 'artp-type';
        // 没有图片资源 -> 类型只是占位，不显示（显示「占位」）
        tp.textContent = avail ? jobArtTypeCn(a.type) : '占位';
        cell.appendChild(tp);
        cell.title = avail
            ? (a.name + '\n' + (a.desc || ''))
            : ('⛔ ' + a.name + '：还没有局内识别图片资源（god_vessel 为空），选了局内也切不了\n' + (a.desc || ''));
        cell.addEventListener('click', function () {
            if (!t) return;
            if (!avail) {
                setStatus('⛔「' + a.name + '」还没有局内识别图片资源，暂不可选');
                return;
            }
            if (jobArtifactPickTarget === 'boss') t.bossArtifact = a.name;
            else t.artifact = a.name;
            // ★ 改数据 -> 重绘 -> 最后记录（§10.8-H）
            jobCloseArtifactPicker();
            jobRenderArtifactBlock();
            jobSaveLocal();
            setStatus('🏺 ' + (jobArtifactPickTarget === 'boss' ? 'boss 关' : '当前阵容')
                + '携带神器：' + a.name + '（' + jobArtTypeCn(a.type) + '）');
        });
        grid.appendChild(cell);
    });
    if (mobile && !grid.children.length) {
        const empty = document.createElement('div');
        empty.className = 'artp-empty';
        empty.textContent = '没有匹配的神器';
        grid.appendChild(empty);
    }
}

// ---- 绑定 ----
(function () {
    function bind() {
        const close = document.getElementById('artClose');
        if (close) close.addEventListener('click', jobCloseArtifactPicker);
        const clear = document.getElementById('artClear');
        if (clear) clear.addEventListener('click', function () {
            const t = jobTables[currentTable];
            if (!t) return;
            if (jobArtifactPickTarget === 'boss') {
                t.bossArtifact = null;                 // boss：清空 = 沿用普通关
                t.bossArtifactBody = null;
            } else {
                t.artifact = null;
                t.artifactBody = null;
            }
            // ★ 改数据 -> 重绘 -> 最后记录（§10.8-H）
            jobCloseArtifactPicker();
            jobRenderArtifactBlock();
            jobSaveLocal();
            setStatus(jobArtifactPickTarget === 'boss'
                ? '↩ boss 关改为沿用普通关神器'
                : '🚫 当前阵容不再携带神器');
        });
        const search = document.getElementById('artSearch');
        if (search) search.addEventListener('input', function () {
            jobRenderArtifactGrid(search.value.trim());
        });
        const modal = document.getElementById('artifactPicker');
        if (modal) modal.addEventListener('click', function (e) {
            if (e.target === modal) jobCloseArtifactPicker();
        });
        document.addEventListener('keydown', function (e) {
            if (e.key !== 'Escape') return;
            const m = document.getElementById('artifactPicker');
            if (m && m.classList.contains('artp-open')) jobCloseArtifactPicker();
        });
        jobLoadArtifacts().then(jobRenderArtifactBlock);
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', bind);
    } else {
        bind();
    }
})();
