// 传送带的自动开炮和边路补防。只写当前作业显式启用的选项。
window.bindAutoPlayConveyor = function (editor) {
    'use strict';
    const {getJob, edit, belt, recall} = editor;
    const $ = id => document.getElementById(id);
    const cannon = '椰子加农炮';
    const standard = {reserve_plant:'火龙草', after:4, guard_cells:[[2, 1], [4, 1]],
        wind_plant:'飓风甘蓝', wind_column:3};
    let originalGuard;

    // 导入作业可以有自己的留卡植物和坐标。重新勾选时沿用原始参数。
    function load(raw) {
        originalGuard = raw.battle.recognize?.flank_guard;
    }

    function options(data) {
        const plants = new Set(data.cards.map(c => c.plant));
        const canFire = belt() && plants.has(cannon);
        const supports = g => belt() && recall() && plants.has(g.reserve_plant) && plants.has(g.wind_plant);
        return {canFire, supports};
    }

    function clean(data) {
        const rec = data.battle.recognize;
        if (!rec) return;
        const {canFire, supports} = options(data);
        if (!canFire) delete rec.activate_plants;
        if (rec.flank_guard && !supports(rec.flank_guard)) delete rec.flank_guard;
        if (!Object.keys(rec).length) delete data.battle.recognize;
    }

    function draw() {
        const job = getJob();
        const rec = job.battle.recognize || {};
        const {canFire, supports} = options(job);
        $('cannonField').hidden = !canFire;
        $('autoCannon').checked = canFire && rec.activate_plants?.includes(cannon) === true;
        $('guardField').hidden = !supports(standard);
        const guard = rec.flank_guard;
        $('flankGuard').checked = !!guard && supports(guard);
        const hint = $('conveyorHint');
        hint.hidden = !$('flankGuard').checked;
        hint.textContent = '';
        if ($('flankGuard').checked) {
            const cells = guard.guard_cells.map(([row, col]) => row + '行' + col + '列');
            hint.textContent = guard.reserve_plant + '补防 ' + cells.join('、');
        }
    }

    function toggle(id, change) {
        $(id).onchange = () => edit(() => {
            const job = getJob();
            const rec = job.battle.recognize ||= {};
            change(rec, $(id).checked);
            clean(job);
        });
    }
    toggle('autoCannon', (rec, enabled) => {
        if (enabled) rec.activate_plants = [cannon];
        else delete rec.activate_plants;
    });
    toggle('flankGuard', (rec, enabled) => {
        if (!enabled) delete rec.flank_guard;
        else rec.flank_guard = originalGuard && options(getJob()).supports(originalGuard) ? originalGuard : standard;
    });
    return {load, draw, clean};
};
