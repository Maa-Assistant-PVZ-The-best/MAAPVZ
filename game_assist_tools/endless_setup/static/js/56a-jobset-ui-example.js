// 下载模板与示例共用同一份独立前端。client 只在扩展文档里执行。
function jobUiExample() {
    const html = `<header>
  <div class="title">
    <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true">
      <circle cx="20" cy="20" r="20" fill="#f9d474"/>
      <path d="M20 32Q21 24 14 18M20 26Q18 16 28 11" stroke="#275643" stroke-width="2.6" fill="none"/>
      <path d="M19 23Q7 24 7 13Q20 12 19 23M20 21Q19 7 33 8Q34 20 20 21" fill="#275643"/>
    </svg>
    <div><h1 id="name">苗圃手册</h1><button id="world">选择世界</button></div>
  </div>
  <select id="table" aria-label="阵容表"></select>
  <div class="pair"><button id="normal">普通关</button><button id="boss">Boss 关</button></div>
  <div class="history"><button id="undo">↶ 撤销</button><button id="redo">↷ 重做</button></div>
</header>
<main>
  <aside>
    <h2>植物卡槽 <small id="count"></small></h2>
    <div id="slots"></div>
    <details><summary>换阵与失败设置</summary><div id="settings"></div></details>
  </aside>
  <section>
    <div class="bar">
      <div id="tools"></div>
      <select id="generic" aria-label="添加通用动作"></select>
      <button id="queue" aria-pressed="false">格内顺序</button>
      <button id="chains">种植顺序 ↗</button>
    </div>
    <div id="field" role="group" aria-label="种植棋盘"></div>
    <div class="hint">
      <span id="tip"></span>
      <label id="route" hidden>落子去向 <select id="target"></select></label>
    </div>
    <div id="summary" aria-label="整链多选"></div>
  </section>
  <nav id="panels" aria-label="作业集工具"></nav>
  <p id="status" role="status"></p>
</main>`;

    const css = `*{box-sizing:border-box}
:root{--ink:#1c4136;--green:#23674b;--line:#d4dccb;--paper:#fffef6;--sun:#ffdc79}
body{margin:0;color:var(--ink);background:#f2f3e9;font:14px/1.5 system-ui,"Microsoft YaHei",sans-serif}
button,select{font:inherit;color:inherit;border:1px solid var(--line);border-radius:8px;background:var(--paper);padding:7px 12px;cursor:pointer;min-height:38px;touch-action:manipulation}
button:disabled{opacity:.48;cursor:default}
button:not(:disabled):hover,select:hover{border-color:var(--green);filter:brightness(.95)}
button:focus-visible,select:focus-visible{outline:3px solid #e18015;outline-offset:1px;z-index:2}
header,.bar,.title,.pair,.history,.hint,#tools,#summary,nav,h2{display:flex;align-items:center;gap:8px}
header{padding:14px max(18px,calc((100% - 1140px)/2));background:#184539;color:var(--paper);gap:16px;flex-wrap:wrap}
.title{flex:1;min-width:170px;gap:12px}
.title div{min-width:0}
h1,h2,p{margin:0}
h1{font-size:18px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
#world,.history button{background:transparent;color:#e1ecda;border-color:#588070}
#world{padding:0;display:block;text-align:left;min-height:0;border:0;font-size:13px}
#table{color:var(--ink);width:clamp(150px,19vw,260px);max-width:100%}
.pair{gap:2px;padding:3px;background:#0d332a;border-radius:10px}
.pair button{border:0;background:transparent;min-height:34px}
.pair [aria-pressed=true]{color:var(--ink);background:var(--sun);font-weight:700}
main{width:min(1140px,100% - 36px);margin:20px auto;display:grid;grid-template-columns:220px minmax(0,1fr);gap:18px 24px;align-items:start}
aside{padding:16px;background:var(--paper);border:1px solid var(--line);border-radius:14px}
h2{font-size:16px;justify-content:space-between;margin-bottom:12px}
small{color:#476551;font-size:13px;font-weight:500}
#slots{display:grid;gap:7px}
details{margin-top:12px}
summary{cursor:pointer;color:#35684e}
#settings{display:flex;flex-wrap:wrap;gap:10px}
#settings label{display:grid;gap:4px;flex:1 0 148px;font-size:13px;padding-top:6px}
.slot{display:flex;background:#f2f7e8;border:1px solid #c5d6b6;border-radius:8px;min-width:0}
.empty{background:transparent;border-style:dashed;color:#566c58}
.slot button{background:none;border:0;min-height:48px;padding:6px 9px}
.slot button:first-child{flex:1;min-width:0;display:flex;align-items:center;gap:8px;text-align:left}
.slot button:last-child:not(:first-child){padding:5px 9px;font-size:13px}
.slot span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.slot b{flex:none;width:23px;line-height:23px;border-radius:50%;background:#dfe9d1;color:var(--ink);font-variant-numeric:tabular-nums;text-align:center}
.slot.active,#tools [aria-pressed=true],#chains{color:white;background:var(--green);border-color:var(--green)}
.active b,#queue[aria-pressed=true]{background:var(--sun);color:var(--ink)}
.bar,#tools,.hint,#summary,nav{flex-wrap:wrap}
#tools{margin-right:auto}
#generic{width:118px}
#chains{font-weight:700}
#field{margin:14px 0 10px;display:grid;grid-template-columns:22px repeat(9,minmax(0,1fr));grid-template-rows:22px repeat(5,minmax(0,1fr));aspect-ratio:1.93;padding:0 9px 9px 0;border-radius:14px;background:#315a43;box-shadow:0 4px 0 #234835;isolation:isolate}
#field>span{color:#eff8d6;text-align:center;font-size:12px;align-self:center}
#field button{position:relative;display:grid;place-content:center;border:0;border-radius:0;padding:0;min-height:0;background:#c3df90}
#field .shade{background:#aed17f}
#field button:hover{filter:none;background:#ffec95;box-shadow:inset 0 0 0 2px #246748}
#field button:empty:before,#field button:empty:after{content:"";position:absolute;bottom:21%;right:20%;width:4%;height:9%;border-radius:90% 0;background:#61904955;transform:rotate(17deg)}
#field button:empty:after{right:25%;height:7%;transform:rotate(-39deg)}
#field b{margin:auto;display:grid;place-items:center;width:clamp(18px,3vw,34px);aspect-ratio:1;border-radius:50%;background:#235944;color:white;border:2px solid #faffec;box-shadow:0 2px 0 #3f6a43}
#field .tool{background:#784327}
#field small{display:block;color:#153e2c;font-size:12px;max-width:7vw;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;margin-top:3px}
#field i{position:absolute;right:2px;top:2px;padding:0 4px;font-style:normal;font-size:11px;background:var(--sun);border-radius:6px}
.hint{min-height:48px;justify-content:space-between;color:#3c604b}
#target{max-width:200px}
#summary:not(:empty):before{content:"整链多选";color:#3c604b}
#summary button{border:0;border-left:5px solid #447052;background:#e0e8d7;text-align:left;overflow-wrap:anywhere}
#summary .loop{border-color:#a6652d}
#summary .wave{border-color:#a94350}
nav,#status{grid-column:1/-1}
nav{padding-top:14px;border-top:1px solid #cad4c0}
nav button{border:0;background:transparent;padding-inline:8px}
nav button:hover{background:#dce7cf}
#status{color:#446550;overflow-wrap:anywhere}
@media(max-width:920px){
  header{gap:10px}
  main{grid-template-columns:minmax(0,1fr);gap:12px;margin-top:12px}
  aside{padding:0;background:none;border:0}
  h2{display:none}
  #slots{grid-template-columns:repeat(4,minmax(0,1fr))}
  .slot button{min-height:42px}
  #field small{max-width:9vw}
}
@media(max-width:700px){
  header{padding:10px 12px;gap:8px}
  header .title{min-width:42%}
  .title svg{width:30px}
  .history{order:1}
  #table{order:2;width:calc(100% - 154px)}
  .pair{order:3;flex:auto}
  .pair button{flex:auto;white-space:nowrap}
  button,select{padding:6px 8px}
  main{width:calc(100% - 20px)}
  .slot button:first-child{padding:4px;gap:4px;font-size:12px}
  .slot button:last-child:not(:first-child){padding:3px}
  .slot b{width:17px;line-height:17px}
  .bar,#tools,#slots,.history{gap:4px}
  #field{margin-top:8px;grid-template-columns:15px repeat(9,minmax(0,1fr));grid-template-rows:17px repeat(5,minmax(0,1fr));padding:0 4px 4px 0;aspect-ratio:1.58;border-radius:8px}
  #field small{display:none}
  #field b{border-width:1px;font-size:12px}
  #field i{padding:0 2px;font-size:9px;right:0;top:0}
  .hint{font-size:13px;margin-bottom:8px}
}
@media(max-width:520px){
  #slots{grid-template-columns:repeat(2,minmax(0,1fr))}
  .slot button:first-child{font-size:13px;padding:6px;gap:6px}
  .slot button:last-child:not(:first-child){padding-inline:8px}
  #tools{width:100%}
  #tools button,.bar>button,#generic{flex:auto}
  #generic{width:100px}
  .bar button,#generic{font-size:13px;padding-inline:6px}
}`;

    function client() {
        'use strict';
        const $ = id => document.getElementById(id);
        const sdk = window.MaaPvz;
        const make = (tag, text = '') => {
            const el = document.createElement(tag);
            el.textContent = text;
            return el;
        };
        function button(label, click, title = label) {
            const el = make('button', label);
            el.title = title;
            el.setAttribute('aria-label', title);
            el.onclick = click;
            return el;
        }
        function pressed(el, active) {
            el.setAttribute('aria-pressed', String(active));
        }
        function run(action, args) {
            sdk.run(action, args).catch(error => { $('status').textContent = error.message; });
        }
        const open = id => run('open', { id });
        let state;
        let queue = false;
        $('table').onchange = e => run('table', { index: Number(e.target.value) });
        $('target').onchange = e => run('target', { slot: state.armed, index: Number(e.target.value) });
        $('normal').onclick = () => run('board', { boss: false });
        $('boss').onclick = () => run('board', { boss: true });
        $('world').onclick = () => open('world');
        $('chains').onclick = () => open('chains');
        $('undo').onclick = () => run('undo');
        $('redo').onclick = () => run('redo');
        $('queue').onclick = () => { queue = !queue; render(state); };
        $('generic').onchange = e => {
            const id = e.target.value;
            e.target.value = '';
            if (id) run('generic', { id });
        };
        document.addEventListener('keydown', e => {
            if (!state || e.target.tagName === 'SELECT' || e.altKey) return;
            if (e.ctrlKey || e.metaKey) {
                const k = e.key.toLowerCase();
                if (k !== 'z' && k !== 'y') return;
                e.preventDefault();
                if (k === 'y' || e.shiftKey) { if (state.canRedo) run('redo'); }
                else if (state.canUndo) run('undo');
            } else if (e.key === 'Escape') {
                if (queue) { queue = false; render(state); }
                else if (state.armed) run('arm', { slot: 0 });
            }
        });

        function arm(slot) {
            queue = false;
            run('arm', { slot: slot === state.armed ? 0 : slot });
        }
        function card({ slot, name, state: kind }) {
            const row = make('div');
            row.className = 'slot' + (!name ? ' empty' : state.armed === slot ? ' active' : '');
            const pick = () => run('pick', { slot });
            const label = (name || (kind === 'blocked' ? '重新选卡' : '添加植物')) +
                (name && kind === 'inherit' ? ' · 沿用' : '');
            const use = button('', name ? () => arm(slot) : pick, '槽位 ' + slot + ' ' + label);
            use.append(make('b', slot), make('span', label));
            if (name) pressed(use, state.armed === slot);
            row.append(use);
            if (name) row.append(button('换', pick, '更换槽位 ' + slot + ' 的植物'));
            return row;
        }
        function renderField() {
            const cells = [make('span')];
            state.board[0].forEach((_, col) => cells.push(make('span', col + 1)));
            state.board.forEach((line, row) => {
                cells.push(make('span', row + 1));
                line.forEach((items, col) => {
                    const coords = { row, col };
                    const title = (row + 1) + ' 行 ' + (col + 1) + ' 列 ' + items.map(x => x.name).join(' → ');
                    const inspect = () => {
                        if (items.length) run('queue', coords);
                        else $('status').textContent = '这个格子里还没有动作。';
                    };
                    const cell = button('', () => {
                        if (queue || (!state.armed && items.length)) inspect();
                        else if (state.armed) run('place', coords);
                        else $('status').textContent = '请先选择植物卡槽或落子工具。';
                    }, title);
                    cell.oncontextmenu = e => { e.preventDefault(); inspect(); };
                    if ((col + row) % 2) cell.className = 'shade';
                    if (items.length) {
                        const item = items[0];
                        const tool = item.slot > 8 || !item.slot;
                        const token = make('b', tool ? item.name.slice(0, 1) : item.slot);
                        if (tool) token.className = 'tool';
                        cell.append(token, make('small', item.name));
                        if (items.length > 1) cell.append(make('i', '+' + (items.length - 1)));
                    }
                    cells.push(cell);
                });
            });
            $('field').replaceChildren(...cells);
        }

        function render(next) {
            if (!next) return;
            state = next;
            const active = document.activeElement;
            const group = active?.closest('#field,#slots,#tools,#panels,#summary,#settings');
            const focusIndex = group && Array.from(group.querySelectorAll('button,select')).indexOf(active);
            $('name').textContent = state.name || '未命名作业集';
            $('world').textContent = (state.world || '选择世界') + ' ↗';
            $('status').textContent = state.status;
            $('table').replaceChildren(...state.tables.map(t => new Option(t.name, t.index)));
            $('table').value = state.table;
            pressed($('normal'), !state.boss);
            pressed($('boss'), state.boss);
            pressed($('queue'), queue);
            $('undo').disabled = !state.canUndo;
            $('redo').disabled = !state.canRedo;
            $('count').textContent = state.slots.filter(s => s.name).length + ' / ' + state.slots.length;
            $('slots').replaceChildren(...state.slots.map(card));
            $('settings').replaceChildren(...state.settings.map(field => {
                const label = make('label', field.name);
                const select = make('select');
                select.append(...field.options.map(o => new Option(o.name, o.value)));
                select.value = field.value;
                select.onchange = () => run('setting', { id: field.id, value: select.value });
                label.append(select);
                return label;
            }));
            $('generic').replaceChildren(new Option('添加动作', ''), ...state.generic.map(a => new Option(a.name, a.id)));
            $('tools').replaceChildren(...state.tools.map(({ slot, name }) => {
                const tool = button(name, () => arm(slot));
                pressed(tool, state.armed === slot);
                return tool;
            }));
            renderField();
            const armed = [...state.slots, ...state.tools].find(x => x.slot === state.armed);
            $('tip').textContent = queue ? '点击有动作的格子调整顺序，再点「格内顺序」退出。'
                : armed ? '已选 ' + armed.name + '，点击格子落子。' : '先选植物或工具，再点格子落子。';
            $('route').hidden = !armed || queue;
            if (armed) {
                $('target').replaceChildren(...state.targets.map(t => new Option(t.name, t.index)));
                $('target').value = armed.target;
            }
            $('summary').replaceChildren(...state.chains.map((c, chain) => {
                if (!c.steps.length) return null;
                const label = c.name + ' · ' + c.steps.length + ' 步' + (c.skipped ? '（跳过）' : '');
                const item = button(label, () => {
                    const selection = c.steps.map((_, step) => ({ chain, step }));
                    run('multi', { selection });
                }, '整链多选 ' + label);
                item.className = c.type;
                return item;
            }).filter(Boolean));
            const links = state.panels.filter(p => !['chains', 'world', 'jobs'].includes(p.id));
            $('panels').replaceChildren(...links.map(p => button(p.name, () => open(p.id))),
                button('完整编辑器 ↗', () => sdk.native()));
            if (group) group.querySelectorAll('button,select')[focusIndex]?.focus({ preventScroll: true });
        }
        sdk.subscribe(render);
    }

    return {
        format: 'maapvz-ui', version: 2, name: '苗圃手册',
        description: '双色草坪、编号卡槽与落子工具，可直接在棋盘上编排。',
        html, css, js: '(' + client.toString() + ')();'
    };
}
