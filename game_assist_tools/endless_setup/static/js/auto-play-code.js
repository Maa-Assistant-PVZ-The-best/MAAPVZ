// 模型：GPT-6，思考强度：未知。两份脚本仍使用原有文本框，沿用作业的保存和校验流程。
(() => {
    'use strict';

    const byId = id => document.getElementById(id);
    const root = byId('advanced'), pick = byId('cardScript'), battle = byId('battleScript');
    const pickBox = byId('pickCode'), help = byId('scriptHelp');
    const indent = '    ';
    const wide = 710;
    const keywords = new Set('var let if else while func function return break continue true false null'.split(' '));
    let source = battle, context, entries, plants, activeLine, completion;

    // 模型：GPT-6，思考强度：未知。参考栏、补全和高亮共用同一份宿主接口表。
    function library() {
        const belt = context.gameplay === '传送带';
        const formation = context.gameplay === '坚不可摧';
        const selecting = source === pick;
        const deck = context.cards.map(c => c.plant).filter(p => p && p !== '任意');
        plants = [...new Set(selecting || context.pickScript || belt ? [...deck, ...context.plants] : deck)];
        const plant = JSON.stringify(plants[0] || '向日葵');
        const arg = !belt && (context.pickScript || !deck.length) ? 'slot(1)' : plant;
        const items = [];
        function add(signature, description, example) {
            items.push({name:signature.split('(')[0], signature, description, example});
        }

        if (selecting) {
            add('pick(槽位, 植物, 阶数)', '槽位从 1 开始，指定植物至少 1 阶', 'pick(1, ' + plant + ', 1);');
            add('info(植物)', '查询最高阶，未拥有时返回 0', 'info(' + plant + ')');
        } else {
            if (belt) add('ready(植物)', '检查来卡，按植物分别判断', 'ready(' + arg + ')');
            add('deploy(植物, 行, 列[, 毫秒])', belt ? '种下已送达的植物' : '自动等待可种，再放到指定格', 'deploy(' + arg + ', 3, 1);');
            if (formation) add('start()', '完成布阵后开始战斗', 'start();');
            add('bean(行, 列[, 毫秒])', '给指定格的植物喂能量豆', 'bean(3, 1);');
            add('shovel(行, 列[, 毫秒])', '铲除指定格的植物', 'shovel(3, 1);');
            add('wait(毫秒)', '等待一段时间', 'wait(500);');
            add('wait_ready(植物[, 超时])', belt ? '等指定植物送达' : '等到可以种植', 'wait_ready(' + arg + ');');
            if (!belt) add('wait_sun(数量[, 超时])', '等待阳光达到指定值', 'wait_sun(100);');
            add('wait_beans(数量[, 超时])', '等待能量豆达到指定值', 'wait_beans(1);');
            add('restart()', '重开后继续执行下一句', 'restart();');
            if (!belt) {
                add('slot(槽位)', '读取卡槽里的植物名，从 1 开始', 'slot(1)');
                add('slots()', '读取卡组中的植物名列表', 'slots()');
                add('slot_tier(槽位)', '读取指定阶数，未指定时为 0', 'slot_tier(1)');
                add('ready(植物)', '阳光足够且冷却完成时返回 1', 'ready(' + arg + ')');
            }
            add('cd(植物)', belt ? '未送达时返回 1' : '正在冷却时返回 1', 'cd(' + arg + ')');
            add('click(x, y[, 毫秒])', '点击屏幕坐标', 'click(640, 360);');
            add('swipe(x1, y1, x2, y2[, 毫秒])', '从起点滑到终点', 'swipe(500, 360, 700, 360, 200);');
            add('swipe_path(路径, 耗时, 停留)', '每段耗时和每点停留均用毫秒', 'swipe_path([[500, 360], [700, 360]], 200, [0, 0]);');
            add('cell_left(行, 列)', '格子左边界的横坐标', 'cell_left(3, 1)');
            add('cell_right(行, 列)', '格子右边界的横坐标', 'cell_right(3, 1)');
            add('cell_cy(行, 列)', '格子中心的纵坐标', 'cell_cy(3, 1)');
            add('log(内容)', '写入运行日志', 'log("已完成");');
            for (const [name, desc] of [['world','当前世界'], ['level','关卡编号'], ['mode','关卡难度'], ['beans','能量豆数量']]) {
                add(name, desc, name);
            }
            if (!belt) add('sun', '当前阳光数量', 'sun');
        }
        const test = selecting ? 'info(' + plant + ') > 0' : 'ready(' + arg + ')';
        const action = selecting ? 'pick(1, ' + plant + ', 1);' : 'deploy(' + arg + ', 3, 1);';
        add('if(条件)', selecting ? '拥有这株植物时才选卡' : belt ? '来卡后种植，可插入多条分支' : '可以种植时才执行', 'if (' + test + ') {\n    ' + action + '\n}');
        add('while(条件)', '重复执行一段操作', 'var i = 0;\nwhile (i < 3) {\n    i = i + 1;\n}');
        add('var', '声明变量', 'var i = 0;');
        add('func(参数)', '定义可复用的函数', 'func twice(n) {\n    return n * 2;\n}');
        return items;
    }

    // 模型：GPT-6，思考强度：未知。仅插入固定布局，所有作业内容均通过文本节点显示。
    function mount() {
        root.innerHTML = [
            '<div class="apc-top"><div role="tablist" aria-label="脚本阶段">',
            '<button type="button" role="tab" aria-controls="cardScript">选卡脚本</button>',
            '<button type="button" role="tab" aria-controls="battleScript">局内脚本</button></div>',
            '<button type="button" class="apc-find" title="查找 Ctrl+F">查找</button>',
            '<button type="button" class="apc-docs" aria-controls="apcRef">函数</button>',
            '<button type="button" class="apc-check" title="检查脚本语法">检查</button></div>',
            '<div class="apc-search" hidden><input type="search" placeholder="在当前脚本中查找" aria-label="查找脚本内容">',
            '<span aria-live="polite"></span><button type="button" title="上一处 Shift+Enter">↑</button>',
            '<button type="button" title="下一处 Enter">↓</button><button type="button" title="关闭查找 Esc">×</button></div>',
            '<div class="apc-body"><div class="apc-stage"><div class="apc-gutter" aria-hidden="true"></div>',
            '<div class="apc-page"><pre aria-hidden="true"></pre><span class="apc-width" aria-hidden="true"></span>',
            '<div class="apc-suggest" hidden></div></div></div>',
            '<aside id="apcRef"><input type="search" placeholder="搜索函数或用途，点击插入" aria-label="搜索函数或用途">',
            '<div class="apc-list"></div></aside></div>',
            '<div class="apc-error" role="alert" hidden></div>',
            '<div class="apc-status"><span class="apc-pos"></span><span class="apc-keys">Ctrl + 空格 补全　Ctrl + / 注释</span></div>'
        ].join('');
        root.classList.add('apc');
        pickBox.replaceChildren(pick);
        for (const el of [pick, battle]) {
            el.wrap = 'off';
            el.autocomplete = 'off';
            el.placeholder = '输入代码，或点「函数」插入示例';
            el.setAttribute('autocapitalize', 'off');
            el.setAttribute('aria-label', el === pick ? '选卡脚本' : '局内脚本');
        }
        root.querySelector('.apc-page').append(pickBox, battle);
        root.querySelector('.apc-status').append(help);
    }

    mount();
    const find = selector => root.querySelector(selector);
    const tabs = root.querySelectorAll('[role=tab]');
    const page = find('.apc-page'), gutter = find('.apc-gutter'), mirror = find('pre');
    const pos = find('.apc-pos'), error = find('.apc-error'), docs = find('.apc-docs');
    const suggestions = find('.apc-suggest'), measure = find('.apc-width');
    const ref = find('#apcRef'), filter = find('#apcRef input'), list = find('.apc-list');
    const search = find('.apc-search'), query = find('.apc-search input');
    const [prev, next, close] = search.querySelectorAll('button');

    function element(tag, text, className) {
        const el = document.createElement(tag);
        el.textContent = text;
        if (className) el.className = className;
        return el;
    }

    // 模型：GPT-6，思考强度：未知。文本框负责光标、选区、输入法和原生撤销，底层只读着色。
    function paint() {
        const builtin = new Set(entries.map(item => item.name));
        const tokens = /\/\*[\s\S]*?(?:\*\/|$)|\/\/[^\n]*|"(?:\\[\s\S]|[^"\\])*(?:"|$)|'(?:\\[\s\S]|[^'\\])*(?:'|$)|[\p{L}_][\p{L}\d_]*|\d+(?:\.\d+)?|&&|\|\||[=<>!]=?|[+*%/-]/gu;
        const lines = document.createDocumentFragment(), nums = document.createDocumentFragment();
        let line, index = 0, count = 0;
        function newline() {
            line = element('div', '');
            lines.append(line);
            nums.append(element('div', ++count));
        }
        function write(text, kind) {
            text.split('\n').forEach((part, i) => {
                if (i) newline();
                if (part) line.append(kind ? element('span', part, 'apc-' + kind) : part);
            });
        }
        const value = source.value;
        newline();
        for (const match of value.matchAll(tokens)) {
            const word = match[0];
            write(value.slice(index, match.index));
            const kind = word.startsWith('//') || word.startsWith('/*') ? 'comment'
                : /^['"]/.test(word) ? 'string' : /^\d/.test(word) || ['null','true','false'].includes(word) ? 'number'
                : keywords.has(word) || /^[+*%=<>!/&|-]/.test(word) ? 'keyword'
                : builtin.has(word) ? 'builtin' : '';
            write(word, kind);
            index = match.index + word.length;
        }
        write(value.slice(index));
        mirror.replaceChildren(lines);
        gutter.replaceChildren(nums);
        activeLine = -1;
        cursor();
        align();
    }

    function align() {
        mirror.scrollTop = gutter.scrollTop = source.scrollTop;
        mirror.scrollLeft = source.scrollLeft;
    }

    function cursor() {
        const caret = source.selectionDirection === 'backward' ? source.selectionStart : source.selectionEnd;
        const before = source.value.slice(0, caret);
        const row = before.split('\n').length - 1, column = caret - before.lastIndexOf('\n');
        pos.textContent = '行 ' + (row + 1) + '，列 ' + column;
        if (row === activeLine) return;
        for (const el of [gutter, mirror]) {
            el.children[activeLine]?.classList.remove('current');
            el.children[row]?.classList.add('current');
        }
        activeLine = row;
    }

    function selectRange(start, end) {
        source.setSelectionRange(start, end);
        cursor();
        const height = parseFloat(getComputedStyle(source).lineHeight);
        source.scrollTop = height * activeLine - source.clientHeight / 3;
        measure.textContent = source.value.slice(0, start).split('\n').pop();
        source.scrollLeft = measure.offsetWidth - source.clientWidth / 3;
        align();
    }

    function edit(text, start = source.selectionStart, end = source.selectionEnd) {
        dismiss();
        source.focus({preventScroll:true});
        source.setSelectionRange(start, end);
        // 先走浏览器的编辑命令以保留 Ctrl+Z 记录，旧内核不支持时补发 input。
        if (!document.execCommand?.('insertText', false, text)) {
            source.setRangeText(text, start, end, 'end');
            source.dispatchEvent(new Event('input', {bubbles:true}));
        }
    }

    function insert(text, start) {
        const line = source.value.slice(0, start).split('\n').pop();
        const prefix = line.match(/^\s*/)[0];
        const separate = /[;}]\s*$/.test(line) && /[;}]$/.test(text);
        edit((separate ? '\n' + prefix : '') + text.replaceAll('\n', '\n' + prefix), start);
    }

    function drawReference() {
        const word = filter.value.trim().toLowerCase();
        list.replaceChildren();
        for (const item of entries) {
            if (!(item.signature + item.description).toLowerCase().includes(word)) continue;
            const button = element('button', '');
            button.type = 'button';
            button.title = '插入示例\n' + item.example;
            button.append(element('code', item.signature), element('span', item.description));
            button.onclick = () => {
                insert(item.example, source.selectionStart);
                if (root.clientWidth < wide) toggleDocs(false);
            };
            list.append(button);
        }
        if (!list.childElementCount) list.append(element('p', '当前阶段没有匹配的函数'));
    }

    function toggleDocs(show) {
        docs.setAttribute('aria-expanded', String(show));
        ref.hidden = !show;
    }

    // 模型：GPT-6，思考强度：未知。函数栏切换为悬浮抽屉时收起一次，之后仍可手动展开。
    let wasWide = false;
    new ResizeObserver(([entry]) => {
        const width = entry.contentRect.width;
        if (!width) return;
        if (wasWide && width < wide) toggleDocs(false);
        wasWide = width >= wide;
        align();
    }).observe(root);

    function activate(el) {
        source = el;
        dismiss();
        pickBox.hidden = !context.pickScript;
        tabs[0].hidden = !context.pickScript;
        [pick, battle].forEach((area, i) => {
            tabs[i].setAttribute('aria-selected', String(el === area));
            area.hidden = el !== area;
        });
        help.hidden = el === pick;
        entries = library();
        filter.value = '';
        drawReference();
        paint();
        if (!search.hidden) locate(0);
    }

    // 模型：GPT-6，思考强度：未知。补全仅替换光标前缀，双引号或单引号内改为当前可用植物。
    function dismiss() {
        suggestions.hidden = true;
        completion = null;
    }

    function choose(index) {
        const count = suggestions.childElementCount;
        completion.index = (index + count) % count;
        const selected = suggestions.children[completion.index];
        suggestions.querySelector('.current')?.classList.remove('current');
        selected.classList.add('current');
        suggestions.scrollTop = Math.max(0, selected.offsetTop - selected.offsetHeight * 2);
    }

    function complete(force) {
        dismiss();
        if (source.selectionStart !== source.selectionEnd) return;
        const before = source.value.slice(0, source.selectionStart).split('\n').pop();
        const quote = before.match(/^(?:[^"'\/]|\/(?![*/])|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')*["']([^"']*)$/);
        const prefix = quote ? quote[1] : before.match(/[\p{L}_\d]*$/u)[0];
        if (!force && !prefix) return;
        let choices;
        if (quote) {
            choices = plants.filter(p => p.startsWith(prefix) && p !== prefix)
                .map(name => ({signature:name, example:name, description:'植物'}));
        } else {
            if (before.includes('//')) return;
            choices = entries.filter(item => item.name.startsWith(prefix));
        }
        if (!choices.length) return;
        completion = {start:source.selectionStart - prefix.length, choices};
        suggestions.replaceChildren();
        choices.forEach((item, i) => {
            const option = element('button', '');
            option.type = 'button';
            option.append(element('code', item.signature), element('span', item.description));
            option.onmousedown = e => e.preventDefault();
            option.onclick = () => insert(choices[i].example, completion.start);
            suggestions.append(option);
        });
        suggestions.hidden = false;
        measure.textContent = before;
        const height = parseFloat(getComputedStyle(source).lineHeight);
        const x = measure.offsetWidth + 12 - source.scrollLeft;
        const y = activeLine * height + 12 - source.scrollTop;
        const top = y + height + suggestions.offsetHeight > page.clientHeight ? y - suggestions.offsetHeight : y + height;
        suggestions.style.left = Math.max(0, Math.min(x, page.clientWidth - suggestions.offsetWidth)) + 'px';
        suggestions.style.top = Math.max(0, top) + 'px';
        choose(0);
    }

    function indentLines(comment, remove) {
        const {value, selectionStart:a, selectionEnd:b} = source;
        const start = value.slice(0, a).lastIndexOf('\n') + 1;
        const newline = value.indexOf('\n', a === b ? b : b - 1);
        const lines = value.slice(start, newline < 0 ? value.length : newline).split('\n');
        const uncomment = comment && lines.every(line => /^\s*\/\//.test(line));
        const changed = lines.map(line => {
            if (comment) return uncomment ? line.replace(/^(\s*)\/\/ ?/, '$1') : line.replace(/^(\s*)/, '$1// ');
            return remove ? line.replace(/^( {1,4}|\t)/, '') : indent + line;
        }).join('\n');
        const end = newline < 0 ? value.length : newline;
        edit(changed, start, end);
        if (a === b) {
            const caret = Math.max(start, a + changed.length - (end - start));
            source.setSelectionRange(caret, caret);
        } else source.setSelectionRange(start, start + changed.length);
        cursor();
    }

    function keydown(e) {
        if (e.isComposing || e.keyCode === 229) return;
        const key = e.key, mod = e.ctrlKey || e.metaKey;
        if (mod && key.toLowerCase() === 's') byId('save').click();
        else if (mod && key.toLowerCase() === 'f') openSearch();
        else if (mod && e.code === 'Space') complete(true);
        else if (mod && key === '/') indentLines(true);
        else if (completion && ['ArrowUp','ArrowDown'].includes(key)) choose(completion.index + (key === 'ArrowDown' ? 1 : -1));
        else if (completion && (key === 'Enter' || key === 'Tab')) insert(completion.choices[completion.index].example, completion.start);
        else if (key === 'Escape') {
            if (completion) dismiss();
            else if (!search.hidden) close.click();
            else docs.focus();
        } else if (key === 'Tab' && !mod && !e.altKey) {
            if (e.shiftKey || source.selectionStart !== source.selectionEnd) indentLines(false, e.shiftKey);
            else edit(indent);
        } else if (key === 'Enter' && !mod) {
            const line = source.value.slice(0, source.selectionStart).split('\n').pop();
            const leading = line.match(/^\s*/)[0], block = /{\s*$/.test(line);
            const nextLine = '\n' + leading + (block ? indent : '');
            const closeBlock = block && source.value[source.selectionEnd] === '}';
            const caret = source.selectionStart + nextLine.length;
            edit(closeBlock ? nextLine + '\n' + leading : nextLine);
            source.setSelectionRange(caret, caret);
            cursor();
        } else {
            if (!['Control','Shift','Alt','Meta'].includes(key)) dismiss();
            return;
        }
        e.preventDefault();
        e.stopPropagation();
    }

    // 模型：GPT-6，思考强度：未知。查找框获得焦点后原生选区可能不可见，在着色层标出命中范围。
    function highlightMatch(start, length) {
        if (!CSS.highlights) return;
        const range = new Range(), row = mirror.children[activeLine];
        const walker = document.createTreeWalker(row, NodeFilter.SHOW_TEXT);
        let offset = source.value.slice(0, start).split('\n').pop().length;
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            if (offset >= 0 && offset < node.length) range.setStart(node, offset);
            if (offset + length <= node.length) {
                range.setEnd(node, offset + length);
                CSS.highlights.set('apc-match', new Highlight(range));
                break;
            }
            offset -= node.length;
        }
    }

    function locate(direction) {
        CSS.highlights?.delete('apc-match');
        const matches = [], text = query.value;
        if (text) {
            let index = source.value.indexOf(text);
            while (index >= 0) {
                matches.push(index);
                index = source.value.indexOf(text, index + text.length);
            }
        }
        const count = matches.length;
        let n = matches.findIndex(offset => offset >= source.selectionStart);
        if (n < 0) n = count;
        if (direction < 0) n--;
        else if (direction > 0 && matches[n] === source.selectionStart) n++;
        if (count) {
            n = (n + count) % count;
            selectRange(matches[n], matches[n] + text.length);
            highlightMatch(matches[n], text.length);
        }
        find('.apc-search span').textContent = !text ? '' : count ? (n + 1) + ' / ' + count : '无匹配';
        prev.disabled = next.disabled = !count;
    }

    function openSearch() {
        dismiss();
        if (root.clientWidth < wide) toggleDocs(false);
        const selection = source.value.slice(source.selectionStart, source.selectionEnd);
        if (selection && !selection.includes('\n')) query.value = selection;
        search.hidden = false;
        query.focus();
        query.select();
        locate(0);
    }

    find('.apc-find').onclick = () => search.hidden ? openSearch() : close.click();
    find('.apc-check').onclick = () => document.dispatchEvent(new CustomEvent('auto-play-check'));
    docs.onclick = () => toggleDocs(ref.hidden);
    prev.onclick = () => locate(-1);
    next.onclick = () => locate(1);
    close.onclick = () => {
        search.hidden = true;
        CSS.highlights?.delete('apc-match');
        source.focus({preventScroll:true});
    };
    [query, filter].forEach(field => {
        field.oninput = e => {
            e.stopPropagation();
            if (field === query) locate(0);
            else drawReference();
        };
        field.onchange = e => e.stopPropagation();
        field.onkeydown = e => {
            if (e.key === 'Escape') {
                e.preventDefault();
                if (field === query) close.click();
                else { toggleDocs(false); source.focus(); }
            } else if (field === query && e.key === 'Enter' && !e.isComposing) {
                e.preventDefault();
                locate(e.shiftKey ? -1 : 1);
            }
        };
    });

    [pick, battle].forEach((area, i) => {
        tabs[i].onclick = () => {
            activate(area);
            source.focus({preventScroll:true});
        };
        area.addEventListener('keydown', keydown);
        area.addEventListener('scroll', () => {
            if (area !== source) return;
            align();
            dismiss();
        });
        area.addEventListener('blur', dismiss);
        area.addEventListener('pointerdown', dismiss);
        area.addEventListener('input', e => {
            if (area !== source) return;
            if (!search.hidden) close.click();
            report('');
            dismiss();
            paint();
            if (e.inputType === 'insertText' && !e.isComposing && e.data?.length === 1) complete(false);
        });
        area.addEventListener('compositionend', () => complete(false));
    });
    document.addEventListener('selectionchange', () => {
        if (!root.hidden && document.activeElement === source) cursor();
    });

    function sync(options) {
        const first = !context;
        context = {cards:[], plants:[], ...options};
        if (first) toggleDocs(root.clientWidth >= wide);
        report('');
        activate(options.pickScript ? source : battle);
    }

    // 模型：GPT-6，思考强度：未知。服务端先 strip 再解析，定位时把开头空行加回。
    function report(message) {
        error.hidden = !message;
        error.textContent = message;
        if (!message || !message.includes('脚本')) return;
        search.hidden = true;
        if (root.clientWidth < wide) toggleDocs(false);
        CSS.highlights?.delete('apc-match');
        activate(message.includes('选卡') && context.pickScript ? pick : battle);
        const line = message.match(/第\s*(\d+)\s*行/);
        if (!line) return;
        const value = source.value;
        const leading = value.match(/^\s*/)[0].split('\n').length - 1;
        const lines = value.split('\n'), row = Math.min(Number(line[1]) + leading - 1, lines.length - 1);
        const start = value.length - lines.slice(row).join('\n').length;
        error.textContent = message.replace(line[0], '第 ' + (row + 1) + ' 行');
        // 外层的检查请求在 finally 中才会恢复编辑区的焦点。
        queueMicrotask(() => {
            source.focus();
            selectRange(start, start + lines[row].length);
        });
    }

    window.AutoPlayCode = {sync, report};
})();
