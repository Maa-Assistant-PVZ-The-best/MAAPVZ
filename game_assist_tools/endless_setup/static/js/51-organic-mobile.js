// ============================================================
// 51-organic-mobile.js —— 「有机」前端的手机壳（2026-12-05）
//
// ★ 它与 44-jobset-mobile.js **互斥**，两套只能装配一个：
//   · 经典模式：44 装配（四屏 + 表条 + 槽位快选条 + 「?」速查），本文件直接 return；
//   · 有机模式：44 在开头 return，本文件接管（三屏 + 顶栏 + 工具坞 + 擦除模式）。
//   判据都来自 17-frontend-mode.js（jobFrontendIsOrganic）。
// ★ 一屏完成主流程：上方换表，中间棋盘，下方 8 槽 + 工具，底栏三项。
//   屏切换只改 body[data-mtab]（纯 CSS 显隐），不搬 DOM、不留残余类。
// ★ 业务动作全部转调原函数 / 点击原控件（落子、换植物、删这株、切链条、撤销…）。
// ★ 相对离线单文件版：顶部加门控；静默保留 `window.jobMobileActive` 契约
//   （有机层别处用它判断"当前是不是手机壳"）。
// ============================================================
(function () {
'use strict';
if (typeof jobFrontendIsOrganic !== 'function' || !jobFrontendIsOrganic()) return;
const { $, el, assetURL } = window.OB;
const mq = matchMedia('(max-width: 900px), (pointer: coarse) and (max-width: 1180px)');
let tab = 'board', erase = false, sheetFor = 0, built = false;
let top_, dock, sheet, toast, nav, eraseButton;
let pressTimer = 0, pressedCell = null, swallow = false, pending = 0;

const isMobile = () => document.body.classList.contains('m-app');
const isBoss = () => typeof jobIsBossBoard === 'function' && jobIsBossBoard();
const table = () => jobTables[currentTable];
const nameOf = (i) => (table() ? jobSlotNameCtx(table(), i, isBoss()) || '' : '');
const actionOf = (no) => (typeof JOB_BOARD_ACTIONS !== 'undefined' ? JOB_BOARD_ACTIONS.find((a) => a.armedNo === no) : null);
const keyOf = (no) => { const a = actionOf(no); return a ? a.id : jobSlotKeyOf(no); };
const btn = (cls, html, act) => { const b = el('button', cls, html); b.type = 'button'; if (act) b.dataset.act = act; return b; };
const icons = {
  prev: 'M15 5l-7 7 7 7', next: 'M9 5l7 7-7 7', down: 'M6 9l6 6 6-6',
  undo: 'M9 4L3 10l6 6M3 10h11a6 6 0 0 1 6 6v3',
  redo: 'M15 4l6 6-6 6M21 10H10a6 6 0 0 0-6 6v3',
  board: 'M3 3h18v18H3zM9 3v18M15 3v18M3 9h18M3 15h18',
  order: 'M3 5a2 2 0 1 0 4 0 2 2 0 1 0-4 0M7 5h9.5a3.5 3.5 0 0 1 0 7h-9a3.5 3.5 0 0 0 0 7H17M17 19a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  job: 'M3 7V5a1 1 0 0 1 1-1h6l2 3h8a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V7ZM3 10h18',
  erase: 'M9 20l-6-6L14 3l7 7-10 10H9Zm-2-10 7 7M10 20h11',
  add: 'M5 12h14M12 5v14', leaf: 'M4 20l10-10M6 18C1 7 14 7 20 3c0 9-1 19-14 15Z',
};
const icon = (name) => '<svg aria-hidden="true" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="' + icons[name] + '"/></svg>';
const topButton = (act, label) => '<button type="button" data-act="' + act + '" aria-label="' + label + '">' + icon(act) + '</button>';

function cancelPress(discard) {
  // 切表等操作虽然会取消定时器，系统的 contextmenu 仍可能在其后到达。
  if (discard === true && pressedCell) swallow = {cell: pressedCell, at: performance.now()};
  pressedCell = null;
  clearTimeout(pressTimer);
  pressTimer = 0;
}

function build() {
  if (built) return;
  built = true;
  top_ = el('header'); top_.id = 'mTop';
  top_.innerHTML = topButton('prev', '上一张表')
    + '<button type="button" class="mt-name" data-act="layout" title="打开布局配置" aria-haspopup="dialog"><span><b></b><small></small></span>' + icon('down') + '</button>'
    + topButton('next', '下一张表') + topButton('undo', '撤销') + topButton('redo', '重做');
  document.body.appendChild(top_);
  dock = el('div'); dock.id = 'mDock';
  dock.innerHTML = '<div class="md-slots" role="group" aria-label="植物槽位"></div><div class="md-tools" role="group" aria-label="落子工具"></div>';
  eraseButton = dock.appendChild(btn('md-tool erase', icon('erase') + '擦除', 'erase'));
  document.body.appendChild(dock);
  sheet = el('div'); sheet.id = 'mSlotSheet';
  sheet.innerHTML = '<div class="ms-card" role="dialog" aria-modal="true" aria-labelledby="msTitle"></div>';
  document.body.appendChild(sheet);
  toast = el('div'); toast.id = 'mToast'; toast.setAttribute('aria-live', 'polite');
  document.body.appendChild(toast);
  nav = $('mNav');
  nav.innerHTML = [['board', '棋盘'], ['order', '顺序'], ['job', '作业集']]
    .map(([id, label]) => '<button type="button" class="m-nav-item" data-mtab="' + id + '"><span class="m-ico">' + icon(id) + '</span><span class="m-txt">' + label + '</span></button>').join('');

  nav.addEventListener('click', (e) => {
    const b = e.target.closest('.m-nav-item'); if (!b) return;
    const to = b.dataset.mtab;
    go(to === tab && to === 'order' ? 'board' : to);          // 顺序页再点一次 = 回棋盘
  });
  top_.addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    const a = b.dataset.act;
    if (a === 'prev' || a === 'next') { if (jobTables.length > 1) jobCycleTable(a === 'prev' ? -1 : 1); else setStatus('只有一张表，到「作业集 → 布局配置」新建'); }
    else if (a === 'layout') jobOpenLayout();
    else if (a === 'undo') undoBoard();
    else if (a === 'redo') redoBoard();
    render();
  });
  dock.addEventListener('click', onDock);
  sheet.addEventListener('click', onSheet);
  document.addEventListener('keydown', (e) => {
    if (sheetFor && e.key === 'Escape') { e.preventDefault(); closeSheet(); }
  });

  // 擦除模式：点格子 = 原来的右键（单个落子清空；多个弹格内顺序）
  const board = $('colBoard');
  const handledByHold = (cell) => swallow && swallow.cell === cell && performance.now() - swallow.at < 1200;
  board.addEventListener('click', (e) => {
    if (!isMobile()) return;
    const cell = e.target.closest('#gridEarly .cell, #gridLate .cell');
    if (!cell) return;
    if (handledByHold(cell)) { e.stopPropagation(); e.preventDefault(); swallow = false; return; }
    if (!erase) return;
    e.stopPropagation(); e.preventDefault();
    rightClick(cell, e.clientX, e.clientY);
  }, true);

  // 长按格子 = 右键
  let sx = 0, sy = 0;
  board.addEventListener('touchstart', (e) => {
    swallow = false; cancelPress();
    if (!isMobile() || e.touches.length !== 1) return;
    const cell = e.target.closest('.cell');
    if (!cell || !cell.querySelector('.tag')) return;
    pressedCell = cell;
    const startTable = table(), startBoss = isBoss();
    sx = e.touches[0].clientX; sy = e.touches[0].clientY;
    pressTimer = setTimeout(() => {
      pressTimer = 0;
      pressedCell = null;
      swallow = { cell, at: performance.now() };
      if (!isMobile() || tab !== 'board' || cell.isConnected === false || !cell.querySelector('.tag')
          || table() !== startTable || isBoss() !== startBoss) return;
      rightClick(cell, sx, sy);
      if (navigator.vibrate) navigator.vibrate(15);
    }, 480);
  }, { passive: true });
  board.addEventListener('touchmove', (e) => {
    if (pressTimer && (e.touches.length !== 1 || Math.hypot(e.touches[0].clientX - sx, e.touches[0].clientY - sy) > 10)) cancelPress();
  }, { passive: true });
  board.addEventListener('touchend', cancelPress);
  board.addEventListener('touchcancel', cancelPress);
  // 部分 Android 浏览器的原生长按比 480ms 更晚。先到的动作生效，后到的不能再删一次。
  board.addEventListener('contextmenu', (e) => {
    if (!isMobile() || !e.isTrusted) return;
    const cell = e.target.closest('.cell');
    if (!cell) return;
    if (handledByHold(cell)) { e.preventDefault(); e.stopPropagation(); }
    else if (pressTimer) { cancelPress(); swallow = { cell, at: performance.now() }; }
  }, true);

  // 任何弹窗打开时收起底栏/工具坞，避免遮住弹窗底部按钮
  let queued = false;
  const check = () => {
    queued = false;
    if (!isMobile()) return;
    const open = JOB_MODAL_SELECTORS.some((s) => s !== '#orbStage.on' && s !== '#mSlotSheet.m-open' && document.querySelector(s))
      || ['outerPicker', 'exportNoteModal', 'customPicker', 'genCfgModal'].some((id) => { const n = $(id); return n && n.style.display && n.style.display !== 'none'; });
    document.body.classList.toggle('m-modal', open);
    if (open) { cancelPress(true); closeSheet(); }
  };
  new MutationObserver((list) => {
    if (queued || !isMobile()) return;
    if (list.every((m) => m.target.closest && m.target.closest('#orbStage,#mDock,#mTop,#mToast'))) return;
    queued = true; requestAnimationFrame(check);
  }).observe(document.body, { attributes: true, attributeFilter: ['class', 'style', 'open'], subtree: true });

  const _status = window.setStatus;
  window.setStatus = function (msg) {
    _status.apply(this, arguments);
    if (!isMobile() || !msg || (tab === 'order' && !document.querySelector('#orbStage.orb-list-only'))) return;
    toast.textContent = msg;
    toast.classList.add('on');
    clearTimeout(toast._t); toast._t = setTimeout(() => toast.classList.remove('on'), 2200);
  };
  ['jobLoadTable', 'jobRenderTabs', 'jobRenderSlots', 'jobApplyLoaded'].forEach((fn) => {
    const orig = window[fn];
    if (typeof orig !== 'function') return;
    window[fn] = function () {
      const r = orig.apply(this, arguments);
      // 选卡、快捷键也能从工具坞外选中槽位。换表时也不要把擦除带到新棋盘。
      if (fn === 'jobLoadTable' || fn === 'jobApplyLoaded') { cancelPress(true); closeSheet(); }
      if (fn === 'jobLoadTable' || jobArmedSlot) exitErase();
      queueRender();
      return r;
    };
  });
  $('tabHeaders').addEventListener('click', () => { cancelPress(true); closeSheet(); exitErase(); queueRender(); });
  document.addEventListener('ob:seq', (e) => {
    if (!isMobile()) return;
    if (!e.detail && tab === 'order') setTab('board');
    if (e.detail && tab !== 'order') setTab('order');
    syncOrbit();
  });
}

// 星图可收起。无 WebGL 时种植顺序有 Canvas 预览，旧版只显示列表。
function syncOrbit() {
  const stage = $('orbStage');
  if (!stage) return;
  let stars = stage.querySelector('.orb-stars');
  if (!isMobile()) {
    if (stars) stars.remove();
    stage.classList.remove('orb-list-only');
    return;
  }
  if (tab !== 'order') return;
  stage.querySelectorAll('[data-k=table] button:not([data-v="0"])').forEach((button) => {
    button.setAttribute('aria-label', button.dataset.v === '-1' ? '上一张表' : '下一张表');
  });
  if (stage.querySelector('.sq-right.no-gl') && !stage.classList.contains('orb-editing')) {
    if (stars) stars.remove();
    stage.classList.add('orb-list-only');
    return;
  }
  if (stars) return;
  stage.classList.remove('orb-list-only');
  stars = btn('orb-btn orb-stars on', '星图');
  stars.setAttribute('aria-pressed', 'true');
  stars.setAttribute('aria-controls', 'orbCanvas');
  stars.addEventListener('click', (e) => {
    // 不触发 49 的 onBar 全量重绘，保留已展开的步骤和列表位置。
    e.stopPropagation();
    const showing = !stage.classList.toggle('orb-list-only');
    stars.classList.toggle('on', showing);
    stars.setAttribute('aria-pressed', String(showing));
  });
  stage.querySelector('.orb-bar').appendChild(stars);
}

function rightClick(cell, x, y) {
  cell.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 2 }));
  queueRender();
}
function queueRender() { if (!pending && isMobile()) pending = requestAnimationFrame(() => { pending = 0; render(); }); }

function exitErase() {
  if (!erase) return;
  erase = false;
  toast.classList.remove('on');
  queueRender();
}

function setTab(t) {
  cancelPress(true);
  closeSheet();
  exitErase();
  if (toast) toast.classList.remove('on');
  tab = t;
  document.body.dataset.mtab = t;
  nav.querySelectorAll('.m-nav-item').forEach((b) => {
    const active = b.dataset.mtab === t;
    b.classList.toggle('m-on', active);
    if (active) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  });
}
function go(t) {
  if (!isMobile()) return;
  const seq = window.obOrbit;
  if (t === 'order' && typeof jobOpenBlockEditor === 'function') {
    cancelPress(true); closeSheet(); exitErase();
    return jobOpenBlockEditor();
  }
  const returning = t !== 'order' && seq.isOpen();
  if (returning) {
    seq.close();
    // 输入未通过校验，或只退回了动作选择器的上一层。
    if (seq.isOpen()) return;
  }
  if (!returning || tab !== t) setTab(t);
  if (t === 'order') seq.open();
  else scrollTo(0, 0);
  render();
}

function render() {
  if (!built || !isMobile() || !table()) return;
  top_.querySelector('b').textContent = jobTableName(currentTable);
  top_.querySelector('small').textContent = (currentTable + 1) + '/' + jobTables.length + ' · ' + jobCoverText(table()) + (isBoss() ? ' · Boss 关' : '');
  const slots = dock.querySelector('.md-slots');
  const tools = dock.querySelector('.md-tools');
  const slotScroll = slots.scrollLeft, toolScroll = tools.scrollLeft;
  const targets = jobPlacementTargets(table(), isBoss());
  slots.innerHTML = '';
  for (let i = 1; i <= 8; i++) {
    const name = nameOf(i), p = name && jobFindPlant(name);
    const b = slots.appendChild(btn('md-slot' + (jobArmedSlot === i ? ' on' : '') + (name ? '' : ' empty'), '', 'slot'));
    b.dataset.slot = i;
    const target = name && jobPlacementTarget(table(), keyOf(i), isBoss(), targets);
    b.setAttribute('aria-label', '槽' + i + ' ' + (name || '空') + (target ? ' · ' + jobPlacementLabel(target, true) : ''));
    b.setAttribute('aria-pressed', String(jobArmedSlot === i));
    if (p && p.img) { const im = b.appendChild(el('img')); im.src = assetURL(p.img); im.alt = ''; im.draggable = false; }
    else b.appendChild(el('span', 'plus', icon(name ? 'leaf' : 'add')));
    b.appendChild(el('i')).textContent = i;
    if (target) {
      const badge = b.appendChild(el('em'));
      badge.dataset.chainType = target.type;
      badge.textContent = target.index || '未';
    }
  }
  tools.innerHTML = '';
  (typeof JOB_BOARD_ACTIONS !== 'undefined' ? JOB_BOARD_ACTIONS : []).forEach((a) => {
    const armed = jobArmedSlot === a.armedNo;
    const show = a.artifactSwipe
      ? armed || jobBoardActionHasPlacement(a) || (typeof jobSwipeArtifactOf === 'function' && !!jobSwipeArtifactOf())
      : a.builtin || armed || jobBoardActionHasPlacement(a);
    if (!show) return;
    const b = tools.appendChild(btn('md-tool' + (armed ? ' on' : ''), '', 'tool'));
    b.dataset.no = a.armedNo;
    b.setAttribute('aria-pressed', String(armed));
    b.textContent = a.name;
  });
  tools.appendChild(btn('md-tool', icon('add') + '更多', 'more'));
  eraseButton.classList.toggle('on', erase);
  eraseButton.setAttribute('aria-pressed', String(erase));
  slots.scrollLeft = slotScroll;
  tools.scrollLeft = toolScroll;
  // 从植物选择器、更多动作或键盘选中靠后的项，也把它露出来，不滚动整页。
  if (tab === 'board' && jobArmedSlot && dock.dataset.armed !== String(jobArmedSlot)) {
    const strip = jobArmedSlot <= 8 ? slots : tools;
    const active = strip.querySelector('.on');
    if (active) {
      const row = strip.getBoundingClientRect(), item = active.getBoundingClientRect();
      strip.scrollLeft += Math.min(0, item.left - row.left - 3) + Math.max(0, item.right - row.right + 3);
    }
  }
  dock.dataset.armed = String(jobArmedSlot);
}

function arm(no) { jobArmedSlot = no; jobRenderSlots(); render(); }

function onDock(e) {
  const b = e.target.closest('button'); if (!b) return;
  const a = b.dataset.act;
  // 打开选择器后即使取消也不会触发 jobRenderSlots，先同步退出擦除。
  if (a !== 'erase') exitErase();
  if (a === 'slot' || a === 'tool') {
    const no = Number(a === 'slot' ? b.dataset.slot : b.dataset.no);
    if (a === 'slot' && !nameOf(no)) {
      const x = document.querySelector('#jobSlots [data-slot="' + no + '"] [data-act="del"]');
      return x && x.textContent === '↩' ? openSheet(no) : jobOpenPicker(no);   // boss 已删除槽：可恢复沿用
    }
    if (jobArmedSlot === no) return openSheet(no);       // 再点已选中的 = 打开选项
    arm(no);
    const target = jobPlacementTarget(table(), keyOf(no), isBoss());
    setStatus((a === 'slot' ? nameOf(no) : actionOf(no).name) + ' · ' + jobPlacementLabel(target, true)
      + (target.id ? '，点格子放置' : '，放置后暂不执行') + ' · 再点一次换链');
  } else if (a === 'more') { jobOpenBoardMoreList(); }
  else if (a === 'erase') { erase = !erase; if (erase) jobArmedSlot = 0; jobRenderSlots(); render(); setStatus(erase ? '擦除模式：点格子清除，再点「擦除」退出' : '已退出擦除'); }
}

function openSheet(no) {
  sheetFor = no;
  const card = sheet.querySelector('.ms-card'), isSlot = no >= 1 && no <= 8;
  const name = isSlot ? nameOf(no) : actionOf(no).name;
  card.innerHTML = '';
  const title = card.appendChild(el('h4'));
  title.id = 'msTitle';
  title.textContent = isSlot ? '槽' + no + ' · ' + (name || 'Boss 关已删除') : name;
  if (name) {
    const targets = jobPlacementTargets(table(), isBoss());
    const cur = jobPlacementTarget(table(), keyOf(no), isBoss(), targets);
    card.appendChild(el('p', '', '选择下次落子的链条。「未编排」的落子暂不执行。'));
    const seg = card.appendChild(el('div', 'ms-seg'));
    for (const target of targets) {
      const active = target.id === cur.id;
      const b = seg.appendChild(btn(active ? 'on' : '', '', 'mode'));
      b.textContent = jobPlacementLabel(target, true);
      b.dataset.chainType = target.type;
      b.dataset.mode = target.id;
      b.setAttribute('aria-pressed', String(active));
    }
  }
  if (isSlot) {
    card.appendChild(btn('ms-btn', '更换植物', 'pick'));
    const orig = document.querySelector('#jobSlots [data-slot="' + no + '"] [data-act="del"]');
    if (orig) card.appendChild(btn('ms-btn danger', orig.textContent === '↩' ? '恢复沿用普通关' : '删除这株', 'del'));
  }
  card.appendChild(btn('ms-btn', '取消选中', 'unarm'));
  card.appendChild(btn('ms-btn ghost', '关闭', 'close'));
  sheet.classList.add('m-open');
  card.scrollTop = 0;
  const current = card.querySelector('.on') || card.querySelector('button');
  if (current) current.focus({ preventScroll: true });
}
function closeSheet() {
  if (!sheetFor) return;
  sheet.classList.remove('m-open');
  sheetFor = 0;
}

function onSheet(e) {
  if (e.target === sheet) return closeSheet();
  const b = e.target.closest('button'); if (!b || !sheetFor) return;
  const no = sheetFor, a = b.dataset.act;
  closeSheet();
  if (a === 'mode') {
    const target = jobChoosePlacement(table(), keyOf(no), b.dataset.mode, isBoss());
    jobRenderSlots();
    setStatus(target.id ? '下次落子加入「' + jobPlacementLabel(target, true) + '」' : '下次落子未编排，暂不执行');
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
        args[1] = '点槽位选中植物，<b>再点一次</b>可以选择下次落子加入的链条。角标显示目标链序号。';
      } else if (sel === '#seqToggle') {
        go('board'); args[0] = '#mNav [data-mtab=order]';
        args[1] = '<b>👉 点底部的「顺序」</b>，调整动作顺序和参数。';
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
  else {
    delete document.body.dataset.mtab;
    document.body.classList.remove('m-modal');
    cancelPress(); swallow = false; exitErase(); closeSheet();
    if (toast) toast.classList.remove('on');
  }
  syncOrbit();
}
apply();
mq.addEventListener('change', apply);
addEventListener('load', () => setTimeout(render, 80));
window.obMobile = { go, tab: () => tab, render };
window.jobMobileActive = isMobile;
})();
