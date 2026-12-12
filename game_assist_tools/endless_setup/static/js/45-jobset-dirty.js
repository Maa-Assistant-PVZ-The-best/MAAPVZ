// ============================================================
// 45-jobset-dirty.js —— 未保存改动防护（2026-11-02）
//
// ★ 要解决的问题
//   「本地缓存」是 300ms 自动存的（localStorage），**但写回作业集文件必须手点 💾**
//   —— 这两件事在界面上完全看不出来。于是：
//     · 改了半天，切到另一个作业集 → 改动没了（内存里那份被换掉）；
//     · 手机浏览器把标签页回收 / 误关 → 也一样；
//     · 桌面上连一个「有未保存改动」的提示都没有。
//
// ★ 做法
//   ① **脏标记 = 内容签名与「基线」不一致**：
//      基线在「载入磁盘内容」和「保存成功后」两处刷新；
//      比较走 `JSON.stringify(jobBuild())`（就是保存时导出的那份，口径完全一致），
//      复用 `jobSaveLocal` 的 300ms 防抖，随本地缓存保存未写盘标记，
//      避免每次落子都算一遍。
//   ② 左下角一个「● 有未保存改动」胶囊：**点它就是保存**（复用 jobSave）。
//   ③ `beforeunload`：脏的时候拦一下（浏览器自带的"确定离开吗"）。
//   ④ 三个真会丢东西的入口先 confirm：载入别的作业集 / 新建 / 删除当前作业集。
//
// ★ 为什么不能一调用 jobSaveLocal 就置脏
//   jobSaveLocal 也是「渲染副作用」的落点（§10.8-H：渲染会补 seq/ord、回写覆盖率段），
//   在里面直接置脏会把「只是渲染了一下」也当成改动 —— 所以这里**只比较签名**，
//   渲染来回补的字段最终值不变，签名就不会变，也就不会误报。
// ============================================================
(function () {
    'use strict';

    let baseSig = null;        // 基线签名（= 上次写盘/载入时的内容）
    let dirty = false;
    let badge = null;

    function currentSig() {
        try {
            if (typeof jobBuild !== 'function') return null;
            return JSON.stringify(jobBuild());
        } catch (e) { return null; }
    }

    function ensureBadge() {
        if (badge && badge.parentNode) return badge;
        badge = document.getElementById('jobDirtyBadge');
        if (badge) return badge;
        badge = document.createElement('button');
        badge.id = 'jobDirtyBadge';
        badge.type = 'button';
        badge.title = '作业集有改动还没写回文件（💾 才会写盘）；点这里直接保存';
        badge.textContent = '● 有未保存改动';
        badge.addEventListener('click', function () {
            if (typeof jobSave === 'function') jobSave();
        });
        (document.body || document.documentElement).appendChild(badge);
        return badge;
    }

    function paint() {
        const el = ensureBadge();
        if (el) el.classList.toggle('on', !!dirty);
    }

    function refresh() {
        const s = currentSig();
        if (s === null) return;                 // 还没初始化好 / 导出失败 -> 不动状态
        if (baseSig === null) { baseSig = s; }
        const d = (s !== baseSig);
        if (d !== dirty) { dirty = d; paint(); }
    }

    // 保存请求发出后仍可继续编辑。只认实际发送的那份 JSON。
    function markClean(savedSig) {
        const s = currentSig();
        baseSig = savedSig === undefined ? s : savedSig;
        dirty = s !== baseSig;
        paint();
    }

    // 导入文件、从缓存恢复未保存的草稿时，没有可供比较的磁盘版本。
    function markUnsaved() {
        baseSig = '';  // 任何有效的 JSON 签名都不会是空字符串
        dirty = true;
        paint();
    }

    function isDirty() { refresh(); return dirty; }

    // 由实际替换内容的入口检查返回值。删除操作把提示并入原有的删除确认框。
    window.jobConfirmDiscard = function (action) {
        return !isDirty() || window.confirm('⚠️ 当前作业集有改动还没保存。\n'
            + '继续' + action + '会丢掉这些改动。\n\n继续吗？');
    };

    // ---- ④ 关页面 / 刷新时拦一下 ----
    window.addEventListener('beforeunload', function (e) {
        if (!isDirty()) return;
        if (e && typeof e.preventDefault === 'function') e.preventDefault();
        if (e) e.returnValue = '';              // 老浏览器需要它才会弹原生确认
    });

    // 首次基线由 jobInit 在恢复完本地缓存、渲染完棋盘后建立。
    window.jobIsDirty = isDirty;
    window.jobDirtyMarkClean = markClean;
    window.jobDirtyMarkUnsaved = markUnsaved;
    window.jobDirtyRefresh = refresh;
})();
