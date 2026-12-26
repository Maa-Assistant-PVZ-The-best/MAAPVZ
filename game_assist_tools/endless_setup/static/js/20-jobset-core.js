
// ============================================================
// 作业集（JobSet）编辑器 —— 新增（S1）
// ============================================================
// 选择世界（2026-10-13）：主适配世界（单选）+ 副世界（多选）。
// 与 task/endless_ref 的「选择世界」选项注入值同名对齐
// （注意 GUI 的「埃及世界」case 注入的是「神秘埃及」）。
// ★ 2026-11 追加「地宫无尽」（排最后=童话世界之后）：
//   地宫是无尽专用地图（不是 16 个常规世界之一），只在编辑器里当适配标注用；
//   它不是 task/endless_ref 的「选择世界」case，所以运行时 _check_world 只在
//   GUI 真的注入了「当前世界」时才比对 —— 地宫作业集一般走 secret_realm 任务，
//   没有注入值 -> 不比对 -> 不会误报（见 §5 世界字段说明）。
// ★ 2026-12-10：世界清单**外置到 static/data/worlds.json**（用户要求「用 json 管理资源」）。
//   唯一真源 = worlds.json 的 worlds[].name；立绘文件名也在同一个文件里
//   （37-jobset-world.js 的 JOB_WORLD_IMG 同样由它填）。
//   · 这里只留**空数组**，由 jobLoadWorlds() 异步填充 —— 到达前为空 =
//     「选择世界」弹窗是空的，到达后自己补一次重绘（同 plants.json / mech.json 的做法）。
//   · 为什么不是 const 字面量：改世界要开 JS 文件，正是这次要消掉的负担。
//   · 为什么不是同步：页面静态资源，没有服务端模板注入；异步 + 补画是本仓既有模式。
//   ⚠️ 所有引用点都在**函数内部**（点开弹窗才读），所以「到达前为空」不会画错东西；
//      唯一的加载期用法是 50-organic-loader.js 的 JOB_WORLDS.length，它自带 17 兜底。
//   ★ 所有手动维护的数据文件统一放 static/data/（用户 2026-12-10 要求建一个文件夹归类）。
let JOB_WORLDS = [];
const JOB_WORLDS_URL = '/static/data/worlds.json';

// 读 static/data/worlds.json，填充 JOB_WORLDS（名字数组，顺序 = 弹窗顺序）
//   ★ 宽松策略同 mech.json：文件缺失 / JSON 写错 / 结构不对 -> 保持空数组 + 状态栏提示，
//     其余功能一律不受影响（不 throw）。
function jobLoadWorlds() {
    if (typeof fetch !== 'function') return Promise.resolve(false);
    return fetch(JOB_WORLDS_URL, { cache: 'no-store' })
        .then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        })
        .then(function (raw) {
            const list = (raw && Array.isArray(raw.worlds)) ? raw.worlds : [];
            const names = [];
            list.forEach(function (w) {
                const nm = (w && typeof w.name === 'string') ? w.name.trim() : '';
                if (!nm) { console.warn('[worlds] 有一条世界缺 name，已跳过'); return; }
                if (names.indexOf(nm) !== -1) { console.warn('[worlds] 世界名重复「' + nm + '」，已跳过'); return; }
                names.push(nm);
            });
            JOB_WORLDS = names;
            // 立绘映射（37）与机制层（40）都依赖这份清单 -> 到达后各自补画
            if (typeof jobWorldApplyImgs === 'function') jobWorldApplyImgs(list);
            if (typeof jobWorldSyncLabel === 'function') jobWorldSyncLabel();
            console.log('[worlds] 已加载 ' + JOB_WORLDS_URL + '：' + JOB_WORLDS.length + ' 个世界');
            return true;
        })
        .catch(function (err) {
            console.warn('[worlds] 加载 ' + JOB_WORLDS_URL + ' 失败：', err);
            if (typeof setStatus === 'function') {
                setStatus('⚠️ 世界清单没读到（' + JOB_WORLDS_URL + '），「选择世界」弹窗是空的');
            }
            return false;
        });
}

let jobTables = [];          // 行为表数组
let currentTable = 0;        // 当前编辑的表索引
let plantCache = null;       // /plants 缓存
let currentSlotEditing = -1; // 正在编辑的槽位号
let jobArmedSlot = 0;        // 已选中待落子的槽位（0=未选中）
let jobLastDrop = null;      // 最近一次落子位置 {r,c,id}：用于只播一次入场动画

// ------------------------------------------------------------
// ★ 失败后行为（2026-11-02，**每张表单独设**）
// ------------------------------------------------------------
//   把 MAA option「失败后选项」搬进网页。机制很简单：
//   那个 option 做的**唯一**一件事，就是覆盖
//   `无尽挑战_提示_返回地图` 的 next（见 task/endless_ref/endless_ref.json）：
//       停止任务      -> next = []
//       重置后继续打  -> next = ['无尽挑战_方案1_失败后重置']
//       继续挑战      -> next = ['无尽挑战_方案2_失败后继续']
//   runtime 换表时做同一件事（运行时 override 覆盖 GUI 那份）。
//
//   ★ 2026-11-02 用户定稿：**不要「跟随 MAA 全局选项」这一档** ——
//     默认就是 stop，他自己会把 MAA 那边那个 option 删掉。
//     （默认 stop 注入的 next=[] 正好等于 pipe 原值，所以旧作业集行为不变。）
//   ⚠️ 失败**计数**（特殊表用）是另一件事，现在还没做；这里只改行为。
const JOB_FAIL_AFTER_DEFAULT = 'stop';
const JOB_FAIL_AFTER_OPTIONS = [
    { id: 'stop',     name: '停止任务',     next: [] },
    { id: 'reset',    name: '重置后继续打', next: ['无尽挑战_方案1_失败后重置'] },
    { id: 'continue', name: '继续挑战',     next: ['无尽挑战_方案2_失败后继续'] }
];

// 归一化：只认上面三个 id；undefined / null / 空串 / 旧数据 / 手写垃圾一律 -> 默认 stop
function jobNormFailAfter(v) {
    const s = (v === undefined || v === null) ? '' : String(v);
    return JOB_FAIL_AFTER_OPTIONS.some(function (o) { return o.id === s; })
        ? s : JOB_FAIL_AFTER_DEFAULT;
}

// ★ 重开换表归一化（表级，2026-11-02）：{count, to}
//   count = 本关重开满几次；to = 切到第几张表（1 起）
//   任一 <= 0 / 非法 -> 0 = 不切换（所以旧作业集没有该字段时行为不变）
function jobNormOnRestart(v) {
    const o = (v && typeof v === 'object') ? v : {};
    const c = parseInt(o.count, 10);
    const to = parseInt(o.to, 10);
    return {
        count: (Number.isFinite(c) && c >= 1 && c <= 9999) ? Math.floor(c) : 0,
        to: (Number.isFinite(to) && to >= 1) ? Math.floor(to) : 0
    };
}

// ★ 谁在引用第 toNo 张表（1 起）：返回引用它的表序号数组（1 起）
//   用途：① 特殊表身份标记 ② 删表前拦截 ③ 保存校验
function jobTablesReferencing(toNo) {
    const n = parseInt(toNo, 10) || 0;
    const out = [];
    if (n < 1 || typeof jobTables === 'undefined' || !Array.isArray(jobTables)) return out;
    jobTables.forEach(function (t, i) {
        const o = jobNormOnRestart(t && t.onRestart);
        if (o.count > 0 && o.to === n && i + 1 !== n) out.push(i + 1);
    });
    return out;
}

// ★ 被引用即特殊表（不参与按关卡选表）—— 与 agent 侧 engine 的派生口径一致
function jobTableIsSpecial(idx0) {
    if (typeof jobTables === 'undefined' || !Array.isArray(jobTables)) return false;
    const no = idx0 + 1;
    return jobTablesReferencing(no).length > 0;
}

// 与 engine.JobSet.level_tables 同步。全表互相引用时仍按图层选出开局表。
function jobLevelTableIndices(tables = jobTables) {
    const special = new Set();
    const all = tables.map(function (t, i) {
        const o = jobNormOnRestart(t && t.onRestart);
        if (o.count > 0 && o.to > 0 && o.to !== i + 1) special.add(o.to - 1);
        return i;
    });
    const normal = all.filter(function (i) { return !special.has(i); });
    return normal.length ? normal : all;
}

// ★ 保存前的「重开换表」校验（返回错误文案数组；空 = 通过）
//   ① 悬空引用：to 指向不存在的表
//   ② 普通表区间撞车：两张**普通表** from_level 相同（按关卡选表时会互相遮死）
//      —— 这一条专门抓「原本是特殊表、失去引用后变回普通表、from_level 又和别的表撞」
function jobValidateOnRestart() {
    const errs = [];
    if (typeof jobTables === 'undefined' || !Array.isArray(jobTables)) return errs;
    const n = jobTables.length;

    // ① 悬空引用
    jobTables.forEach(function (t, i) {
        const o = jobNormOnRestart(t && t.onRestart);
        if (o.count > 0 && o.to >= 1 && o.to > n) {
            errs.push('表' + (i + 1) + ' 的「重开换表」目标 表' + o.to
                + ' 不存在（作业集只有 ' + n + ' 张表）');
        }
    });

    // ② 普通表 from_level 撞车（图层模式不管 —— 它按 levels 优先级盖）
    const candidates = jobLevelTableIndices();
    const layered = candidates.some(function (i) {
        return Array.isArray(jobTables[i].levels);
    });
    if (!layered) {
        const byFrom = {};
        candidates.forEach(function (i) {
            const t = jobTables[i];
            const f = (t && t.from_level) ? parseInt(t.from_level, 10) : 1;
            const k = String(Number.isFinite(f) ? f : 1);
            (byFrom[k] = byFrom[k] || []).push(i + 1);
        });
        Object.keys(byFrom).forEach(function (k) {
            const list = byFrom[k];
            if (list.length > 1) {
                errs.push('表' + list.join(' / 表')
                    + ' 的起始关卡都是 ' + k + '（都是普通表，按关卡选表会互相遮死）。'
                    + '如果是「特殊表失去引用后变回普通表」，请给它填一个不冲突的起始关卡，'
                    + '或者恢复引用关系');
            }
        });
    }
    return errs;
}

function jobNewTable() {
    // ★ 新建之前先把「当前正在编辑的棋盘」存回它所属的表。
    //   否则新表会把全局 boardEarly 覆盖，上一个阵容的布阵就丢了。
    //   （jobSaveCurrentBoard 依赖 currentTable，所以必须在切 before 表之前调）
    if (jobTables.length > 0) jobSaveCurrentBoard();

    const last = jobTables.length > 0 ? jobTables[jobTables.length - 1] : null;
    const t = {
        from_level: 1,
        to_level: '',
        label: '',                // 表名（布局配置里可改；空 = 显示「表N」）
        colorIdx: null,           // ★ 固定色块序号（随表走，删除/调层不变色；新建复用最小空位）
        iconPlant: '',            // 表格头像：指定的植物名（空 = 跟随槽1）
        iconMode: 'auto',         // auto=槽1植物(无植物退回色块) / plant=指定植物 / color=强制色块
        // ★ 关卡覆盖：picks = 单点关卡列表（相位模式曾下架调整，将来回归再议）
        cover: { picks: [] },
        levels: null,             // 物化缓存（null = 待算；由 jobNormalizeCover 维护）
        lineupMode: 'plants',
        deckNo: 1,
        loopPlant: false,
        oncePlant: false,
        // （inheritBoss 已移除：boss 链永远用本表自己的 boardLate，
        //   见 27-jobset-board.js 的 jobBuild）
        waveEnabled: false,
        slots: {},
        // ---- boss 关阵容（与普通关独立；bossLineupMode='' = 完全沿用普通关）----
        bossLineupMode: '',       // '' = 沿用普通关 | 'plants' = 单独选卡 | 'deck' = 切换编队
        bossDeckNo: 1,            // boss 关编队号（bossLineupMode='deck' 时生效）
        bossSlots: {},            // boss 关槽位覆盖层，三态：key 不存在=沿用普通关同槽 / null=已删除（boss 不用这个槽）/ '植物名'=覆盖
        // ---- 神器（占位：暂无图片资源，暂无 UI；参与导出与运行时阵容签名）----
        artifact: null,           // 普通关神器
        bossArtifact: null,       // boss 关神器（null = 沿用普通关）
        // ---- 普通关配置 ----
        slotOrder: null,          // 单次链的槽位顺序（拖动链条调整）
        loopOrder: null,          // 循环链的槽位顺序
        endOrder: null,           // 收尾链的槽位顺序（最后一波执行一次；仅普通关）
        slotModes: {},            // 槽的放置形态：{ card1:'once'|'loop', feed:..., shovel:... }
        waitAfter: {},            // 动作后的等待秒数：{ 'once|card2|r,c|seq': 3, ... }
        endType: 'detect',        // 收尾类型：detect=识别僵尸头像 / loops=循环链跑满 N 圈
        endPostDelay: 15000,      // 收尾前等待 = 收尾检测节点 post_delay（ms，仅 detect）
        endLoopCount: 3,          // 循环链跑满 N 圈（仅 loops：N=0 也至少跑 1 圈；★ 2026-12-07 口径 = 总圈数）
        endAfterAction: 'sub',    // 收尾超时后动作：sub=执行子动作 / restart=重开 / settle=等待结算
        // 模型：GPT-6，思考强度：未知
        endSettleMs: JOB_END_SETTLE_MS_DEFAULT,
        endSubAction: 'loop',     // 子动作：once=单次动作 / loop=循环动作 / end=收尾动作
        // ---- boss 关配置（与普通关完全独立；null = 未配置 -> boss 关只等结算）----
        bossSlotOrder: null,      // boss 关单次链顺序
        bossLoopOrder: null,      // boss 关循环链顺序
        bossEndOrder: null,       // boss 关收尾链顺序（2026-12-06 恢复：boss 也允许收尾）
        // ★ 2026-12-07：「本关重开满 N 次 → 收尾」这个触发已按用户要求删除
        //   （它会自锁：要先重开过 N 次，而重开只能由收尾链产生）。
        //   boss 现在与普通关一样，只由「循环链跑满 N 圈」（endLoopCount）触发。
        //   `bossEndAfterRestarts` 字段不再读写；老作业集里残留的键会被忽略。
        // ★ boss 收尾参数按关别分开（2026-12-06）：null = 沿用普通关；
        //   用户在 boss 面板改过才会写具体值。
        bossEndAfterAction: null, // 'sub' | 'restart' | 'settle'
        bossEndSubAction: null,   // 'once' | 'loop' | 'end'
        bossEndSettleMs: null,    // 等待结算时长（仅 settle）
        // ★ 2026-12-06：战前动作（设计见 HANDOFF §10.28；**后端待接入**）
        //   值 = null（不设置 / boss 侧=沿用普通关）| true（开）| false（关）。
        //   现在只做到「UI + 存盘 + 导出/读回」，runtime 还不消费。
        autoWave: null,           // 自动刷新下一波（普通关；boss 关不做战前动作）
        zombieSpeed: null,        // 僵尸场外加速（普通关；boss 关不做战前动作）
        battleWaitMs: 0,          // 战前等待（毫秒；0 = 不等）
        bossSlotModes: {},        // boss 关槽位形态
        bossWaitAfter: {},        // boss 关动作后等待
        supplyPicks: null,        // 补给选取顺序（每个阵容独立；null -> 首次渲染时填默认）
        // ★ 失败后行为（2026-11-02，**每张表单独设**）：把 MAA option「失败后选项」
        //   搬进网页。三档 stop / reset / continue，默认 stop（= 注入 []，与 pipe 原值一致）。
        failAfter: JOB_FAIL_AFTER_DEFAULT,
        // ★ 重开换表（2026-11-02，表级）：本关重开满 count 次 -> 切到第 to 张表。
        //   count=0 / to=0 = 不切换。★ 被别人 `to` 指向的表**自动算特殊表**
        //   （不参与按关卡选表），身份由 agent 侧 engine 派生，文件里不写 special 标记。
        onRestart: { count: 0, to: 0 },
        // （innerWaits 已移除：从未有过消费者，纯遗留字段）
        boardEarly: Array.from({ length: rows }, () => Array(cols).fill(null).map(() => [])),
        boardLate: Array.from({ length: rows }, () => Array(cols).fill(null).map(() => []))
    };
    for (let i = 1; i <= 8; i++) t.slots[i] = '';
    // 默认形态：单次（铺开局为主；要循环再右键/F 切）
    jobAllSlotKeys().forEach(function (k) { t.slotModes[k] = 'once'; });
    // ★ 预留接口字段（16-jobset-reserved.js）：preBattle / pickFavorite / pickTiers
    //   只给默认值，不接任何界面（用户要求「只留接口，不写功能」，见 §10.10）。
    if (typeof jobReservedDefaults === 'function') jobReservedDefaults(t);
    if (last) {
        // ★★ 棋盘与槽位严格对应（用户要求）：新表槽位是全空的，
        //   那么棋盘/链条/落点等待也必须全空 —— 不能只继承 boss 棋盘
        //   而槽位是空的（棋盘上有植物、槽位列表没植物 = 数据对不上）。
        //   所以这里**不继承** boardLate / slotOrder / loopOrder / endOrder /
        //   bossSlotOrder / bossLoopOrder / bossSlotModes / waitAfter / bossWaitAfter。
        //
        //   只沿用**纯参数**（不引用任何槽位/落点）：收尾的类型/延时/超时后动作，
        //   用户调过的话新表接着用，免得每张表都重调一遍。
        if (last.endType === 'loops') t.endType = 'loops';
        if (typeof last.endPostDelay === 'number') t.endPostDelay = last.endPostDelay;
        if (typeof last.endLoopCount === 'number' && last.endLoopCount >= 0) t.endLoopCount = last.endLoopCount;
        if (last.endAfterAction === 'restart' || last.endAfterAction === 'settle') t.endAfterAction = last.endAfterAction;
        if (typeof last.endSettleMs === 'number') t.endSettleMs = last.endSettleMs;
        if (last.endSubAction === 'once' || last.endSubAction === 'end') t.endSubAction = last.endSubAction;
    }
    jobTables.push(t);
    // ★ 新表成为当前编辑对象 —— 否则后续 jobSaveCurrentBoard 会写错表
    currentTable = jobTables.length - 1;
    // ★ 第一张表默认铺满 1-149（兼容空白模板语义；后续新表默认不覆盖任何关，
    //   在布局配置弹窗里圈关）
    if (!last) {
        for (let i = 1; i <= JOB_MAX_LV; i++) t.cover.picks.push(i);
    }
    jobNormalizeCover(t);           // 物化 levels
    return t;
}

// ============================================================
// ★★ 关卡覆盖（独占模型）
//   · 覆盖 = cover.picks 单点列表（排序去重后物化成 levels）。
//   · 一关只能属于一张表：弹窗里盖到别人的关 = 直接抢过来。
//   · 某关没人覆盖 = 不合法（保存时拦截，运行时加载报错）。
// ============================================================
const JOB_MAX_LV = 149;

// 找最小的空闲色块序号（新建表复用被删表的颜色）
function jobNextFreeColorIdx() {
    const used = {};
    jobTables.forEach(function (t) {
        if (t && Number.isInteger(t.colorIdx)) used[t.colorIdx] = 1;
    });
    let k = 0;
    while (used[k]) k++;
    return k;
}

// 保证 cover 结构合法，并把覆盖物化成 levels（排序去重）
function jobNormalizeCover(t) {
    if (!t) return;
    if (!Number.isInteger(t.colorIdx)) t.colorIdx = jobNextFreeColorIdx();
    if (!t.cover || typeof t.cover !== 'object' || !Array.isArray(t.cover.picks)) {
        t.cover = { picks: [] };
    }
    const set = {};
    t.cover.picks = t.cover.picks
        .map(function (v) { return v | 0; })
        .filter(function (v) { return v >= 1 && v <= JOB_MAX_LV; });
    t.cover.picks.forEach(function (v) { set[v] = 1; });
    t.cover.picks = Object.keys(set).map(Number);
    t.levels = t.cover.picks.slice().sort(function (a, b) { return a - b; });
}

// 图层序（数组序）第一个覆盖 lv 的表索引；-1 = 没人覆盖
function jobLevelOwner(lv, candidates = jobLevelTableIndices()) {
    for (const i of candidates) {
        const t = jobTables[i];
        if (t && Array.isArray(t.levels) && t.levels.indexOf(lv) !== -1) return i;
    }
    return -1;
}

// 1..149 里没人覆盖的关卡
function jobUncoveredLevels() {
    const out = [];
    const candidates = jobLevelTableIndices();
    for (let i = 1; i <= JOB_MAX_LV; i++) if (jobLevelOwner(i, candidates) === -1) out.push(i);
    return out;
}

// 覆盖摘要（表列表/弹窗里的一行小字）：只显示关数，区间/相位/散点细节不显示
function jobCoverText(t) {
    if (!t) return '';
    const index = jobTables.indexOf(t);
    if (index >= 0 && !jobLevelTableIndices().includes(index)) return '仅在重开时换入';
    jobNormalizeCover(t);
    return t.levels.length + ' 关';
}

function jobTableName(i) {
    const t = jobTables[i];
    const lb = t && String(t.label || '').trim();
    return '表' + (i + 1) + (lb ? '（' + lb + '）' : '');
}

function jobSaveCurrentBoard() {
    const t = jobTables[currentTable];
    if (!t) return;
    t.boardEarly = JSON.parse(JSON.stringify(boardEarly));
    t.boardLate = JSON.parse(JSON.stringify(boardLate));
}

function jobLoadTable(idx, skipSave) {
    if (!skipSave) jobSaveCurrentBoard();        // 先把旧表棋盘存回去
    const _prevTable = currentTable;
    currentTable = idx;
    const t = jobTables[idx];
    boardEarly = jobBoardOrBlank(t.boardEarly);
    boardLate = jobBoardOrBlank(t.boardLate);
    renderAllBoards();
    jobFillForm();
    jobRenderTabs();
    jobRenderSlots();
    // ★ 换表 = 换棋盘：格内落子方块窗（43）的上下文失效，直接关掉
    //   （它的 _cqCtx 存的是当时那块棋盘的**数组引用**，换表后就指向旧数组了）
    if (typeof jobCloseCellQueue === 'function') {
        try { jobCloseCellQueue(); } catch (e) { console.warn('[cellqueue] close', e); }
    }
    // ★ 换表 = 换上下文：撤销栈必须重置（否则 Ctrl+Z 会把上一张表的棋盘灌进来）。
    //   同一个表号重载（复制阵容等）不算换上下文 —— 那时**记一笔**就好，
    //   这样"复制阵容"也能被 Ctrl+Z 撤销。
    if (typeof jobUndoReset === 'function') {
        if (_prevTable !== idx) jobUndoReset();
        else if (typeof jobUndoRecord === 'function') jobUndoRecord();
    }
}

// 用存档棋盘，结构不对时退化为空白棋盘（不能只看 .length：空棋盘也是合法数据）
function jobBoardOrBlank(saved) {
    const blank = function () {
        return Array.from({ length: rows }, function () {
            return Array.from({ length: cols }, function () { return []; });
        });
    };
    if (!Array.isArray(saved) || saved.length !== rows) return blank();
    for (let r = 0; r < rows; r++) {
        if (!Array.isArray(saved[r]) || saved[r].length !== cols) return blank();
    }
    return JSON.parse(JSON.stringify(saved));
}
