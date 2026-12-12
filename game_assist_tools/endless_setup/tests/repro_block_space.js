// node tests/repro_block_space.js —— 用真实 Three.js 曲线、相机和拾取，模拟无 WebGL 的画布和帧时钟。
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { mkEl, ok, done } = require('./harness');
const THREE = require('../static/vendor/three.min.js');

const queue = new Map(), frames = [];
let now = 0, serial = 0, calm = false, disconnected = false, bead, picked;
function schedule(fn, ms = 0) {
    queue.set(++serial, { fn, at: now + ms });
    return serial;
}
function tick(n = 1) {
    for (let i = 0; i < n; i++) {
        now += 50;
        for (const [id, task] of [...queue]) if (task.at <= now && queue.delete(id)) task.fn(now);
    }
}
function moving(message) {
    frames.length = 0;
    tick(8);
    // 同时检查实际投影，避免帧还在重绘、画面却已静止。
    ok(frames.length >= 3 && JSON.stringify(frames.at(-1)) !== JSON.stringify(frames.at(-3)), message);
}
function element(tag) {
    const el = mkEl(tag);
    const ctx = new Proxy({
        clearRect() { frames.push([]); },
        arc(x, y, r) { frames.at(-1)?.push(x, y, r); },
        createRadialGradient(_x, _y, _r, x, y) {
            bead = { clientX: x, clientY: y };
            return { addColorStop() {} };
        }
    }, { get: (target, key) => target[key] ?? (() => {}) });
    return Object.assign(el, {
        clientWidth: 500, clientHeight: 440, offsetWidth: 50, offsetHeight: 22,
        getBoundingClientRect: () => ({ left: 0, top: 0, width: 500, height: 440 }),
        getContext: kind => kind === '2d' ? ctx : null, setPointerCapture() {},
        append(...kids) { kids.forEach(child => el.appendChild(child)); },
        replaceChildren() { el.children = []; }, remove() { el.parentNode?.removeChild(el); }
    });
}
const env = vm.createContext({
    THREE: { ...THREE, WebGLRenderer: class { constructor() { throw Error('无 WebGL'); } } },
    document: { createElement: element }, devicePixelRatio: 1,
    jobFrontendIsOrganic: () => true, jobFindPlant: () => null,
    OB: { loadThree: () => true, reduced: () => calm, webglOK: () => false },
    requestAnimationFrame: schedule, cancelAnimationFrame: id => queue.delete(id),
    setTimeout: schedule, clearTimeout: id => queue.delete(id),
    ResizeObserver: class { observe() {} disconnect() { disconnected = true; } }
});
env.window = env;
vm.runInContext(fs.readFileSync(path.join(__dirname, '../static/js/55-jobset-block-space.js'), 'utf8'), env);

const host = element('div');
const catalog = [{ ref: 'a', label: '坚果墙', seg: { type: 'plant', label: '坚果墙' } }];
const plan = { blocks: ['once', 'loop', 'end'].map(id => ({
    id, name: id, enabled: true, loop: id === 'loop', rule: 'count', count: 2, actions: [{ ref: 'a' }]
})) };
const space = env.jobBlockSpace(host, plan, catalog, 0, (i, j) => { picked = [i, j]; }, -1);
const canvas = host.children[0].children[0];
moving('未开启跟随，星图默认播放');
plan.blocks.push({ ...plan.blocks[0], id: 'extra', name: '新板块', actions: [] });
space.sync(plan, catalog, 3, -1);
moving('新增空板块并切到新板块后继续播放');
space.follow(true);
moving('开启跟随时星图继续播放');
ok(space.following(), '跟随开关已开启');
space.follow(false);
moving('关闭跟随只停止运镜');
ok(!space.following(), '跟随开关已关闭');
const pointer = (type, point) => canvas.dispatchEvent({ type, button: 0, pointerId: 1, ...point });
pointer('pointerdown', bead);
pointer('pointerup', bead);
ok(picked?.[1] === 0, '点击真实投影位置能选中动作');
moving('选中动作后继续播放');
space.follow(true);
tick(3);
pointer('pointerdown', { clientX: 50, clientY: 40 });
pointer('pointermove', { clientX: 140, clientY: 70 });
pointer('pointerup', { clientX: 140, clientY: 70 });
moving('手动旋转后继续播放');
calm = true;
space.sync(plan, catalog, 0, -1);
tick();
frames.length = 0;
tick(6);
ok(frames.length < 2 || frames.every(f => JSON.stringify(f) === JSON.stringify(frames[0])), '简洁模式不连续运镜');
calm = false;
space.sync(plan, catalog, 0, -1);
moving('恢复完整动效后继续播放');
space();
ok(!queue.size && !host.children.length && disconnected, '销毁后释放画布、观察器和定时任务');
done('自由链星图');
