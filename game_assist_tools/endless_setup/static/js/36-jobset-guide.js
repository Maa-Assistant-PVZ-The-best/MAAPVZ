
// ============================================================
// 新手引导（首次打开弹窗 + 新手教学）
//
//   · 第一次打开编辑器时弹出「第一次使用？」：
//       我是小登…  -> 记录 newbie，进入新手教学（多步弹窗）
//       我是老手！ -> 记录 veteran，以后不再弹
//   · 选择存 localStorage（maapvz_guide_choice），不清缓存就只问一次。
//   · 点 ✕ 关闭 = 不记录，下次打开还会再问。
//   · jobGuideOpen() = 标题右侧「🌱 新手教程」按钮的重开入口。
//
//   ★ 教学步骤内容全在 JOB_GUIDE_STEPS 里：改文案 / 加步骤只动这个数组。
// ============================================================

const JOB_GUIDE_KEY = 'maapvz_guide_choice';

// ---- 引导动画样式（注入一次）：弹窗弹出 / 聚光灯滑动过渡 ------------------
(function jobGuideInjectStyle() {
    if (document.getElementById('jobGuideStyle')) return;
    const st = document.createElement('style');
    st.id = 'jobGuideStyle';
    st.textContent =
        '@keyframes guidePop { from { opacity:0; transform:scale(.94) translateY(6px); } to { opacity:1; transform:none; } }\n' +
        '.guide-pop { animation: guidePop .18s ease-out both; }\n' +
        '.guide-spot-el { transition: left .28s ease, top .28s ease, width .28s ease,' +
        ' height .28s ease, opacity .16s ease; }\n';
    document.head.appendChild(st);
})();

// ---- 教学课题（「你需要了解的……」系列，小登按需点选）----------------------
//   普通课题：{title, html} 静态图文；
//   交互课题：{title, interactive:{stages:[...]}} 在真实界面上按阶段指：
//     每阶段 {targetSel, html, next}：
//       next='click'  -> 等用户亲手点 targetSel 才进下一阶段
//       next='button' -> 气泡上给「下一步」按钮
//       next='done'   -> 最后阶段，给「完成」
const JOB_GUIDE_STEPS = [
    {
        title: '📂 作业集选择',
        interactive: {
            stages: [
                {
                    targetSel: '#jobPickBtn',
                    html:
                        '所有打法配置都装在「作业集」里——这是全局最重要的按钮。<br>' +
                        '<b>👉 点它试试</b>，打开作业集列表。',
                    next: 'click'
                },
                {
                    targetSel: '#jobPickModal .jp-panel',
                    html:
                        // 模型：GPT-6，思考强度：未知
                        '点作业集名称可载入文件。切换前请先保存改动。<br><br>' +
                        '在此弹窗或编辑器顶部点<b>「配置作业链」</b>，为各世界指定作业集。手机上先点「作业集」。<br>' +
                        '导入 JSON 时会按主世界填入空位，保留已有绑定。你也可以手动跨世界选择。<br><br>' +
                        '世界未识别或未配置时，使用<b>默认作业集</b>。未设置默认作业集时，使用当前编辑且已保存的作业集。',
                    next: 'done'
                },
            ]
        }
    },
    {
        title: '🔗 链条规则',
        interactive: {
            stages: [
                {
                    targetSel: '#slotPlantPanel',
                    html:
                        '选中植物或工具，选择下次落子加入的链条，再点棋盘格。<br>' +
                        '右键点槽位或按 <b>F</b> 可切换链条。选「未编排」的落子暂不执行。',
                    next: 'button'
                },
                {
                    targetSel: '#seqToggle',
                    html: '<b>👉 点右边的「种植顺序」</b>，在同一页调整动作顺序和参数。',
                    next: 'click'
                },
                {
                    targetSel: '#jobBlockEditor .jb-head',
                    html:
                        '点动作可改参数、插入等待或调整顺序。点「多选」可批量调参或设置无间隔组。<br>' +
                        // 模型：GPT-6，思考强度：未知
                        '点「添加链条」新建一条，选单次、循环或跳过。普通关可把「进入条件」设为「识别到最后一波」，这条链会标红。末波出现时，做完当前动作就跳到红色链。<br>在最后一条链的「结束后」选择等待结算、重开或回跳。点「完成」更新草稿，点「取消」放弃修改。执行前点「保存此作业集」。',
                    next: 'done'
                },
            ]
        }
    },
    {
        title: '🧩 布局配置',
        interactive: {
            stages: [
                {
                    targetSel: '#jobLayoutBtn',
                    html:
                        '149 关不需要 149 套阵容——「布局配置」决定<b>每张阵容表管哪些关</b>。<br>' +
                        '<b>👉 点它</b>打开布局面板。',
                    next: 'click'
                },
                {
                    targetSel: '#layoutModal .lz-side',
                    html:
                        '左边是<b>阵容表图层</b>：点表名选中 = 拿笔；上面的表优先盖住下面的表。<br>' +
                        '「＋ 新建表格」加表，✏️/双击改名。',
                    next: 'button',
                    missingHtml:
                        '布局面板没有打开——「布局配置」得先有作业集：<br>' +
                        '先回主界面 <b>📂 选择作业集</b> 载入一个，再来这里圈关卡。'
                },
                {
                    targetSel: '#layoutModal .lz-body',
                    html:
                        '右边是 1~149 关的格子：<b>点/拖动 = 把圈到的关划给当前表</b>。<br>' +
                        '玩到某关就自动切到对应的表，换阵容、换链条全自动；' +
                        '保存前请把全部 149 关分配到阵容表。',
                    next: 'done',
                    missingHtml:
                        '布局面板没有打开——「布局配置」得先有作业集：<br>' +
                        '先回主界面 <b>📂 选择作业集</b> 载入一个，再来这里圈关卡。'
                },
            ]
        }
    },
    {
        title: '🔄 更新后重启编辑器',
        html:
            '<b>更新 MAAPVZ 后，编辑器必须重启一次</b>，否则跑的还是旧代码。<br><br>' +
            '两种办法，任选其一：<br>' +
            '① <b>直接再双击一次 pvz.bat</b>——它会自动顶掉旧实例再开新的，不用先关；<br>' +
            '② 鼠标移到本页<b>右上角</b>，浮出红色「✕ 关闭后台」点一下，再双击 pvz.bat。<br><br>' +
            '关错也别慌：编辑器只是个本地小服务，关掉不影响 MAA 主程序；' +
            '页面还在但接口全断 = 后端已关，重启 pvz.bat 就好。',
    },
];

// ============================================================
// 首次询问弹窗（第一次使用？）
// ============================================================

function jobGuideEnsureModal() {
    let modal = document.getElementById('jobGuideModal');
    if (modal) return modal;

    modal = document.createElement('div');
    modal.id = 'jobGuideModal';
    modal.style.cssText =
        'display:none; position:fixed; top:0; left:0; width:100%; height:100%;' +
        'background:rgba(0,0,0,0.5); z-index:10050; justify-content:center; align-items:center;';
    modal.innerHTML =
        '<div style="background:#fff; padding:24px 28px; border-radius:12px; max-width:380px;' +
        ' box-shadow:0 4px 12px rgba(0,0,0,0.3); position:relative; text-align:center;">' +
        '  <button id="jobGuideClose" title="下次再问" style="position:absolute; top:8px; right:10px;' +
        '   border:none; background:none; font-size:16px; cursor:pointer; color:#94a3b8;">✕</button>' +
        '  <div style="font-size:20px; font-weight:700; margin-bottom:6px;">🌱 第一次使用？</div>' +
        '  <div style="font-size:13px; color:#64748b; margin-bottom:18px;">这个工具是「无尽挑战」作业集编辑器</div>' +
        '  <div style="display:flex; justify-content:center; gap:14px;">' +
        '    <button id="jobGuideNewbie" class="btn btn-primary" style="font-size:15px; padding:10px 18px;">我是小登…</button>' +
        '    <button id="jobGuideVeteran" class="btn" style="font-size:15px; padding:10px 18px;">我是老手！</button>' +
        '  </div>' +
        '</div>';
    document.body.appendChild(modal);

    document.getElementById('jobGuideClose').onclick = function () {
        modal.style.display = 'none';           // 不记录，下次再问
    };
    document.getElementById('jobGuideNewbie').onclick = function () {
        jobGuideChoose('newbie');
    };
    document.getElementById('jobGuideVeteran').onclick = function () {
        jobGuideChoose('veteran');
    };
    return modal;
}

// 记录选择：老手直接收摊；小登进教学课题菜单
function jobGuideChoose(choice) {
    try { localStorage.setItem(JOB_GUIDE_KEY, choice); } catch (e) { /* 无痕模式等，忽略 */ }
    const modal = document.getElementById('jobGuideModal');
    if (modal) modal.style.display = 'none';
    if (choice === 'newbie') jobGuideMenuOpen();
}

// ★ 2026-12-05：教学「看完」的唯一出口。
//   两个完成点（交互式指引按「完成」/ 静态课题按「看完了」）都走这里，
//   只派发一次 `job-guide-done` —— 18-frontend-ask.js 靠它弹「选哪套界面」。
//   为什么用事件而不是直接调用：18 与 36 谁先加载都无所谓，也不用互相 import。
let _jobGuideDoneFired = false;
function jobGuideDone() {
    if (_jobGuideDoneFired) return;
    _jobGuideDoneFired = true;
    try { document.dispatchEvent(new CustomEvent('job-guide-done')); }
    catch (e) { /* 老浏览器没有 CustomEvent 就算了：只影响"首次选外观"提示 */ }
}

// 打开首次询问弹窗（标题按钮入口）
function jobGuideOpen() {
    const modal = jobGuideEnsureModal();
    const mobile = document.body.classList.contains('m-app');
    document.getElementById('jobGuideNewbie').textContent = mobile ? '查看教程' : '我是小登…';
    document.getElementById('jobGuideVeteran').textContent = mobile ? '开始编辑' : '我是老手！';
    modal.style.display = 'flex';
    const panel = modal.firstElementChild;
    if (panel) { panel.classList.remove('guide-pop'); void panel.offsetWidth; panel.classList.add('guide-pop'); }
}

// ============================================================
// 新手教学：课题菜单 + 单课题弹窗（「你需要了解的……」）
//
//   小登进来先看到课题菜单（JOB_GUIDE_STEPS 每项一个按钮），
//   点哪个看哪个；单课题弹窗里「返回列表」回菜单。
// ============================================================

let _jobGuideStepIdx = 0;

// ---- 课题菜单 ----
function jobGuideEnsureMenuModal() {
    let modal = document.getElementById('jobGuideMenuModal');
    if (modal) return modal;

    modal = document.createElement('div');
    modal.id = 'jobGuideMenuModal';
    modal.style.cssText =
        'display:none; position:fixed; top:0; left:0; width:100%; height:100%;' +
        'background:rgba(0,0,0,0.5); z-index:10051; justify-content:center; align-items:center;';

    let btns = '';
    JOB_GUIDE_STEPS.forEach(function (s, i) {
        btns += '<button class="btn job-guide-topic" data-i="' + i + '" style="' +
            'display:block; width:100%; margin:8px 0; padding:12px; font-size:15px; text-align:left;">' +
            s.title + '</button>';
    });

    modal.innerHTML =
        '<div style="background:#fff; padding:22px 26px; border-radius:12px; max-width:380px; width:90%;' +
        ' box-shadow:0 4px 12px rgba(0,0,0,0.3); position:relative;">' +
        '  <button id="jobGuideMenuClose" style="position:absolute; top:8px; right:10px;' +
        '   border:none; background:none; font-size:16px; cursor:pointer; color:#94a3b8;">✕</button>' +
        '  <div style="font-size:12px; color:#94a3b8; margin-bottom:4px;">你需要了解的……</div>' +
        '  <div style="font-size:18px; font-weight:700; margin-bottom:10px;">挑一个看看：</div>' +
        btns +
        '</div>';
    document.body.appendChild(modal);

    Array.prototype.forEach.call(
        modal.querySelectorAll('.job-guide-topic'), function (btn) {
            btn.onclick = function () {
                modal.style.display = 'none';
                const i = Number(btn.getAttribute('data-i'));
                // 「作业集选择」走交互式指引（指着真实界面让用户点），其余先静态图文
                if (JOB_GUIDE_STEPS[i] && JOB_GUIDE_STEPS[i].interactive) {
                    jobGuideSpotStart(JOB_GUIDE_STEPS[i].interactive);
                } else {
                    jobGuideStepOpen(i);
                }
            };
        });
    document.getElementById('jobGuideMenuClose').onclick = function () {
        modal.style.display = 'none';
    };
    return modal;
}

function jobGuideMenuOpen() {
    const modal = jobGuideEnsureMenuModal();
    modal.style.display = 'flex';
    const panel = modal.firstElementChild;
    if (panel) { panel.classList.remove('guide-pop'); void panel.offsetWidth; panel.classList.add('guide-pop'); }
}

// ---- 单课题弹窗 ----
function jobGuideEnsureStepModal() {
    let modal = document.getElementById('jobGuideStepModal');
    if (modal) return modal;

    modal = document.createElement('div');
    modal.id = 'jobGuideStepModal';
    modal.style.cssText =
        'display:none; position:fixed; top:0; left:0; width:100%; height:100%;' +
        'background:rgba(0,0,0,0.5); z-index:10052; justify-content:center; align-items:center;';
    modal.innerHTML =
        '<div style="background:#fff; padding:22px 26px; border-radius:12px; max-width:440px; width:90%;' +
        ' box-shadow:0 4px 12px rgba(0,0,0,0.3); position:relative;">' +
        '  <div style="font-size:12px; color:#94a3b8; margin-bottom:4px;">你需要了解的……</div>' +
        '  <div id="jobGuideStepTitle" style="font-size:18px; font-weight:700; margin-bottom:10px;"></div>' +
        '  <div id="jobGuideStepBody" style="font-size:13px; color:#334155; line-height:1.7; min-height:120px;"></div>' +
        '  <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:14px;">' +
        '    <button id="jobGuideStepBack" class="btn">返回列表</button>' +
        '    <button id="jobGuideStepDone" class="btn btn-primary">看完了</button>' +
        '  </div>' +
        '</div>';
    document.body.appendChild(modal);

    document.getElementById('jobGuideStepBack').onclick = function () {
        modal.style.display = 'none';
        jobGuideMenuOpen();
    };
    document.getElementById('jobGuideStepDone').onclick = function () {
        modal.style.display = 'none';
        jobGuideDone();                     // 静态课题看完 -> 首次「选界面」提示
    };
    return modal;
}

// 打开第 i 个课题
function jobGuideStepOpen(i) {
    const s = JOB_GUIDE_STEPS[i];
    if (!s) return;
    _jobGuideStepIdx = i;
    const modal = jobGuideEnsureStepModal();
    document.getElementById('jobGuideStepTitle').innerHTML = s.title;
    document.getElementById('jobGuideStepBody').innerHTML = s.html;
    modal.style.display = 'flex';
    const panel = modal.firstElementChild;
    if (panel) { panel.classList.remove('guide-pop'); void panel.offsetWidth; panel.classList.add('guide-pop'); }
}

// 首次打开自动弹（没选过才弹）
window.addEventListener('load', function () {
    let choice = null;
    try { choice = localStorage.getItem(JOB_GUIDE_KEY); } catch (e) { /* ignore */ }
    if (!choice) jobGuideOpen();
});

// ============================================================
// 交互式指引（聚光灯）：高亮真实界面元素 + 气泡箭头，引导用户亲手点
//
//   jobGuideSpotStart(cfg) 按 cfg.stages 逐阶段走：
//     next='click'  等用户亲手点目标 -> 350ms 后（等弹窗开出来）进下一阶段
//     next='button' 气泡给「下一步」
//     next='done'   气泡给「完成」
//   不用全屏遮罩 —— 用户要能直接点真实界面。
// ============================================================

let _spot = null;   // {ring, bubble, target, onScroll, onTarget}

function _spotEnsureEls() {
    if (_spot) return;
    const ring = document.createElement('div');
    ring.className = 'guide-spot-el';
    ring.style.cssText =
        'position:fixed; z-index:13050; pointer-events:none; border-radius:8px;' +
        'box-shadow:0 0 0 3px #3b82f6, 0 0 18px 4px rgba(59,130,246,0.55); opacity:0;';

    const bubble = document.createElement('div');
    bubble.className = 'guide-spot-el';
    bubble.style.cssText =
        'position:fixed; z-index:13051; max-width:320px; background:#fff; border-radius:10px;' +
        'padding:12px 14px; font-size:13px; color:#334155; line-height:1.7;' +
        'box-shadow:0 6px 20px rgba(0,0,0,0.35); opacity:0;';
    document.body.appendChild(ring);
    document.body.appendChild(bubble);

    _spot = { ring: ring, bubble: bubble, target: null, onTarget: null, onScroll: null };
    // 首帧淡入
    requestAnimationFrame(function () {
        ring.style.opacity = '1';
        bubble.style.opacity = '1';
    });
}

function jobGuideSpotStop(backToMenu) {
    if (_spot) {
        const s = _spot;
        _spot = null;
        if (s.target && s.onTarget) s.target.removeEventListener('click', s.onTarget);
        if (s.onScroll) {
            window.removeEventListener('resize', s.onScroll);
            window.removeEventListener('scroll', s.onScroll, true);
        }
        // 淡出再移除
        s.ring.style.opacity = '0';
        s.bubble.style.opacity = '0';
        setTimeout(function () { s.ring.remove(); s.bubble.remove(); }, 180);
    }
    if (backToMenu) jobGuideMenuOpen();
}

// 把聚光灯挪到 elem 上（环形高亮 + 气泡 + 箭头方向自动算）
function _spotLayout(elem, bubble, ring) {
    const r = elem.getBoundingClientRect();
    ring.style.left = (r.left - 6) + 'px';
    ring.style.top = (r.top - 6) + 'px';
    ring.style.width = (r.width + 12) + 'px';
    ring.style.height = (r.height + 12) + 'px';

    // 气泡优先放目标下方；放不下了放上方
    const bw = bubble.offsetWidth, bh = bubble.offsetHeight;
    let left = Math.max(8, Math.min(window.innerWidth - bw - 8, r.left + r.width / 2 - bw / 2));
    let top, arrowUp;
    if (r.bottom + 14 + bh < window.innerHeight) {
        top = r.bottom + 14; arrowUp = true;        // 气泡在下，箭头朝上指目标
    } else {
        top = Math.max(8, r.top - 14 - bh); arrowUp = false;
    }
    bubble.style.left = left + 'px';
    bubble.style.top = top + 'px';
    const arrow = bubble.querySelector('.guide-spot-arrow');
    if (arrow) {
        arrow.style.top = arrowUp ? '-6px' : 'auto';
        arrow.style.bottom = arrowUp ? 'auto' : '-6px';
        arrow.style.left = Math.max(12, Math.min(bw - 24, r.left + r.width / 2 - left - 6)) + 'px';
    }
}

function _spotShow(targetSel, bodyHtml, footerHtml, onTargetClick, missingHtml) {
    _spotEnsureEls();
    if (document.body.classList.contains('m-app')) {
        if (!document.body.classList.contains('ob-on') && typeof jobMobileSetTab === 'function') {
            if (targetSel === '#jobPickBtn' || targetSel === '#jobLayoutBtn') {
                jobMobileSetTab('job');
                document.querySelector(targetSel).scrollIntoView({ block: 'center' });
            } else if (targetSel === '#slotPlantPanel') {
                jobMobileSetTab('board');
                targetSel = '#mSlotStrip';
                bodyHtml = '点空槽选植物，从下拉框选择链条，再点棋盘格放置。再点已选槽可切换链条，长按可替换或删除植物。';
            } else if (targetSel === '#seqToggle') {
                jobMobileSetTab('board');
                targetSel = '#mNav [data-mtab="order"]';
                bodyHtml = '点导航栏里的<b>顺序</b>，调整动作顺序和参数。';
            }
        }
        if (targetSel === '#seqDrawer' && window.obOrbit) targetSel = '#orbStage';
        if (targetSel === '#layoutModal .lz-side') bodyHtml = '点表名选择阵容表。点<b>新表</b>添加一张，点铅笔改名。';
        if (targetSel === '#layoutModal .lz-body') bodyHtml = '点按或横划关卡分配给当前表，开启连选后可以跨行选择。保存前要覆盖全部 149 关。';
    }
    const target = targetSel ? document.querySelector(targetSel) : null;
    const visible = target && target.getBoundingClientRect().width > 1;

    // 目标找不到/没显示（比如面板没打开）-> 居中气泡给提示
    if (!visible) {
        if (!missingHtml) { jobGuideSpotStop(true); return; }
        _spotTargetless(missingHtml);
        return;
    }

    const ring = _spot.ring, bubble = _spot.bubble;
    ring.style.display = '';
    bubble.innerHTML =
        '<div class="guide-spot-arrow" style="position:absolute; width:12px; height:12px;' +
        ' background:#fff; transform:rotate(45deg);"></div>' +
        '<div>' + bodyHtml + '</div>' +
        '<div style="display:flex; justify-content:flex-end; gap:8px; margin-top:10px;">' +
        (footerHtml || '') + '</div>';

    if (_spot.target && _spot.onTarget) {
        _spot.target.removeEventListener('click', _spot.onTarget);
        _spot.onTarget = null;
    }
    _spot.target = target;
    if (onTargetClick) {
        const h = function () { setTimeout(onTargetClick, 350); };   // 等目标动作（弹窗）出来
        _spot.onTarget = h;
        target.addEventListener('click', h);
    }

    if (!_spot.onScroll) {
        const layout = function () {
            if (_spot && _spot.target) _spotLayout(_spot.target, _spot.bubble, _spot.ring);
        };
        _spot.onScroll = layout;
        window.addEventListener('resize', layout);
        window.addEventListener('scroll', layout, true);
    }
    _spotLayout(target, bubble, ring);   // CSS transition 负责平滑滑过去
}

// 目标缺失时的居中小气泡（无高亮环）
function _spotTargetless(missingHtml) {
    const bubble = _spot.bubble;
    _spot.ring.style.display = 'none';
    bubble.innerHTML =
        '<div>' + missingHtml + '</div>' +
        '<div style="display:flex; justify-content:flex-end; gap:8px; margin-top:10px;">' +
        '<button class="btn" id="guideSpotBack">返回列表</button></div>';
    // 居中
    bubble.style.left = Math.max(8, (window.innerWidth - bubble.offsetWidth) / 2) + 'px';
    bubble.style.top = Math.max(8, window.innerHeight * 0.35) + 'px';
    const back = document.getElementById('guideSpotBack');
    if (back) back.onclick = function () { jobGuideSpotStop(true); };
}

function jobGuideSpotStart(cfg) {
    jobGuideSpotStop(false);             // 清掉可能残留的上一个指引
    const stages = cfg.stages || [];
    let idx = 0;

    const showStage = function () {
        const s = stages[idx];
        if (!s) { jobGuideSpotStop(false); return; }

        const isLast = (idx === stages.length - 1);
        let footer = '<button class="btn" id="guideSpotBack">返回列表</button>';
        if (s.next === 'button') footer += '<button class="btn btn-primary" id="guideSpotNext">下一步</button>';
        if (s.next === 'done' || isLast) footer += '<button class="btn btn-primary" id="guideSpotDone">完成</button>';

        _spotShow(s.targetSel, s.html, footer,
            (s.next === 'click') ? function () { idx++; showStage(); } : null,
            s.missingHtml);

        const back = document.getElementById('guideSpotBack');
        if (back) back.onclick = function () { jobGuideSpotStop(true); };
        const nextBtn = document.getElementById('guideSpotNext');
        if (nextBtn) nextBtn.onclick = function () { idx++; showStage(); };
        const doneBtn = document.getElementById('guideSpotDone');
        if (doneBtn) doneBtn.onclick = function () { jobGuideSpotStop(false); jobGuideDone(); };
    };

    showStage();
}
