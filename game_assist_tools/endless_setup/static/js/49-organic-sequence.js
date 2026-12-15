// ============================================================
// 49-organic-sequence.js —— 「有机」前端的顺序链舞台（2026-12-05）
//
// ★ 可选皮肤：门控在 17-frontend-mode.js（jobFrontendIsOrganic），经典模式一行不执行。
// ★ 它做了什么：把「右缘抽屉 #seqDrawer」换成全屏双栏舞台
//     · 左：默认嵌入 54 自由编排，可回到原三段式动作来源与拖拽
//     · 右：原三链沿用 Space；自定义板块和无 WebGL 的预览交给 55
//   旧抽屉被 organic.css 里 `#seqDrawer{display:none}` 关掉；旧的 #seqChains
//   DOM **整块搬进**舞台底部「批量台账」抽屉 —— 勾选 / 无间隔组 / 批量参数
//   这些原能力一个都没重写，仍是 27c 的渲染 + 27* 的写入口。
// ★ 铁律：改顺序/改形态/删步骤只走原出口
//   （jobApplyDrop / jobMoveStepsToChain / jobDeleteStep / jobOpenStepCfg /
//    jobInsertWaitAfter / jobSaveLocal）。
// ★ 与仓库版的差异（相对离线单文件版）：① 顶部加门控；② #orbStage 改成
//   **静态登记**（27e 的 JOB_MODAL_SELECTORS，不再运行时 push）；
//   ③ 教程锚点用运行时打补丁（不 fork 36）。
// ============================================================
(function () {
'use strict';
if (typeof jobFrontendIsOrganic !== 'function' || !jobFrontendIsOrganic()) return;
const { $, el, clamp, damp, assetURL } = window.OB;
// three 是懒加载的 —— 必须现算，加载完之前 window.THREE 不存在
const hasWebGL = () => window.OB.webglOK();
const calm = () => window.OB.reduced();
const mobile = () => document.body.classList.contains('m-app');
const CHAINS = ['once', 'loop', 'end'];
const STAGE = {
  once: { no: '1', name: '单次链', rule: '第一次执行的链条', color: 0xe0b45a, css: '#e0b45a' },
  loop: { no: '2', name: '循环链', rule: '单次链走完后进入，反复执行', color: 0x9fd07a, css: '#9fd07a' },
  end: { no: '3', name: '收尾链', rule: '循环链退出后进入，走完等结算', color: 0xe08a6a, css: '#e08a6a' },
};
const RARE_COLOR = [0xcfd6c4, 0x7fbf6a, 0x5fa8c8, 0xa886c9, 0xe0a04a];

let stage, listBox, view, canvas, ledger, ready = false;
let steps = { once: [], loop: [], end: [] };   // [{id, which, step, info, index}]
let selected = null, cancelDrag = null, closeTimer = 0, openTimer = 0;
let editing = null, blockSky = null, exiting = null;

const boss = () => !!(jobCurrentBoard && typeof jobIsBossBoard === 'function' && jobIsBossBoard());
// ★ 2026-12-06：boss 关也有收尾链了（触发 = 重开满 N 次），三链一律显示
const available = () => CHAINS;
const table = () => jobTables[currentTable];
const find = (id) => CHAINS.reduce((hit, w) => hit || steps[w].find((s) => s.id === id), null);

function describe(t, board, st, which) {
  if (st.kind === 'plant') {
    const act = jobBoardActionOfKey(st.key);
    const place = jobPlacementsOf(board, st.key, which)[st.gidx];
    const cell = place ? '第' + (place.c + 1) + '列 第' + (place.r + 1) + '行' : '';
    if (act) return { name: act.name, icon: act.icon, img: jobBoardActionImg(act), sub: cell, color: 0xd98d5f };
    const no = Number(String(st.key).replace('card', ''));
    const plant = place && place.item && place.item.plant;
    return { name: jobSlotNameCtx(t, no, boss()) || ('槽' + no), img: plant && plant.img, icon: '🌱', sub: '槽' + no + ' · ' + cell, color: RARE_COLOR[(plant && plant.rare) || 0] };
  }
  const wait = st.kind === 'wait';
  const ga = jobGenericActionOfKey(st.key) || { name: st.key, icon: '⚡' };
  return { name: wait ? '等待 ' + st.ms + 'ms' : ga.name, icon: wait ? '⏱' : ga.icon, img: wait ? null : ga.img, sub: wait ? '时间节点' : '通用动作', color: wait ? 0x8ea4a0 : 0x6f9f8a };
}

/* ---------- DOM ---------- */
function build() {
  stage = el('div'); stage.id = 'orbStage';
  stage.innerHTML =
    '<div class="orb-bar">' +
      '<div class="orb-title">种植顺序<small>SEQUENCE</small></div>' +
      '<div class="orb-seg" data-k="board"><button type="button" data-v="early">普通关</button><button type="button" data-v="late">boss关</button></div>' +
      '<div class="orb-seg" data-k="table"><button type="button" data-v="-1">◀</button><button type="button" data-v="0" disabled></button><button type="button" data-v="1">▶</button></div>' +
      '<div class="orb-spacer"></div>' +
      '<button type="button" class="orb-btn" data-a="follow">▷ 跟随流程</button>' +
      '<button type="button" class="orb-btn" data-a="ledger">批量台账</button>' +
    '</div>' +
    '<div class="sq-split">' +
      '<div class="sq-left"><button type="button" class="job-block-link" aria-haspopup="dialog">自由编排</button><div class="sq-list"></div><div class="sq-foot">拖 ⠿ 改顺序，拖进另一段即换链 · 点一项展开操作</div></div>' +
      '<div class="sq-right"><canvas id="orbCanvas"></canvas><div class="sq-tags"></div><div class="orb-status" aria-live="polite"></div><div class="sq-phase"></div></div>' +
    '</div>' +
    '<div class="orb-ledger"><div class="head"><b>批量台账</b><span>勾选 / 无间隔组 / 批量参数 / 改等待时长</span></div></div>';
  document.body.appendChild(stage);
  listBox = stage.querySelector('.sq-list');
  view = stage.querySelector('.sq-right');
  canvas = $('orbCanvas');
  ledger = stage.querySelector('.orb-ledger');
  const head = ledger.querySelector('.head');
  const filter = $('seqChainFilter');
  if (filter) head.appendChild(filter);
  const x = el('button', 'orb-btn', '收起'); x.type = 'button'; x.onclick = () => toggleLedger(false); head.appendChild(x);
  ledger.appendChild($('seqChains'));
  stage.querySelector('.orb-bar').addEventListener('click', onBar);
  // ★ 键盘闸口的登记是**静态**的：'#orbStage.on' 直接写在 27e 的 JOB_MODAL_SELECTORS
  //   数组里（repro_registry §10 会查），这里不再运行时 push —— 静态表才看得见。
  listBox.addEventListener('pointerdown', onRowDown);
  listBox.addEventListener('click', onListClick);
  if (hasWebGL()) { try { Space.init(); } catch (e) { console.warn('[seq3d]', e); view.classList.add('no-gl'); } }
  else view.classList.add('no-gl');
  ready = true;
}

function sync() {
  if (!ready || !stage.classList.contains('on')) return;
  // 换表、切关或其它操作重建步骤时，旧手势的行和落点都已失效。
  if (cancelDrag) cancelDrag();
  const t = table();
  if (!t) return;
  const board = jobCurrentBoard();
  jobEnsureSeq(board);
  CHAINS.forEach((w) => {
    steps[w] = (available().indexOf(w) < 0 ? [] : jobResolveSteps(t, w, board)).map((st, i) => {
      const info = describe(t, board, st, w);
      info.noint = st.noint === true;
      info.picked = jobIsPicked(w, st);
      return { id: w + '|' + jobStepId(st), which: w, step: st, info, index: i };
    });
  });
  if (selected && !find(selected)) selected = null;
  renderBar();
  renderList();
  Space.sync();
}

function renderBar() {
  if (typeof jobRenderBlockLink === 'function') jobRenderBlockLink(stage.querySelector('.job-block-link'), table());
  const tab = document.querySelector('#tabHeaders .tab.active');
  stage.querySelectorAll('[data-k=board] button').forEach((b) => b.classList.toggle('on', !!tab && tab.dataset.tab === b.dataset.v));
  stage.querySelector('[data-k=table] [data-v="0"]').textContent = jobTableName(currentTable);
  stage.querySelectorAll('[data-k=table] button:not([data-v="0"])').forEach((b) => { b.disabled = jobTables.length < 2; });
  stage.querySelector('[data-a=follow]').classList.toggle('on', blockSky ? blockSky.following() : Space.following());
}

function renderList() {
  const top = listBox.scrollTop;
  listBox.innerHTML = '';
  const custom = typeof jobHasBlockPlan === 'function' && jobHasBlockPlan(table(), boss());
  CHAINS.forEach((w, wi) => {
    const m = STAGE[w], off = available().indexOf(w) < 0;
    if (wi && !custom) {
      const link = listBox.appendChild(el('div', 'sq-link' + (off ? ' off' : '')));
      link.textContent = w === 'loop' ? '↓ 单次链执行完毕'
        : (boss() || table().endType === 'loops')
          ? '↓ 循环 ' + jobIntOrDef(table().endLoopCount, 3) + ' 圈后进入收尾链'
          : '↓ 退出条件：检测到最后一波';
    }
    const sec = listBox.appendChild(el('section', 'sq-stage s-' + w + (off ? ' off' : '')));
    sec.dataset.which = w;
    const hint = custom ? '这里只排来源，执行顺序请在「自由编排」调整' : m.rule;
    const head = sec.appendChild(el('button', 'sq-head', '<i>' + (w === 'loop' ? '↻' : m.no) + '</i><span><b>' + m.name + '</b><small>' + hint + '</small></span><em>' + (off ? '—' : steps[w].length) + '</em>'));
    head.type = 'button';
    const body = sec.appendChild(el('div', 'sq-body'));
    if (off) { body.appendChild(el('div', 'sq-empty', 'boss 关没有收尾链')); return; }
    steps[w].forEach((s) => body.appendChild(row(s)));
    body.appendChild(el('div', 'sq-empty', '还没有步骤，可从其它段拖进来'));
  });
  listBox.scrollTop = top;
}

function row(s) {
  const n = el('div', 'sq-row' + (s.id === selected ? ' sel' : '') + (s.info.picked ? ' picked' : ''));
  n.dataset.id = s.id;
  const main = n.appendChild(el('div', 'sq-main'));
  main.appendChild(el('span', 'sq-grip', '⠿'));
  main.appendChild(el('span', 'sq-no', String(s.index + 1)));
  const ico = main.appendChild(el('span', 'sq-ico'));
  if (s.info.img) { const im = ico.appendChild(el('img')); im.src = assetURL(s.info.img); im.alt = ''; im.draggable = false; }
  else ico.textContent = s.info.icon || '⚡';
  const txt = main.appendChild(el('span', 'sq-txt'));
  txt.appendChild(el('b')).textContent = s.info.name;
  txt.appendChild(el('small')).textContent = s.info.sub;
  if (s.info.noint) main.appendChild(el('span', 'sq-flag', '无间隔'));
  if (s.id === selected) {
    const acts = n.appendChild(el('div', 'sq-acts'));
    const add = (label, a, dis, cls) => { const b = acts.appendChild(el('button', cls || '')); b.type = 'button'; b.textContent = label; b.dataset.a = a; b.disabled = !!dis; };
    add('↑ 前移', 'up', s.index === 0);
    add('↓ 后移', 'down', s.index === steps[s.which].length - 1);
    available().filter((w) => w !== s.which).forEach((w) => add('→ ' + STAGE[w].name, 'to-' + w));
    add('设置', 'cfg');
    add('插入等待', 'wait');
    add('删除', 'del', false, 'danger');
  }
  return n;
}

function select(id, from) {
  if (editing && id && from === '3d') {
    const hit = find(id);
    if (hit) return editing.pick(CHAINS.indexOf(hit.which), hit.index);
  }
  selected = id;
  renderList();
  Space.focus(id ? { id } : null);
  if (id && (from === '3d' || mobile())) {
    const n = listBox.querySelector('.sq-row.sel');
    if (n) n.scrollIntoView({ block: 'nearest', behavior: calm() ? 'auto' : 'smooth' });
  }
}

function onListClick(e) {
  if (cancelDrag || listBox.dataset.justDragged) return;
  const head = e.target.closest('.sq-head');
  if (head) return Space.focus({ chain: head.parentNode.dataset.which });
  const rowEl = e.target.closest('.sq-row');
  if (!rowEl) return;
  const btn = e.target.closest('.sq-acts button');
  if (!btn) return select(rowEl.dataset.id === selected && e.target.closest('.sq-main') ? null : rowEl.dataset.id);
  const s = find(rowEl.dataset.id), a = btn.dataset.a;
  if (!s) return;
  if (a === 'up' || a === 'down') nudge(s, a === 'up' ? -1 : 1);
  else if (a.indexOf('to-') === 0) move(s, a.slice(3), null);
  else if (a === 'cfg') jobOpenStepCfg(s.which, s.step, s.info.name);
  else if (a === 'wait') jobInsertWaitAfter(table(), s.which, jobCurrentBoard(), s.step, 1000);
  else if (a === 'del') { selected = null; jobDeleteStep(table(), s.which, jobCurrentBoard(), s.step); sync(); }
}

/* ---------- 改顺序（全部走原有出口） ---------- */
function payload(s) {
  if (jobIsPicked(s.which, s.step)) {
    const group = jobSelectedInOrder(s.which, jobCurrentBoard());
    if (group.length > 1) return { which: s.which, kind: 'group', group };
  }
  return { which: s.which, kind: 'step', step: s.step };
}
function refollow(s) {
  const hit = steps[s.which].find((q) => q.step.uid === s.step.uid && q.step.key === s.step.key);
  select(hit ? hit.id : null);
}
function nudge(s, dir) {
  const other = steps[s.which][s.index + dir];
  if (!other) return;
  jobApplyDrop({ which: s.which, kind: 'step', step: s.step }, { t: table(), which: s.which, board: jobCurrentBoard(), step: other.step, after: dir > 0 });
  sync(); refollow(s);
}
function move(s, to, before) {
  if (jobMoveStepsToChain(table(), jobCurrentBoard(), payload(s), to, before ? before.step : null, false)) { selected = null; Space.focus(null); }
  sync();
}

/* ---------- 列表拖拽：Pointer Events，鼠标与触屏同一套 ---------- */
function onRowDown(e) {
  if (cancelDrag || (e.pointerType === 'mouse' && e.button !== 0)) return;
  const main = e.target.closest('.sq-main');
  if (!main) return;
  // 触屏只有拖柄能起拖，其余区域留给滚动
  if (e.pointerType !== 'mouse' && !e.target.closest('.sq-grip')) return;
  const rowEl = main.parentNode, s = find(rowEl.dataset.id);
  if (!s) return;
  const sourceTable = table(), sourceBoard = jobCurrentBoard();
  const pid = e.pointerId, sx = e.clientX, sy = e.clientY;
  let x = sx, y = sy, ghost = null, scroller = 0;

  const place = () => {
    ghost.style.transform = 'translate(' + (x - ghost.dataset.dx) + 'px,' + (y - ghost.dataset.dy) + 'px)';
    const secs = Array.from(listBox.querySelectorAll('.sq-stage:not(.off)'));
    let best = null, bd = 1e9;
    secs.forEach((sec) => { const r = sec.getBoundingClientRect(); const d = y < r.top ? r.top - y : y > r.bottom ? y - r.bottom : 0; if (d < bd) { bd = d; best = sec; } });
    if (!best) return;
    const body = best.querySelector('.sq-body');
    const next = Array.from(body.querySelectorAll('.sq-row')).find((r) => { if (r === rowEl) return false; const b = r.getBoundingClientRect(); return y < b.top + b.height / 2; });
    const anchor = next || body.querySelector('.sq-empty');
    if (rowEl.nextSibling !== anchor || rowEl.parentNode !== body) body.insertBefore(rowEl, anchor);
    secs.forEach((sec) => sec.classList.toggle('over', sec === best));
  };
  const auto = () => {
    const r = listBox.getBoundingClientRect();
    const v = y < r.top + 46 ? -9 : y > r.bottom - 46 ? 9 : 0;
    if (v) { listBox.scrollTop += v; place(); }
    scroller = requestAnimationFrame(auto);
  };
  const onMove = (ev) => {
    if (ev.pointerId !== pid) return;
    x = ev.clientX; y = ev.clientY;
    if (!ghost) {
      if (Math.hypot(x - sx, y - sy) < 6) return;
      const r = rowEl.getBoundingClientRect();
      ghost = main.cloneNode(true); ghost.className = 'sq-main sq-ghost';
      ghost.style.width = r.width + 'px';
      ghost.dataset.dx = sx - r.left; ghost.dataset.dy = sy - r.top;
      if (jobIsPicked(s.which, s.step) && jobSelectedInOrder(s.which, jobCurrentBoard()).length > 1) ghost.appendChild(el('span', 'sq-flag', '整组 ' + jobSelectedInOrder(s.which, jobCurrentBoard()).length));
      stage.appendChild(ghost);
      rowEl.classList.add('dragging');
      scroller = requestAnimationFrame(auto);
    }
    ev.preventDefault();
    place();
  };
  const cleanup = () => {
    cancelDrag = null;
    removeEventListener('pointermove', onMove, true);
    removeEventListener('pointerup', onUp, true);
    removeEventListener('pointercancel', onCancel, true);
    removeEventListener('keydown', onKey, true);
    removeEventListener('blur', onCancel);
    cancelAnimationFrame(scroller);
    if (!ghost) return;
    ghost.remove();
    rowEl.classList.remove('dragging');
    listBox.querySelectorAll('.over').forEach((n) => n.classList.remove('over'));
    listBox.dataset.justDragged = '1'; setTimeout(() => { delete listBox.dataset.justDragged; }, 60);
  };
  const finish = (commit) => {
    cleanup();
    if (!ghost) return;
    if (!commit || !isOpen() || table() !== sourceTable || jobCurrentBoard() !== sourceBoard) return sync();
    const sec = rowEl.closest('.sq-stage'), to = sec && sec.dataset.which;
    const sib = (dir) => { let n = rowEl[dir]; while (n && !n.classList.contains('sq-row')) n = n[dir]; return n ? find(n.dataset.id) : null; };
    const next = sib('nextElementSibling'), prev = sib('previousElementSibling');
    const newIndex = Array.from(rowEl.parentNode.querySelectorAll('.sq-row')).indexOf(rowEl);
    if (to && to !== s.which) return move(s, to, next);
    if (to === s.which && newIndex !== s.index && (next || prev)) {
      jobApplyDrop(payload(s), { t: table(), which: s.which, board: jobCurrentBoard(), step: (next || prev).step, after: !next });
    }
    sync();
  };
  const onUp = (ev) => { if (ev.pointerId === pid) finish(true); };
  const onCancel = (ev) => { if (ev.type === 'blur' || ev.pointerId === pid) finish(false); };
  const onKey = (ev) => { if (ghost || ev.key === 'Escape') { ev.stopImmediatePropagation(); ev.preventDefault(); if (ev.key === 'Escape') finish(false); } };
  cancelDrag = cleanup;  // 按下到移动满 6px 之间，也可能被另一根手指切走
  addEventListener('pointermove', onMove, true);
  addEventListener('pointerup', onUp, true);
  addEventListener('pointercancel', onCancel, true);
  addEventListener('keydown', onKey, true);
  addEventListener('blur', onCancel);
}

/* =========================================================
 * 右侧星体：一条看得懂的执行路线
 *   单次链 = 从左上滑入的弧线；循环链 = 绕恒星的闭环；收尾链 = 从环右侧甩出的弧线
 * ========================================================= */
const Space = (function () {
  let renderer, scene, camera, raf = 0, last = 0, on = false;
  let core, comet, trail, paths = {}, nodes = new Map(), tags = {}, ro;
  let focus = null, follow = false, clock = 0;
  const cam = { yaw: 0, pitch: .1, dist: 30, x: 0, y: 0, z: 0 };
  const user = { yaw: 0, pitch: .1, zoom: 1 };
  const texCache = new Map();
  const R = 3.3, TILT = .52;

  const ringPoint = (a) => new THREE.Vector3(Math.sin(a) * R, Math.cos(a) * R * Math.cos(TILT), -Math.cos(a) * R * Math.sin(TILT));
  function curves() {
    const V = (x, y, z) => new THREE.Vector3(x, y, z || 0);
    const top = ringPoint(0), side = ringPoint(Math.PI / 2);
    const once = new THREE.CubicBezierCurve3(V(-6.4, 6.6), V(-6.4, 3.4), V(-3.4, top.y + .1, top.z), top);
    const end = new THREE.CubicBezierCurve3(side, V(R, -3.4), V(6.4, -3.6), V(6.4, -6.6));
    const loop = new THREE.Curve(); loop.getPoint = (t, out) => (out || new THREE.Vector3()).copy(ringPoint(t * Math.PI * 2));
    return { once, loop, end };
  }

  function init() {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(42, 1, .1, 400);
    scene.add(new THREE.HemisphereLight(0xeaf7d6, 0x16241a, 1.7));
    const sun = new THREE.PointLight(0xffe2a8, 60, 40); sun.position.set(0, 0, 1); scene.add(sun);
    const key = new THREE.DirectionalLight(0xbfe6ff, .9); key.position.set(-5, 8, 10); scene.add(key);

    const c = curves();
    CHAINS.forEach((w) => {
      const curve = c[w];
      const mat = new THREE.MeshBasicMaterial({ color: STAGE[w].color, transparent: true, opacity: .4 });
      const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, 120, .035, 6, w === 'loop'), mat);
      scene.add(tube);
      // 方向箭头
      const arrows = [];
      (w === 'loop' ? [.25, .75] : [.5]).forEach((u) => {
        const a = new THREE.Mesh(new THREE.ConeGeometry(.16, .42, 10), mat);
        a.position.copy(curve.getPoint(u));
        a.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), curve.getPoint(u + .01).sub(curve.getPoint(u - .01)).normalize());
        scene.add(a); arrows.push(a);
      });
      paths[w] = { curve, mat, tube, arrows };
      const tag = el('button', 'sq-tag s-' + w, '<i>' + (w === 'loop' ? '↻' : STAGE[w].no) + '</i>' + STAGE[w].name);
      tag.type = 'button'; tag.onclick = () => editing ? editing.pick(CHAINS.indexOf(w), -1) : setFocus({ chain: w });
      view.querySelector('.sq-tags').appendChild(tag);
      tags[w] = tag;
    });

    // 三颗星体：种子（起点）· 恒星（循环中心）· 果实（终点）
    const body = (geo, color, emissive) => new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, emissive, roughness: .6, flatShading: true }));
    core = new THREE.Group();
    core.add(body(new THREE.IcosahedronGeometry(1.15, 2), 0xb6d27c, 0x3f5e24));
    core.add(new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(1.65, 1)), new THREE.LineBasicMaterial({ color: 0xcfe8a9, transparent: true, opacity: .16 })));
    scene.add(core);
    const seed = body(new THREE.OctahedronGeometry(.52, 0), 0xe0b45a, 0x6a4a14); seed.position.copy(c.once.getPoint(0)); scene.add(seed);
    const fruit = body(new THREE.DodecahedronGeometry(.56, 0), 0xe08a6a, 0x6a2e1c); fruit.position.copy(c.end.getPoint(1)); scene.add(fruit);
    paths.once.star = seed; paths.end.star = fruit;

    comet = new THREE.Mesh(new THREE.SphereGeometry(.2, 16, 12), new THREE.MeshBasicMaterial({ color: 0xfff4cf }));
    scene.add(comet);
    trail = [];
    for (let i = 1; i <= 14; i++) { const d = new THREE.Mesh(new THREE.SphereGeometry(.17 * (1 - i / 16), 8, 6), new THREE.MeshBasicMaterial({ color: 0xfff4cf, transparent: true, opacity: .55 * (1 - i / 15) })); scene.add(d); trail.push(d); }

    const n = 260, pos = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) pos.set([(Math.random() - .5) * 60, (Math.random() - .5) * 46, -6 - Math.random() * 28], i * 3);
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    scene.add(new THREE.Points(g, new THREE.PointsMaterial({ color: 0xcfe8a9, size: .09, transparent: true, opacity: .45 })));

    bindInput();
    ro = new ResizeObserver(resize); ro.observe(view);
  }

  function resize() {
    if (!renderer) return;
    const w = view.clientWidth, h = view.clientHeight;
    if (!w || !h) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, mobile() ? 1.5 : 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h; camera.updateProjectionMatrix();
    if (on) draw(0);
  }

  function badge(info, order, small) {
    const key = [info.img, info.icon, info.name, order, info.picked, small].join('|');
    if (texCache.has(key)) return texCache.get(key);
    const c = el('canvas'); c.width = 192; c.height = 192;
    const x = c.getContext('2d'), tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    const paint = (img) => {
      x.clearRect(0, 0, 192, 192);
      if (img) { const k = Math.min(140 / img.width, 140 / img.height); x.drawImage(img, 96 - img.width * k / 2, 100 - img.height * k / 2, img.width * k, img.height * k); }
      else { x.font = '84px "Microsoft YaHei",sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillStyle = '#fff'; x.fillText(info.icon || '⚡', 96, 104); }
      x.fillStyle = info.picked ? '#ffd27a' : '#e9f6cd'; x.beginPath(); x.arc(38, 38, 30, 0, 7); x.fill();
      x.fillStyle = '#14231a'; x.font = '700 34px Consolas,monospace'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(String(order), 38, 40);
      tex.needsUpdate = true;
    };
    paint(null);
    if (info.img) { const im = new Image(); im.onload = () => paint(im); im.src = assetURL(info.img); }
    texCache.set(key, tex);
    return tex;
  }

  function sync() {
    if (!renderer) return;
    const alive = new Set();
    CHAINS.forEach((w) => {
      const list = steps[w], n = list.length, open = available().indexOf(w) >= 0;
      paths[w].open = open;
      const size = clamp(paths[w].curve.getLength() * (w === 'loop' ? 1 : .74) / Math.max(n, 1) / 1.38, .3, 1);
      list.forEach((s, i) => {
        alive.add(s.id);
        let node = nodes.get(s.id);
        if (!node) {
          const group = new THREE.Group();
          const ball = new THREE.Mesh(new THREE.SphereGeometry(.44, 20, 14), new THREE.MeshStandardMaterial({ roughness: .5, transparent: true, opacity: .93 }));
          const halo = new THREE.Mesh(new THREE.TorusGeometry(.66, .03, 8, 48), new THREE.MeshBasicMaterial({ color: 0xfff4cf, transparent: true, opacity: 0 }));
          const spr = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false, depthTest: false }));
          spr.scale.set(1.3, 1.3, 1);
          group.add(ball, halo, spr); scene.add(group);
          ball.userData.id = s.id;
          node = { group, ball, halo, spr, u: null, flash: 0 };
          nodes.set(s.id, node);
        }
        // 单次/收尾留出两端的星体位置；循环链均分整圈
        node.goal = w === 'loop' ? (i + .5) / n : w === 'once' ? .12 + .74 * (i + .5) / n : .14 + .74 * (i + .5) / n;
        if (node.u === null) node.u = node.goal;
        node.which = w; node.size = size;
        node.ball.material.color.setHex(s.info.color);
        node.spr.material.map = badge(s.info, i + 1, size < .6);
        node.spr.material.needsUpdate = true;
      });
    });
    nodes.forEach((node, id) => {
      if (alive.has(id)) return;
      scene.remove(node.group);
      node.ball.geometry.dispose(); node.ball.material.dispose(); node.halo.geometry.dispose(); node.halo.material.dispose(); node.spr.material.dispose();
      nodes.delete(id);
    });
  }

  function setFocus(f) {
    focus = f; follow = false;
    user.yaw = 0; user.pitch = .1; user.zoom = 1;
    CHAINS.forEach((w) => tags[w] && tags[w].classList.toggle('on', !!f && f.chain === w));
    if (ready) renderBar();
  }

  /* 单次 → 循环 ×2 → 收尾 → 停顿；2026-12-06 起 boss 关也有收尾链，一并演示 */
  function phase(t) {
    const seq = [['once', 2], ['loop', 2.4], ['loop', 2.4], ['end', 2]];
    seq.push([null, .7]);
    let left = t % seq.reduce((a, s) => a + s[1], 0), lap = 0;
    for (const [w, d] of seq) {
      if (w === 'loop') lap++;
      if (left < d) return { w, u: left / d, lap };
      left -= d;
    }
    return { w: null, u: 0, lap };
  }

  function bindInput() {
    const pts = new Map();
    let start = null, pinch = 0;
    canvas.addEventListener('pointerdown', (e) => {
      try { canvas.setPointerCapture(e.pointerId); } catch (x) { }
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pts.size === 1) start = { x: e.clientX, y: e.clientY, yaw: user.yaw, pitch: user.pitch, moved: false };
      else { const [a, b] = pts.values(); pinch = Math.hypot(a.x - b.x, a.y - b.y); if (start) start.moved = true; }
    });
    canvas.addEventListener('pointermove', (e) => {
      if (!pts.has(e.pointerId) || !start) return;
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pts.size > 1) {
        const [a, b] = pts.values(), d = Math.hypot(a.x - b.x, a.y - b.y);
        if (pinch && d) user.zoom = clamp(user.zoom * pinch / d, .55, 1.7);
        pinch = d; return;
      }
      const dx = e.clientX - start.x, dy = e.clientY - start.y;
      if (!start.moved && Math.hypot(dx, dy) < 7) return;
      start.moved = true; follow = false;
      user.yaw = clamp(start.yaw - dx * .006, -1, 1);
      user.pitch = clamp(start.pitch + dy * .005, -.45, .8);
    });
    const up = (e) => {
      if (!pts.delete(e.pointerId)) return;
      if (pts.size) return;
      if (start && !start.moved && e.type === 'pointerup') {
        const r = canvas.getBoundingClientRect(), ray = new THREE.Raycaster();
        ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
        const hit = ray.intersectObjects(Array.from(nodes.values()).map((n) => n.ball), false)[0];
        if (hit) select(hit.object.userData.id, '3d');
        else { select(null); setFocus(null); }
      }
      start = null; pinch = 0;
    };
    canvas.addEventListener('pointerup', up);
    canvas.addEventListener('pointercancel', up);
    canvas.addEventListener('wheel', (e) => { e.preventDefault(); user.zoom = clamp(user.zoom * (1 + Math.sign(e.deltaY) * .1), .55, 1.7); }, { passive: false });
  }

  const tmp = () => new THREE.Vector3();
  function draw(dt) {
    const w = view.clientWidth, h = view.clientHeight;
    if (!w || !h) return;
    if (!calm()) clock += dt;
    const ph = phase(clock);
    CHAINS.forEach((key) => {
      const p = paths[key], hot = (focus && focus.chain === key) || ph.w === key;
      p.mat.opacity = damp(p.mat.opacity, !p.open ? .07 : hot ? .85 : .32, 6, dt || 1);
      if (p.star) { p.star.visible = !!p.open; p.star.rotation.y += dt * .6; p.star.scale.setScalar(ph.w === key ? 1.18 : 1); }
    });
    core.rotation.y += dt * .16; core.children[1].rotation.x += dt * .07;
    core.scale.setScalar(1 + Math.sin(clock * 1.5) * .025 + (ph.w === 'loop' ? .06 : 0));

    comet.visible = !!ph.w && !calm();
    if (ph.w) paths[ph.w].curve.getPoint(ph.u, comet.position);
    trail.forEach((d, i) => {
      const q = phase(Math.max(0, clock - (i + 1) * .028));
      d.visible = comet.visible && !!q.w;
      if (q.w) paths[q.w].curve.getPoint(q.u, d.position);
    });

    nodes.forEach((n, id) => {
      let du = n.goal - n.u;
      if (n.which === 'loop') du -= Math.round(du);
      n.u = dt ? n.u + du * (1 - Math.exp(-8 * dt)) : n.goal;
      if (n.which === 'loop') n.u = (n.u + 1) % 1;
      paths[n.which].curve.getPoint(clamp(n.u, 0, 1), n.group.position);
      const sel = id === selected;
      if (ph.w === n.which && Math.abs(ph.u - n.u) < .04) n.flash = 1;
      n.flash = Math.max(0, n.flash - dt * 2);
      n.group.scale.setScalar(n.size * (sel ? 1.3 : 1 + n.flash * .25));
      n.halo.material.opacity = Math.max(sel ? .95 : 0, n.flash * .8);
      n.halo.quaternion.copy(camera.quaternion);
    });

    /* 运镜：总览 / 聚焦某段 / 聚焦节点 / 跟随流程 */
    const tan = Math.tan(camera.fov * Math.PI / 360), aspect = w / h;
    let goal = tmp(), dist = Math.max(8.4 / tan, 8 / tan / aspect), yaw = user.yaw, pitch = user.pitch;
    const sel = focus && focus.id && nodes.get(focus.id);
    if (follow && ph.w) { goal.copy(comet.position); dist *= .5; yaw += goal.x * .06; }
    else if (sel) { goal.copy(sel.group.position); dist *= .72; yaw += goal.x * .05; }
    else if (focus && focus.chain) { goal.copy(paths[focus.chain].curve.getPoint(.5)); if (focus.chain === 'loop') goal.set(0, 0, 0); dist *= .66; }
    else if (!calm()) yaw += Math.sin(clock * .22) * .09;
    dist *= user.zoom;
    // ★ 2026-12-06（用户实报「关闭时 3D 瞬间跳到固定视角」）：
    //   这里原来有一段 `if (leaving) { dist *= 2.6; yaw=.95; pitch=.75; … }` 的
    //   退场运镜，一关舞台就**强制切到那个固定机位**，看着很别扭。
    //   现在关闭只做 clip-path 收拢，镜头保持当前视角不动。
    const k = calm() || !dt ? 1 : 1 - Math.exp(-3.2 * dt);
    cam.x += (goal.x - cam.x) * k; cam.y += (goal.y - cam.y) * k; cam.z += (goal.z - cam.z) * k;
    cam.dist += (dist - cam.dist) * k; cam.yaw += (yaw - cam.yaw) * k; cam.pitch += (pitch - cam.pitch) * k;
    const cp = Math.cos(cam.pitch);
    camera.position.set(cam.x + Math.sin(cam.yaw) * cp * cam.dist, cam.y + Math.sin(cam.pitch) * cam.dist, cam.z + Math.cos(cam.yaw) * cp * cam.dist);
    camera.lookAt(cam.x, cam.y, cam.z);
    renderer.render(scene, camera);

    const anchors = { once: paths.once.curve.getPoint(0), loop: ringPoint(-Math.PI / 2), end: paths.end.curve.getPoint(1) };
    const off = { once: [0, -30], loop: [-62, 4], end: [0, 30] };
    const labelInset = mobile() ? 25 : 18;
    CHAINS.forEach((key) => {
      const v = anchors[key].project(camera), t = tags[key];
      const tw = t.offsetWidth / 2 + 8;
      t.style.transform = 'translate(-50%,-50%) translate(' + clamp((v.x + 1) / 2 * w + off[key][0], tw, w - tw) + 'px,' + clamp((1 - v.y) / 2 * h + off[key][1], labelInset, h - labelInset) + 'px)';
      t.style.display = paths[key].open && v.z < 1 ? '' : 'none';
      t.classList.toggle('run', ph.w === key);
    });
    const label = view.querySelector('.sq-phase');
    const txt = calm() ? '单次链 → 循环链 ↻ → 收尾链' : !ph.w ? '一轮结束' : ph.w === 'once' ? '① 单次链：首次执行' : ph.w === 'loop' ? '② 循环链：第 ' + ph.lap + ' 圈' : '③ 收尾链：循环已退出';
    if (label.textContent !== txt) label.textContent = txt;
  }

  function frame(now) {
    if (!on) return;
    raf = requestAnimationFrame(frame);
    const dt = clamp((now - last) / 1000, 0, .05); last = now;
    draw(dt);
  }

  return {
    init,
    sync,
    focus: (f) => { if (renderer) setFocus(f); },
    following: () => follow,
    toggleFollow: () => { follow = !follow; if (follow) { focus = null; user.zoom = 1; clock = 0; } },
    start() {
      if (!renderer) return;
      follow = false; clock = 0; setFocus(null);
      Object.assign(cam, calm() ? { yaw: 0, pitch: .1, dist: 30 } : { yaw: -1.15, pitch: .9, dist: 70 }, { x: 0, y: 0, z: 0 });
      on = true; resize();
      cancelAnimationFrame(raf); last = performance.now(); raf = requestAnimationFrame(frame);
    },
    stop() { on = false; cancelAnimationFrame(raf); },
    debug: () => ({ nodes, cam, running: () => on }),
  };
})();

/* ---------- 开合 ---------- */
function toggleLabel(open) {
  const t = $('seqToggle');
  if (!t) return;
  t.classList.toggle('ob-back', open);
  const txt = t.querySelector('.seq-toggle-txt');
  if (txt) txt.textContent = open ? '返回棋盘' : '种植顺序';
  t.title = open ? '返回棋盘（Esc）' : '种植顺序';
}
const announce = (open) => document.dispatchEvent(new CustomEvent('ob:seq', { detail: open }));

// 顺序入口和动作来源共用一个舞台。仅首次进入播放加载动画，切换编辑区保留舞台。
function beginEdit(root, callbacks) {
  if (!ready) build();
  finishExit(root);
  toggleLedger(false);
  editing = { ...callbacks, root };
  stage.classList.add('orb-editing');
  stage.querySelector('.sq-left').appendChild(root);
  if (!isOpen()) return open();
  selected = null;
  Space.focus(null);
  sync();
  announce(true);
}

function removeBlockSky(resume = true) {
  if (!blockSky) return;
  blockSky();
  blockSky = null;
  view.classList.remove('orb-free');
  view.querySelector('.sq-phase').textContent = '';
  if (resume) Space.start();
}

function showPlan(plan, catalog, follow, index, step) {
  if (!editing) return;
  editing.plan = plan;
  if (follow && !view.classList.contains('no-gl')) {
    const keepFollowing = blockSky?.following();
    removeBlockSky();
    const which = CHAINS[index], row = which && steps[which][step];
    const focus = row ? row.id : which;
    if (editing.focus !== focus) {
      editing.focus = focus;
      selected = row ? row.id : null;
      Space.focus(row ? { id: row.id } : which ? { chain: which } : null);
    }
    if (keepFollowing) { Space.toggleFollow(); renderBar(); }
    return;
  }
  editing.focus = null;
  if (blockSky) return blockSky.sync(plan, catalog, index, step);
  Space.stop();
  view.classList.add('orb-free');
  const phase = view.querySelector('.sq-phase');
  phase.textContent = '';
  blockSky = window.jobBlockSpace(view, plan, catalog, index, editing.pick, step, (text, on) => {
    phase.textContent = text;
    stage.querySelector('[data-a=follow]').classList.toggle('on', on);
  });
  if (Space.following()) blockSky.follow(true);
  renderBar();
}

// 收起圆形遮罩时保留最后一帧，避免退出时闪回旧链表。快速重开时 root 已装入新内容。
function finishExit(reusing) {
  if (!exiting) return;
  exiting.inert = false;
  if (exiting !== reusing) {
    exiting.replaceChildren();
    document.body.appendChild(exiting);
  }
  exiting = null;
  stage.classList.remove('orb-editing');
  removeBlockSky(isOpen());
}

function endEdit(keepStage) {
  exiting = editing.root;
  exiting.inert = true;
  editing = null;
  selected = null;
  if (!keepStage) return close();
  finishExit();
  Space.focus(null);
  sync();
  announce(true);
}

function open() {
  if (!ready) build();
  if (isOpen()) return;
  finishExit();
  clearTimeout(closeTimer);
  stage.classList.remove('leaving');
  stage.classList.add('on'); void stage.offsetWidth; stage.classList.add('open');
  document.body.classList.add('ob-seq');
  selected = null;
  // ★ 2026-12-06（用户实报「点击返回棋盘的一瞬间 UI 变成一颗大绿药丸」）：
  //   按钮的「返回棋盘」绿色态要**等展开动画结束**再切。
  //   原来一点就切：舞台还在从右侧圆点扩散（0.75s），那颗亮绿药丸先整颗浮在棋盘上，
  //   看着像 UI 坏了。展开期间让它保持原来的深色「种植顺序」，动画完再翻牌。
  clearTimeout(openTimer);
  openTimer = setTimeout(function () { toggleLabel(true); }, calm() ? 0 : 760);
  jobRenderSeqChains();
  Space.start();
  sync();
  listBox.scrollTop = 0;
  window.OB.loader(stage, 'chain');
  announce(true);
}
function close() {
  if (!isOpen()) return;
  if (editing) return editing.back();
  if (cancelDrag) cancelDrag();
  toggleLedger(false);
  selected = null;
  clearTimeout(openTimer);          // 展开动画中途就关：别让「返回棋盘」的翻牌补上来
  stage.classList.remove('open');
  stage.classList.add('leaving');
  document.body.classList.remove('ob-seq');
  toggleLabel(false);
  clearTimeout(closeTimer);
  closeTimer = setTimeout(() => {
    stage.classList.remove('on', 'leaving');
    stage.querySelectorAll('.obl').forEach((n) => n.remove());
    finishExit();
    Space.stop();
  }, calm() ? 0 : mobile() ? 180 : 900);
  const board = $('colBoard');
  if (board && !mobile() && !calm()) board.animate([{ transform: 'scale(.94)', filter: 'blur(5px)' }, { transform: 'none', filter: 'blur(0)' }], { duration: 700, delay: 220, easing: 'cubic-bezier(.16,1,.3,1)', fill: 'backwards' });
  announce(false);
}
const isOpen = () => !!stage && stage.classList.contains('open');

function toggleLedger(v) {
  if (!ledger) return;
  const on = v === undefined ? !ledger.classList.contains('on') : v;
  ledger.classList.toggle('on', on);
  stage.querySelector('[data-a=ledger]').classList.toggle('on', on);
}
function onBar(e) {
  const b = e.target.closest('button'); if (!b) return;
  const seg = b.parentNode.dataset.k;
  if (b.disabled || (seg === 'board' && b.classList.contains('on'))) return;
  if (editing && (seg === 'board' || seg === 'table' || b.dataset.a === 'ledger')) {
    return editing.navigate(() => {
      onBar({ target: b });
      if (seg) window.jobOpenBlockEditor();
    });
  }
  if (seg === 'board') { const tab = document.querySelector('#tabHeaders .tab[data-tab=' + b.dataset.v + ']'); if (tab) tab.click(); selected = null; Space.focus(null); jobRenderSeqChains(); }
  else if (seg === 'table') { selected = null; Space.focus(null); jobCycleTable(Number(b.dataset.v)); jobRenderSeqChains(); }
  else if (b.dataset.a === 'follow') {
    if (blockSky) blockSky.follow(!blockSky.following());
    else Space.toggleFollow();
    return renderBar();
  }
  else if (b.dataset.a === 'ledger') toggleLedger();
  sync();
}

const otherModal = () => JOB_MODAL_SELECTORS.some((s) => s !== '#orbStage.on' && document.querySelector(s));
addEventListener('keydown', (e) => {
  if (!isOpen() || cancelDrag || otherModal() || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  const k = String(e.key).toLowerCase();
  if (e.ctrlKey && (k === 'z' || k === 'y')) {
    e.preventDefault(); selected = null;
    if (k === 'y' || e.shiftKey) redoBoard(); else undoBoard();
    jobRenderSeqChains();
    return;
  }
  if (k === 'escape') {
    e.stopPropagation();
    if (ledger.classList.contains('on')) toggleLedger(false);
    else if (selected) select(null);
    else close();
  } else if (k === 'arrowup' || k === 'arrowdown') {
    e.preventDefault();
    const dir = k === 'arrowdown' ? 1 : -1;
    const all = CHAINS.reduce((a, w) => a.concat(steps[w]), []);
    if (!all.length) return;
    const cur = find(selected);
    if (e.shiftKey && cur) return nudge(cur, dir);
    const i = all.indexOf(cur);
    select(all[i < 0 ? 0 : (i + dir + all.length) % all.length].id, '3d');
  }
}, true);

const _status = window.setStatus;
window.setStatus = function (msg) {
  _status.apply(this, arguments);
  const box = stage && stage.querySelector('.orb-status');
  if (!box) return;
  box.textContent = msg;
  clearTimeout(box._t); box._t = setTimeout(() => { box.textContent = ''; }, 2600);
};

const Seq = { open, close, sync, isOpen, beginEdit, showPlan, endEdit,
  debug: () => Object.assign({ steps, plan: editing?.plan }, Space.debug()) };
window.obOrbit = Seq;

// 兼容仍然指向旧抽屉的引导步骤。
try {
  if (typeof JOB_GUIDE_STEPS !== 'undefined' && JOB_GUIDE_STEPS.length) {
    JOB_GUIDE_STEPS.forEach(function (topic) {
      const stages = topic && topic.interactive && topic.interactive.stages;
      if (!stages) return;
      stages.forEach(function (st) {
        if (!st) return;
        if (st.targetSel === '#seqDrawer') {
          st.targetSel = '#jobBlockEditor .jb-head';
          st.html = '可增减板块并设置循环条件，星图会同步展示路线。点「动作来源」可编辑原三链。关闭自动应用到草稿，执行前记得保存作业集。';
        } else if (st.targetSel === '#seqToggle' && st.next === 'click') {
          st.html = '<b>👉 点右边的「种植顺序」</b>，打开自由编排。';
        }
      });
    });
  }
} catch (e) { console.warn('[organic] 教程锚点补丁失败：', e); }

const _renderChains = window.jobRenderSeqChains;
window.jobRenderSeqChains = function () { _renderChains.apply(this, arguments); Seq.sync(); };
// 点击顺序统一由 27d 进入自由编排，兼容旧调用直接打开抽屉的情况。
new MutationObserver(() => {
  const d = $('seqDrawer');
  if (!d.classList.contains('seq-open')) return;
  jobCloseSeqDrawer();
  open();
}).observe($('seqDrawer'), { attributes: true, attributeFilter: ['class'] });
})();
