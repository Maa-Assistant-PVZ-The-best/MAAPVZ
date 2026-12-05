// ============================================================
// 51-organic-mobile.js —— 「有机」前端的手机壳（2026-12-05）
//
// ★ 它与 44-jobset-mobile.js **互斥**，两套只能装配一个：
//   · 经典模式：44 装配（四屏 + 表条 + 槽位快选条 + 「?」速查），本文件直接 return；
//   · 有机模式：44 在开头 return，本文件接管（三屏 + 顶栏 + 工具坞 + 擦除模式）。
//   判据都来自 17-frontend-mode.js（jobFrontendIsOrganic）。
// ★ 一屏完成主流程：上方换表，中间棋盘，下方 8 槽 + 工具，底栏三项。
//   屏切换只改 body[data-mtab]（纯 CSS 显隐），不搬 DOM、不留残余类。
// ★ 业务动作全部转调原函数 / 点击原控件（落子、换植物、删这株、切形态、撤销…）。
// ★ 相对离线单文件版：顶部加门控；静默保留 `window.jobMobileActive` 契约
//   （有机层别处用它判断"当前是不是手机壳"）。
// ============================================================
(function () {
'use strict';
if (typeof jobFrontendIsOrganic !== 'function' || !jobFrontendIsOrganic()) return;
const { $, el, assetURL } = window.OB;
const mq = matchMedia('(max-width: 900px)');
const CHAIN = { once: '单次链', loop: '循环链', end: '收尾链' };
let tab = 'board', erase = false, sheetFor = 0, built = false;
let top_, dock, sheet, toast, nav;

const isMobile = () => document.body.classList.contains('m-app');
const isBoss = () => typeof jobIsBossBoard === 'function' && jobIsBossBoard();
const table = () => jobTables[currentTable];
const nameOf = (i) => (table() ? jobSlotNameCtx(table(), i, isBoss()) || '' : '');
const actionOf = (no) => (typeof JOB_BOARD_ACTIONS !== 'undefined' ? JOB_BOARD_ACTIONS.find((a) => a.armedNo === no) : null);
const keyOf = (no) => { const a = actionOf(no); return a ? a.id : jobSlotKeyOf(no); };
const btn = (cls, html, act) => { const b = el('button', cls, html); b.type = 'button'; if (act) b.dataset.act = act; return b; };

function build() {
  if (built) return;
  built = true;
  top_ = el('header'); top_.id = 'mTop';
  top_.innerHTML = '<button type="button" data-act="prev" aria-label="上一张表">◀</button><div class="mt-name"><b></b><small></small></div><button type="button" data-act="next" aria-label="下一张表">▶</button>'
    + '<button type="button" data-act="undo" aria-label="撤销">↩</button><button type="button" data-act="redo" aria-label="重做">↪</button>';
  document.body.appendChild(top_);
  dock = el('div'); dock.id = 'mDock';
  dock.innerHTML = '<div class="md-slots"></div><div class="md-tools"></div>';
  document.body.appendChild(dock);
  sheet = el('div'); sheet.id = 'mSlotSheet';
  sheet.innerHTML = '<div class="ms-card"></div>';
  document.body.appendChild(sheet);
  toast = el('div'); toast.id = 'mToast'; toast.setAttribute('aria-live', 'polite');
  document.body.appendChild(toast);
  nav = $('mNav');
  nav.innerHTML = [['board', '🎯', '棋盘'], ['order', '🔗', '顺序'], ['job', '💾', '作业集']]
    .map((t) => '<button type="button" class="m-nav-item" data-mtab="' + t[0] + '"><span class="m-ico">' + t[1] + '</span><span class="m-txt">' + t[2] + '</span></button>').join('');

  nav.addEventListener('click', (e) => {
    const b = e.target.closest('.m-nav-item'); if (!b) return;
    const to = b.dataset.mtab;
    go(to === tab && to === 'order' ? 'board' : to);          // 顺序页再点一次 = 回棋盘
  });
  top_.addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    const a = b.dataset.act;
    if (a === 'prev' || a === 'next') { if (jobTables.length > 1) jobCycleTable(a === 'prev' ? -1 : 1); else setStatus('只有一张表，到「作业集 → 布局配置」新建'); }
    else if (a === 'undo') undoBoard();
    else redoBoard();
    render();
  });
  dock.addEventListener('click', onDock);
  sheet.addEventListener('click', onSheet);

  // 擦除模式：点格子 = 原来的右键（单个落子清空；多个弹格内顺序）
  const board = $('colBoard');
  board.addEventListener('click', (e) => {
    if (!isMobile()) return;
    const cell = e.target.closest('#gridEarly .cell, #gridLate .cell');
    if (!cell) return;
    if (swallow) { e.stopPropagation(); e.preventDefault(); swallow = false; return; }
    if (!erase) return;
    e.stopPropagation(); e.preventDefault();
    rightClick(cell, e.clientX, e.clientY);
  }, true);

  // 长按格子 = 右键
  let timer = 0, sx = 0, sy = 0;
  const cancel = () => { clearTimeout(timer); timer = 0; };
  board.addEventListener('touchstart', (e) => {
    swallow = false; cancel();
    if (!isMobile() || e.touches.length !== 1) return;
    const cell = e.target.closest('.cell');
    if (!cell || !cell.querySelector('.tag')) return;
    sx = e.touches[0].clientX; sy = e.touches[0].clientY;
    timer = setTimeout(() => { timer = 0; swallow = true; rightClick(cell, sx, sy); if (navigator.vibrate) navigator.vibrate(15); }, 480);
  }, { passive: true });
  board.addEventListener('touchmove', (e) => { if (timer && Math.hypot(e.touches[0].clientX - sx, e.touches[0].clientY - sy) > 10) cancel(); }, { passive: true });
  board.addEventListener('touchend', cancel);
  board.addEventListener('touchcancel', cancel);
  // 系统自己弹了 contextmenu：取消自己的计时，避免执行两次
  board.addEventListener('contextmenu', (e) => { if (e.isTrusted && timer) { cancel(); swallow = true; } }, true);

  // 任何弹窗打开时收起底栏/工具坞，避免遮住弹窗底部按钮
  let queued = false;
  const check = () => {
    queued = false;
    const open = JOB_MODAL_SELECTORS.some((s) => s !== '#orbStage.on' && s !== '#mSlotSheet.m-open' && document.querySelector(s))
      || ['outerPicker', 'exportNoteModal', 'customPicker', 'genCfgModal'].some((id) => { const n = $(id); return n && n.style.display && n.style.display !== 'none'; });
    document.body.classList.toggle('m-modal', open);
    if (open) closeSheet();
  };
  new MutationObserver((list) => {
    if (queued || !isMobile()) return;
    if (list.every((m) => m.target.closest && m.target.closest('#orbStage,#mDock,#mTop,#mToast'))) return;
    queued = true; requestAnimationFrame(check);
  }).observe(document.body, { attributes: true, attributeFilter: ['class', 'style'], subtree: true });

  const _status = window.setStatus;
  window.setStatus = function (msg) {
    _status.apply(this, arguments);
    if (!isMobile() || !msg || tab === 'order') return;
    toast.textContent = msg;
    toast.classList.add('on');
    clearTimeout(toast._t); toast._t = setTimeout(() => toast.classList.remove('on'), 2200);
  };
  ['jobLoadTable', 'jobRenderSlots', 'jobApplyLoaded'].forEach((fn) => {
    const orig = window[fn];
    if (typeof orig !== 'function') return;
    window[fn] = function () { const r = orig.apply(this, arguments); queueRender(); return r; };
  });
  $('tabHeaders').addEventListener('click', queueRender);
  document.addEventListener('ob:seq', (e) => {
    if (!isMobile()) return;
    if (!e.detail && tab === 'order') setTab('board');
    if (e.detail && tab !== 'order') setTab('order');
  });
}

let swallow = false, pending = 0;
function rightClick(cell, x, y) {
  cell.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 2 }));
  queueRender();
}
function queueRender() { if (!pending && isMobile()) pending = requestAnimationFrame(() => { pending = 0; render(); }); }

function setTab(t) {
  tab = t;
  document.body.dataset.mtab = t;
  nav.querySelectorAll('.m-nav-item').forEach((b) => b.classList.toggle('m-on', b.dataset.mtab === t));
}
function go(t) {
  closeSheet(); erase = false;
  const seq = window.obOrbit;
  setTab(t);
  if (t === 'order') seq.open();
  else { if (seq.isOpen()) seq.close(); scrollTo(0, 0); }
  render();
}

function render() {
  if (!built || !isMobile() || !table()) return;
  top_.querySelector('b').textContent = jobTableName(currentTable);
  top_.querySelector('small').textContent = (currentTable + 1) + '/' + jobTables.length + ' · ' + jobCoverText(table()) + (isBoss() ? ' · boss关' : '');
  const slots = dock.querySelector('.md-slots');
  slots.innerHTML = '';
  for (let i = 1; i <= 8; i++) {
    const name = nameOf(i), p = name && jobFindPlant(name);
    const b = slots.appendChild(btn('md-slot' + (jobArmedSlot === i ? ' on' : '') + (name ? '' : ' empty'), '', 'slot'));
    b.dataset.slot = i;
    b.setAttribute('aria-label', '槽' + i + ' ' + (name || '空'));
    if (p && p.img) { const im = b.appendChild(el('img')); im.src = assetURL(p.img); im.alt = ''; }
    else b.appendChild(el('span', 'plus', name ? '🌱' : '＋'));
    b.appendChild(el('i')).textContent = i;
    if (name) b.appendChild(el('em', 'm-' + jobSlotMode(table(), keyOf(i)), { once: '单', loop: '循', end: '尾' }[jobSlotMode(table(), keyOf(i))]));
  }
  const tools = dock.querySelector('.md-tools');
  tools.innerHTML = '';
  (typeof JOB_BOARD_ACTIONS !== 'undefined' ? JOB_BOARD_ACTIONS : []).forEach((a) => {
    const armed = jobArmedSlot === a.armedNo;
    const show = a.artifactSwipe
      ? armed || jobBoardActionHasPlacement(a) || (typeof jobSwipeArtifactOf === 'function' && !!jobSwipeArtifactOf())
      : a.builtin || armed || jobBoardActionHasPlacement(a);
    if (!show) return;
    const b = tools.appendChild(btn('md-tool' + (armed ? ' on' : ''), '', 'tool'));
    b.dataset.no = a.armedNo;
    b.textContent = a.name;
  });
  tools.appendChild(btn('md-tool', '＋更多', 'more'));
  tools.appendChild(btn('md-tool erase' + (erase ? ' on' : ''), '⌫ 擦除', 'erase'));
}

function arm(no) { jobArmedSlot = no; erase = false; jobRenderSlots(); render(); }

function onDock(e) {
  const b = e.target.closest('button'); if (!b) return;
  const a = b.dataset.act;
  if (a === 'slot' || a === 'tool') {
    const no = Number(a === 'slot' ? b.dataset.slot : b.dataset.no);
    if (a === 'slot' && !nameOf(no)) {
      const x = document.querySelector('#jobSlots [data-slot="' + no + '"] [data-act="del"]');
      return x && x.textContent === '↩' ? openSheet(no) : jobOpenPicker(no);   // boss 已删除槽：可恢复沿用
    }
    if (jobArmedSlot === no && !erase) return openSheet(no);       // 再点已选中的 = 打开选项
    arm(no);
    setStatus('已选「' + (a === 'slot' ? nameOf(no) : actionOf(no).name) + '」，点格子放置 · 再点一次看选项');
  } else if (a === 'more') { erase = false; jobOpenBoardMoreList(); }
  else if (a === 'erase') { erase = !erase; if (erase) jobArmedSlot = 0; jobRenderSlots(); render(); setStatus(erase ? '擦除模式：点格子清除，再点「擦除」退出' : '已退出擦除'); }
}

function openSheet(no) {
  sheetFor = no;
  const card = sheet.querySelector('.ms-card'), isSlot = no >= 1 && no <= 8;
  const name = isSlot ? nameOf(no) : actionOf(no).name;
  const cur = jobSlotMode(table(), keyOf(no));
  card.innerHTML = '';
  card.appendChild(el('h4')).textContent = isSlot ? '槽' + no + ' · ' + (name || 'boss 关已删除') : name;
  card.appendChild(el('p', '', '接下来落的子放进哪条链？（已落的在「顺序」页换链）'));
  const seg = card.appendChild(el('div', 'ms-seg'));
  (isBoss() ? ['once', 'loop'] : ['once', 'loop', 'end']).forEach((m) => { const b = seg.appendChild(btn(m === cur ? 'on' : '', CHAIN[m], 'mode')); b.dataset.mode = m; });
  if (isSlot) {
    card.appendChild(btn('ms-btn', '更换植物', 'pick'));
    const orig = document.querySelector('#jobSlots [data-slot="' + no + '"] [data-act="del"]');
    if (orig) card.appendChild(btn('ms-btn danger', orig.textContent === '↩' ? '恢复沿用普通关' : '删除这株', 'del'));
  }
  card.appendChild(btn('ms-btn', '取消选中', 'unarm'));
  card.appendChild(btn('ms-btn ghost', '关闭', 'close'));
  sheet.classList.add('m-open');
}
function closeSheet() { if (sheet) sheet.classList.remove('m-open'); sheetFor = 0; }

function onSheet(e) {
  if (e.target === sheet) return closeSheet();
  const b = e.target.closest('button'); if (!b || !sheetFor) return;
  const no = sheetFor, a = b.dataset.act;
  closeSheet();
  if (a === 'mode') {
    const key = keyOf(no);
    for (let i = 0; i < 3 && jobSlotMode(table(), key) !== b.dataset.mode; i++) jobToggleSlotMode(table(), key);
    jobRenderSlots(); jobRenderSeqChains(); jobSaveLocal(); render();
    setStatus('已放进' + CHAIN[b.dataset.mode]);
  } else if (a === 'pick') jobOpenPicker(no);
  else if (a === 'del') { const x = document.querySelector('#jobSlots [data-slot="' + no + '"] [data-act="del"]'); if (x) x.click(); queueRender(); }
  else if (a === 'unarm') arm(0);
}

// 新手教程指向的桌面控件在手机上不可见：切到对应屏，换成手机上的等价目标
const _spot = window._spotShow;
if (typeof _spot === 'function') {
  window._spotShow = function (sel, html) {
    const args = Array.from(arguments);
    if (isMobile() && sel) {
      if (sel === '#slotPlantPanel') {
        go('board'); args[0] = '#mDock';
        args[1] = '落子分三条链：<b>单次链</b> → <b>循环链</b> → <b>收尾链</b>。<br>点一下槽位选中，<b>再点一次</b>就能选它进哪条链。';
      } else if (sel === '#seqToggle') {
        go('board'); args[0] = '#mNav [data-mtab=order]';
        args[1] = '<b>👉 点底部的「顺序」</b>，查看三条链。';
      } else {
        const t = document.querySelector(sel);
        if (t && t.closest('#jobsetPanel,.toolbar')) go('job');
        else if (t && t.closest('#colBoard')) go('board');
      }
    }
    return _spot.apply(this, args);
  };
}

function apply() {
  const on = mq.matches;
  document.body.classList.toggle('m-app', on);
  if (on) { build(); setTab(window.obOrbit.isOpen() ? 'order' : 'board'); render(); }
  else { delete document.body.dataset.mtab; document.body.classList.remove('m-modal'); erase = false; closeSheet(); }
}
apply();
mq.addEventListener('change', apply);
addEventListener('load', () => setTimeout(render, 80));
window.obMobile = { go, tab: () => tab, render };
window.jobMobileActive = isMobile;
})();
