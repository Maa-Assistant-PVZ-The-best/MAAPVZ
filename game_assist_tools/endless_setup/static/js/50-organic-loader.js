// ============================================================
// 50-organic-loader.js —— 「有机」前端的载入动画族（2026-12-05）
//
// ★ 可选皮肤：门控在 17-frontend-mode.js，经典模式一行不执行。
// ★ 它是什么：给五个模块各配一段「夜色底 + 经纬格 + 描线 + 刻度环 + 大数字」的
//   覆盖动画（world 世界图鉴 / plant 植物样本 / chain 顺序链 / outer 局外卡组 /
//   layout 关卡版图）。**纯覆盖层**：不拦数据、不写字段，点一下即跳过，
//   1050ms 自动退场；`body.ob-calm`（动效=简洁）下直接不画。
// ★ 触发方式：MutationObserver 盯每个弹层的「由关到开」（watch() 在文件末尾），
//   所以任何入口打开的弹窗都会播 —— 不需要在每个调用点插一行。
// ★ 数字全是**现算**的（JOB_WORLDS.length / plantPickList.length / 步骤数 /
//   局外已选数 / 149），算不出来就显示 0，绝不让 loader 抛错挡住业务。
// ============================================================
(function () {
'use strict';
if (typeof jobFrontendIsOrganic !== 'function' || !jobFrontendIsOrganic()) return;
const { el } = window.OB;
const G = '#cfe8a9', A = '#e0a04a', M = '#6f9f8a';
const d = (s) => 'style="--d:' + s.toFixed(2) + 's"';
const ring = (r, delay, op) => '<circle class="draw" pathLength="1" cx="200" cy="200" r="' + r + '" stroke="' + G + '" stroke-opacity="' + (op || .45) + '" ' + d(delay) + '/>';
const ticks = (r, n) => { let s = '<g class="spin">'; for (let i = 0; i < n; i++) s += '<path d="M200 ' + (200 - r - (i % 6 ? 6 : 12)) + 'V' + (200 - r) + '" stroke="' + G + '" stroke-opacity=".4" transform="rotate(' + (i * 360 / n) + ' 200 200)"/>'; return s + '</g>'; };
const dot = (x, y, r, fill, delay) => '<circle class="pop" cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="' + r + '" fill="' + fill + '" ' + d(delay) + '/>';
const line = (path, delay, color, width) => '<path class="draw" pathLength="1" d="' + path + '" stroke="' + (color || G) + '" stroke-width="' + (width || 1.2) + '" ' + d(delay) + '/>';

const KINDS = {
  world: {
    en: 'WORLD ATLAS', zh: '展开世界图鉴',
    num: () => (typeof JOB_WORLDS !== 'undefined' ? JOB_WORLDS.length : 17), unit: '个世界',
    art() {
      let s = ring(118, .02, .8) + ticks(138, 72);
      [34, 72, 104].forEach((rx, i) => { s += '<ellipse class="draw" pathLength="1" cx="200" cy="200" rx="' + rx + '" ry="118" stroke="' + G + '" stroke-opacity=".35" ' + d(.1 + i * .08) + '/>'; });
      [-70, -36, 0, 36, 70].forEach((y, i) => { const w = Math.sqrt(118 * 118 - y * y); s += line('M' + (200 - w) + ' ' + (200 + y) + 'Q200 ' + (200 + y + 20) + ' ' + (200 + w) + ' ' + (200 + y), .16 + i * .05, G, .8); });
      [[158, 148, A], [244, 176, G], [186, 238, M], [262, 246, G], [136, 214, A]].forEach((p, i) => { s += dot(p[0], p[1], 7, p[2], .4 + i * .08); });
      return s + '<g class="spin fast"><path d="M200 34c14 -16 30 -14 36 -8c-8 14 -22 18 -36 8Z" fill="#7ca75f"/></g>';
    },
  },
  plant: {
    en: 'SPECIMEN INDEX', zh: '培育植物样本',
    num: () => (typeof plantPickList !== 'undefined' ? plantPickList.length : 0), unit: '份样本',
    art() {
      let s = ticks(150, 90);
      const colors = [G, '#7fbf6a', '#5fa8c8', '#a886c9', A];
      for (let i = 4; i < 110; i++) { const a = i * 2.39996, r = 12.4 * Math.sqrt(i); s += dot(200 + Math.cos(a) * r, 200 + Math.sin(a) * r, +(2 + i / 30).toFixed(1), colors[Math.min(4, i * 5 / 110 | 0)], .04 + i * .005); }
      s += line('M200 222C198 206 204 196 200 178', .1, '#a9bf93', 3);
      s += '<path class="leaf" d="M201 196c10 -24 28 -28 42 -22c-6 18 -22 28 -42 22Z" fill="#7ca75f" ' + d(.3) + '/>';
      return s + '<path class="leaf r" d="M199 206c-10 -22 -28 -26 -42 -20c6 18 22 26 42 20Z" fill="#5f8f4f" ' + d(.42) + '/>';
    },
  },
  chain: {
    en: 'SEQUENCE LINK', zh: '接通种植顺序',
    num: () => {
      const data = window.obOrbit?.debug();
      if (!data) return 0;
      if (data.plan) return data.plan.blocks.reduce((n, b) => n + b.actions.length, 0);
      return Object.values(data.steps).reduce((n, list) => n + list.length, 0);
    }, unit: '个步骤',
    art() {
      let s = line('M62 66C62 120 130 118 200 118', .02, A, 2.5) + line('M200 118a82 82 0 1 1 -.1 0', .26, '#9fd07a', 2.5) + line('M282 200C282 276 338 270 338 336', .62, '#e08a6a', 2.5);
      s += dot(62, 66, 11, A, .05) + dot(104, 111, 6, A, .18);
      for (let i = 0; i < 6; i++) { const a = -Math.PI / 2 + (i + .5) / 6 * Math.PI * 2; s += dot(200 + Math.cos(a) * 82, 200 + Math.sin(a) * 82, 7, '#9fd07a', .34 + i * .05); }
      s += dot(306, 262, 6, '#e08a6a', .78) + dot(338, 336, 11, '#e08a6a', .88) + dot(200, 200, 26, '#b6d27c', .2);
      s += '<g class="spin fast"><circle cx="200" cy="118" r="5" fill="#fff4cf"/></g>';
      return s + ticks(112, 60);
    },
  },
  outer: {
    // 模型：gpt-6.3-astra，思考强度：ultra
    en: 'OUTSIDE DECK', zh: '整理局外卡组',
    num: () => { const b = document.getElementById('outerPickCount'); return b ? Number(b.textContent) || 0 : 0; }, unit: '株黄框植物',
    art() {
      const n = this.num();
      let s = '';
      for (let i = 0; i < 80; i++) {
        const c = i % 10, r = i / 10 | 0, x = 66 + c * 27.4, y = 80 + r * 30.5, lit = i < n;
        s += '<rect class="pop" x="' + x + '" y="' + y + '" width="20" height="25" rx="6" fill="' + (lit ? A : 'none') + '" stroke="' + (lit ? A : G) + '" stroke-opacity="' + (lit ? 1 : .35) + '" ' + d(.03 + (c + r) * .035) + '/>';
      }
      s += line('M48 62H352M48 332H352', .1) + '<path class="scan" d="M52 70V326" stroke="' + G + '" stroke-width="2"/>';
      return s;
    },
  },
  layout: {
    en: 'FIELD SURVEY', zh: '测绘关卡版图',
    num: () => 149, unit: '关地块',
    art() {
      const owner = {};
      const palette = [];
      (typeof jobTables !== 'undefined' ? jobTables : []).forEach((t, i) => {
        palette[i] = typeof jobTableColor === 'function' ? jobTableColor(i) : A;
        (t.levels || []).forEach((lv) => { owner[lv] = i; });
      });
      let s = '';
      for (let i = 0; i < 6; i++) { const r = 60 + i * 26; s += line('M200 ' + (200 - r) + 'C' + (200 + r * 1.35) + ' ' + (200 - r * .9) + ' ' + (200 + r * .8) + ' ' + (200 + r) + ' 200 ' + (200 + r * .86) + 'S' + (200 - r * 1.3) + ' ' + (200 - r * .5) + ' 200 ' + (200 - r) + 'Z', .04 + i * .06, G, .6); }
      for (let i = 0; i < 149; i++) {
        const c = i % 15, r = i / 15 | 0, has = owner[i + 1] !== undefined;
        s += '<rect class="pop" x="' + (66 + c * 18) + '" y="' + (110 + r * 18) + '" width="14" height="14" rx="3" fill="' + (has ? palette[owner[i + 1]] : '#26372b') + '" ' + d(.08 + (c + r) * .024) + '/>';
      }
      return s;
    },
  },
};

function loader(host, kind) {
  const k = KINDS[kind];
  // 手机顺序页保留原进场动画，连续选卡仍跳过遮罩。
  if (!host || !k || (kind !== 'chain' && document.body.classList.contains('m-app')) || window.OB.reduced()) return;
  host.querySelectorAll(':scope > .obl').forEach((n) => n.remove());
  if (getComputedStyle(host).position === 'static') host.style.position = 'relative';
  const box = el('div', 'obl obl-' + kind);
  box.setAttribute('role', 'status');
  let grid = '';
  for (let i = 0; i <= 400; i += 32) grid += 'M' + i + ' 0V400M0 ' + i + 'H400';
  let num = 0;
  try { num = k.num(); } catch (e) { }
  let art = '';
  try { art = k.art(); } catch (e) { console.warn('[loader]', e); }
  box.innerHTML =
    '<svg class="obl-grid" viewBox="0 0 400 400" preserveAspectRatio="xMidYMid slice"><path d="' + grid + '" stroke="' + G + '" stroke-opacity=".06" fill="none"/></svg>' +
    '<svg class="obl-art" viewBox="0 0 400 400" fill="none" stroke-linecap="round">' + art + '</svg>' +
    '<i class="obl-c tl"></i><i class="obl-c br"></i>' +
    '<div class="obl-cap">' + k.en + '<b>' + String(num).padStart(2, '0') + '<small>' + k.unit + '</small></b>' + k.zh + '</div>' +
    '<div class="obl-bar"><i></i></div>';
  host.appendChild(box);
  let gone = false;
  const leave = () => {
    if (gone) return;
    gone = true;
    box.classList.add('out');
    setTimeout(() => box.remove(), 420);
  };
  box.addEventListener('click', (e) => { e.stopPropagation(); leave(); });
  setTimeout(leave, 1050);
}
window.OB.loader = loader;

/* 监听弹层「由关到开」，任何入口打开都会播放 */
function watch(sel, isOpen, onOpen) {
  const node = document.querySelector(sel);
  if (!node) return;
  let was = isOpen(node);
  new MutationObserver(() => {
    const now = isOpen(node);
    if (now && !was) onOpen(node);
    if (!now && was) node.querySelectorAll('.obl').forEach((n) => n.remove());
    was = now;
  }).observe(node, { attributes: true, attributeFilter: ['class', 'style'] });
}
const has = (c) => (n) => n.classList.contains(c);
watch('#worldPicker', has('sp-open'), (n) => loader(n.querySelector('.wp-panel'), 'world'));
watch('#layoutModal', (n) => n.classList.contains('lz-open') && !n.classList.contains('ob-yield'), (n) => { if (!n.dataset.obResume) loader(n.querySelector('.lz-panel'), 'layout'); });
watch('#plantPicker', has('job-open'), (n) => loader(n.firstElementChild, 'plant'));
watch('#outerPicker', (n) => !!n.style.display && n.style.display !== 'none', (n) => loader(n.firstElementChild, 'outer'));
})();
