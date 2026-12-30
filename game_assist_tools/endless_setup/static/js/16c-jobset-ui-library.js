// 完整界面的源码单独放在 IndexedDB，不挤占作业草稿和 v1 主题的 localStorage。
const jobUiLibrary = (() => {
    'use strict';
    const entries = new Map();
    const storeName = 'frontends';

    async function transaction(mode, task) {
        const db = await new Promise((resolve, reject) => {
            const request = indexedDB.open('maapvz_job_ui', 1);
            request.onupgradeneeded = () => request.result.createObjectStore(storeName);
            request.onerror = () => reject(request.error);
            request.onsuccess = () => resolve(request.result);
        });
        try {
            return await new Promise((resolve, reject) => {
                const tx = db.transaction(storeName, mode);
                const result = task(tx.objectStore(storeName));
                tx.oncomplete = () => resolve(result.result);
                tx.onabort = () => reject(tx.error || new Error('界面存储操作失败。'));
            });
        } finally { db.close(); }
    }

    async function restore() {
        const rows = await transaction('readonly', store => store.getAll());
        for (const row of rows) {
            if (!/^ui-[a-z0-9-]+$/.test(row?.id)) continue;
            try { entries.set(row.id, jobUiPackage.validate(row.pack)); }
            catch { /* 跳过损坏的界面，内置界面仍可用。 */ }
        }
    }

    // 启动时读取和导入使用同一个就绪信号；存储不可用也不阻塞编辑器。
    const ready = restore().then(() => true, () => false);

    async function install(raw) {
        if (!(await ready)) throw new Error('浏览器无法使用本地界面库，请允许此站点存储数据。');
        const pack = jobUiPackage.validate(raw);
        const names = new Set([...entries.values()].map(item => item.name.toLowerCase()));
        const original = [...pack.name];
        for (let n = 2; names.has(pack.name.toLowerCase()); n++) {
            const suffix = ' (' + n + ')';
            pack.name = original.slice(0, 24 - suffix.length).join('') + suffix;
        }
        const id = 'ui-' + crypto.getRandomValues(new Uint32Array(3)).join('-');
        await transaction('readwrite', store => store.add({ id, pack: jobUiPackage.validate(pack) }, id));
        entries.set(id, pack);
        return { id, pack };
    }

    async function remove(id) {
        await transaction('readwrite', store => store.delete(id));
        entries.delete(id);
    }

    return { ready, install, remove, list: () => entries.entries() };
})();
