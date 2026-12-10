
// ============================================================
// 备注配置弹窗（2026-10-13 建；2026-12-08 重构交互）
//
// ★ 2026-12-08 用户要求（推翻原来的四模式设计）：
//     「查看，装背挂件，都不要了，点击植物就可以详细配置阶数，挂件，之类的选项」
//   所以：
//     · 删掉「👁 查看 / 🔢 调配阶数 / 💎 佩戴挂件 / 🎭 装扮」四个模式按钮
//     · 删掉模式专用的「武装条」（阶数条 / 挂件条 / 挂件阶数条）
//     · 点任意一株植物 -> 弹出**单株配置弹窗**，阶数/挂件/挂件阶数/装扮一次配完
//   好处：以前配一株要「先切模式 -> 先选挂件 -> 再点植物」三步，现在一步。
//
// 交互（现在）：
//   点「📝 配置」-> 弹窗列出本作业集用到的神器与植物。
//   神器：点一下 = 阶数 1→2→3→4→5→任意 循环（只有一个可配项，不值得开弹窗）。
//   植物：点一下 = 弹出「单株配置」：阶数 / 挂件 / 挂件阶数 / 装扮 / 清除。
//   下面还有一块「未使用的植物」（折叠，带搜索）—— 没进阵容表的植物也能提前标好。
//
// 数据（一个字都没改，仍是跨语言契约，engine.py 在读）：
//   jobPlantNotes    = { 植物名: { tier: 1-5, pendant: "挂件中文名",
//                                  pendantTier: 1-5, costume: true } }
//   jobArtifactNotes = { 神器名: { tier: 1-5 } }
//   tier 缺省 = 任意阶数可用；pendant 缺省 = 无挂件；pendantTier 缺省 = 任意阶。
//   出口：jobGetPlantNotes() / jobSetPlantNotes(n)
//         jobGetArtifactNotes() / jobSetArtifactNotes(n)（都剪掉空备注）
//   ★ 纯标注：运行时**不消费**这些字段，只在网页上显示 + 导出给作业集。
//
// 素材：static/pendants/item_*.png（挂件，45 个，有中文名的全收录）
//       static/ranks/rank1..5.png（卡面阶数角标）
// ============================================================

const PENDANT_IMG_DIR = '/static/pendants/';
const RANK_IMG_DIR = '/static/ranks/';

// 挂件清单（对照表里有中文名的 45 个；item_hat/item_ring 无中文名未收录）
//
// ★ 2026-12-10：清单**外置到 static/data/pendants.json**（用户要求「用 json 管理资源」）。
//   这里只留空数组，由 jobLoadRefs() 异步填充（与 refs.json 同一次请求）。
//   · JOB_PENDANT_IMG（中文名 -> 图标文件名）不再是「加载时 forEach 构建」——
//     那是一次性快照，数据异步到达后就永远是空的。改成 **getter 现算**（见下）。
//   · 引用点只有 jobRenderNotes 那两处，都在函数里，到达前读到空对象也不报错。
let JOB_PENDANTS = [];
let JOB_PENDANT_IMG = {};     // 挂件中文名 -> 图标文件（jobLoadRefs 填，别直接手改）

// ---- 状态（作业集级）----
let jobPlantNotes = {};          // { 植物名: {tier, pendant, pendantTier, costume:true,
                                 //            stats: {sun, cooldown, hp, atk, interval}} }
                                 // costume = 布尔：是否需要装扮
                                 // stats = 详细属性（2026-12-08）：**不填 = 默认**，只收正整数
let jobArtifactNotes = {};       // { 神器名: {tier} }（2026-10-25 神器阶数）
let npPlantEditing = null;       // 单株配置弹窗正在编辑的植物名（null = 没开）
let npKeyword = '';              // 「未使用」区的搜索词（纯界面状态，不存盘）

// ============================================================
// 详细属性（2026-12-08 用户要求）
// ------------------------------------------------------------
//   五个可填项：阳光消耗 / 种植冷却 / 生命值 / 攻击力 / 攻击间隔
//   ★ 不填 = 默认（游戏里本来是多少就是多少）—— 所以空字符串一律剪掉，
//     不写进作业集，导出时整个 stats 字段都不出现。
//   ★ 只收数字（正整数）。手输别的（小数/负数/字母）一律当「没填」。
//   ★ 存在 plant_notes.<植物名>.stats 下，仍是**纯标注**（运行时不消费）。
//     ⚠️ 后端 engine._parse_plant_notes() 目前只保留 tier/pendant/costume，
//        会把这个字段过滤掉；编辑器读回走的是作业集 JSON 原文（28-jobset-io），
//        所以网页端自洽。将来真要让运行时消费，得同时改 engine.py 的白名单。
// ============================================================
// ★ 2026-12-10：五个属性定义**外置到 static/data/refs.json 的 plantStats**
//   （用户要求「用 json 管理资源」）。这里留空数组，由 jobLoadRefs() 填充。
//   引用点全在函数里（弹窗渲染时读），到达前读到空数组 = 属性区不显示，不报错。
let JOB_PLANT_STATS = [];


// 把一个属性值洗成「非负整数」；空 / 非法 -> null（= 没填，走游戏默认）
//   ★ 用 null 而不是 0 当「没填」：阳光消耗 0 是真实存在的（免费植物），
//     用 0 当哨兵会把「填了 0」和「没填」混成同一个状态。
function _npStatVal(v, def) {
    if (v === null || v === undefined || v === '') return null;
    const n = parseInt(v, 10);
    if (!Number.isFinite(n) || n < 0) return null;
    return Math.min(n, def.max);
}

// 从备注里取出洗好的 stats（只留有值的键；全空 -> {}）
function _npStatsOf(note) {
    const out = {};
    const raw = (note && note.stats && typeof note.stats === 'object') ? note.stats : {};
    JOB_PLANT_STATS.forEach(function (d) {
        const v = _npStatVal(raw[d.key], d);
        if (v !== null) out[d.key] = v;
    });
    return out;
}

// ============================================================
// 基因（2026-12-08 用户要求）
// ------------------------------------------------------------
//   ★ 所有植物都可以设，取值 1..10，0 = 没设（不写进作业集）。
//   ★ 存在 plant_notes.<植物名>.gene 下，和 tier/pendant 同层。
//   ★ 图标 static/gene_coin.webp（用户提供的「基因币」图，已转 webp）。
//   ⚠️ 与 stats 一样，运行时 engine._parse_plant_notes() 目前不认这个字段，
//      纯前端标注；编辑器读回走 JSON 原文，所以网页端自洽。
// ============================================================
const JOB_GENE_MAX = 10;
const JOB_GENE_IMG = '/static/gene_coin.webp';

// 洗成 1..10 或 0（0 = 没设 / 非法）
function _npGeneVal(v) {
    const n = parseInt(v, 10);
    if (!Number.isFinite(n) || n < 1) return 0;
    return Math.min(n, JOB_GENE_MAX);
}

// ============================================================
// 局外选卡分布建议（2026-12-08 用户要求）
// ------------------------------------------------------------
//   ★ 参数：五档卡色各给一个「建议数量」，总和恒为 80。
//   ★ 未改动时上限 80（全给橙卡）：橙 80 / 其余 0。
//   ★ 硬约束（用户原话）：局内选卡（= 阵容表在用植物）里已经出现的卡色，
//     该卡色的建议数**不能小于**它已被占用的个数；总数依旧 80。
//     例如阵容表用了 1 株橙卡 -> 橙卡下限 1，剩余 79 按用户分配。
//   ★ 结构调整策略：改某一档时，差额从「还有余量可减」的卡色里补/扣，
//     总和超过 80 时按 白 -> 绿 -> 蓝 -> 紫 -> 橙 的顺序扣，保证总和 <= 80 且不跌破各档下限。
//     ★ 2026-12-08 用户更正：总数可以小于 80（只是不能大于 80），所以不做补足。
//   ★ 纯标注，存在 outer_pick.dist（不参与运行时选取）。
// ============================================================
// ★ 2026-12-10：稀有度档位 / 配色 / 总数**外置到 static/data/refs.json**
//   （rarities / rarityColor / outerDistTotal）。这里留空/默认值，由 jobLoadRefs() 填充。
//   引用点全在函数里（弹窗与分布计算时读），到达前读到空数组不报错。
//   ⚠️ 顺序有语义（白 -> 绿 -> 蓝 -> 紫 -> 橙 的扣减顺序），改 JSON 时别乱调。
let JOB_OUTER_DIST_TOTAL = 80;
let JOB_OUTER_RARITIES = [];        // 与 data/plants.json 的 rarity 一致
let JOB_OUTER_RARITY_COLOR = {};

// ★ 2026-12-11：品质映射（品质 -> 序号 / 卡背图 / 颜色）也搬进 refs.json 了。
//   以前 RARITY_TO_RARE 硬写在 27e、卡背图路径硬拼在 6 个文件里（rare_<n>.webp），
//   加一个品质要改 6 处。现在唯一真源 = refs.json 的 plantRarity + cardBg。
//   这里只留**兜底默认值**（refs.json 没到达 / 老缓存时仍能画对现有 5 档）。
let JOB_PLANT_RARITY = {
    '白': { rare: 0, color: '#94a3b8' },
    '绿': { rare: 1, color: '#22a65e' },
    '蓝': { rare: 2, color: '#2d7aff' },
    '紫': { rare: 3, color: '#7c3aed' },
    '橙': { rare: 4, color: '#f5b40a' }
};
let JOB_CARD_BG_TPL = 'static/card_bg/rare_{rare}.webp';

// 品质名 -> 序号（0~4）。未知品质按 0（白卡）—— 与旧 RARITY_TO_RARE 的兜底一致。
function jobRarityToRare(rarity) {
    const e = JOB_PLANT_RARITY[String(rarity || '').trim()];
    return e ? e.rare : 0;
}

// 品质名 -> 配色（唯一出口；38 的局外分布 / 49 的有机层都走它）
function jobRarityColor(rarity) {
    const k = String(rarity || '').trim();
    const e = JOB_PLANT_RARITY[k];
    if (e && e.color) return e.color;
    return JOB_OUTER_RARITY_COLOR[k] || '#94a3b8';
}

// 品质序号 -> 卡背图路径（唯一出口；替换掉 6 处手拼 'static/card_bg/rare_' + n + '.webp'）
//   ★ 传品质名也行：jobCardBgPath('橙') / jobCardBgPath(4) 都对。
function jobCardBgPath(rarityOrRare) {
    let n;
    if (typeof rarityOrRare === 'number') n = rarityOrRare;
    else n = jobRarityToRare(rarityOrRare);
    if (!Number.isFinite(n) || n < 0) n = 0;
    return String(JOB_CARD_BG_TPL).replace('{rare}', String(n));
}

// 植物对象 -> 品质序号（p.rare 优先，其次按 p.rarity 查表）—— 唯一出口
function jobPlantRare(p) {
    if (p && typeof p.rare === 'number') return p.rare;
    return jobRarityToRare(p && p.rarity);
}

// ============================================================
// 对照表异步加载（2026-12-10，用户要求「用 json 管理资源」）
// ------------------------------------------------------------
//   一次性取两个文件：
//     static/data/pendants.json -> JOB_PENDANTS + JOB_PENDANT_IMG（中文名 -> 图标）
//     static/data/refs.json     -> JOB_PLANT_STATS / JOB_OUTER_RARITIES /
//                                  JOB_OUTER_RARITY_COLOR / JOB_OUTER_DIST_TOTAL
//   到达后若备注弹窗正开着，补画一次（同 plants.json 的「到达后补画」模式）。
//   ★ 宽松策略：单个文件失败只影响它自己那块，另一个照常生效；绝不 throw。
// ============================================================
function jobLoadRefs() {
    if (typeof fetch !== 'function') return Promise.resolve(false);
    const getJSON = function (url) {
        return fetch(url, { cache: 'no-store' }).then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        });
    };
    const pPendant = getJSON('/static/data/pendants.json').then(function (raw) {
        const list = (raw && Array.isArray(raw.pendants)) ? raw.pendants : [];
        const arr = [];
        const map = {};
        list.forEach(function (p) {
            const nm = (p && typeof p.name === 'string') ? p.name.trim() : '';
            const im = (p && typeof p.img === 'string') ? p.img.trim() : '';
            if (!nm) { console.warn('[pendants] 有一条挂件缺 name，已跳过'); return; }
            if (map[nm]) { console.warn('[pendants] 挂件名重复「' + nm + '」，已跳过'); return; }
            arr.push({ img: im, name: nm });
            if (im) map[nm] = im;
        });
        JOB_PENDANTS = arr;
        JOB_PENDANT_IMG = map;
        console.log('[pendants] 已加载：' + arr.length + ' 个挂件');
        return true;
    }).catch(function (e) {
        console.warn('[pendants] 加载失败', e);
        return false;
    });
    const pRefs = getJSON('/static/data/refs.json').then(function (raw) {
        const r = raw || {};
        if (Array.isArray(r.plantStats) && r.plantStats.length) {
            JOB_PLANT_STATS = r.plantStats.filter(function (d) {
                return d && typeof d.key === 'string' && d.key;
            });
        }
        if (Array.isArray(r.rarities) && r.rarities.length) {
            JOB_OUTER_RARITIES = r.rarities.filter(function (x) { return typeof x === 'string' && x; });
        }
        if (r.rarityColor && typeof r.rarityColor === 'object') {
            JOB_OUTER_RARITY_COLOR = r.rarityColor;
        }
        // ★ 2026-12-11：品质映射（品质 -> 序号 / 颜色）+ 卡背图路径模板
        if (r.plantRarity && typeof r.plantRarity === 'object') {
            const pr = {};
            Object.keys(r.plantRarity).forEach(function (k) {
                const e = r.plantRarity[k];
                if (!e || typeof e !== 'object') return;
                const n = parseInt(e.rare, 10);
                if (!Number.isFinite(n) || n < 0) {
                    console.warn('[refs] plantRarity「' + k + '」的 rare 不是非负整数，已跳过');
                    return;
                }
                pr[k] = { rare: n, color: (typeof e.color === 'string') ? e.color : '' };
            });
            if (Object.keys(pr).length) JOB_PLANT_RARITY = pr;
        }
        if (r.cardBg && typeof r.cardBg.path === 'string' && r.cardBg.path.trim()) {
            JOB_CARD_BG_TPL = r.cardBg.path.trim();
        }
        const tot = parseInt(r.outerDistTotal, 10);
        if (Number.isFinite(tot) && tot > 0) JOB_OUTER_DIST_TOTAL = tot;
        console.log('[refs] 已加载：稀有度 ' + JOB_OUTER_RARITIES.length
            + ' 档 / 品质映射 ' + Object.keys(JOB_PLANT_RARITY).length
            + ' 档 / 属性 ' + JOB_PLANT_STATS.length + ' 项');
        return true;
    }).catch(function (e) {
        console.warn('[refs] 加载失败', e);
        return false;
    });
    return Promise.all([pPendant, pRefs]).then(function () {
        // 到达后补画（只画「正开着」的那几个，避免无谓重绘）：
        //   jobRenderNotesPicker  = 📝 配置弹窗（植物/神器列表）
        //   jobRenderPlantConfig  = 单株配置弹窗（阶数/挂件/属性——最依赖这几张表）
        // 两个函数都在本文件里，且都自带「元素不存在就 return」的保护。
        try {
            if (typeof jobRenderNotesPicker === 'function') jobRenderNotesPicker();
        } catch (e) { console.warn('[refs] 补画备注列表失败', e); }
        try {
            if (typeof jobRenderPlantConfig === 'function') jobRenderPlantConfig();
        } catch (e) { console.warn('[refs] 补画单株配置失败', e); }
        return true;
    });
}


// 出口：导出/缓存用（剪掉「任意阶 + 无挂件 + 无装扮 + 无属性」的空备注）
function jobGetPlantNotes() {
    const out = {};
    Object.keys(jobPlantNotes).forEach(function (name) {
        const n = jobPlantNotes[name] || {};
        const tier = parseInt(n.tier) || 0;
        const pendant = (typeof n.pendant === 'string' && n.pendant) ? n.pendant : '';
        const ptier = parseInt(n.pendantTier) || 0;
        const costume = !!n.costume;
        const stats = _npStatsOf(n);
        const hasStats = Object.keys(stats).length > 0;
        const gene = _npGeneVal(n.gene);
        if (tier >= 1 && tier <= 5 || pendant || costume || hasStats || gene >= 1) {
            out[name] = {};
            if (tier >= 1 && tier <= 5) out[name].tier = tier;
            if (pendant) {
                out[name].pendant = pendant;
                if (ptier >= 1 && ptier <= 5) out[name].pendantTier = ptier;
            }
            if (costume) out[name].costume = true;
            if (hasStats) out[name].stats = stats;
            if (gene >= 1) out[name].gene = gene;
        }
    });
    return out;
}
function jobSetPlantNotes(notes) {
    jobPlantNotes = {};
    if (notes && typeof notes === 'object') {
        Object.keys(notes).forEach(function (name) {
            const n = notes[name] || {};
            const tier = parseInt(n.tier) || 0;
            const pendant = (typeof n.pendant === 'string' && n.pendant) ? n.pendant : '';
            const ptier = parseInt(n.pendantTier) || 0;
            const costume = !!n.costume;   // 旧版字符串装扮名也视为「需要装扮」
            const stats = _npStatsOf(n);
            jobPlantNotes[name] = {};
            if (tier >= 1 && tier <= 5) jobPlantNotes[name].tier = tier;
            if (pendant) {
                jobPlantNotes[name].pendant = pendant;
                if (ptier >= 1 && ptier <= 5) jobPlantNotes[name].pendantTier = ptier;
            }
            if (costume) jobPlantNotes[name].costume = true;
            if (Object.keys(stats).length) jobPlantNotes[name].stats = stats;
            const gene = _npGeneVal(n.gene);
            if (gene >= 1) jobPlantNotes[name].gene = gene;
        });
    }
    if (document.getElementById('notesPicker')) jobRenderNotesPicker();
}

// 神器阶数备注（2026-10-25）：结构与植物同款，剪掉「任意阶」的空备注
function jobGetArtifactNotes() {
    const out = {};
    Object.keys(jobArtifactNotes).forEach(function (name) {
        const tier = parseInt((jobArtifactNotes[name] || {}).tier) || 0;
        if (tier >= 1 && tier <= 5) out[name] = { tier: tier };
    });
    return out;
}
function jobSetArtifactNotes(notes) {
    jobArtifactNotes = {};
    if (notes && typeof notes === 'object') {
        Object.keys(notes).forEach(function (name) {
            const tier = parseInt((notes[name] || {}).tier) || 0;
            if (tier >= 1 && tier <= 5) jobArtifactNotes[name] = { tier: tier };
        });
    }
    if (document.getElementById('notesPicker')) jobRenderNotesPicker();
}

// ---- 聚合：阵容表里的植物 / 局外选卡额外选的植物 / 神器 ----
// ★ 2026-12-08 用户更正：「使用的植物是阵容表中使用的植物，
//   局外选卡选上但是阵容表没有的不标黄框」。
//   所以这里把两类分开返回，不再合并成一个 plants：
//     plants    = **阵容表**槽位（普通 + boss 覆盖）里的植物  -> 黄框，进主区
//     outerOnly = 局外 80 选卡选了、但阵容表里没有的植物      -> 不进主区，
//                 归到「未使用」里的一个专门分组（用户 2026-12-08 定）
function jobCollectUsed() {
    const tablePlants = new Set(), outerPlants = new Set(), artifacts = new Set();
    (jobTables || []).forEach(function (t) {
        if (!t) return;
        Object.keys(t.slots || {}).forEach(function (k) { const v = t.slots[k]; if (v) tablePlants.add(v); });
        Object.keys(t.bossSlots || {}).forEach(function (k) { const v = t.bossSlots[k]; if (v) tablePlants.add(v); });
        if (t.artifact) artifacts.add(t.artifact);
        if (t.bossArtifact) artifacts.add(t.bossArtifact);
    });
    if (typeof jobOuterPick !== 'undefined' && jobOuterPick) {
        (jobOuterPick.plants || []).forEach(function (p) { if (p) outerPlants.add(p); });
    }
    // 局外选卡里也可能出现阵容表的植物（顺序表 order 里会带）—— 那些仍算「阵容表」
    const outerOnly = [...outerPlants].filter(function (n) { return !tablePlants.has(n); });
    return { plants: [...tablePlants], outerOnly: outerOnly, artifacts: [...artifacts] };
}

// ---- 局外选卡分布建议：数据层 ----
// 取某个植物名的稀有度（白/绿/蓝/紫/橙）；查不到返回 ''
function _npRarityOf(name) {
    if (typeof plantCache === 'undefined' || !plantCache) return '';
    const p = plantCache.find(function (x) { return x && x.name === name; });
    return (p && JOB_OUTER_RARITIES.indexOf(p.rarity) !== -1) ? p.rarity : '';
}

// 阵容表在用的植物按卡色计数 —— 这就是每档的「硬下限」
function _npTableRarityCounts() {
    const out = {};
    JOB_OUTER_RARITIES.forEach(function (r) { out[r] = 0; });
    jobCollectUsed().plants.forEach(function (n) {
        const r = _npRarityOf(n);
        if (r) out[r] += 1;
    });
    return out;
}

// 读当前分布（没设过 / 字段非法 -> 全给橙卡 80）
function _npOuterDistRaw() {
    const d = {};
    const src = (typeof jobOuterPick !== 'undefined' && jobOuterPick && jobOuterPick.dist
        && typeof jobOuterPick.dist === 'object') ? jobOuterPick.dist : null;
    JOB_OUTER_RARITIES.forEach(function (r) {
        const v = src ? parseInt(src[r], 10) : NaN;
        d[r] = Number.isFinite(v) && v >= 0 ? Math.min(v, JOB_OUTER_DIST_TOTAL) : null;
    });
    return d;
}

// ★ 归一化：结果是「总和 <= 80、每档 >= 阵容表占用数」的一份合法分布。
//   ★ 2026-12-08 用户更正：**总数可以小于 80，只是不能大于 80**。
//     所以「差额补给橙卡」这条兜底规则已经删掉了 —— 用户拖多少就是多少。
//   规则：① 每档先顶到下限（阵容表占用数）② 总和超 80 时按 白->绿->蓝->紫->橙 扣回去
function jobOuterDistNormalize(dist) {
    const mins = _npTableRarityCounts();
    const out = {};
    const fixed = dist || _npOuterDistRaw();
    JOB_OUTER_RARITIES.forEach(function (r) {
        const want = (fixed[r] === null || fixed[r] === undefined) ? null : parseInt(fixed[r], 10);
        const base = Number.isFinite(want) ? Math.max(0, want) : 0;
        out[r] = Math.max(base, mins[r]);
    });
    // 若用户从没设过（全 null）-> 默认全给橙卡
    const neverSet = JOB_OUTER_RARITIES.every(function (r) { return fixed[r] === null; });
    if (neverSet) {
        JOB_OUTER_RARITIES.forEach(function (r) { out[r] = mins[r]; });
        out['橙'] = Math.max(mins['橙'], JOB_OUTER_DIST_TOTAL - JOB_OUTER_RARITIES
            .filter(function (r) { return r !== '橙'; })
            .reduce(function (s, r) { return s + out[r]; }, 0));
    }
    // 总和修正：★ 只处理「超出」。「不足 80」是合法的，不再补足（2026-12-08 用户定：
    //   总数可以小于 80，只是不能大于 80）。
    //   扣的顺序是 白->绿->蓝->紫->橙（低档先被削），橙卡是兜底档、最后才动。
    const order = JOB_OUTER_RARITIES.slice();          // 白->绿->蓝->紫->橙
    let sum = order.reduce(function (s, r) { return s + out[r]; }, 0);
    if (sum > JOB_OUTER_DIST_TOTAL) {
        let over = sum - JOB_OUTER_DIST_TOTAL;
        // 从白开始往下扣，但每档不低于下限
        for (let i = 0; i < order.length && over > 0; i++) {
            const r = order[i];
            const room = out[r] - mins[r];
            const take = Math.min(room, over);
            if (take > 0) { out[r] -= take; over -= take; }
        }
        // 扣到所有档都贴住下限仍超额 -> 说明下限之和 > 80，无法满足，原样返回
    }
    return out;
}

// 读（对外）：返回归一化后的分布
function jobGetOuterDist() { return jobOuterDistNormalize(_npOuterDistRaw()); }

// 写：归一化后存进 jobOuterPick.dist
function jobSetOuterDist(dist) {
    if (typeof jobOuterPick === 'undefined' || !jobOuterPick) return;
    const norm = jobOuterDistNormalize(dist);
    jobOuterPick.dist = norm;
    if (typeof jobRenderNotesPicker === 'function') jobRenderNotesPicker();
    if (typeof jobSaveLocal === 'function') jobSaveLocal();
}

// 重置为默认（全给橙卡，扣除下限）
function jobResetOuterDist() {
    if (typeof jobOuterPick === 'undefined' || !jobOuterPick) return;
    delete jobOuterPick.dist;
    if (typeof jobRenderNotesPicker === 'function') jobRenderNotesPicker();
    if (typeof jobSaveLocal === 'function') jobSaveLocal();
}

function _npPlantImg(name) {
    const p = (plantCache || []).find(function (x) { return x && x.name === name; });
    return (p && p.img) ? p.img : '';
}
function _npArtifactImg(name) {
    if (typeof jobArtifactOf !== 'function') return '';
    const a = jobArtifactOf(name);
    if (!a) return '';
    let img = a.img || (a.en ? ('static/artifact/artifact_' + a.en + '.webp') : '');
    if (img && img[0] !== '/') img = '/' + img;
    return img;
}

// ============================================================
// 单株植物配置弹窗（2026-12-08）
// ------------------------------------------------------------
// ★ 记录点顺序（铁律，§10.8-H）：改数据 -> 重绘（本弹窗 + 主网格）-> 最后 jobSaveLocal()
//   调换顺序 = 按 Ctrl+Z 第一下看起来没反应（重绘本身会改数据）。
// ============================================================

// 统一提交：改完数据后走这一个口（顺序不能改）
function _npPlantCommit() {
    jobRenderPlantConfig();
    if (typeof jobRenderNotesPicker === 'function') jobRenderNotesPicker();
    if (typeof jobSaveLocal === 'function') jobSaveLocal();
}

// 小按钮（阶数 / 装扮共用）：on = 当前选中
function _nppBtn(label, on, onClick, tip) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'npp-item' + (on ? ' npp-on' : '');
    b.textContent = label;
    if (tip) b.title = tip;
    b.addEventListener('click', onClick);
    return b;
}

// 带图的小按钮（挂件用）
function _nppImgBtn(src, label, on, onClick) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'npp-item npp-item-img' + (on ? ' npp-on' : '');
    b.title = label;
    const im = document.createElement('img');
    im.src = src;
    im.alt = label;
    b.appendChild(im);
    b.addEventListener('click', onClick);
    return b;
}

function jobRenderPlantConfig() {
    const name = npPlantEditing;
    if (!name) return;
    const note = jobPlantNotes[name] || {};
    const tier = parseInt(note.tier) || 0;
    const pendant = note.pendant || '';
    const ptier = parseInt(note.pendantTier) || 0;
    const costume = !!note.costume;

    // ---- 标题 / 副标题（品质 + 识别图情况，数据来自 /plants）----
    const tt = document.getElementById('nppTitle');
    if (tt) tt.textContent = name;
    const sub = document.getElementById('nppSub');
    if (sub) {
        const bits = [];
        const p = (typeof plantCache !== 'undefined' && plantCache)
            ? plantCache.find(function (x) { return x && x.name === name; }) : null;
        if (p && p.rarity) bits.push(p.rarity + '卡');
        if (p && typeof jobPlantAvail === 'function') {
            const av = jobPlantAvail(p);
            if (!av.hasImg) bits.push('⛔ 无局内识别图');
            else if (av.sup === 'collected') bits.push('超装 ' + av.supCount + ' 个');
            else if (av.sup === 'missing') bits.push('⚠️ 缺超装图');
        }
        sub.textContent = bits.join(' · ');
    }

    // ---- 阶数 ----
    const tr = document.getElementById('nppTierRow');
    if (tr) {
        tr.innerHTML = '';
        tr.appendChild(_nppBtn('任意', tier === 0, function () {
            if (jobPlantNotes[name]) delete jobPlantNotes[name].tier;
            setStatus('🔢 ' + name + ' → 任意阶数');
            _npPlantCommit();
        }, '不限制阶数（默认）'));
        for (let i = 1; i <= 5; i++) {
            (function (k) {
                tr.appendChild(_nppBtn(String(k), tier === k, function () {
                    jobPlantNotes[name] = jobPlantNotes[name] || {};
                    jobPlantNotes[name].tier = k;
                    setStatus('🔢 ' + name + ' → ' + k + ' 阶启用');
                    _npPlantCommit();
                }, k + ' 阶启用'));
            })(i);
        }
    }

    // ---- 基因（2026-12-08）：1..10，0/不设 = 无基因 ----
    const gr = document.getElementById('nppGeneRow');
    if (gr) {
        const gene = _npGeneVal(note.gene);
        gr.innerHTML = '';
        gr.appendChild(_nppBtn('✕ 无', gene === 0, function () {
            if (jobPlantNotes[name]) delete jobPlantNotes[name].gene;
            setStatus('🧬 ' + name + ' → 无基因');
            _npPlantCommit();
        }, '不设基因（默认）'));
        for (let i = 1; i <= JOB_GENE_MAX; i++) {
            (function (k) {
                gr.appendChild(_nppBtn(String(k), gene === k, function () {
                    jobPlantNotes[name] = jobPlantNotes[name] || {};
                    jobPlantNotes[name].gene = k;
                    setStatus('🧬 ' + name + ' → 基因 ' + k);
                    _npPlantCommit();
                }, '基因 ' + k));
            })(i);
        }
    }

    // ---- 挂件（✕ 无 + 45 个）----
    const pr = document.getElementById('nppPendantRow');
    if (pr) {
        pr.innerHTML = '';
        pr.appendChild(_nppBtn('✕ 无', !pendant, function () {
            if (jobPlantNotes[name]) {
                delete jobPlantNotes[name].pendant;
                delete jobPlantNotes[name].pendantTier;
            }
            setStatus('💎 ' + name + ' → 无挂件');
            _npPlantCommit();
        }, '这株不戴挂件'));
        JOB_PENDANTS.forEach(function (pd) {
            pr.appendChild(_nppImgBtn(
                PENDANT_IMG_DIR + pd.img, pd.name, pendant === pd.name,
                function () {
                    jobPlantNotes[name] = jobPlantNotes[name] || {};
                    jobPlantNotes[name].pendant = pd.name;
                    setStatus('💎 ' + name + ' 佩戴 ' + pd.name);
                    _npPlantCommit();
                }
            ));
        });
    }

    // ---- 挂件阶数（没戴挂件时整段隐藏）----
    const ptSec = document.getElementById('nppPendantTierSec');
    if (ptSec) ptSec.hidden = !pendant;
    const ptr = document.getElementById('nppPendantTierRow');
    if (ptr) {
        ptr.innerHTML = '';
        if (pendant) {
            ptr.appendChild(_nppBtn('任意', ptier === 0, function () {
                if (jobPlantNotes[name]) delete jobPlantNotes[name].pendantTier;
                setStatus('💎 ' + name + ' 的 ' + pendant + ' → 任意阶');
                _npPlantCommit();
            }, '挂件任意阶（默认）'));
            for (let i = 1; i <= 5; i++) {
                (function (k) {
                    ptr.appendChild(_nppBtn(String(k), ptier === k, function () {
                        jobPlantNotes[name] = jobPlantNotes[name] || {};
                        jobPlantNotes[name].pendantTier = k;
                        setStatus('💎 ' + name + ' 的 ' + pendant + ' → ' + k + ' 阶');
                        _npPlantCommit();
                    }, '挂件 ' + k + ' 阶'));
                })(i);
            }
        }
    }

    // ---- 装扮 ----
    const cr = document.getElementById('nppCostumeRow');
    if (cr) {
        cr.innerHTML = '';
        cr.appendChild(_nppBtn(costume ? '✓ 需要装扮' : '需要装扮', costume, function () {
            if (costume) {
                if (jobPlantNotes[name]) delete jobPlantNotes[name].costume;
                setStatus('🎭 ' + name + ' → 不需要装扮');
            } else {
                jobPlantNotes[name] = jobPlantNotes[name] || {};
                jobPlantNotes[name].costume = true;
                setStatus('🎭 ' + name + ' → 需要装扮');
            }
            _npPlantCommit();
        }, '点一下切换'));
    }

    // ---- 详细属性（2026-12-08）：5 个数字框，不填 = 默认 ----
    const sr = document.getElementById('nppStatsRow');
    if (sr) {
        const stats = _npStatsOf(note);
        sr.innerHTML = '';
        JOB_PLANT_STATS.forEach(function (d) {
            const wrap = document.createElement('label');
            wrap.className = 'npp-stat';
            wrap.title = d.label + '（不填 = 默认；只收数字）';

            const nm = document.createElement('span');
            nm.className = 'npp-stat-label';
            nm.textContent = d.label;
            wrap.appendChild(nm);

            const inp = document.createElement('input');
            inp.type = 'number';
            inp.className = 'npp-stat-input';
            inp.min = String(d.min);
            inp.max = String(d.max);
            inp.step = '1';
            inp.placeholder = '默认';
            inp.value = (stats[d.key] !== undefined) ? String(stats[d.key]) : '';
            // ★ 实时写回数据（不重绘，避免输入框失焦）；离开框 / 回车 / 关弹窗时才重绘+记录
            inp.addEventListener('input', function () {
                // 只认数字：清掉非数字字符（type=number 在部分浏览器仍可粘进 e/+/..）
                const raw = String(inp.value || '').replace(/[^\d]/g, '');
                if (raw !== String(inp.value || '')) inp.value = raw;
                const v = _npStatVal(raw, d);
                jobPlantNotes[name] = jobPlantNotes[name] || {};
                if (v !== null) {
                    jobPlantNotes[name].stats = jobPlantNotes[name].stats || {};
                    jobPlantNotes[name].stats[d.key] = v;
                } else if (jobPlantNotes[name].stats) {
                    delete jobPlantNotes[name].stats[d.key];
                    if (!Object.keys(jobPlantNotes[name].stats).length) {
                        delete jobPlantNotes[name].stats;
                    }
                }
            });
            // 失焦 / 回车：走标准提交（重绘 + 记录），把越界值夹回来
            const commit = function () {
                const v = _npStatVal(inp.value, d);
                inp.value = (v !== null) ? String(v) : '';
                setStatus(v !== null
                    ? '📊 ' + name + ' · ' + d.label + ' = ' + v + (d.unit || '')
                    : '📊 ' + name + ' · ' + d.label + ' = 默认');
                _npPlantCommit();
            };
            inp.addEventListener('change', commit);
            inp.addEventListener('keydown', function (e) {
                if (e.key === 'Enter') { e.preventDefault(); inp.blur(); }
            });
            wrap.appendChild(inp);

            if (d.unit) {
                const un = document.createElement('span');
                un.className = 'npp-stat-unit';
                un.textContent = d.unit;
                wrap.appendChild(un);
            }
            sr.appendChild(wrap);
        });
    }

    // ---- 底部摘要 ----
    const tip = document.getElementById('nppTip');
    if (tip) {
        const bits = [];
        if (tier >= 1) bits.push(tier + ' 阶');
        if (pendant) bits.push(pendant + (ptier >= 1 ? ' ' + ptier + '阶' : ''));
        if (costume) bits.push('需装扮');
        const nStat = Object.keys(_npStatsOf(note)).length;        if (nStat) bits.push(nStat + ' 项属性');
        tip.textContent = bits.length ? ('当前：' + bits.join(' · ')) : '当前：无标注';
    }
}

function jobOpenPlantConfig(name) {
    if (!name) return;
    const m = document.getElementById('npPlantModal');
    if (!m) return;
    npPlantEditing = name;
    jobRenderPlantConfig();
    m.classList.add('npp-open');
}

function jobClosePlantConfig() {
    const m = document.getElementById('npPlantModal');
    if (m) m.classList.remove('npp-open');
    npPlantEditing = null;
    // ★ 关窗兜底提交：数字框的 input 只改了内存，change 才记录撤销点。
    //   输入完不失焦就直接按 Esc / 点遮罩时 change 不会触发，这里补一次
    //   （jobSaveLocal 会去重，没改动时不会灌空条目）。
    //   顺序仍守铁律：改数据 -> 重绘 -> 最后记录。
    if (typeof jobRenderNotesPicker === 'function') jobRenderNotesPicker();
    if (typeof jobSaveLocal === 'function') jobSaveLocal();
}

// 清除这株的全部标注（阶数 + 挂件 + 挂件阶数 + 装扮一起清）
function jobClearPlantConfig() {
    const name = npPlantEditing;
    if (!name) return;
    delete jobPlantNotes[name];
    setStatus('🧹 已清除「' + name + '」的所有标注');
    _npPlantCommit();
}

// ============================================================
// 局外选卡分布建议 —— 渲染（2026-12-08，滑块版）
//   每档一行：卡色 · 滑块 · 数字（可手输）
//   数字受两条约束：总和 <= 80（可以不足 80）；本档 >= 阵容表里该卡色的植物数（下限）
//   ★ 用户 2026-12-08 指定：不要加减按钮，用拖动滑块展示；做成二级弹窗。
// ============================================================
function _npRenderOuterDist() {
    const dist = jobGetOuterDist();
    const mins = _npTableRarityCounts();

    // ---- 入口按钮上的总计（弹窗关着时也能看一眼）----
    const sum = JOB_OUTER_RARITIES.reduce(function (s, r) { return s + dist[r]; }, 0);
    const entrySum = document.getElementById('npDistEntrySum');
    if (entrySum) entrySum.textContent = '总计 ' + sum;
    const sub = document.getElementById('npdSub');
    if (sub) {
        sub.textContent = '拖动滑块分配，总数不超过 ' + JOB_OUTER_DIST_TOTAL;
        sub.style.color = (sum > JOB_OUTER_DIST_TOTAL) ? '#dc2626' : '#64748b';
    }

    // ---- 弹窗正文（没打开时不用建 DOM）----
    const host = document.getElementById('npdRow');
    if (!host) return;
    host.innerHTML = '';

    JOB_OUTER_RARITIES.forEach(function (r) {
        const row = document.createElement('div');
        row.className = 'npd-item';

        // 卡色标签
        const tag = document.createElement('span');
        tag.className = 'npd-tag';
        tag.textContent = r + '卡';
        tag.style.background = JOB_OUTER_RARITY_COLOR[r];
        row.appendChild(tag);

        // 滑块：0..80，最小值 = 该档下限（阵容表占用数）
        const sl = document.createElement('input');
        sl.type = 'range';
        sl.className = 'npd-range';
        sl.min = String(mins[r]);
        sl.max = String(JOB_OUTER_DIST_TOTAL);
        sl.step = '1';
        sl.value = String(dist[r]);
        sl.title = r + '卡建议 ' + dist[r] + ' 个'
            + (mins[r] ? '（下限 ' + mins[r] + '：阵容表已用）' : '');
        // ★ 拖动中：只更新数字显示，不重绘（重绘会让滑块脱手）
        const num = document.createElement('input');
        num.type = 'number';
        num.className = 'npd-num';
        num.min = String(mins[r]);
        num.max = String(JOB_OUTER_DIST_TOTAL);
        num.step = '1';
        num.value = String(dist[r]);
        num.title = '也可以直接输入数字';
        const fill = document.createElement('span');
        fill.className = 'npd-fill';
        fill.style.background = JOB_OUTER_RARITY_COLOR[r];

        sl.addEventListener('input', function () {
            num.value = sl.value;
            num.dataset.dirty = '1';
            _npDistLiveHint();
        });
        // 松手 / 键盘调值后才真正写数据（归一化 + 记录撤销点）
        sl.addEventListener('change', function () {
            const next = Object.assign({}, dist);
            next[r] = _npDistNum(sl.value);
            jobSetOuterDist(next);          // 内部归一化（总和 80 + 下限）
        });

        row.appendChild(sl);

        // 数字框
        num.addEventListener('change', function () {
            const next = Object.assign({}, dist);
            next[r] = _npDistNum(num.value);
            jobSetOuterDist(next);
        });
        num.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') { e.preventDefault(); num.blur(); }
        });
        row.appendChild(num);

        // 下限提示（阵容表已经占掉的）
        if (mins[r] > 0) {
            const mn = document.createElement('span');
            mn.className = 'npd-min';
            mn.textContent = '≥' + mins[r];
            mn.title = '阵容表里已有 ' + mins[r] + ' 株' + r + '卡，建议数不能少于它';
            row.appendChild(mn);
        }
        row.appendChild(fill);   // 最后一条：色条（用 CSS 铺在行底）

        host.appendChild(row);
    });
}

// 把滑块/数字框的值洗成合法非负整数
function _npDistNum(v) {
    const n = parseInt(v, 10);
    if (!Number.isFinite(n) || n < 0) return 0;
    return Math.min(n, JOB_OUTER_DIST_TOTAL);
}

// 拖动过程中的临时提示（不写数据，只让人看到当前总和）
function _npDistLiveHint() {
    const boxes = document.querySelectorAll('#npdRow .npd-num');
    let s = 0;
    for (let i = 0; i < boxes.length; i++) s += _npDistNum(boxes[i].value);
    const tip = document.getElementById('npdTip');
    if (tip) {
        tip.textContent = '松手后超出的部分会自动压回 ' + JOB_OUTER_DIST_TOTAL + '（当前 ' + s + '）';
        tip.style.color = (s > JOB_OUTER_DIST_TOTAL) ? '#b45309' : '#64748b';
    }
}

// 打开 / 关闭分布建议弹窗
function jobOpenOuterDist() {
    _npRenderOuterDist();
    const m = document.getElementById('npDistModal');
    if (m) m.classList.add('npd-open');
}
function jobCloseOuterDist() {
    const m = document.getElementById('npDistModal');
    if (m) m.classList.remove('npd-open');
    const tip = document.getElementById('npdTip');
    if (tip) { tip.textContent = ''; }
    // 关窗兜底：滑块 input 只动了显示，change 才写数据；这里补一次
    if (typeof jobSaveLocal === 'function') jobSaveLocal();
}

// ============================================================
// 总览渲染
// ============================================================
// 单株植物卡片（主区和未使用区共用这一份构建逻辑）
//   kind = 'table' -> 阵容表在用：黄框（#f5b40a，与局外选卡同色同义）
//        = 'outer' -> 局外选卡选了、但阵容表没用：蓝色虚线框（区分开，不是「在用」）
//        = 'none'  -> 完全没用到：无边框
function _npPlantCard(name, kind) {
    const note = jobPlantNotes[name] || {};
    const tier = parseInt(note.tier) || 0;
    const pendant = note.pendant || '';
    const ptier = parseInt(note.pendantTier) || 0;
    const costume = !!note.costume;
    const gene = _npGeneVal(note.gene);

    const card = document.createElement('div');
    card.className = 'np-item np-clickable'
        + (kind === 'table' ? ' np-used' : '')
        + (kind === 'outer' ? ' np-outer' : '');
    card.title = name
        + (tier >= 1 ? ` · ${tier}阶启用` : ' · 任意阶数')
        + (gene >= 1 ? ` · 基因 ${gene}` : '')
        + (pendant ? ` · 挂件：${pendant}` + (ptier >= 1 ? `${ptier}阶` : '') : '')
        + (costume ? ' · 需要装扮' : '')
        + '\n点击配置阶数 / 基因 / 挂件 / 装扮'
        + (kind === 'table' ? '\n（阵容表在用）'
            : kind === 'outer' ? '\n（局外选卡选了，但阵容表没用它）'
            : '\n（阵容表没用、局外也没选，标注只是备注）');

    // ★ 基因角标（2026-12-08）：左上角「基因币 + 等级」，优先级高于其他角标
    if (gene >= 1) {
        const gb = document.createElement('div');
        gb.className = 'np-badge np-badge-gene';
        gb.title = '基因 ' + gene + ' 级';
        const gi = document.createElement('img');
        gi.src = JOB_GENE_IMG;
        gi.alt = '基因';
        gi.onerror = function () { this.style.visibility = 'hidden'; };
        gb.appendChild(gi);
        const gn = document.createElement('span');
        gn.className = 'np-gene-lv';
        gn.textContent = String(gene);
        gb.appendChild(gn);
        card.appendChild(gb);
    }

    const im = document.createElement('img');
    im.className = 'np-plant-img';
    im.src = _npPlantImg(name);
    im.alt = name;
    im.onerror = function () { this.style.visibility = 'hidden'; };
    card.appendChild(im);

    const nd = document.createElement('div');
    nd.className = 'np-name';
    nd.textContent = name;
    card.appendChild(nd);

    if (pendant && JOB_PENDANT_IMG[pendant]) {
        const tg = document.createElement('img');
        tg.className = 'np-badge np-badge-pendant';
        tg.src = PENDANT_IMG_DIR + JOB_PENDANT_IMG[pendant];
        tg.title = '挂件：' + pendant + (ptier >= 1 ? `（${ptier}阶）` : '');
        card.appendChild(tg);
        // 挂件阶数迷你角标：挂在挂件徽章正下方（与植物自身阶数角标区分）
        if (ptier >= 1 && ptier <= 5) {
            const pt = document.createElement('img');
            pt.className = 'np-badge np-badge-ptier';
            pt.src = RANK_IMG_DIR + 'rank' + ptier + '.png';
            pt.title = `挂件 ${ptier} 阶`;
            card.appendChild(pt);
        }
    }
    // 底栏右下那一栏：[装扮][阶数] 并排 —— 只有标记了才显示
    if (costume) {
        const tg = document.createElement('img');
        tg.className = 'np-badge np-badge-costume';
        tg.src = '/static/costume.png';
        tg.alt = '装扮';
        tg.title = '需要装扮';
        tg.onerror = function () { this.style.visibility = 'hidden'; };
        card.appendChild(tg);
    }
    if (tier >= 1 && tier <= 5) {
        const tg = document.createElement('img');
        tg.className = 'np-badge np-badge-tier';
        tg.src = RANK_IMG_DIR + 'rank' + tier + '.png';
        tg.title = tier + ' 阶启用';
        card.appendChild(tg);
    }

    // ★ 2026-12-08：点一下 = 开单株配置弹窗（不再有「先切模式 / 先选挂件」这套）
    card.addEventListener('click', function () { jobOpenPlantConfig(name); });
    return card;
}

function jobRenderNotesPicker() {
    const used = jobCollectUsed();
    _npRenderOuterDist();

    // ---- 神器行：点一下 = 阶数循环（任意 -> 1 -> 2 -> 3 -> 4 -> 5 -> 任意）----
    //   神器只有一个可配项，开弹窗不划算，所以保持「点一下就走一步」。
    const artRow = document.getElementById('npArtRow');
    if (artRow) {
        artRow.innerHTML = '';
        if (!used.artifacts.length) {
            artRow.innerHTML = '<span class="np-empty">（本作业集未使用神器）</span>';
        }
        used.artifacts.forEach(function (name) {
            const aTier = parseInt((jobArtifactNotes[name] || {}).tier) || 0;
            const card = document.createElement('div');
            card.className = 'np-art np-clickable';
            card.title = name + (aTier >= 1 ? ` · ${aTier}阶` : ' · 任意阶数')
                + '\n点击切换阶数：任意 → 1 → 2 → 3 → 4 → 5 → 任意';
            const im = document.createElement('img');
            im.src = _npArtifactImg(name);
            im.alt = name;
            im.onerror = function () { this.style.visibility = 'hidden'; };
            card.appendChild(im);
            const nd = document.createElement('div');
            nd.className = 'np-name';
            nd.textContent = name;
            card.appendChild(nd);
            if (aTier >= 1 && aTier <= 5) {
                const tg = document.createElement('img');
                tg.className = 'np-badge np-badge-tier';
                tg.src = RANK_IMG_DIR + 'rank' + aTier + '.png';
                tg.title = aTier + ' 阶';
                card.appendChild(tg);
            }
            card.addEventListener('click', function () {
                const next = (aTier >= 5) ? 0 : (aTier + 1);   // 0 = 任意
                if (next >= 1) jobArtifactNotes[name] = { tier: next };
                else delete jobArtifactNotes[name];
                setStatus('🔢 神器 ' + name + ' → ' + (next >= 1 ? next + ' 阶' : '任意阶数'));
                jobRenderNotesPicker();                       // 1. 先重绘
                if (typeof jobSaveLocal === 'function') jobSaveLocal();   // 2. 最后记录
            });
            artRow.appendChild(card);
        });
    }

    // ---- 植物：主区 = 阵容表里的（黄框）；未使用区 = 局外选卡额外选的 + 完全没用的 ----
    const tableSet = {};
    used.plants.forEach(function (n) { tableSet[n] = 1; });
    const outerSet = {};
    used.outerOnly.forEach(function (n) { outerSet[n] = 1; });

    const grid = document.getElementById('npGrid');
    if (!grid) return;
    grid.innerHTML = '';
    if (!used.plants.length) {
        grid.innerHTML = '<span class="np-empty">（阵容表还没配植物）</span>';
    }
    used.plants.forEach(function (name) {
        grid.appendChild(_npPlantCard(name, 'table'));
    });

    // ---- 未使用区 ----
    const gridU = document.getElementById('npGridUnused');
    const cntEl = document.getElementById('npUnusedCount');
    if (gridU) {
        gridU.innerHTML = '';
        const kw = (npKeyword || '').toLowerCase();
        const all = (typeof plantCache !== 'undefined' && plantCache) ? plantCache : [];
        const matchKw = function (p) {
            if (!kw) return true;
            return (p.name || '').toLowerCase().includes(kw)
                || (p.en || '').toLowerCase().includes(kw);
        };

        // ① 局外选卡选了、但阵容表没用的（用户 2026-12-08 要求单独分类）
        const outerList = used.outerOnly
            .map(function (n) {
                const p = all.find(function (x) { return x && x.name === n; });
                return p || { name: n, img: _npPlantImg(n) };   // 列表没加载到也照样显示
            })
            .filter(matchKw);

        // ② 完全没用到（阵容表没有、局外选卡也没选）
        const restList = all.filter(function (p) {
            if (!p || !p.name) return false;
            if (tableSet[p.name] || outerSet[p.name]) return false;
            return matchKw(p);
        });

        if (cntEl) cntEl.textContent = '（局外 ' + outerList.length + ' · 其他 ' + restList.length + '）';

        if (!outerList.length && !restList.length) {
            gridU.innerHTML = '<span class="np-empty">'
                + (kw ? '（没有匹配「' + kw + '」的植物）' : '（没有未使用的植物）')
                + '</span>';
        }

        // ① 局外选卡多选的（蓝色虚线框，和「阵容表黄框」区分开）
        if (outerList.length) {
            const t1 = document.createElement('div');
            t1.className = 'np-sub-title';
            t1.textContent = '局外选卡选了 · 阵容表没用';
            t1.title = '这些植物在「局外选卡」的 80 个里，但阵容表槽位里没有它们';
            gridU.appendChild(t1);
            const g1 = document.createElement('div');
            g1.className = 'np-grid';
            outerList.forEach(function (p) { g1.appendChild(_npPlantCard(p.name, 'outer')); });
            gridU.appendChild(g1);
        }

        // ② 其他完全没用到的
        if (restList.length) {
            const t2 = document.createElement('div');
            t2.className = 'np-sub-title';
            t2.textContent = '其他植物';
            gridU.appendChild(t2);
            const g2 = document.createElement('div');
            g2.className = 'np-grid';
            restList.forEach(function (p) { g2.appendChild(_npPlantCard(p.name, 'none')); });
            gridU.appendChild(g2);
        }
    }

    const tip = document.getElementById('npTip');
    if (tip) {
        const noted = Object.keys(jobGetPlantNotes()).length;
        const artNoted = Object.keys(jobGetArtifactNotes()).length;
        tip.textContent = `神器 ${used.artifacts.length} · 阵容表植物 ${used.plants.length}`
            + (used.outerOnly.length ? ` · 局外额外 ${used.outerOnly.length}` : '')
            + ` · 已标注 ${noted + artNoted}`;
    }
}

// ---- 开关 ----
function jobOpenNotesPicker() {
    const p = document.getElementById('notesPicker');
    if (!p) return;
    const open = function () {
        jobRenderNotesPicker();
        p.classList.add('sp-open');
    };
    // ★「未使用的植物」要读全部植物列表 —— 没加载完就先把列表拉下来
    //   （照抄 32 号局外选卡 jobOpenOuterPicker 的做法）
    if (typeof jobLoadPlants === 'function'
        && !(typeof plantCache !== 'undefined' && plantCache)) {
        jobLoadPlants().then(open).catch(open);
    } else {
        open();
    }
}
function jobCloseNotesPicker() {
    const p = document.getElementById('notesPicker');
    if (p) p.classList.remove('sp-open');
    // 压在它上面的两个弹窗一起关掉
    if (typeof jobCloseTagPicker === 'function') jobCloseTagPicker();          // 标签（41）
    if (typeof jobClosePlantConfig === 'function') jobClosePlantConfig();      // 单株配置（本文件）
}

// ---- 「是否查看配置」提示条（载入作业集后由 jobApplyLoaded 调用）----
let _nprTimer = null;
function jobPromptViewNotes(label) {
    const bar = document.getElementById('notesPrompt');
    if (!bar) return;
    const txt = document.getElementById('nprText');
    if (txt) txt.textContent = `已载入「${label || '作业集'}」，是否查看配置（植物阶数/挂件/装扮需求）？`;
    bar.style.display = 'flex';
    clearTimeout(_nprTimer);
    _nprTimer = setTimeout(function () { bar.style.display = 'none'; }, 10000);
}
function _jobHideNotesPrompt() {
    clearTimeout(_nprTimer);
    const bar = document.getElementById('notesPrompt');
    if (bar) bar.style.display = 'none';
}

function jobNotesInit() {
    const btn = document.getElementById('notesToggle');
    if (btn) btn.addEventListener('click', jobOpenNotesPicker);
    const close = document.getElementById('notesPickerClose');
    if (close) close.addEventListener('click', jobCloseNotesPicker);
    const done = document.getElementById('notesPickerDone');
    if (done) done.addEventListener('click', jobCloseNotesPicker);

    // ---- 单株配置弹窗的绑定 ----
    const pc = document.getElementById('nppClose');
    if (pc) pc.addEventListener('click', jobClosePlantConfig);
    const pd = document.getElementById('nppDone');
    if (pd) pd.addEventListener('click', jobClosePlantConfig);
    const pcl = document.getElementById('nppClear');
    if (pcl) pcl.addEventListener('click', jobClearPlantConfig);
    const pm = document.getElementById('npPlantModal');
    if (pm) pm.addEventListener('click', function (e) {
        if (e.target === pm) jobClosePlantConfig();   // 点遮罩关闭
    });
    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Escape') return;
        const mm = document.getElementById('npPlantModal');
        if (mm && mm.classList.contains('npp-open')) jobClosePlantConfig();
    });

    // ---- 分布建议二级弹窗的绑定（2026-12-08，滑块版）----
    const dOpen = document.getElementById('npDistOpen');
    if (dOpen) dOpen.addEventListener('click', jobOpenOuterDist);
    const dClose = document.getElementById('npdClose');
    if (dClose) dClose.addEventListener('click', jobCloseOuterDist);
    const dDone = document.getElementById('npdDone');
    if (dDone) dDone.addEventListener('click', jobCloseOuterDist);
    const dReset = document.getElementById('npdReset');
    if (dReset) dReset.addEventListener('click', function () {
        setStatus('📊 局外选卡分布 → 恢复默认（全部给橙卡）');
        jobResetOuterDist();
    });
    const dModal = document.getElementById('npDistModal');
    if (dModal) dModal.addEventListener('click', function (e) {
        if (e.target === dModal) jobCloseOuterDist();   // 点遮罩关闭
    });
    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Escape') return;
        const dm = document.getElementById('npDistModal');
        if (dm && dm.classList.contains('npd-open')) jobCloseOuterDist();
    });

    // ---- 未使用区：点标题展开/收起；搜索框实时过滤 ----
    const unusedHead = document.getElementById('npUnusedHead');
    if (unusedHead) {
        unusedHead.addEventListener('click', function () {
            const body = document.getElementById('npUnusedBody');
            if (!body) return;
            const willOpen = body.hidden;
            body.hidden = !willOpen;
            const ar = unusedHead.querySelector('.np-fold-arrow');
            if (ar) ar.textContent = willOpen ? '▾' : '▸';
        });
    }
    const unusedSearch = document.getElementById('npUnusedSearch');
    if (unusedSearch) {
        unusedSearch.addEventListener('input', function () {
            npKeyword = unusedSearch.value.trim();
            jobRenderNotesPicker();
        });
    }

    // 「是否查看配置」提示条
    const view = document.getElementById('nprView');
    if (view) view.addEventListener('click', function () { _jobHideNotesPrompt(); jobOpenNotesPicker(); });
    const skip = document.getElementById('nprSkip');
    if (skip) skip.addEventListener('click', _jobHideNotesPrompt);
}
