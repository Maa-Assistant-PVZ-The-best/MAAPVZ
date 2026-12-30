// 传送带的开炮、边路补防和第 4 天专用策略。只写当前作业显式启用的选项。
window.bindAutoPlayConveyor = function (editor) {
    'use strict';
    const {getJob, edit, belt, recall} = editor;
    const $ = id => document.getElementById(id);
    const cannon = '椰子加农炮';
    const standard = {reserve_plant:'火龙草', after:4, guard_cells:[[2, 1], [4, 1]],
        wind_plant:'飓风甘蓝', wind_column:3};
    let original;

    // 导入作业可以有自己的留卡植物和坐标。重新勾选时沿用原始参数。
    function load(raw) {
        original = raw.battle.recognize || {};
    }

    function options(data) {
        const rec = data.battle.recognize || {};
        const plants = new Set(data.cards.map(c => c.plant));
        const canFire = belt() && plants.has(cannon);
        const firing = canFire && rec.activate_plants?.includes(cannon);
        const dayFour = belt() && recall() && data.level.level === 4;
        const supports = g => belt() && recall() && plants.has(g.reserve_plant) && plants.has(g.wind_plant);
        return {canFire, firing, supports, rails:dayFour && firing, freeze:dayFour && plants.has('冰冻生菜')};
    }

    function clean(data) {
        const rec = data.battle.recognize;
        if (!rec) return;
        const {canFire, firing, supports, rails, freeze} = options(data);
        if (!canFire) delete rec.activate_plants;
        if (!firing) delete rec.avoid_jesters;
        if (!rails) delete rec.rail_moves;
        if (!freeze) delete rec.freeze_jesters;
        if (rec.flank_guard && !supports(rec.flank_guard)) delete rec.flank_guard;
        if (!Object.keys(rec).length) delete data.battle.recognize;
    }

    function draw() {
        const job = getJob();
        const rec = job.battle.recognize || {};
        const {canFire, firing, supports, rails, freeze} = options(job);
        $('cannonField').hidden = !canFire;
        $('autoCannon').checked = !!firing;
        $('jesterField').hidden = !firing;
        $('avoidJesters').checked = !!firing && rec.avoid_jesters === true;
        $('guardField').hidden = !supports(standard);
        const guard = rec.flank_guard;
        $('flankGuard').checked = !!guard && supports(guard);
        const hints = [];
        if ($('flankGuard').checked) {
            const cells = guard.guard_cells.map(([row, col]) => row + '行' + col + '列');
            hints.push(guard.reserve_plant + '补防 ' + cells.join('、'));
        }
        if (rails && rec.rail_moves?.length) hints.push('自动换轨 ' + rec.rail_moves.length + ' 步');
        if (freeze && rec.freeze_jesters) hints.push('冰冻生菜优先冻小丑');
        $('conveyorHint').textContent = hints.join(' · ');
        $('conveyorHint').hidden = !hints.length;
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
        if (enabled) {
            rec.activate_plants = [cannon];
            if (original.rail_moves) rec.rail_moves = original.rail_moves;
        } else delete rec.activate_plants;
    });
    toggle('avoidJesters', (rec, enabled) => {
        if (enabled) rec.avoid_jesters = true;
        else delete rec.avoid_jesters;
    });
    toggle('flankGuard', (rec, enabled) => {
        if (!enabled) delete rec.flank_guard;
        else {
            const guard = original.flank_guard;
            rec.flank_guard = guard && options(getJob()).supports(guard) ? guard : standard;
        }
    });
    return {load, draw, clean};
};
