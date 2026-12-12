// ============================================================
// 48-organic-core.js —— 「有机」前端的核心交互层（2026-12-05）
//
// ★ 这是**可选皮肤**：只有「⚙ 高级设置 → 前端外观 = 有机」才装配，默认经典。
//   门控唯一出口 = jobFrontendIsOrganic()（17-frontend-mode.js），切完刷新才生效。
//   经典模式下一行都不执行 —— 这是本层能存在的前提。
// ★ 铁律：只做「表现」与「入口」，一个数据字段都不自己写 ——
//   落子 / 排序 / 删除 / 切表 / 存盘 全部转调原函数
//   （jobApplyDrop / jobMoveStepsToChain / jobDeleteStep / jobLoadTable / jobSaveLocal…，
//     AGENTS 铁律 9）。本文件里的"第二套界面"是渲染器，不是第二套数据逻辑。
// ★ 内容来源：离线单文件版 jobset_organic.html 的 <script id="ob-organic">，
//   原样搬来，只有三处改动：
//     ① 顶部加门控；
//     ② three.js 改成**懒加载**（仓库版不内嵌 669KB 库，见下面 loadThree）；
//     ③ 样式搬进 static/css/organic.css（由 17 注入），本文件不写 <style>。
// ★ 隐式 DOM 契约（改名这里会静默失效，repro_registry §10 盯着）：
//   #colBoard / #gridEarly|#gridLate / #jobSlots / #plantGrid / #plantPicker
//   / #jobPickModal / #jpBody / #tabHeaders / #seqChains / #jobGuideBtn
// ============================================================
(function () {
'use strict';
// 门控：经典模式直接不装配（typeof 兜底 = 测试里单独加载本文件不会炸）
if (typeof jobFrontendIsOrganic !== 'function' || !jobFrontendIsOrganic()) return;
const $ = (id) => document.getElementById(id);
const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; };
// 默认完整动效（本次需求的核心）；页头「动效」按钮可切到简洁模式，选择会记住
let REDUCED = false;
try { REDUCED = localStorage.getItem('ob_motion') === 'calm'; } catch (e) { }
document.body.classList.toggle('ob-calm', REDUCED);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const damp = (cur, to, k, dt) => cur + (to - cur) * (1 - Math.exp(-k * dt));
const RARE_COLOR = [0xcfd6c4, 0x7fbf6a, 0x5fa8c8, 0xa886c9, 0xe0a04a];
const assetURL = (p) => (window.__OFFLINE_ASSETS && window.__OFFLINE_ASSETS[String(p).replace(/^\/?static\//, '')]) || p;
// WebGL 可用性必须**现算**：three.js 是懒加载的，加载完之前 window.THREE 根本不存在
const webglOK = () => { try { return !!(window.THREE && document.createElement('canvas').getContext('webgl')); } catch (e) { return false; } };

window.OB = { $, el, clamp, damp, assetURL, webglOK, reduced: () => REDUCED, loader: () => { } };

/* three.js（r160 · MIT）懒加载 —— 仓库版不内嵌那 669KB。
 * 谁需要它：① 删表碎裂（本文件）；② 顺序链的星体舞台（49）。
 * 没有它也能用，只是退化：① 退回原删除；② 舞台显示 organic.css 里
 * 「当前浏览器没有 WebGL」那条提示，左侧链表/勾选/拖拽照常。
 * 只尝试一次：失败就记下来，别每次删表都再拉一遍。 */
const THREE_URL = '/static/vendor/three.min.js';
function loadThree() {
    if (window.THREE) return true;
    if (OB._threeFailed || OB._threeLoading) return false;
    OB._threeLoading = true;
    const s = document.createElement('script');
    s.src = THREE_URL;
    s.onload = () => { OB._threeLoading = false; };
    s.onerror = () => { OB._threeFailed = true; OB._threeLoading = false; };
    document.head.appendChild(s);
    return false;
}
OB.loadThree = loadThree;

/* =========================================================
 * 2. 删除表格：整个「布阵棋盘」面板碎裂（纯表现层，数据由原函数同步处理完）
 *    第二轮修复：目标 = #colBoard 里的棋盘面板；布局弹窗先让位，动画结束再回来
 * ========================================================= */
const boardPanel = () => {
  const g = document.querySelector('.tab-content.active [id^=grid]') || $('gridEarly');
  return (g && g.closest('#colBoard > .panel')) || (g && g.closest('.panel')) || $('colBoard');
};
function visibleGrid() {
  const g = document.querySelector('.tab-content.active [id^=grid]') || $('gridEarly');
  return g && g.getBoundingClientRect().width ? g : null;
}

/* 把面板同步画进 canvas（底色 / 边框 / 图片 / 文字），作为碎片贴图 */
function paintDOM(root) {
  const box = root.getBoundingClientRect(), k = Math.min(devicePixelRatio || 1, 2);
  const c = el('canvas');
  c.width = Math.round(box.width * k); c.height = Math.round(box.height * k);
  const x = c.getContext('2d'); x.scale(k, k);
  x.fillStyle = '#fcfbf5'; x.fillRect(0, 0, box.width, box.height);
  const range = document.createRange();
  const visit = (n) => {
    const cs = getComputedStyle(n);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return;
    const r = n.getBoundingClientRect(), X = r.left - box.left, Y = r.top - box.top;
    x.save();
    x.globalAlpha *= Number(cs.opacity);
    if (r.width && r.height) {
      const rad = Math.min(parseFloat(cs.borderTopLeftRadius) || 0, r.width / 2, r.height / 2);
      x.beginPath(); x.roundRect(X, Y, r.width, r.height, rad);
      if (cs.backgroundColor !== 'rgba(0, 0, 0, 0)') { x.fillStyle = cs.backgroundColor; x.fill(); }
      const bw = parseFloat(cs.borderTopWidth) || 0;
      if (bw && cs.borderTopStyle !== 'none') {
        x.strokeStyle = cs.borderTopColor; x.lineWidth = bw;
        x.setLineDash(cs.borderTopStyle === 'dashed' ? [4, 3] : []); x.stroke(); x.setLineDash([]);
      }
      if (n.tagName === 'IMG' && n.complete && n.naturalWidth) {
        const s = Math.min(r.width / n.naturalWidth, r.height / n.naturalHeight);
        try { x.drawImage(n, X + (r.width - n.naturalWidth * s) / 2, Y + (r.height - n.naturalHeight * s) / 2, n.naturalWidth * s, n.naturalHeight * s); } catch (e) { }
      }
    }
    x.font = cs.fontStyle + ' ' + cs.fontWeight + ' ' + cs.fontSize + ' ' + cs.fontFamily;
    x.fillStyle = cs.color; x.textBaseline = 'middle';
    const say = (text, q) => { if (q.width) x.fillText(text, q.left - box.left, q.top - box.top + q.height / 2, q.width + 2); };
    if (n.tagName === 'SELECT') { const o = n.options[n.selectedIndex]; if (o) say(o.text, { left: r.left + 6, top: r.top, width: r.width - 12, height: r.height }); }
    else n.childNodes.forEach((child) => {
      if (child.nodeType === 3 && child.textContent.trim()) { range.selectNodeContents(child); say(child.textContent.trim(), range.getBoundingClientRect()); }
      else if (child.nodeType === 1) visit(child);
    });
    x.restore();
  };
  visit(root);
  return { canvas: c, left: box.left, top: box.top, width: box.width, height: box.height };
}

function shatter(shot, done) {
  const cv = el('canvas'); cv.id = 'obShatter'; document.body.appendChild(cv);
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ canvas: cv, alpha: true, antialias: true }); } catch (e) { cv.remove(); return done(); }
  const W = innerWidth, H = innerHeight;
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2)); renderer.setSize(W, H, false);
  const scene = new THREE.Scene();
  const D = H / 2 / Math.tan(20 * Math.PI / 180);                   // z=0 平面 1 单位 = 1px
  const camera = new THREE.PerspectiveCamera(40, W / H, 10, D * 3); camera.position.z = D;
  const tex = new THREE.CanvasTexture(shot.canvas); tex.colorSpace = THREE.SRGBColorSpace;

  const nx = shot.width < 600 ? 7 : 11, ny = shot.width < 600 ? 9 : 7, pts = [];
  for (let j = 0; j <= ny; j++) for (let i = 0; i <= nx; i++) {
    const jx = (i && i < nx) ? (Math.random() - .5) * .75 : 0, jy = (j && j < ny) ? (Math.random() - .5) * .75 : 0;
    pts.push([(i + jx) / nx * shot.width, (j + jy) / ny * shot.height]);
  }
  const ix = shot.width * (.4 + Math.random() * .2), iy = shot.height * (.35 + Math.random() * .2);
  const far = Math.hypot(shot.width, shot.height);
  const shards = [];
  const make = (tri) => {
    const cx = (tri[0][0] + tri[1][0] + tri[2][0]) / 3, cy = (tri[0][1] + tri[1][1] + tri[2][1]) / 3;
    const pos = [], uv = [];
    tri.forEach((p) => { pos.push(p[0] - cx, cy - p[1], 0); uv.push(p[0] / shot.width, 1 - p[1] / shot.height); });
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ map: tex, side: THREE.DoubleSide, transparent: true }));
    const home = new THREE.Vector3(shot.left + cx - W / 2, H / 2 - shot.top - cy, 0);
    m.position.copy(home);
    const line = new THREE.LineLoop(g, new THREE.LineBasicMaterial({ color: 0x2f3f2c, transparent: true, opacity: 0 }));
    m.add(line); scene.add(m);
    const dx = cx - ix, dy = cy - iy, d = Math.hypot(dx, dy) || 1, near = 1 - d / far;
    shards.push({ m, line, home, delay: .2 + d / far * .46,                  // 由撞击点向外分层崩落
      v: new THREE.Vector3(dx / d * (90 + 330 * near), -dy / d * (70 + 240 * near) + 90, (Math.random() - .25) * 420 * near + 40),
      w: new THREE.Vector3((Math.random() - .5) * 7, (Math.random() - .5) * 7, (Math.random() - .5) * 4), crack: d / far * .18 });
  };
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const a = pts[j * (nx + 1) + i], b = pts[j * (nx + 1) + i + 1], c = pts[(j + 1) * (nx + 1) + i], d = pts[(j + 1) * (nx + 1) + i + 1];
    if (Math.random() < .5) { make([a, b, c]); make([b, d, c]); } else { make([a, b, d]); make([a, d, c]); }
  }
  const n = 160, dpos = new Float32Array(n * 3), dv = [];
  for (let i = 0; i < n; i++) {
    dpos.set([shot.left + ix - W / 2, H / 2 - shot.top - iy, 0], i * 3);
    const a = Math.random() * 7, s = 60 + Math.random() * 520;
    dv.push([Math.cos(a) * s, Math.sin(a) * s, (Math.random() - .5) * 300]);
  }
  const dg = new THREE.BufferGeometry(); dg.setAttribute('position', new THREE.BufferAttribute(dpos, 3));
  const debris = new THREE.Points(dg, new THREE.PointsMaterial({ color: 0x7c9a56, size: 5, transparent: true }));
  scene.add(debris);

  const LIFE = 1.9;
  let finished = false, guard = 0;
  const finish = () => {
    if (finished) return;
    finished = true; clearTimeout(guard);
    shards.forEach((s) => { s.m.geometry.dispose(); s.m.material.dispose(); s.line.material.dispose(); });
    dg.dispose(); tex.dispose(); renderer.dispose(); renderer.forceContextLoss(); cv.remove();
    done();
  };
  cv.addEventListener('click', finish);               // 点一下跳过
  guard = setTimeout(finish, (LIFE + .6) * 1000);     // 后台标签页等情况的兜底
  const t0 = performance.now(); let prev = t0;
  let revealed = false;
  (function tick(now) {
    if (finished) return;
    const t = Math.max(0, (now - t0) / 1000), dt = clamp((now - prev) / 1000, 0, .033); prev = now;
    const drag = Math.exp(-1.5 * dt);
    shards.forEach((s) => {
      s.line.material.opacity = t > s.crack ? .85 : 0;
      if (t < s.delay) { const j = t > s.crack ? 1.8 : 0; s.m.position.set(s.home.x + (Math.random() - .5) * j, s.home.y + (Math.random() - .5) * j, 0); return; }
      s.v.multiplyScalar(drag); s.v.y -= 1250 * dt;                          // 阻尼 + 重力
      s.m.position.addScaledVector(s.v, dt);
      s.w.multiplyScalar(Math.exp(-.6 * dt));
      s.m.rotation.x += s.w.x * dt; s.m.rotation.y += s.w.y * dt; s.m.rotation.z += s.w.z * dt;
      s.m.material.opacity = clamp((LIFE - t) / .6, 0, 1); s.line.material.opacity *= s.m.material.opacity;
    });
    if (t > .15) {
      const p = dg.attributes.position;
      dv.forEach((v, i) => { v[0] *= drag; v[1] = v[1] * drag - 600 * dt; p.setXYZ(i, p.getX(i) + v[0] * dt, p.getY(i) + v[1] * dt, p.getZ(i) + v[2] * dt); });
      p.needsUpdate = true;
    }
    debris.material.opacity = t < .15 ? 0 : clamp((1.3 - t) / .7, 0, 1);
    renderer.render(scene, camera);
    if (!revealed && t > 1.05) { revealed = true; done.reveal(); }         // 下一张棋盘从深处浮现
    if (t < LIFE) return requestAnimationFrame(tick);
    finish();
  })(t0);
}

let deleting = false;
const _layoutDel = window.jobLayoutDel;
window.jobLayoutDel = function (i) {
  // 删除其它表可能只改变当前表的序号，不能对仍在编辑的棋盘播放碎裂或切表动画。
  const removeTable = () => {
    deleting = true;
    try { return _layoutDel.apply(this, arguments); } finally { deleting = false; }
  };
  if (i !== currentTable || jobTables.length <= 1 || REDUCED || $('obShatter')) return removeTable();
  if (!webglOK()) { loadThree(); return removeTable(); }
  const modal = $('layoutModal');
  const wasTab = window.obMobile && document.body.classList.contains('m-app') ? window.obMobile.tab() : null;
  let shot = null, panel = null, scrollBack = scrollY;
  try {
    if (wasTab && wasTab !== 'board') window.obMobile.go('board');
    if (modal) { modal.classList.add('ob-yield'); modal.dataset.obResume = '1'; }
    panel = boardPanel();
    const r = panel.getBoundingClientRect();
    scrollTo({ top: scrollY + r.top - Math.max(8, (innerHeight - r.height) / 2), behavior: 'instant' });
    shot = paintDOM(panel);
  } catch (e) { console.warn('[shatter]', e); }
  const restore = () => {
    if (panel) panel.style.visibility = '';
    if (modal) { modal.classList.remove('ob-yield'); setTimeout(() => { delete modal.dataset.obResume; }, 0); }
    if (wasTab && wasTab !== 'board') window.obMobile.go(wasTab);
    scrollTo({ top: scrollBack, behavior: 'instant' });
  };
  try { removeTable(); } catch (e) { restore(); throw e; }
  if (!shot) return restore();
  panel.style.visibility = 'hidden';
  let shown = false;
  const done = () => { done.reveal(); restore(); };
  done.reveal = () => {
    if (shown) return;
    shown = true;
    panel.style.visibility = '';
    panel.animate([{ opacity: 0, transform: 'perspective(900px) translateZ(-160px)' }, { opacity: 1, transform: 'none' }], { duration: 600, easing: 'cubic-bezier(.16,1,.3,1)' });
    enter(1, 80);
  };
  try { shatter(shot, done); } catch (e) { console.warn('[shatter]', e); const c = $('obShatter'); if (c) c.remove(); done(); }
};

/* =========================================================
 * 3. 切表：残影退场 + 视差入场 + 标尺同步
 * ========================================================= */
function renderRuler() {
  const tabs = $('tabHeaders');
  if (!tabs) return;
  let r = $('obRuler');
  if (!r) {
    r = el('div'); r.id = 'obRuler';
    r.innerHTML = '<button class="nav" data-d="-1" type="button" title="上一张表（Q）">◀</button><div class="track"><i class="cursor"></i></div><button class="nav" data-d="1" type="button" title="下一张表（E）">▶</button>';
    tabs.parentNode.insertBefore(r, tabs);
    r.addEventListener('click', (e) => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.d) return jobCycleTable(Number(b.dataset.d));
      const i = Number(b.dataset.i);
      if (i !== currentTable) { jobLoadTable(i); jobSaveLocal(); setStatus('📑 ' + jobTableName(i)); }
    });
  }
  const track = r.querySelector('.track'), cursor = r.querySelector('.cursor');
  const ticks = track.querySelectorAll('.tk');
  if (ticks.length !== jobTables.length) {
    ticks.forEach((n) => n.remove());
    jobTables.forEach((t, i) => { const b = el('button', 'tk'); b.type = 'button'; b.dataset.i = i; track.appendChild(b); });
  }
  track.querySelectorAll('.tk').forEach((b, i) => { b.textContent = jobTableName(i) + ' · ' + jobCoverText(jobTables[i]); b.classList.toggle('on', i === currentTable); });
  const cur = track.querySelector('.tk.on');
  queueMicrotask(() => { if (cur) { cursor.style.width = cur.offsetWidth + 'px'; cursor.style.transform = 'translateX(' + cur.offsetLeft + 'px)'; } });
}
const _renderTabs = window.jobRenderTabs;
window.jobRenderTabs = function () { _renderTabs.apply(this, arguments); renderRuler(); };

const EASE = 'cubic-bezier(.16,1,.3,1)';
const _loadTable = window.jobLoadTable;
window.jobLoadTable = function (idx) {
  const from = currentTable;
  const grid = visibleGrid();
  if (idx === from || deleting || REDUCED || !grid || (window.obOrbit && window.obOrbit.isOpen())) {
    const out = _loadTable.apply(this, arguments);
    return out;
  }
  document.querySelectorAll('.ob-ghost,.ob-scan').forEach((n) => n.remove());
  const dir = idx > from ? 1 : -1;
  const box = grid.getBoundingClientRect();
  const ghost = grid.cloneNode(true);                  // id 保留以沿用样式；插在文档末尾，不会抢占查询
  const out = _loadTable.apply(this, arguments);
  ghost.classList.add('ob-ghost');
  Object.assign(ghost.style, { left: box.left + 'px', top: box.top + 'px', width: box.width + 'px', height: box.height + 'px' });
  ghost.setAttribute('aria-hidden', 'true');
  document.body.appendChild(ghost);
  ghost.animate([{ transform: 'none', opacity: 1, clipPath: 'inset(0 0 0 0)' },
    { transform: 'perspective(900px) translateX(' + (-dir * 90) + 'px) rotateY(' + (dir * 14) + 'deg) scale(.92)', opacity: 0, clipPath: dir > 0 ? 'inset(0 100% 0 0)' : 'inset(0 0 0 100%)' }],
    { duration: 520, easing: 'cubic-bezier(.7,0,.2,1)', fill: 'forwards' }).onfinish = () => ghost.remove();
  const scan = el('div', 'ob-scan');
  Object.assign(scan.style, { left: (dir > 0 ? box.right : box.left) + 'px', top: box.top + 'px', height: box.height + 'px' });
  document.body.appendChild(scan);
  scan.animate([{ transform: 'translateX(0)', opacity: 1 }, { transform: 'translateX(' + (-dir * box.width) + 'px)', opacity: 0 }], { duration: 520, easing: 'cubic-bezier(.7,0,.2,1)' }).onfinish = () => scan.remove();
  queueMicrotask(() => enter(dir, 90));
  return out;
};
function enter(dir, base) {
  const grid = visibleGrid();
  if (!grid || REDUCED) return;
  grid.querySelectorAll('.cell').forEach((cell) => {
    const c = +cell.dataset.c, r = +cell.dataset.r;
    cell.animate([{ opacity: 0, transform: 'translateX(' + (dir * (26 + r * 7)) + 'px) scale(.86)' }, { opacity: 1, transform: 'none' }],
      { duration: 520, delay: base + (dir > 0 ? c : 8 - c) * 28 + r * 12, easing: EASE, fill: 'backwards' });
  });
  document.querySelectorAll('#jobSlots > div').forEach((s, i) => s.animate([{ opacity: 0, translate: (dir * -18) + 'px 0' }, { opacity: 1, translate: '0 0' }], { duration: 460, delay: base + i * 35, easing: EASE, fill: 'backwards' }));
  const lab = $('jobTableLabel');
  if (lab) lab.animate([{ opacity: 0, translate: '0 ' + (dir * 10) + 'px' }, { opacity: 1, translate: '0 0' }], { duration: 400, delay: base, easing: EASE, fill: 'backwards' });
}

/* =========================================================
 * 4. 作业集弹窗：MG 图形编排
 * ========================================================= */
function artSVG() {
  let s = '<svg viewBox="0 0 340 560" preserveAspectRatio="xMidYMid slice" fill="none" stroke-linecap="round">';
  for (let i = 0; i < 14; i++) s += '<path d="M' + (i * 26) + ' 0V560M0 ' + (i * 40) + 'H340" stroke="#cfe8a9" stroke-opacity=".06"/>';
  [52, 88, 124].forEach((r, i) => { s += '<circle class="draw" pathLength="1" cx="170" cy="230" r="' + r + '" stroke="#cfe8a9" stroke-opacity="' + (.6 - i * .15) + '" style="--d:' + (.15 + i * .12) + 's"/>'; });
  s += '<g class="spin">'; for (let i = 0; i < 72; i++) s += '<path d="M170 ' + (i % 6 ? 90 : 84) + 'V96" stroke="#cfe8a9" stroke-opacity=".45" transform="rotate(' + i * 5 + ' 170 230)"/>'; s += '</g>';
  s += '<g class="spin rev"><circle class="pop" cx="170" cy="142" r="7" fill="#e0a04a" style="--d:.8s"/><circle class="pop" cx="246" cy="274" r="5" fill="#cfe8a9" style="--d:.9s"/><circle class="pop" cx="46" cy="230" r="9" fill="#6f9f8a" style="--d:1s"/></g>';
  s += '<path class="draw" pathLength="1" d="M170 440C168 380 150 330 170 262S182 216 170 196" stroke="#a9bf93" stroke-width="3" style="--d:.35s"/>';
  [[168, 366, -1, .75], [158, 310, 1, .9], [170, 262, -1, 1.05], [176, 222, 1, 1.2]].forEach((l) => {
    const [x, y, d, delay] = l;
    s += '<path class="leaf" d="M' + x + ' ' + y + 'c' + (d * 10) + ' -34 ' + (d * 44) + ' -44 ' + (d * 66) + ' -36c' + (-d * 8) + ' 28 ' + (-d * 34) + ' 44 ' + (-d * 66) + ' 36Z" fill="' + (d > 0 ? '#5f8f4f' : '#7ca75f') + '" style="--d:' + delay + 's;transform-origin:' + (d > 0 ? '0%' : '100%') + ' 100%"/>';
  });
  s += '<circle class="pop" cx="170" cy="192" r="12" fill="#cfe8a9" style="--d:1.35s"/>';
  s += '<path class="draw" pathLength="1" d="M24 56V24H56M284 24H316V56" stroke="#cfe8a9" style="--d:.55s"/>';
  return s + '</svg>';
}

function decoratePicker() {
  const panel = document.querySelector('#jobPickModal .jp-panel');
  if (!panel) return;
  let art = $('mgArt');
  if (art) art.remove();                                // 每次打开重建 -> 动画重播
  art = el('div'); art.id = 'mgArt';
  const planted = (jobTables || []).reduce((n, t) => n + Object.keys(t.slots || {}).filter((k) => t.slots[k]).length, 0);
  art.innerHTML = artSVG() + '<div class="stats">SPECIMEN SET<b>' + String(jobTables.length).padStart(2, '0') + '</b>张阵容表 · ' + planted + ' 个已配槽位</div>';
  panel.insertBefore(art, panel.firstChild);
}

function decorateBody() {
  const body = $('jpBody');
  if (!body) return;
  body.querySelectorAll('.mg-now,.mg-drop').forEach((n) => n.remove());
  body.querySelectorAll('.jp-item').forEach((n, i) => { n.style.animationDelay = (.3 + i * .07) + 's'; });
  jobSaveCurrentBoard();
  const now = el('div', 'mg-now', '<div class="k">CURRENT · 当前作业集</div>');
  now.appendChild(el('div')).textContent = jobMeta.name || jobMeta.code || '未命名作业集';
  jobTables.slice(0, 6).forEach((t, i) => {
    const row = now.appendChild(el('div', 'row'));
    row.appendChild(el('span')).textContent = jobTableName(i) + ' · ' + jobCoverText(t);
    const chips = row.appendChild(el('div', 'chips'));
    for (let s = 1; s <= 8; s++) {
      const info = t.slots[s] && jobFindPlant(t.slots[s]);
      const chip = chips.appendChild(el('i'));
      chip.style.backgroundImage = 'url("' + assetURL(jobCardBgPath(info ? jobPlantRare(info) : 0)) + '")';
      chip.style.animationDelay = (.45 + i * .08 + s * .03) + 's';
      chip.title = t.slots[s] || '未设置';
      if (info && info.img) { const im = chip.appendChild(el('img')); im.src = info.img; im.alt = info.name; }
    }
  });
  body.insertBefore(now, body.firstChild);
  const drop = el('div', 'mg-drop', '把作业集 JSON 拖到这里，或点击选择文件');
  drop.onclick = () => $('jpImportFile').click();
  body.appendChild(drop);
}

const modal = $('jobPickModal');
const _renderPicker = window.jobRenderJobPicker;
window.jobRenderJobPicker = function () { _renderPicker.apply(this, arguments); decorateBody(); };
const _openPicker = window.jobOpenJobPicker;
window.jobOpenJobPicker = function () { clearTimeout(closingTimer); closingTimer = 0; modal.classList.remove('mg-closing'); decoratePicker(); _openPicker.apply(this, arguments); };
let pickerWasOpen = false, closingTimer = 0;
new MutationObserver(() => {
  if (modal.classList.contains('mg-closing') && modal.classList.contains('jp-open') && closingTimer) return;   // 收束动画进行中
  const open = modal.classList.contains('jp-open');
  if (open && !pickerWasOpen) {
    clearTimeout(closingTimer); closingTimer = 0; modal.classList.remove('mg-closing');
    if (!$('mgArt')) { decoratePicker(); decorateBody(); }
  } else if (!open && pickerWasOpen && !modal.classList.contains('mg-closing') && !REDUCED) {
    modal.classList.add('mg-closing', 'jp-open');          // 保留画面播放收束动画
    closingTimer = setTimeout(() => { closingTimer = 0; pickerWasOpen = false; modal.classList.remove('jp-open', 'mg-closing'); const a = $('mgArt'); if (a) a.remove(); }, 300);
  }
  pickerWasOpen = modal.classList.contains('jp-open') && !modal.classList.contains('mg-closing');
}).observe(modal, { attributes: true, attributeFilter: ['class'] });
['dragover', 'dragleave', 'drop'].forEach((type) => modal.addEventListener(type, (e) => {
  e.preventDefault();
  const z = modal.querySelector('.mg-drop'); if (z) z.classList.toggle('over', type === 'dragover');
  if (type === 'drop' && e.dataTransfer.files[0]) jobImportJobset(e.dataTransfer.files[0]);
}));

/* =========================================================
 * 5. 槽位植物：生态样本轮盘
 * ========================================================= */
const Dial = (function () {
  const SLOTS = 16;
  let root, lens, ring, pos = 0, target = 0, raf = 0, nodes = new Map(), list = null, dragging = null, shown = '';
  const picker = $('plantPicker');

  function build() {
    root = el('div'); root.id = 'obDial';
    root.innerHTML = '<svg class="scale"></svg><div class="od-lens"></div><div class="od-pos"></div><div class="od-tip">滚轮 / 拖动旋转 · 点样本对焦 · 回车确认 · 右键收藏</div>';
    $('plantPickerBody').insertBefore(root, $('plantPickerBody').firstChild);
    lens = root.querySelector('.od-lens'); ring = root.querySelector('.scale');
    root.addEventListener('wheel', (e) => { e.preventDefault(); step(Math.sign(e.deltaY) * Math.max(1, Math.round(Math.abs(e.deltaY) / 100))); }, { passive: false });
    const angle = (e) => { const r = root.getBoundingClientRect(); return Math.atan2(e.clientY - r.top - r.height / 2, e.clientX - r.left - r.width / 2); };
    root.addEventListener('pointerdown', (e) => { if (e.button || e.target.closest('.od-lens')) return; dragging = { a: angle(e), moved: 0, node: e.target.closest('.od-spec') }; root.setPointerCapture(e.pointerId); });
    root.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      let d = angle(e) - dragging.a;
      if (d > Math.PI) d -= Math.PI * 2; if (d < -Math.PI) d += Math.PI * 2;
      dragging.a = angle(e); dragging.moved += Math.abs(d);
      target = clamp(target - d / (Math.PI * 2 / SLOTS), 0, Math.max(0, list.length - 1)); kick();
    });
    root.addEventListener('pointerup', () => {
      const d = dragging; dragging = null;
      if (!d) return;
      if (d.moved < .04 && d.node) focus(Number(d.node.dataset.i)); else focus(Math.round(target));
    });
    root.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      const n = e.target.closest('.od-spec');
      const p = list[n ? Number(n.dataset.i) : plantPickIndex];
      if (p) fav(p);
    });
    addEventListener('resize', () => { if (isOpen()) { drawScale(); kick(); } });
  }
  const isOpen = () => picker.classList.contains('job-open');
  function fav(p) { jobToggleFav(p); plantPickIndex = 0; jobRenderPlantGrid(); const i = plantPickList.indexOf(p); if (i >= 0) focus(i); }
  function focus(i) {
    if (!list.length) return;
    plantPickIndex = clamp(i, 0, list.length - 1); target = plantPickIndex; renderLens(); kick();
  }
  function step(d) { focus(Math.round(target) + d); }

  function geometry() {
    const w = root.clientWidth, h = root.clientHeight;
    const m = w < 560;
    const rx = Math.max(110, w / 2 - (m ? 36 : 62)), ry = Math.max(110, h / 2 - (m ? 40 : 56));
    return { w, h, rx: Math.min(rx, ry * 1.45), ry };
  }
  function drawScale() {
    const { w, h, rx, ry } = geometry();
    ring.setAttribute('width', w); ring.setAttribute('height', h);
    let s = '<ellipse cx="' + w / 2 + '" cy="' + h / 2 + '" rx="' + rx + '" ry="' + ry + '" fill="none" stroke="#cfe8a9" stroke-opacity=".18"/>';
    for (let i = 0; i < 128; i++) {
      const a = i / 128 * Math.PI * 2, k = i % 8 ? .93 : .9;
      s += '<line x1="' + (w / 2 + Math.cos(a) * rx * .95) + '" y1="' + (h / 2 + Math.sin(a) * ry * .95) + '" x2="' + (w / 2 + Math.cos(a) * rx * k) + '" y2="' + (h / 2 + Math.sin(a) * ry * k) + '" stroke="#cfe8a9" stroke-opacity=".22"/>';
    }
    ring.innerHTML = s + '<path d="M' + (w / 2 - 8) + ' ' + (h / 2 - ry * .84) + 'h16l-8 -12z" fill="#cfe8a9"/>';
    lens.style.setProperty('--lens', (root.clientWidth < 560 ? clamp(Math.min(rx * 1.7, ry * 1.15), 190, 230) : clamp(Math.min(rx * 1.25, ry * 1.3), 190, 320)) + 'px');
  }

  function slotsOf(name) {
    const t = jobTables[currentTable], boss = typeof jobIsBossBoard === 'function' && jobIsBossBoard();
    for (let s = 1; s <= 8; s++) if (t && jobSlotNameCtx(t, s, boss) === name) return s;
    return 0;
  }
  function specimen(i) {
    const p = list[i], n = el('div', 'od-spec'); n.dataset.i = i;
    const fr = n.appendChild(el('div', 'fr'));
    fr.style.backgroundImage = 'url("' + assetURL(jobCardBgPath(jobPlantRare(p))) + '")';
    if (p.img) { const im = fr.appendChild(el('img')); im.alt = p.name; im.draggable = false; im.src = p.img; im.onerror = () => { im.style.display = 'none'; }; }
    const s = slotsOf(p.name), av = jobPlantAvail(p);
    if (s) fr.appendChild(el('i', 'od-tag', '槽' + s));
    if (s && s !== currentSlotEditing) n.classList.add('used');
    if (!av.hasImg) n.classList.add('none');
    n.appendChild(el('span')).textContent = (jobIsFav(p) ? '♥ ' : '') + p.name;
    root.appendChild(n);
    return n;
  }
  function renderLens() {
    const p = list[plantPickIndex];
    root.querySelector('.od-pos').textContent = p ? 'SPECIMEN ' + String(plantPickIndex + 1).padStart(3, '0') + ' / ' + String(list.length).padStart(3, '0') + '　槽' + currentSlotEditing : 'NO SPECIMEN';
    if (!p) { lens.innerHTML = '<div class="st">没有匹配的植物</div>'; shown = ''; return; }
    const av = jobPlantAvail(p), s = slotsOf(p.name), dup = s && s !== currentSlotEditing;
    const status = !av.hasImg ? '⛔ 没有图片资源' : dup ? '已被 槽' + s + ' 使用' : s ? '当前 槽' + s + ' 已选' : av.sup === 'collected' ? '✅ 有 ' + av.supCount + ' 个超装资源' : av.sup === 'missing' ? '⚠️ 超装未收集' : '该植物无超装';
    const changed = shown !== p.name; shown = p.name;
    lens.innerHTML = '';
    const img = lens.appendChild(el('img', 'big' + (changed ? ' in' : ''))); img.alt = p.name; if (p.img) img.src = p.img;
    lens.appendChild(el('div', 'nm')).textContent = p.name;
    lens.appendChild(el('div', 'en')).textContent = (p.en || '').toUpperCase() + (p.rarity ? ' · ' + p.rarity + '卡' : '');
    lens.appendChild(el('div', 'st')).textContent = status;
    const acts = lens.appendChild(el('div', 'acts'));
    const ok = acts.appendChild(el('button', 'ok', '装入槽位')); ok.type = 'button'; ok.disabled = !av.hasImg;
    // 复用原卡片的点击逻辑（查重 / 替换指定表 / boss 覆盖 全部保留）
    ok.onclick = () => { const card = $('plantGrid').children[plantPickIndex]; if (card) card.click(); };
    const fv = acts.appendChild(el('button', '', jobIsFav(p) ? '♥' : '♡')); fv.type = 'button'; fv.title = '收藏'; fv.onclick = () => fav(p);
  }

  function draw() {
    const { w, h, rx, ry } = geometry();
    const half = SLOTS / 2, keep = new Set();
    for (let i = Math.max(0, Math.ceil(pos - half + .01)); i < Math.min(list.length, pos + half); i++) {
      keep.add(i);
      let n = nodes.get(i); if (!n) { n = specimen(i); nodes.set(i, n); }
      const off = i - pos, a = off / SLOTS * Math.PI * 2 - Math.PI / 2;
      const depth = 1 - Math.abs(off) / half;
      n.style.transform = 'translate(' + (w / 2 + Math.cos(a) * rx) + 'px,' + (h / 2 + Math.sin(a) * ry) + 'px) scale(' + ((.76 + .42 * Math.pow(depth, 3)) * (w < 560 ? .62 : 1)) + ')';
      n.style.opacity = clamp(depth * 2.2, 0, 1);
      n.style.zIndex = Math.round(depth * 20);
      n.classList.toggle('cur', i === plantPickIndex);
    }
    nodes.forEach((n, i) => { if (!keep.has(i)) { n.remove(); nodes.delete(i); } });
  }
  function kick() {
    if (raf) return;
    let prev = performance.now();
    const loop = (now) => {
      const dt = clamp((now - prev) / 1000, .001, .05); prev = now;
      pos = REDUCED ? target : damp(pos, target, 11, dt);
      if (dragging) { const i = Math.round(target); if (i !== plantPickIndex) { plantPickIndex = i; renderLens(); } }
      const done = Math.abs(pos - target) < .002;
      if (done) pos = target;
      draw();
      raf = (done && !dragging) || !isOpen() ? 0 : requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
  }

  const wheel = () => picker.classList.contains('ob-wheel');
  let seg;
  function setMode(m) {
    const on = m === 'wheel';
    picker.classList.toggle('ob-wheel', on);
    seg.querySelectorAll('button').forEach((b) => { b.classList.toggle('on', b.dataset.v === m); b.setAttribute('aria-pressed', b.dataset.v === m); });
    if (on) { list = null; sync(); return; }
    // 回到全局：按轮盘里最后对焦的样本重画高亮并滚到可见处
    const keep = plantPickIndex;
    jobRenderPlantGrid();
    plantPickIndex = keep;                              // 对焦位置两种模式共用
    const card = $('plantGrid').children[keep];
    if (card) card.scrollIntoView({ block: 'nearest' });
  }
  function buildSwitch() {
    seg = el('div'); seg.id = 'obPickMode';
    seg.innerHTML = '<button type="button" data-v="global" class="on">▦ 全局</button><button type="button" data-v="wheel">◎ 轮盘</button>';
    seg.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b && b.classList.contains('on') === false) setMode(b.dataset.v); });
    $('plantPickerClose').parentNode.insertBefore(seg, $('plantPickerClose'));
  }
  function reset() {                                   // 每次打开都从「全局」开始
    picker.classList.remove('ob-wheel');
    seg.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.v === 'global'));
  }
  buildSwitch();

  function sync() {
    if (!wheel()) return;
    if (!root) build();
    const fresh = !list || list.length !== plantPickList.length || list[0] !== plantPickList[0];
    list = plantPickList.slice();
    nodes.forEach((n) => n.remove()); nodes.clear();
    target = clamp(plantPickIndex, 0, Math.max(0, list.length - 1));
    if (fresh) pos = Math.max(0, target - 5);                     // 换筛选时轮盘旋入
    requestAnimationFrame(() => { if (!isOpen()) return; drawScale(); renderLens(); draw(); kick(); });
  }
  return { sync, reset };
})();
const _renderGrid = window.jobRenderPlantGrid;
window.jobRenderPlantGrid = function () { _renderGrid.apply(this, arguments); Dial.sync(); };
// 打开时 job-open 类在渲染之后才加上，这里补一次
const _openPlant = window.jobOpenPicker;
window.jobOpenPicker = function () { Dial.reset(); _openPlant.apply(this, arguments); };
$('plantSearch').addEventListener('input', () => setTimeout(Dial.sync, 0));

// 动效开关
const guideBtn = $('jobGuideBtn');
if (guideBtn) {
  const mb = el('button', 'btn'); mb.id = 'obMotionBtn'; mb.type = 'button';
  const label = () => { mb.textContent = REDUCED ? '◌ 动效：简洁' : '◉ 动效：完整'; };
  mb.onclick = () => {
    REDUCED = !REDUCED; label(); document.body.classList.toggle('ob-calm', REDUCED);
    try { localStorage.setItem('ob_motion', REDUCED ? 'calm' : 'full'); } catch (e) { }
  };
  label(); guideBtn.after(mb);
}

// three.js 后台预热：失败也只是"没有碎裂/没有星体"，不影响任何功能
loadThree();

// 首屏
renderRuler();
addEventListener('load', () => setTimeout(renderRuler, 60));
addEventListener('resize', renderRuler);
})();
