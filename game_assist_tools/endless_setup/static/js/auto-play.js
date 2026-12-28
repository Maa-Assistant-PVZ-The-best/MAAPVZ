// 模型：GPT-6，思考强度：未知。普通关卡编辑原生 AutoPlay 作业，共用无尽的动作注册表和素材。
(() => {
    'use strict';
    const $ = id => document.getElementById(id);
    const api = '/auto-play/';
    const plantsByName = new Map();
    let focusBeforeModal, selectedStep = -1, insertAt = 0;
    const tools = jobBoardBuiltinActions();
    // 模型：GPT-6，思考强度：未知。只影响当前这局，重开后不回放前面的步骤。
    const restartHint = '清空场上布阵，重开同一关。进场后从下一步继续，不占打关次数。';
    // 模型：GPT-6，思考强度：未知。入口、难度与玩法互相独立，传送带和固定卡组不补卡。
    const startHint = '坚不可摧先布阵，再点「开始战斗」。省略这步时，最后一个动作结束后自动开始。';
    // 模型：GPT-6，思考强度：未知。同一段连续种植按植物分支，每条分支有自己的落点顺序。
    const beltHint = '随机来卡，哪种先来就先种哪种。每种植物单独编号，按编号试完落点就停用它。';
    // 模型：GPT-6，思考强度：未知。编号表示本卡的落点顺序，不预设家族加成后的冷却时长。
    const cooldownHint = '每种植物单独编号。一张卡在冷却时，其他卡能种就先种。';
    const readyHint = '同一张卡连种，自动等冷却。';
    const generic = new Map();
    const artifactImages = new Map();
    const actionFor = op => jobBoardActionById(op === 'bean' ? 'feed' : op);
    let catalog, job, code = '', source = '', active = 0, picker = -1;
    let baseline, undo = [], redo = [];
    const steps = () => job.battle.steps;
    const scripted = () => typeof job.battle?.script === 'string';
    const pickScript = () => typeof job.card_script === 'string';
    const locating = () => job.action === 'locate';
    // 模型：GPT-6，思考强度：未知。三目标作业使用活动关卡信息，同时保留选卡和棋盘编排。
    const memoryChallenge = () => job.action === 'memory_challenge';
    const memoryScene = () => job.level.scene === '回忆之旅';
    const activity = () => memoryScene() || job.level.scene === '时空秘境';
    // 模型：GPT-6，思考强度：未知。旧作业保留原字段，菜单和示例使用玩家熟悉的玩法名。
    const rule = (name = job.level.gameplay) => catalog.playRules[name];
    const playName = name => rule(name)?.name || name;
    const vases = () => rule()?.board === 'tapcell';
    const modeDrafts = new Map();
    const vaseActions = new Set(['time', 'ga:speed', 'click', 'swipe']);
    const vaseHint = '按顺序点棋盘上的罐子。每格点一次，可在「砸罐顺序」中插入等待。';
    const memoryActions = new Set(['time', 'sun', 'start', 'deploy_ready', 'ga:wave', 'ga:speed', 'ga:timed_wave', 'ga:bean']);
    const boardTools = () => memoryChallenge() || vases() ? [] : tools;
    const plantCount = () => steps().filter(s => s.op === 'deploy').length;
    const belt = () => rule()?.cards === 'belt';
    const fixed = () => rule()?.cards === 'fixed';
    const partial = () => rule()?.cards === 'partial';
    const formation = () => rule()?.board === 'formation';
    const canCool = () => !scripted() && !locating() && rule()?.board === 'cooldown';
    const multiCool = () => canCool() && job.battle.multi_cooldown === true;
    const branching = () => !scripted() && (belt() || multiCool());
    const supplied = i => belt() || fixed() || i < (job.level.locked_slots || 0);
    const any = () => ({plant:'任意'});
    const clone = obj => JSON.parse(JSON.stringify(obj));
    const changed = () => baseline !== JSON.stringify(job);
    // 模型：GPT-6，思考强度：未知。作业链草稿独立于棋盘，切换关卡、保存单关都保留编排。
    let chain = [];
    const chainChanged = () => chain.length !== catalog.chain.length ||
        chain.some((row, i) => row.code !== catalog.chain[i].code || row.count !== catalog.chain[i].count);

    function el(tag, text, cls) {
        const node = document.createElement(tag);
        if (text != null) node.textContent = text;
        if (cls) node.className = cls;
        return node;
    }

    function button(text, tip, run) {
        const b = el('button', text);
        b.type = 'button';
        b.title = tip;
        b.setAttribute('aria-label', tip);
        b.onclick = run;
        return b;
    }

    function picture(src) {
        const img = el('img');
        img.alt = '';
        img.loading = 'lazy';
        img.src = '/' + src;
        img.onerror = () => img.remove();
        return img;
    }

    function plantArt(name) {
        const art = plantsByName.get(name)?.img;
        return art ? picture(art) : el('b', name.slice(0, 2));
    }

    function message(text, error = false) {
        $('notice').textContent = text;
        $('notice').classList.toggle('error', error);
        if (error) $('notice').scrollIntoView({block:'nearest'});
    }

    // 模型：GPT-6，思考强度：未知。沿用无尽弹窗的显隐标志与快捷键拦截。
    function enterModal(target) {
        focusBeforeModal = document.activeElement;
        $('editor').inert = true;
        hideTooltip();
        target.focus({preventScroll:true});
    }

    function leaveModal() {
        $('append').hidden = true;
        jobClosePicker();
        jobCloseWorldPicker();
        $('jobBlockEditor').classList.remove('open');
        $('jobPickModal').classList.remove('jp-open');
        $('editor').inert = false;
        handleMouseLeave();
        if (focusBeforeModal?.isConnected) focusBeforeModal.focus({preventScroll:true});
    }

    function ask(text, run) {
        $('confirm').hidden = false;
        $('editor').inert = true;
        $('save').disabled = true;
        $('confirm').querySelector('span').textContent = text;
        $('proceed').onclick = () => { $('cancel').click(); run(); };
        $('confirm').scrollIntoView({block:'nearest'});
        $('cancel').focus({preventScroll:true});
    }

    async function request(url, data) {
        const response = await fetch(api + url, data === undefined ? {} : {
            method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.msg || '读取失败，请重新启动编辑任务。');
        return result;
    }

    async function busy(fn) {
        $('editor').inert = true;
        $('save').disabled = true;
        try {
            await fn();
        } catch (err) {
            message(err.message, true);
        } finally {
            $('editor').inert = false;
            $('save').disabled = !job;
        }
    }

    function updateState() {
        $('state').textContent = changed() ? '有未保存的修改' :
            (code && code === catalog.current ? '当前作业 · 已保存' : '尚未设为当前');
        $('undo').disabled = $('seqUndo').disabled = !undo.length;
        $('redo').disabled = $('seqRedo').disabled = !redo.length;
        $('remove').disabled = !code;
        $('copy').disabled = !code;
    }

    function library() {
        // 模型：GPT-6，思考强度：未知。按玩法命名，支持在作业列表直接搜「传送带」等关键词。
        const choices = [...catalog.jobs];
        for (const [key, example] of Object.entries(catalog.examples)) {
            if (key === 'memory1') {
                choices.push({code:'@memory1', name:'回忆之旅普通第 1 天 · 三目标全开'});
                continue;
            }
            const {world, level, gameplay} = example.level;
            const label = key === 'simple' ? '棋盘编排' : key === 'script' ? '高级脚本' : playName(gameplay);
            choices.push({code:'@' + key, name:world + '第 ' + level + ' 关 · ' + label});
        }
        $('jobPickLabel').textContent = choices.find(item => item.code === source)?.name || '未保存的作业';
        const list = $('jpBody');
        const query = $('jpSearch').value.trim().toLowerCase();
        list.replaceChildren();
        for (const {code:id, name} of choices) {
            const example = id.startsWith('@');
            const label = example ? '示例' : id === catalog.current ? '当前作业' : '本机作业';
            if (!(label + name).toLowerCase().includes(query)) continue;
            const entry = button('', '打开' + name, () => {
                leaveModal();
                switchTo(() => open(id));
            });
            entry.className = 'jp-item' + (id === source ? ' jp-item-on' : '');
            entry.append(el('span', name, 'jp-item-name'), el('span', label, 'jp-item-cur'));
            list.append(entry);
        }
        if (!list.childElementCount) list.append(el('p', '没有匹配的作业', 'jp-empty'));
    }

    // 模型：GPT-6，思考强度：未知。只有可开战且已保存的作业才能加入作业链。
    const playable = item => item?.level?.world && !item.locate;
    function chainLevel(item) {
        if (item?.locate) return '仅定位';
        if (!playable(item)) return '作业已失效';
        const {world, scene, level, mode} = item.level;
        const unit = scene && scene !== '世界地图' ? '天' : '关';
        return world + ' · ' + mode + '第 ' + level + ' ' + unit;
    }

    function chainChoices() {
        const select = $('chainJob');
        select.replaceChildren();
        for (const item of catalog.jobs) {
            const label = (item.code === code ? '正在编辑 · ' : '') + item.name + '（' + chainLevel(item) + '）';
            const option = new Option(label, item.code);
            option.disabled = !playable(item);
            select.add(option);
            if (item.code === code && !option.disabled) option.selected = true;
        }
        $('chainAdd').disabled = select.disabled = !catalog.jobs.some(playable);
        if (select.disabled) select.add(new Option('请先保存一份战斗作业', '', true, true), 0);
        drawChain();
    }

    // 模型：GPT-6，思考强度：未知。局数输入期间只更新汇总，避免丢失输入焦点。
    function chainStatus() {
        const dirty = chainChanged();
        const missing = $('chainRows').querySelector('.chain-missing');
        const invalid = $('chainRows').querySelector('input:invalid');
        const total = chain.reduce((sum, item) => sum + item.count, 0);
        const stats = chain.length + ' 项 · ' + total + ' 局';
        const error = (!dirty && catalog.chainError) || (missing && '请先移除链中已失效或仅定位的作业。') ||
            (invalid && '每项局数请填 1 至 99 的整数。');
        $('jobChainSummary').textContent = dirty ? '未保存 · ' + (error ? '待修正' : total + ' 局') :
            error ? '待修正' : chain.length ? stats : '连续打关';
        $('chainState').textContent = error || (dirty ? '未保存 · ' + stats : chain.length ? '已保存 · ' + stats :
            $('chainAdd').disabled ? '先在下方保存作业。仅定位的作业不能连打。' : '选一份作业加入，可重复添加、分别设置局数。');
        $('chainState').classList.toggle('error', Boolean(error));
        $('chainSave').disabled = !!(missing || invalid) || (!dirty && !catalog.chainError);
    }

    // 模型：GPT-6，思考强度：未知。与棋盘顺序编辑共用按对象引用移动的规则，重复作业各自独立。
    function drawChain() {
        const list = $('chainRows');
        list.replaceChildren();
        chain.forEach((row, index) => {
            const item = catalog.jobs.find(j => j.code === row.code);
            const li = el('li');
            const name = el('div', null, 'chain-name');
            name.append(el('b', item?.name || '找不到这份作业'), el('span', chainLevel(item), 'tip'));
            if (!playable(item)) li.className = 'chain-missing';
            const count = el('input');
            Object.assign(count, {type:'number', min:'1', max:'99', required:true, inputMode:'numeric', value:row.count ?? ''});
            const prefix = '第 ' + (index + 1) + ' 项';
            count.setAttribute('aria-label', prefix + '打关次数');
            count.oninput = () => {
                row.count = count.value === '' ? null : count.valueAsNumber;
                chainStatus();
            };
            const times = el('label', '打');
            times.append(count, '局');
            const move = delta => jobApplyDrop({which:'once', step:row},
                {which:'once', step:chain[index + delta], after:delta > 0},
                {steps:chain, commit(ordered) {
                    chain = ordered;
                    drawChain();
                    const buttons = list.children[index + delta].querySelectorAll('button');
                    const target = buttons[delta < 0 ? 0 : 1];
                    (target.disabled ? buttons[delta < 0 ? 1 : 0] : target).focus();
                }});
            const up = button('↑', '上移' + prefix, () => move(-1));
            const down = button('↓', '下移' + prefix, () => move(1));
            up.className = down.className = 'btn';
            up.disabled = index === 0;
            down.disabled = index === chain.length - 1;
            const remove = button('移除', '移除' + prefix, () => {
                chain.splice(index, 1);
                drawChain();
            });
            remove.className = 'btn btn-danger';
            li.append(el('strong', index + 1), name, times, up, down, remove);
            list.append(li);
        });
        chainStatus();
    }

    // 模型：GPT-6，思考强度：未知。普通保存跟进服务端链，已有本地草稿时只同步明确删除的作业。
    function syncCatalog(result, removed) {
        const keepDraft = chainChanged();
        Object.assign(catalog, result);
        chain = keepDraft ? chain.filter(row => row.code !== removed) : clone(catalog.chain);
    }

    function saveChain() {
        const persist = () => busy(async () => {
            const result = await request('chain', {chain});
            Object.assign(catalog, result);
            chain = clone(result.chain);
            chainChoices();
            library();
            updateState();
            message(changed() ? '已保存作业链。下方单份作业的修改仍需单独保存。' :
                chain.length ? '已保存作业链。回到 MaaPVZ，选择「运行作业链」。' : '已清空作业链，单份作业仍保留。');
        });
        if (catalog.chainError && !catalog.chain.length) ask('原作业链无法读取，确定用这次的编排覆盖吗？', persist);
        else if (!chain.length) ask('确定清空已保存的作业链？单份作业仍会保留。', persist);
        else persist();
    }

    function setJob(raw, id = '', info = '', switching = false) {
        if (!switching) modeDrafts.clear();
        job = clone(raw);
        // 模型：GPT-6，思考强度：未知。示例名称便于在作业列表中识别。
        if (id === '@simple') job.name = '神秘埃及 · 第 1 关 · 向日葵与豌豆';
        if (id === '@script') job.name = '神秘埃及 · 第 1 关 · 高级脚本';
        source = id;
        code = id.startsWith('@') ? '' : id;
        if (!locating()) {
            job.level.gameplay ||= '常规';
            job.artifact ||= '';
            job.cards ||= [];
            while (job.cards.length < 8) job.cards.push(any());
            job.battle.steps ||= [];
            for (const step of job.battle.steps) {
                if (step.op === 'generic') step.params ||= {};
            }
        }
        baseline = JSON.stringify(job);
        undo = [];
        redo = [];
        active = locating() ? 0 : Math.max(0, job.cards.findIndex(c => c.plant !== '任意'));
        selectedStep = -1;
        $('jobsetPanel').hidden = false;
        $('undo').hidden = $('redo').hidden = locating();
        $('advanced').hidden = !scripted();
        $('colBoard').hidden = locating() || scripted();
        $('colSlots').hidden = locating() || pickScript();
        $('event').hidden = !locating();
        // 模型：GPT-6，思考强度：未知。所有入口由作者选择玩法，活动保留仅定位作为默认值。
        $('locatePlay').disabled = $('locatePlay').hidden = !activity();
        $('targetsField').hidden = locating() || !memoryScene();
        for (const field of ['artifactField', 'playHint']) $(field).hidden = locating();
        if (locating()) {
            $('gameplay').value = '仅定位';
            for (const field of ['cooldownField', 'lockedField']) $(field).hidden = true;
            for (const option of $('gameplay').options) option.disabled = false;
        }
        $('pickCode').hidden = !pickScript();
        $('cardScript').value = job.card_script || '';
        $('battleScript').value = job.battle?.script || '';
        $('title').value = job.name || '';
        $('scene').value = job.level.scene || '世界地图';
        $('world').replaceChildren();
        const choices = activity() ? catalog.eventWorlds[job.level.scene] : catalog.worlds;
        // 模型：GPT-6，思考强度：未知。地宫显示常用编号，作业保存游戏内的名称。
        const titles = {'地宫遗迹':'地宫 1 · 地宫遗迹', '地宫镇魂':'地宫 2 · 地宫镇魂', 'Z公司':'Z 公司大收购'};
        for (const w of choices) $('world').add(new Option(titles[w] || w, w));
        $('mapField').hidden = !activity() || choices.length === 1;
        $('worldToggle').hidden = activity();
        $('levelLabel').textContent = activity() ? '第几天' : '关卡';
        const first = activity() ? '普通' : '简单';
        $('mode').replaceChildren(new Option(first, first), new Option('困难', '困难'));
        $('world').value = job.level.world;
        $('level').value = job.level.level;
        $('mode').value = job.level.mode || '简单';
        $('action').value = 'time';
        fields();
        worldArt();
        library();
        // 模型：GPT-6，思考强度：未知。切换正在编辑的作业时，默认选中它的已保存版本。
        if (!switching) chainChoices();
        redraw();
        message(info);
    }

    // 模型：GPT-6，思考强度：未知。切换入口新建独立作业，避免将选卡脚本带进仅定位任务。
    function create(scene) {
        if (scene === '世界地图') {
            setJob({name:'我的普通关卡', level:{world:'神秘埃及', level:1, mode:'简单', gameplay:'常规'},
                // 模型：GPT-6，思考强度：未知。按作者实际填写顺序引导首次编排。
                cards:[], battle:{steps:[], multi_cooldown:true}}, '', '选关卡和玩法，点 ✎ 选植物和阶数，再点棋盘布阵。保存后可加入作业链。');
            return;
        }
        const world = catalog.eventWorlds[scene][0];
        setJob({name:world + ' · 普通第1天', action:'locate', level:{scene, world, level:1, mode:'普通'}},
            '', '选择天数、难度和玩法。选「仅定位」会停在开战前。');
    }

    function showDestination() {
        const {scene, world, mode, level} = job.level;
        const limit = activity() ? catalog.events[scene][world] : 200;
        $('level').max = limit ?? 99;
        if (!locating()) return;
        // 模型：GPT-6，思考强度：未知。只定位仍是默认行为，保存定位作业不会触发开战。
        $('memorySample').hidden = !(locating() && catalog.examples.memory1 &&
            scene === '回忆之旅' && mode === '普通' && level === 1);
        $('destination').textContent = world + ' · ' + mode + '第' + level + '天';
        $('route').textContent = '竞技 → ' + (scene === world ? scene : scene + ' → ' + world)
            + ' → ' + mode + '模式 → 第' + level + '天。'
            + (limit ? '当前支持第 1 至 ' + limit + ' 天。' : '请填地图上可见的关号，未核实总天数。');
    }

    function worldImage(name) {
        return JOB_WORLD_IMG[name] ? WORLD_IMG_DIR + JOB_WORLD_IMG[name] : api + 'world/' + encodeURIComponent(name);
    }

    function worldArt() {
        if (activity()) return;
        $('worldName').textContent = job.level.world;
        $('worldArt').src = worldImage(job.level.world);
    }

    function open(id) {
        if (id.startsWith('@')) {
            // 模型：GPT-6，思考强度：未知。普通示例同时提示玩家按练度调整。
            setJob(catalog.examples[id.slice(1)], id, id === '@simple' ?
                '点 ✎ 换植物或调阶，选中植物后点棋盘布阵。保存后在 MaaPVZ 选「运行当前作业」。' :
                '示例可直接修改。保存后在 MaaPVZ 选「运行当前作业」，填写打关次数。');
        } else {
            return busy(async () => {
                const {job:data} = await request('job?code=' + encodeURIComponent(id));
                // 模型：GPT-6，思考强度：未知。提示保留多份练度作业的方法。
                setJob(data, id, id === catalog.current ? '在 MaaPVZ 选「运行当前作业」。要保留不同练度，修改后点「另存为」。' :
                    '运行前点「保存并设为当前」。要保留原作业，修改后点「另存为」。');
            });
        }
    }

    function switchTo(run) {
        if (changed()) ask('放弃这次还没保存的修改？', run);
        else run();
    }

    function snapshot() {
        const {gameplay, locked_slots} = job.level;
        return {cards:clone(job.cards), steps:clone(steps()), active, gameplay, locked_slots, action:job.action,
            artifact:job.artifact, multi_cooldown:job.battle.multi_cooldown};
    }

    function edit(change, keepFields = false) {
        $('append').hidden = true;
        undo.push(snapshot());
        if (undo.length > 60) undo.shift();
        redo = [];
        change();
        message('');
        if (keepFields) {
            drawBoard();
            updateState();
        } else redraw();
    }

    // 模型：GPT-6，思考强度：未知。玩法草稿只还原卡组与步骤，关卡、神器和挑战选择仍随当前作业。
    function restoreMode(saved) {
        job.cards = saved.cards;
        job.battle.steps = saved.steps;
        if (saved.multi_cooldown === undefined) delete job.battle.multi_cooldown;
        else job.battle.multi_cooldown = saved.multi_cooldown;
        job.level.gameplay = saved.gameplay;
        if (saved.locked_slots) job.level.locked_slots = saved.locked_slots;
        else delete job.level.locked_slots;
        active = memoryChallenge() && typeof saved.active === 'string' ? 0 : saved.active;
        selectedStep = -1;
    }

    function travel(from, to) {
        if (!from.length) return;
        const current = snapshot(), saved = from.pop();
        to.push(current);
        if (current.gameplay !== saved.gameplay) modeDrafts.set(current.gameplay, current);
        if (saved.action) job.action = saved.action;
        job.artifact = saved.artifact;
        restoreMode(saved);
        $('append').hidden = true;
        redraw();
    }

    // 模型：GPT-6，思考强度：未知。切玩法时把不适用的动作和调阶一起纳入撤销记录。
    function switchGameplay(next) {
        // 模型：GPT-6，思考强度：未知。手动切换时保留名称、天数和难度，临时选回定位不清空棋盘。
        if (activity() && (locating() || next === '仅定位')) {
            const data = clone(job), prior = baseline;
            const locate = next === '仅定位';
            // 模型：GPT-6，思考强度：未知。即使将定位作业另存为，仍可切回本次编辑的棋盘草稿。
            const draft = !locate && !data.level.gameplay && modeDrafts.get(next);
            if (locate) {
                modeDrafts.set(job.level.gameplay, snapshot());
                data.action = 'locate';
            }
            else if (draft) data.action = draft.action;
            else if (memoryScene()) data.action = data.level.gameplay ? $('targets').value : 'memory_battle';
            else data.action = 'realm_battle';
            const previous = data.level.gameplay || next;
            if (!locate) {
                data.level.gameplay = previous;
                data.battle ||= {steps:[], multi_cooldown:true};
                data.cards ||= [];
            }
            setJob(data, source, locate ? '保存为仅定位作业时不保留棋盘。' : '请按关卡实际玩法填写植物和落点。', true);
            baseline = prior;
            if (draft) {
                restoreMode(clone(draft));
                redraw();
                message('已恢复「' + playName(next) + '」的卡组和步骤。保存、导出只写当前玩法。');
            }
            if (!locate && previous !== next) switchGameplay(next);
            updateState();
            return;
        }
        const target = rule(next);
        const smash = target.board === 'tapcell';
        const direct = ['belt','fixed'].includes(target.cards);
        $('gameplay').value = job.level.gameplay;
        if (scripted() && smash) return message('砸罐子请用棋盘编排。', true);
        if (pickScript() && target.cards !== 'select') return message('带选卡脚本的作业只能用正常关卡或坚不可摧。请新建棋盘作业。', true);
        const previous = job.level.gameplay;
        const draft = next !== previous && modeDrafts.get(next);
        if (draft) {
            edit(() => {
                modeDrafts.set(previous, snapshot());
                restoreMode(clone(draft));
            });
            message('已恢复「' + playName(next) + '」的卡组和步骤。保存、导出只写当前玩法。');
            return;
        }
        const kept = steps().filter(s => {
            if (s.op === 'tapcell') return smash;
            if (smash) return (s.op === 'wait' && !s.until) || s.op === 'click' || s.op === 'swipe' ||
                (s.op === 'generic' && s.action === 'speed');
            if (s.op === 'start') return target.board === 'formation';
            return target.cards !== 'belt' || !(s.until?.type === 'sun' || (s.op === 'generic' && s.action === 'form'));
        });
        const resets = job.cards.filter(c => direct && c.tier?.value);
        const apply = () => edit(() => {
            if (next !== previous) modeDrafts.set(previous, snapshot());
            job.level.gameplay = next;
            // 模型：GPT-6，思考强度：未知。切入部分锁卡不默认锁首槽。已有作业与草稿由原数据恢复。
            delete job.level.locked_slots;
            for (const card of resets) delete card.tier;
            if (smash) {
                job.cards = Array.from({length:8}, any);
                active = 0;
            }
            job.battle.steps = kept;
            selectedStep = -1;
        });
        const changes = [];
        if (smash && job.cards.some(c => c.plant !== '任意')) changes.push('清空预选卡组');
        if (resets.length) changes.push(resets.length + ' 张关卡提供的卡将保持原阶');
        if (kept.length < steps().length) changes.push('移除 ' + (steps().length - kept.length) + ' 步不适用的动作');
        if (changes.length) ask(changes.join('，') + '。继续切换吗？' +
            (next === previous ? '可以撤销。' : '本次编辑中切回原玩法可恢复。'), apply);
        else apply();
    }

    function drawGameplay() {
        const {gameplay, locked_slots:locked = 0} = job.level;
        $('gameplay').value = gameplay;
        for (const option of $('gameplay').options) {
            const spec = rule(option.value);
            option.disabled = option.hidden || (pickScript() && spec?.cards !== 'select')
                || (scripted() && spec?.board === 'tapcell');
        }
        $('lockedField').hidden = !partial();
        $('lockedField').textContent = '已锁 ' + locked + ' 张 · 自选 ' + (8 - locked) + ' 张';
        $('cooldownField').hidden = !canCool();
        $('multiCooldown').checked = multiCool();
        $('artifact').value = job.artifact;
        const art = artifactImages.get(job.artifact);
        if ($('artifactArt').dataset.name !== job.artifact) {
            $('artifactArt').dataset.name = job.artifact;
            $('artifactArt').replaceChildren(...(art ? [picture(art)] : []));
        }
        if (memoryScene()) $('targets').value = job.action;
        $('colSlots').hidden = vases() || pickScript();
        const orderName = vases() ? '砸罐顺序' : '种植顺序';
        $('orderLabel').textContent = $('seqTitle').textContent = $('seqToggle').lastElementChild.textContent = orderName;
        $('seqClose').setAttribute('aria-label', '关闭' + orderName);
        const hint = vases() ? vaseHint : belt() ? (scripted() ? '按脚本判断随机来卡并种植。' : beltHint) : formation() ? startHint :
            fixed() ? '按游戏中的顺序从第一槽开始填写。空槽留在末尾，进场时不会补卡。' :
            partial() ? '按游戏里给的顺序逐张点「锁定」，锁卡会排到最前面。' :
            pickScript() ? '有选卡脚本时可选择正常关卡或坚不可摧。' : '';
        $('playHint').textContent = hint + (multiCool() ? cooldownHint : canCool() ? '按步骤种植，自动等冷却和阳光。' : '');
        $('slotTitle').textContent = belt() ? '🪴 传送带植物' : fixed() ? '🪴 全锁卡' : partial() ? '🪴 部分锁卡' : '🪴 槽位植物';
        $('slotHelp').textContent = belt() || fixed() ? '保持原阶' : partial() ? '锁卡保持原阶，自选可调阶' : '点 ✎ 换卡或调阶';
        $('slotTip').textContent = belt() ? '只填写作业要用的植物，每种填一次。' :
            fixed() ? '卡槽编号要与局内一致。' : partial() ? '空槽可直接点「锁定」选卡。「任意」槽会自动补齐。' :
            '「任意」槽会在开战前自动补齐。';
        // 模型：GPT-6，思考强度：未知。单步也等冷却，只有多冷却会按植物分支调度。
        $('boardTip').textContent = vases() ? '点格子添加砸罐步骤，右键移除或查看。' : '选植物，再点格子。右键移除或查看步骤。' +
            (belt() ? '来卡后自动种植。' : formation() ? '布阵后再开战。' : readyHint);
        $('scriptHelp').textContent = formation() ? '布阵后用 start(); 开始战斗' :
            belt() ? 'ready("豌豆射手") 判断来卡，deploy 按行列种植' : 'slot 读取卡槽，deploy 按行列种植';
        $('orderMode').textContent = vases() ? '按序砸罐' : belt() ? '随机来卡 · 多分支' : multiCool() ? '多冷却 · 每种植物一行' : '按步骤执行';
        $('orderTip').textContent = branching() ?
            (belt() ? beltHint : readyHint + '不同卡各等各的，同时能种时按原步骤优先。') + '插入其他动作可分组。' :
            formation() || vases() ? hint : '按顺序种植。卡没亮或阳光不够会自动等，不用插入等待。';
        $('readyLabel').textContent = belt() ? '等植物到达' : '等植物就绪';
        for (const option of $('action').options) {
            const key = option.value;
            // 模型：GPT-6，思考强度：未知。三目标同时约束快捷按钮和插入菜单，捡豆不会使用能量豆。
            const blocked = (vases() && !vaseActions.has(key)) || (memoryChallenge() && !memoryActions.has(key)) ||
                (key === 'start' && !formation()) || (belt() && (key === 'sun' || key === 'ga:form'));
            option.disabled = option.hidden = blocked;
            if (key === 'deploy_ready') option.textContent = $('readyLabel').textContent;
            const quick = $('generalActions').querySelector('[data-add="' + key + '"]');
            if (quick) quick.hidden = blocked || (key === 'deploy_ready' && !belt());
        }
    }

    function tierText(card) {
        const t = card.tier;
        if (!t?.value) return '保持原阶';
        const comparison = {'==':'', '>=':'至少 ', '<=':'至多 ', '>':'高于 ', '<':'低于 '};
        return (comparison[t.op || '>='] ?? t.op) + t.value + ' 阶';
    }

    function chooseSlot(i) {
        if (job.cards[i].plant === '任意' || scripted()) return showPicker(i);
        active = i;
        drawSlots();
    }

    // 模型：GPT-6，思考强度：未知。只有在选卡页能自由选择的卡可调阶或设为任意。
    function slotLabel(i) {
        const name = job.cards[i].plant;
        const prefix = belt() ? '卡' : fixed() || partial() ? (supplied(i) ? '锁定 ' : '自选 ') : '槽';
        return prefix + (i + 1) + ': ' + (supplied(i) && name === '任意' ? '未填' : name);
    }

    // 模型：GPT-6，思考强度：未知。游戏把指定卡紧排在最前。锁入时排到锁卡末尾，解锁时成为第一张自选。
    // 这里和选卡合成一次 edit，撤销会同时恢复卡序、调阶、当前选择和切换形态的槽号。
    function moveLock(i) {
        const count = job.level.locked_slots || 0;
        const unlock = i < count;
        const dest = unlock ? count - 1 : count;
        const order = job.cards.map((_, n) => n);
        order.splice(i, 1);
        order.splice(dest, 0, i);
        job.cards = order.map(n => job.cards[n]);
        if (!unlock) delete job.cards[dest].tier;
        if (typeof active === 'number') active = order.indexOf(active);
        for (const step of steps()) {
            if (step.op !== 'generic' || step.action !== 'form') continue;
            const slot = step.params.slot ?? 1;
            step.params.slot = order.indexOf(slot - 1) + 1;
        }
        const total = count + (unlock ? -1 : 1);
        if (total) job.level.locked_slots = total;
        else delete job.level.locked_slots;
        return dest;
    }

    function toggleLock(i) {
        if (job.cards[i].plant === '任意') return showPicker(i, true);
        const reset = !supplied(i) && job.cards[i].tier?.value;
        let dest;
        edit(() => { dest = moveLock(i); });
        $('jobSlots').children[dest].querySelector('[data-act=lock]').focus({preventScroll:true});
        if (reset) message('锁定后保持游戏原阶。可撤销以恢复调阶设置。');
        if (dest !== i && (scripted() || steps().some(s => ['click', 'swipe'].includes(s.op)))) {
            message('卡槽顺序已变化，请核对脚本或坐标操作中的槽位。');
        }
    }

    function drawSlots() {
        const slots = $('jobSlots');
        slots.replaceChildren();
        if (vases()) {
            $('hint').textContent = '点格子砸罐子';
            return;
        }
        job.cards.forEach((card, i) => {
            const empty = card.plant === '任意';
            const name = slotLabel(i);
            const locked = supplied(i) && !belt();
            const item = el('div', null, active === i && !scripted() ? 'job-slot-armed' : '');
            item.dataset.slot = i + 1;
            if (locked && (!empty || !fixed())) item.classList.add('given-card');
            const arm = button('', name, () => chooseSlot(i));
            const frame = el('span', null, 'slot-frame');
            frame.append(picture(jobCardBgPath(jobPlantRare(plantsByName.get(card.plant)))));
            if (!empty) frame.append(plantArt(card.plant));
            arm.append(frame, el('span', name, 'slot-name'));
            arm.setAttribute('aria-pressed', String(active === i && !scripted()));
            const label = locked ? (empty ? '填锁卡' : '换卡') : empty ? '选植物' : belt() ? '换植物' : tierText(card);
            const pick = button(label + ' ✎', name + (supplied(i) ? '，填写植物' : '，换卡或调阶'), () => showPicker(i));
            pick.dataset.act = 'pick';
            item.append(arm, pick);
            if (partial()) {
                const full = !locked && job.level.locked_slots >= 7;
                const tip = full ? '至少留一个自选槽。如需全部锁定，请选「全锁卡」。' :
                    empty ? '选择并锁定植物' : (locked ? '解锁' : '锁定') + card.plant;
                const lock = button(locked ? '解锁' : '锁定', tip, () => toggleLock(i));
                lock.dataset.act = 'lock';
                lock.disabled = full;
                lock.setAttribute('aria-pressed', String(locked));
                item.append(lock);
            }
            slots.append(item);
        });
        $('tools').replaceChildren();
        $('tools').hidden = scripted() || memoryChallenge();
        if (scripted()) return;
        for (const tool of boardTools()) {
            const b = button(tool.name, tool.desc, () => {
                active = tool.id === 'feed' ? 'bean' : tool.id;
                drawSlots();
            });
            b.prepend(picture(jobBoardActionImg(tool)));
            b.className = 'btn';
            b.setAttribute('aria-pressed', String(typeof active === 'string' && actionFor(active) === tool));
            $('tools').append(b);
        }
        const label = typeof active === 'number' ? job.cards[active].plant : actionFor(active).name;
        $('hint').textContent = label === '任意' ? '请先选一株植物' : '已选「' + label + '」';
    }

    function showPicker(i, lockAfterPick = false) {
        picker = i;
        const card = job.cards[i];
        const given = lockAfterPick || supplied(i);
        $('slotLabel').textContent = lockAfterPick ? '选择第 ' + ((job.level.locked_slots || 0) + 1) + ' 张锁卡' : slotLabel(i);
        // 模型：GPT-6，思考强度：未知。空槽点锁定后只有真正选到植物才算锁卡，取消不改草稿。
        $('applyTier').hidden = $('tierOp').hidden = $('tier').hidden = given;
        // 模型：GPT-6，思考强度：未知。选卡时按卡槽状态解释阶数如何生效。
        $('tierHint').textContent = given ? '关卡提供的植物保持原阶。' : card.plant === '任意' ?
            '先选阶数再点植物，默认保持原阶。' : '先选阶数再点植物。只改阶数请点「更新阶数」。';
        $('any').textContent = given ? '清空' : '设为任意';
        $('tierOp').value = card.tier?.op || '>=';
        $('tier').value = card.tier?.value || 0;
        $('applyTier').disabled = $('any').disabled = card.plant === '任意';
        setStatus('');
        // 仅向无尽选卡器提供查重快照，写入由普通关作业自己的 assign 完成。
        jobTables[0] = {slots:['', ...job.cards.map(c => c.plant)]};
        jobOpenPicker(i + 1, name => assign(name, lockAfterPick));
        $('plantGrid').scrollTop = 0;
        enterModal(matchMedia('(pointer: coarse)').matches ? $('plantPickerClose') : $('plantSearch'));
    }

    function assign(name, lockAfterPick = false) {
        const old = job.cards[picker].plant;
        const refs = steps().filter(s => s.plant === old || s.until?.plant === old);
        if (name === '任意' && refs.length) {
            setStatus('先移除引用「' + old + '」的操作，或直接换成另一株植物。');
            return;
        }
        const value = supplied(picker) || lockAfterPick ? 0 : Number($('tier').value);
        const op = $('tierOp').value;
        if (name !== '任意' && ((op === '>' && value === 5) || (op === '<' && value === 1))) {
            setStatus('可选阶数为 1 到 5 阶，请调整阶数条件。');
            return;
        }
        leaveModal();
        edit(() => {
            const card = {plant:name};
            if (value && name !== '任意') card.tier = {op, value};
            job.cards[picker] = card;
            for (const step of refs) {
                if (step.plant === old) step.plant = name;
                if (step.until?.plant === old) step.until.plant = name;
            }
            active = picker;
            if (partial() && (lockAfterPick || (name === '任意' && supplied(picker)))) moveLock(picker);
        });
    }

    function append(step) {
        // 模型：GPT-6，思考强度：未知。限制的是种植动作总数，重复落在同一格也计数。
        if (memoryChallenge() && step.op === 'deploy' && plantCount() >= catalog.memoryPlantLimit) {
            return message('已达到 ' + catalog.memoryPlantLimit + ' 次种植上限，请先移除一个落点。', true);
        }
        if (step.cell) {
            const [r,c] = step.cell;
            jobLastDrop = {r:r-1, c:c-1, id:step.plant || actionFor(step.op).id};
        }
        const adding = !$('append').hidden;
        selectedStep = -1;
        edit(() => steps().splice(adding ? insertAt : steps().length, 0, step));
        if (adding) $('orders').querySelector('[data-step="' + insertAt + '"]')?.scrollIntoView({block:'nearest'});
    }

    function place(cell) {
        // 模型：GPT-6，思考强度：未知。沿用无尽「点击格子」注册项，后端按本关棋盘换算位置。
        if (vases()) return append({op:'tapcell', cell});
        if (typeof active === 'string') return append({op:active, cell});
        const plant = job.cards[active].plant;
        if (plant === '任意') return showPicker(active);
        append({op:'deploy', plant, cell});
    }

    // 模型：GPT-6，思考强度：未知。复用无尽通用动作的参数定义、数字控件和摘要。
    function loadActions(actions) {
        const group = el('optgroup');
        group.label = '无尽通用动作';
        const anchor = $('generalActions').querySelector('[data-add="restart"]');
        for (const spec of actions) {
            const key = 'ga:' + spec.id;
            generic.set(key, spec);
            group.append(new Option(spec.name, key));
            const b = el('button', '', 'gen-act');
            b.dataset.add = key;
            b.title = spec.id === 'artifact' ? '点击一次当前神器图标' : spec.desc;
            b.append(spec.img ? picture(spec.img) : el('span', spec.icon, 'ga-ico'), spec.name);
            anchor.before(b);
        }
        $('action').append(group);
    }

    function paramFields(target, spec, values, onEdit) {
        for (const p of jobActionParams(spec)) {
            const input = jobBuildParamControl(p, values?.[p.key] ?? p.def, {className:'m-param-inp'});
            input.required = true;
            input.name = p.key;
            if (onEdit) {
                const update = () => {
                    if (input.validity.valid && input.valueAsNumber !== (values[p.key] ?? p.def)) {
                        onEdit(values, p.key, input.valueAsNumber);
                    }
                };
                input.oninput = input.onchange = update;
            }
            const wrap = el('label', p.label + (p.suffix ? '（' + p.suffix.trim() + '）' : ''));
            wrap.append(input);
            target.append(wrap);
        }
    }

    function stepImage(s) {
        if (s.op === 'generic') {
            const spec = generic.get('ga:' + s.action);
            return spec.img ? picture(spec.img) : el('span', spec.icon);
        }
        if (s.op === 'deploy') return plantArt(s.plant);
        const tool = actionFor(s.op);
        return tool ? picture(jobBoardActionImg(tool)) : null;
    }

    // 模型：GPT-6，思考强度：未知。只为显示计算分支编号，保存、插入和拖拽仍用原始步骤索引。
    function branchNumbers() {
        if (!branching()) return [];
        const counts = new Map();
        return steps().map(s => {
            if (s.op !== 'deploy') {
                counts.clear();
                return null;
            }
            const n = (counts.get(s.plant) || 0) + 1;
            counts.set(s.plant, n);
            return n;
        });
    }

    function describe(s, compact = false) {
        if (s.op === 'restart') return '↻ 重开本局';
        if (s.op === 'start') return '▶ 开始战斗';
        if (s.op === 'generic') {
            const spec = generic.get('ga:' + s.action);
            return [spec.name, jobParamsSummary(spec, s.params)].filter(Boolean).join(' · ');
        }
        if (s.cell) {
            const action = s.op === 'tapcell' ? '砸罐子' : s.op === 'deploy' ? '种' + s.plant : actionFor(s.op).name;
            const suffix = multiCool() && s.try_next ? ' · 可跳过' : '';
            return (compact ? '' : action + ' · ') + s.cell[0] + ' 行 ' + s.cell[1] + ' 列' + suffix;
        }
        if (s.op === 'click') return '点击 (' + s.point.join(', ') + ')';
        if (s.op === 'swipe') return '滑动 ' + s.points.map(p => '(' + p.join(',') + ')').join(' → ');
        const u = s.until;
        if (!u) return '等待 ' + s.ms / 1000 + ' 秒';
        if (u.type === 'deploy_ready') return '等' + u.plant + (belt() ? '到达' : '就绪');
        if (u.type === 'image') return '等图片' + (u.absent ? '消失' : '出现') + ' · ' + u.template;
        return '等' + (u.type === 'sun' ? '阳光' : '能量豆') + ' ' + (u.op || '>=') + ' ' + u.value;
    }

    // 模型：GPT-6，思考强度：未知。步骤是唯一数据源，棋盘只投影其中带格子的位置。
    function drawBoard() {
        const cells = Array.from({length:rows}, () => Array.from({length:cols}, () => []));
        const numbers = branchNumbers();
        steps().forEach((s, i) => {
            if (!s.cell) return;
            const [r, c] = s.cell;
            const item = {step:numbers[i] || i+1, index:i, label:describe(s)};
            if (s.op === 'deploy') {
                item.id = s.plant;
                item.plant = plantsByName.get(s.plant) || {};
            } else {
                item.id = item.type = actionFor(s.op).id;
            }
            cells[r-1][c-1].push(item);
        });
        renderBoard('gridEarly', cells, false, (cell, row, col, items) => {
            const r = row + 1, c = col + 1;
            cell.tabIndex = 0;
            cell.setAttribute('role', 'button');
            cell.title = items.map(item => item.step + '. ' + item.label).join('\n');
            cell.setAttribute('aria-label', r + ' 行 ' + c + ' 列 ' + cell.title);
            cell.onclick = () => place([r,c]);
            cell.onkeydown = e => {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    cell.click();
                    if (!jobAnyModalOpen()) $('gridEarly').children[row * cols + col].focus({preventScroll:true});
                }
            };
            cell.oncontextmenu = e => {
                e.preventDefault();
                if (!items.length) return;
                if (items.length > 1 && !e.ctrlKey) return showOrder(items[0].index);
                edit(() => {
                    for (const {index} of items.slice().reverse()) steps().splice(index, 1);
                });
            };
        });
        jobLastDrop = null;
        // 模型：GPT-6，思考强度：未知。只预览最新连续种植段，不跨等待、重开等动作串联落点。
        const flow = $('plantFlow'), list = steps(), last = list.length - 1;
        const current = list[last];
        flow.replaceChildren();
        flow.hidden = !canCool() || current?.op !== 'deploy';
        if (flow.hidden) return;
        const lane = laneIndexes(last);
        const previous = list[lane[lane.length - 2] ?? last - 1];
        const spot = (step, named = true) => {
            const tag = el('span');
            if (named) tag.append(plantArt(step.plant), step.plant);
            tag.append(el('b', step.cell[0] + '行' + step.cell[1] + '列'));
            return tag;
        };
        if (previous?.op !== 'deploy') {
            flow.append(spot(current), multiCool() && current.try_next ? '卡亮、阳光够就试种' : '卡亮、阳光够就种');
        } else if (previous.plant === current.plant) {
            flow.append(spot(previous), multiCool() && previous.try_next ? '→ 卡亮就试下一格 →' : '→ 冷却好再种 →', spot(current, false));
        } else if (multiCool()) {
            // 新增另一种植物时，和前一种卡本组的第一个落点一起等就绪。
            const first = laneIndexes(last - 1)[0];
            flow.append(spot(list[first]), spot(current), '哪张能种就先种哪张');
        } else {
            flow.append(spot(previous), '→', spot(current), '按顺序等卡亮');
        }
    }

    // 模型：GPT-6，思考强度：未知。复用作业集的单次链样式与拖拽逻辑，保持原有 AutoPlay 步骤格式。
    function showOrder(index = -1, action) {
        selectedStep = index;
        $('append').hidden = true;
        $('jobBlockEditor').classList.add('open');
        enterModal($('seqClose'));
        drawOrders();
        $('orders').closest('.jb-scroll').scrollTop = 0;
        if (index >= 0) $('orders').querySelector('.jb-detail')?.scrollIntoView({block:'nearest'});
        if (action) showAction(action);
    }

    function showAction(type, at = steps().length) {
        insertAt = at;
        $('action').value = type;
        fields();
        $('actionError').textContent = '';
        $('insertAt').textContent = at === steps().length ? '添加到末尾' : '插入到第 ' + (at+1) + ' 步';
        $('append').hidden = false;
        $('action').focus({preventScroll:true});
        $('append').scrollIntoView({block:'nearest'});
    }

    // 模型：GPT-6，思考强度：未知。只在当前连续种植段内找同种植物，保留其他卡的先后优先级。
    function laneIndexes(i) {
        const list = steps(), indexes = [];
        if (!branching() || list[i]?.op !== 'deploy') return indexes;
        let start = i;
        while (list[start - 1]?.op === 'deploy') --start;
        for (let k = start; list[k]?.op === 'deploy'; ++k) {
            if (list[k].plant === list[i].plant) indexes.push(k);
        }
        return indexes;
    }

    function moveStep(sourceStep, target, after) {
        if (!sourceStep || !target || sourceStep === target) return;
        const all = steps();
        const lane = laneIndexes(all.indexOf(sourceStep));
        const local = lane.includes(all.indexOf(target));
        jobApplyDrop({which:'once', step:sourceStep}, {which:'once', step:target, after}, {
            steps:local ? lane.map(i => all[i]) : all,
            commit(ordered) {
                const result = local ? all.slice() : ordered;
                if (local) lane.forEach((i, n) => { result[i] = ordered[n]; });
                selectedStep = result.indexOf(sourceStep);
                edit(() => { job.battle.steps = result; });
            }
        });
    }

    function stepDetail(s, i) {
        const box = el('div', null, 'jb-detail');
        const line = el('div', null, 'jb-row');
        const lane = laneIndexes(i);
        const n = lane.indexOf(i);
        const before = steps()[lane.length ? lane[n-1] : i-1];
        const after = steps()[lane.length ? lane[n+1] : i+1];
        const prefix = lane.length ? '落点 ' + (n+1) + ' · ' : (i+1) + '. ';
        const prev = button('↑ 上移', '移到上一项之前', () => moveStep(s, before, false));
        const next = button('↓ 下移', '移到下一项之后', () => moveStep(s, after, true));
        prev.disabled = !before;
        next.disabled = !after;
        const duplicate = button('复制动作', '复制第 ' + (i+1) + ' 步', () => edit(() => {
            steps().splice(i+1, 0, clone(s));
            selectedStep = i+1;
        }));
        duplicate.disabled = s.op === 'start' ||
            (memoryChallenge() && s.op === 'deploy' && plantCount() >= catalog.memoryPlantLimit);
        const del = button('移除这步', '移除第 ' + (i+1) + ' 步', () => edit(() => {
            steps().splice(i, 1);
            selectedStep = -1;
        }));
        del.className = 'jb-red';
        line.append(el('b', prefix + describe(s)), prev, next, duplicate, del);
        box.append(line);
        if (s.op === 'restart') box.append(el('p', restartHint, 'jb-notice'));
        if (s.op === 'start') box.append(el('p', startHint, 'jb-notice'));
        const inputs = el('div', null, 'jb-fields');
        const controls = el('div', null, 'jb-row');
        // 模型：GPT-6，思考强度：未知。参数与坐标共用就地修改，保留当前输入框焦点。
        function updateField(obj, key, value) {
            edit(() => { obj[key] = value; }, true);
            line.firstChild.textContent = prefix + describe(s);
            const chip = box.previousElementSibling;
            chip.lastChild.textContent = describe(s, branching() && s.op === 'deploy');
            chip.title = '第 ' + (i+1) + ' 步，' + describe(s);
            chip.setAttribute('aria-label', chip.title);
        }
        function field(label, obj, key, fallback, min, max) {
            const wrap = el('label', label);
            const input = el('input');
            Object.assign(input, {type:'number', min, max, value:obj[key] ?? fallback, required:true});
            wrap.append(input);
            inputs.append(wrap);
            input.oninput = () => {
                if (!input.validity.valid || input.valueAsNumber === (obj[key] ?? fallback)) return;
                updateField(obj, key, input.valueAsNumber);
            };
        }
        if (s.op === 'generic') {
            paramFields(inputs, generic.get('ga:' + s.action), s.params, updateField);
        } else if (s.cell) {
            field('行', s.cell, 0, 1, 1, rows);
            field('列', s.cell, 1, 1, 1, cols);
        } else if (s.op === 'wait' && !s.until) field('等待时长（毫秒）', s, 'ms', 1000, 0, 3600000);
        else if (['sun','bean'].includes(s.until?.type)) {
            field(s.until.type === 'sun' ? '阳光数量' : '能量豆数量', s.until, 'value', 1, 0, 99999);
        } else if (s.op === 'click') {
            field('横坐标', s.point, 0, 640, 0, 1279);
            field('纵坐标', s.point, 1, 360, 0, 719);
        }
        const done = button('完成', '完成步骤编辑', () => {
            selectedStep = -1;
            drawOrders();
        });
        done.className = 'jb-main';
        controls.append(button('＋ 插入动作', '在这步后插入动作', () => showAction('time', i+1)), done);
        if (inputs.childElementCount) box.append(inputs);
        // 模型：GPT-6，思考强度：未知。普通和锁卡关可按落点决定失败后是否继续尝试下一格。
        if (s.op === 'deploy' && multiCool()) {
            const label = el('label', null, 'ap-try-next');
            const checkbox = el('input');
            Object.assign(checkbox, {id:'tryNext', type:'checkbox', checked:s.try_next === true});
            checkbox.onchange = () => updateField(s, 'try_next', checkbox.checked);
            label.append(checkbox, '种不上就试下一格');
            box.append(label);
        } else if (s.op === 'deploy' && belt()) {
            box.append(el('p', '每格只试一次。噬碑藤可以多排几个位置，试完就不再用。', 'jb-notice'));
        }
        box.append(controls);
        return box;
    }

    function drawOrders() {
        const items = steps(), box = $('orders');
        $('count').textContent = items.length + ' 步' + (memoryChallenge() && !vases() ?
            ' · 种植 ' + plantCount() + '/' + catalog.memoryPlantLimit : '');
        $('clear').disabled = !items.length;
        if (!$('jobBlockEditor').classList.contains('open')) return;
        $('summary').textContent = job.level.world + ' · 第 ' + job.level.level + (activity() ? ' 天 · ' : ' 关 · ') + $('gameplay').selectedOptions[0].text + ' · ' + $('count').textContent;
        box.replaceChildren();
        if (!items.length) box.append(el('p', vases() ? vaseHint : '回到棋盘种植物，或点「添加动作」插入等待、点击或滑动。', 'jb-empty'));
        // 模型：GPT-6，思考强度：未知。按连续种植段建行，等待、喂豆等独立动作留在段与段之间。
        const numbers = branchNumbers();
        const lanes = new Map();
        let moving, group;
        items.forEach((s, i) => {
            let row = box;
            if (numbers[i]) {
                if (!lanes.size) {
                    group = el('div', null, 'ap-branches');
                    box.append(group);
                }
                if (!lanes.has(s.plant)) {
                    const lane = el('div', null, 'ap-branch');
                    const title = el('div', null, 'ap-plant');
                    title.append(plantArt(s.plant), s.plant);
                    const line = el('div', null, 'jb-chips');
                    lane.append(title, line);
                    group.append(lane);
                    lanes.set(s.plant, line);
                }
                row = lanes.get(s.plant);
                if (numbers[i] > 1) row.append(el('span', '→', 'jb-icon'));
            } else {
                if (i && !lanes.size) box.append(el('span', '→', 'jb-icon'));
                lanes.clear();
            }
            const chip = button('', '第 ' + (i+1) + ' 步，' + describe(s), () => {
                selectedStep = selectedStep === i ? -1 : i;
                $('append').hidden = true;
                drawOrders();
                box.querySelector('.jb-detail')?.scrollIntoView({block:'nearest'});
            });
            chip.className = 'jb-chip';
            chip.dataset.step = i;
            if (s.op === 'restart' || s.op === 'start') chip.classList.add(s.op);
            chip.setAttribute('aria-pressed', String(selectedStep === i));
            chip.append(el('small', numbers[i] || i+1));
            const img = numbers[i] ? null : stepImage(s);
            if (img) chip.append(img);
            chip.append(describe(s, !!numbers[i]));
            chip.draggable = true;
            chip.ondragstart = e => {
                moving = s;
                e.dataTransfer.setData('text/plain', String(i));
                e.dataTransfer.effectAllowed = 'move';
            };
            chip.ondragend = () => { moving = null; };
            const after = e => e.clientX > chip.getBoundingClientRect().left + chip.offsetWidth / 2;
            chip.ondragover = e => {
                if (!moving) return;
                e.preventDefault();
                chip.dataset.drop = after(e) ? 'after' : 'before';
            };
            chip.ondragleave = () => { delete chip.dataset.drop; };
            chip.ondrop = e => {
                e.preventDefault();
                delete chip.dataset.drop;
                moveStep(moving, s, after(e));
            };
            row.append(chip);
            if (selectedStep === i) row.append(stepDetail(s, i));
        });
    }

    function fields() {
        const target = $('params');
        target.replaceChildren();
        function number(id, title, value, min, max, step = 1) {
            const input = el('input');
            Object.assign(input, {id, type:'number', min, max, step, value, required:true, title});
            input.setAttribute('aria-label', title);
            const label = el('label', title);
            label.append(input);
            target.append(label);
        }
        const action = $('action').value;
        // 模型：GPT-6，思考强度：未知。通用动作和原生等待按钮分开，捡豆与等能量豆不会混用。
        if (generic.has(action)) {
            const spec = generic.get(action);
            const desc = spec.id === 'artifact' ? '点击一次当前神器图标。需要选目标或拖动时，请另行编排点击或滑动。' : spec.desc;
            target.append(el('p', desc, 'jb-notice'));
            paramFields(target, spec);
        } else if (action === 'start') {
            target.append(el('p', startHint, 'jb-notice'));
        } else if (action === 'restart') {
            target.append(el('p', restartHint, 'jb-notice'));
        } else if (action === 'time') {
            number('n', '等待秒数', 5, 0.001, 600, 0.001);
        } else if (action === 'deploy_ready') {
            const select = el('select');
            select.id = 'waitPlant';
            select.setAttribute('aria-label', belt() ? '等待到达的植物' : '等待就绪的植物');
            for (const {plant} of job.cards) {
                if (plant !== '任意') select.add(new Option(plant, plant));
            }
            if (!select.length) select.add(new Option('先指定植物',''));
            target.append(select);
        } else if (action === 'sun' || action === 'bean') {
            number('n', '至少需要的数量', action === 'sun' ? 100 : 1, 1, action === 'sun' ? 99999 : 5);
        } else {
            number('x', '横坐标 0–1279', 640, 0, 1279);
            number('y', '纵坐标 0–719', 360, 0, 719);
            if (action === 'swipe') {
                number('endX', '终点横坐标', 920, 0, 1279);
                number('endY', '终点纵坐标', 360, 0, 719);
                number('ms', '滑动毫秒数', 300, 1, 60000);
            }
        }
    }

    function addAction(e) {
        e.preventDefault();
        const type = $('action').value;
        if (!$('action').selectedOptions.length || $('action').selectedOptions[0].disabled) return;
        const val = id => Number($(id).value);
        if (generic.has(type)) {
            const spec = generic.get(type);
            const params = jobApplyParamsToSeg({}, spec, Object.fromEntries(new FormData($('append'))));
            return append({op:'generic', action:spec.id, params});
        }
        if (type === 'start') {
            const before = steps().slice(0, insertAt).reverse().find(s => s.op === 'start' || s.op === 'restart');
            const after = steps().slice(insertAt).find(s => s.op === 'start' || s.op === 'restart');
            if (before?.op === 'start' || after?.op === 'start') {
                $('actionError').textContent = '这次布阵已有「开始战斗」，可拖动已有步骤调整位置。';
                return;
            }
            return append({op:'start'});
        }
        if (type === 'restart') return append({op:'restart'});
        if (type === 'time') return append({op:'wait', ms:Math.round(val('n') * 1000)});
        if (type === 'click') return append({op:'click', point:[val('x'),val('y')]});
        if (type === 'swipe') {
            return append({op:'swipe', points:[[val('x'),val('y')],[val('endX'),val('endY')]], segment_ms:[val('ms')]});
        }
        if (type === 'deploy_ready') {
            const plant = $('waitPlant').value;
            if (!plant) { $('actionError').textContent = '请先回到棋盘选择植物。'; return; }
            return append({op:'wait', until:{type, plant}});
        }
        append({op:'wait', until:{type, op:'>=', value:val('n')}});
    }

    function redraw() {
        showDestination();
        if (locating()) return updateState();
        drawGameplay();
        drawSlots();
        if (!scripted()) {
            drawBoard();
            drawOrders();
            if ($('action').value === 'deploy_ready' || !$('params').childElementCount) fields();
        }
        updateState();
    }

    function payload() {
        if (!$('level').reportValidity()) throw new Error('请填写正确的关卡号。');
        const data = clone(job);
        if (!data.name?.trim()) throw new Error('给作业取个名字，再保存或导出。');
        data.name = data.name.trim();
        if (locating()) {
            const {scene, world, mode, level} = data.level;
            return {name:data.name, action:'locate', level:{scene, world, mode, level}};
        }
        // 模型：GPT-6，思考强度：未知。保留用户在活动作业里选定的局外神器。
        if (!data.artifact) delete data.artifact;
        // 模型：GPT-6，思考强度：未知。保留草稿中的切换记录，输出只包含本玩法实际执行的选项。
        if (!canCool()) delete data.battle.multi_cooldown;
        for (const s of data.battle.steps) {
            if (!multiCool() || s.op !== 'deploy' || !s.try_next) delete s.try_next;
        }
        // 模型：GPT-6，思考强度：未知。空白只作界面占位，固定卡组不能因过滤空槽导致槽位错位。
        if (vases()) {
            data.cards = [];
            if (!data.battle.steps.some(s => s.op === 'tapcell')) throw new Error('请在棋盘上点选要砸的罐子。');
        } else if (fixed() || belt()) {
            const named = data.cards.filter(c => c.plant !== '任意');
            if (!named.length) throw new Error('请先填写' + (belt() ? '传送带可能出现的植物。' : '关卡指定的卡组。'));
            if (fixed() && data.cards.slice(0, named.length).some(c => c.plant === '任意')) {
                throw new Error('全锁卡请从槽 1 连续填写，中间不能留空。');
            }
            data.cards = named;
        } else if (partial() && !data.level.locked_slots) {
            throw new Error('请在卡槽点「锁定」选出关卡指定的植物。没有锁卡时请选择「正常关卡」。');
        }
        if (!$('advanced').hidden) {
            if (!data.battle.script?.trim()) throw new Error('战斗脚本不能为空。');
            if (!$('pickCode').hidden && !data.card_script?.trim()) throw new Error('选卡脚本不能为空。');
            delete data.battle.steps;
        } else if (!data.battle.steps.length) {
            throw new Error('请先在棋盘上添加一步操作。');
        }
        return data;
    }

    function save(asCopy, confirmed = false) {
        // 模型：GPT-6，思考强度：未知。仅定位不写棋盘，避免不小心用空棋盘覆盖已保存的作业。
        if (!confirmed && !asCopy && code && locating() && job.battle?.steps?.length) {
            return ask('保存为仅定位会清除这份作业的植物和步骤。要保留原作业，请取消后点「另存为」。确定覆盖吗？',
                () => save(false, true));
        }
        busy(async () => {
            const data = payload();
            if (asCopy && catalog.jobs.find(j => j.code === code)?.name === data.name) data.name += '（副本）';
            const result = await request('job', {code:asCopy ? '' : code, job:data});
            // 模型：GPT-6，思考强度：未知。另存后可直接把刚保存的练度版本加入链。
            syncCatalog(result);
            source = code = result.code;
            if (locating()) job = data;
            job.name = $('title').value = data.name;
            baseline = JSON.stringify(job);
            library();
            chainChoices();
            updateState();
            const tip = locating() ? '，仅定位一次。' : '，填写打关次数后启动。';
            message('已将「' + data.name + '」设为当前作业。回到 MaaPVZ 选「运行当前作业」' + tip);
        });
    }

    // 模型：GPT-6，思考强度：未知。文本导出走同一份校验后的作业，保留原 JSON 出口。
    function download(format) {
        busy(async () => {
            const data = payload();
            const checked = await request('check', {job:data, format});
            const plain = format === 'txt';
            if (plain && !checked.text) throw new Error('请重新运行「编辑作业」以更新文本导出服务。');
            const link = el('a');
            link.href = URL.createObjectURL(new Blob([plain ? checked.text : JSON.stringify(data, null, 2)],
                {type:plain ? 'text/plain;charset=utf-8' : 'application/json'}));
            link.download = data.name.replace(/[\\/:*?"<>|]/g, '_') + '.' + format;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 1000);
        });
    }

    function importFile(file) {
        busy(async () => {
            if (file.size > 2048 * 1024) throw new Error('请选择小于 2 MB 的普通关卡作业文件。');
            const text = (await file.text()).replace(/^\uFEFF/, '');
            let body = {text};
            if (!/\.txt$/i.test(file.name)) {
                try { body = {job:JSON.parse(text)}; }
                catch { throw new Error('请选择有效的 JSON 或 UTF-8 文本作业。'); }
            }
            const {job:data} = await request('check', body);
            if (!data.name) data.name = file.name.replace(/\.json$/i, '');
            setJob(data, '', '已导入，尚未保存。请检查所有操作，确认来源可信后再设为当前作业。');
        });
    }

    function bind() {
        // 模型：GPT-6，思考强度：未知。作业链可收起，保留选项、份数与顺序。
        $('jobChainBtn').onclick = () => {
            const panel = $('chainPanel');
            panel.hidden = !panel.hidden;
            $('jobChainBtn').setAttribute('aria-expanded', String(!panel.hidden));
        };
        $('chainAdd').onclick = () => {
            chain.push({code:$('chainJob').value, count:1});
            drawChain();
            $('chainRows').lastElementChild.scrollIntoView({block:'nearest'});
        };
        $('chainSave').onclick = saveChain;
        $('jobPickBtn').onclick = () => {
            $('jpSearch').value = '';
            library();
            $('jobPickModal').classList.add('jp-open');
            enterModal($('jpSearch'));
        };
        $('jpSearch').oninput = library;
        // 模型：GPT-6，思考强度：未知。沿用作业库的草稿确认、示例打开与保存流程。
        $('memorySample').onclick = () => switchTo(() => open('@memory1'));
        $('worldToggle').onclick = () => {
            jobWorldSel.main = job.level.world;
            jobOpenWorldPicker(name => {
                $('world').value = name;
                $('world').dispatchEvent(new Event('input', {bubbles:true}));
                leaveModal();
            }, worldImage);
            enterModal($('worldPickerClose'));
        };
        for (const id of ['jpClose','worldPickerClose','plantPickerClose','seqClose','seqDone']) {
            $(id).onclick = leaveModal;
        }
        for (const id of ['jobPickModal','worldPicker','plantPicker','jobBlockEditor']) {
            $(id).addEventListener('click', e => { if (e.target === $(id)) leaveModal(); });
        }
        $('seqToggle').onclick = $('editOrder').onclick = () => showOrder();
        $('jobBlockEditor').addEventListener('click', e => {
            if (!e.target.closest('button') || e.target.closest('#seqClose, #seqUndo, #seqRedo, .jb-red')) return;
            const invalid = $('orders').querySelector('input:invalid');
            if (invalid) {
                e.stopPropagation();
                invalid.reportValidity();
            }
        }, true);
        $('seqSave').onclick = () => { leaveModal(); save(false); };
        $('newAction').onclick = () => showAction('time');
        $('dismissAction').onclick = () => { $('append').hidden = true; };
        $('generalActions').onclick = e => {
            const add = e.target.closest('[data-add]');
            if (add && !add.hidden) showOrder(-1, add.dataset.add);
        };
        $('gameplay').onchange = () => switchGameplay($('gameplay').value);
        $('targets').onchange = () => edit(() => {
            job.action = $('targets').value;
            if (memoryChallenge() && typeof active === 'string') active = 0;
        });
        $('artifact').onchange = () => edit(() => { job.artifact = $('artifact').value; });
        $('multiCooldown').onchange = () => edit(() => { job.battle.multi_cooldown = $('multiCooldown').checked; });
        $('create').onclick = () => switchTo(() => create($('scene').value));
        $('scene').onchange = () => {
            const next = $('scene').value;
            $('scene').value = job.level.scene || '世界地图';
            switchTo(() => create(next));
        };
        $('import').onclick = () => switchTo(() => $('file').click());
        $('file').onchange = e => {
            const file = e.target.files[0];
            e.target.value = '';
            if (file) importFile(file);
        };
        $('export').onclick = () => download('json');
        $('exportText').onclick = () => download('txt');
        $('save').onclick = () => save(false);
        $('copy').onclick = () => save(true);
        // 模型：GPT-6，思考强度：未知。删除前明确告知对已保存作业链和当前草稿的影响。
        $('remove').onclick = () => {
            const listed = [...chain, ...catalog.chain].some(row => row.code === code);
            const warning = listed ? '作业链中所有引用这份作业的条目会一并移除。' : '';
            ask('确定从本机删除「' + catalog.jobs.find(j => j.code === code).name + '」？' + warning, () => busy(async () => {
                const result = await request('delete', {code});
                syncCatalog(result, code);
                setJob(catalog.examples.simple, '@simple', '已删除本机作业。' + (result.current ?
                    '当前运行的作业没有改变。' : '请重新选择并保存一份作业后再运行。'));
            }));
        };
        $('cancel').onclick = () => {
            $('confirm').hidden = true;
            $('editor').inert = false;
            $('save').disabled = false;
        };
        $('any').onclick = () => assign('任意');
        $('applyTier').onclick = () => assign(job.cards[picker].plant);
        $('plantSearch').oninput = jobRenderPlantGrid;
        $('undo').onclick = $('seqUndo').onclick = () => travel(undo, redo);
        $('redo').onclick = $('seqRedo').onclick = () => travel(redo, undo);
        $('clear').onclick = () => edit(() => { job.battle.steps = []; });
        $('action').onchange = () => { $('actionError').textContent = ''; fields(); };
        document.addEventListener('keydown', e => {
            if (!job || e.isComposing) return;
            // 模型：GPT-6，思考强度：未知。编辑作业链时不触发棋盘快捷键。
            if ($('chainPanel').contains(e.target)) return;
            if ($('editor').inert && !jobAnyModalOpen() && $('confirm').hidden) return;
            if (!$('confirm').hidden) {
                if (e.key === 'Escape') $('cancel').click();
                return;
            }
            if (e.key === 'Escape' && jobAnyModalOpen()) return leaveModal();
            if ($('plantPicker').classList.contains('job-open')) {
                if (e.target.tagName === 'SELECT' || e.target.tagName === 'BUTTON') return;
                const key = e.key.toLowerCase();
                const delta = {arrowup:-1, arrowdown:1, ...(!jobIsTypingTarget(e.target) && {w:-1,s:1,a:-5,d:5})};
                if (key === 'enter' || delta[key]) {
                    e.preventDefault();
                    if (key === 'enter') jobConfirmPick();
                    else jobMovePick(delta[key]);
                }
                return;
            }
            const key = e.key.toLowerCase();
            // 模型：GPT-6，思考强度：未知。切换玩法、神器后焦点仍在下拉框，允许直接 Ctrl+Z。
            const historyKey = (e.ctrlKey || e.metaKey) && (key === 'z' || key === 'y');
            const playHistory = historyKey && ['gameplay', 'targets', 'artifact', 'multiCooldown', 'tryNext'].includes(e.target.id);
            if (locating() || (!playHistory && jobIsTypingTarget(e.target))) return;
            if (!playHistory && jobHotkeyBlocked(e) && !$('jobBlockEditor').classList.contains('open')) return;
            if (historyKey) {
                e.preventDefault();
                if (key === 'y' || e.shiftKey) travel(redo, undo);
                else travel(undo, redo);
            } else if (!jobAnyModalOpen() && !scripted() && !(e.altKey || e.ctrlKey || e.metaKey) && (key === 'w' || key === 's')) {
                const pool = job.cards.flatMap((card,i) => card.plant === '任意' ? [] : [i]);
                pool.push(...boardTools().map(t => t.id === 'feed' ? 'bean' : t.id));
                if (!pool.length) return;
                const start = pool.indexOf(active);
                active = pool[(start + (key === 's' ? 1 : -1) + pool.length) % pool.length];
                drawSlots();
            }
        });
        $('append').onsubmit = addAction;
        $('editor').oninput = e => {
            // 模型：GPT-6，思考强度：未知。玩法选项由各自的 change 事件处理。
            const {id, value} = e.target;
            const autoName = locating() && job.name === $('destination').textContent;
            switch (id) {
                case 'title': job.name = value; break;
                case 'level': job.level.level = Number(value); break;
                case 'mode': job.level.mode = value; break;
                case 'world': job.level.world = value; worldArt(); break;
                case 'cardScript': job.card_script = value; break;
                case 'battleScript': job.battle.script = value; break;
                default: return;
            }
            if (locating()) {
                showDestination();
                if (id !== 'title' && autoName) job.name = $('title').value = $('destination').textContent;
            } else if (id === 'world') {
                showDestination();
            }
            message('');
            updateState();
        };
        window.addEventListener('beforeunload', event => {
            // 模型：GPT-6，思考强度：未知。两处草稿任一未保存，刷新前都提醒。
            if (job && (changed() || chainChanged())) { event.preventDefault(); event.returnValue = ''; }
        });
    }

    async function init() {
        bind();
        // 模型：GPT-6，思考强度：未知。区分旧版服务、资源缺失和当前作业读取失败。
        const read = async file => {
            const response = await fetch('/static/data/' + file + '.json');
            if (!response.ok) throw new Error(file + '.json 读取失败（HTTP ' + response.status + '）');
            return response.json();
        };
        const [info, plants, art] = await Promise.all([request('api'), read('plants'), read('artifact'), jobLoadWorlds(), jobLoadRefs()]);
        if (!info.playRules || !info.eventWorlds || ![info.gameplays, info.artifacts, info.actions].every(Array.isArray)) {
            return message('作业集服务版本过旧。请在 MaaPVZ 里重新运行「编辑作业」，再刷新此页。', true);
        }
        catalog = info;
        // 模型：GPT-6，思考强度：未知。旧服务只提供单关，继续允许编辑和保存单份作业。
        $('jobChainBtn').hidden = !Array.isArray(info.chain);
        if ($('jobChainBtn').hidden) catalog.chain = [];
        chain = clone(catalog.chain);
        // 模型：GPT-6，思考强度：未知。图集保留缺图项，可选状态由当前运行端的模板清单决定。
        for (const item of art.artifacts) artifactImages.set(item.name, item.img);
        const locatePlay = new Option('仅定位', '仅定位');
        locatePlay.id = 'locatePlay';
        $('gameplay').add(locatePlay);
        for (const name of info.gameplays) $('gameplay').add(new Option(playName(name), name));
        $('artifact').add(new Option('保持当前', ''));
        for (const name of artifactImages.keys()) {
            const available = info.artifacts.includes(name);
            const option = new Option(available ? name : name + '（缺图）', name);
            option.disabled = !available;
            $('artifact').add(option);
        }
        loadActions(info.actions);
        // 模型：GPT-6，思考强度：未知。无尽选择器按 has_img 灰显、打叉并拦截鼠标和回车。
        const allowed = new Set(info.plants);
        for (const plant of plants) {
            const name = plant.en === 'akee' ? '阿开木木' : plant.name;
            plantsByName.set(name, {...plant, name, has_img:allowed.has(name) && Boolean(plant.img)});
        }
        plantCache = [...plantsByName.values()];
        jobLoadFavs();
        observeNewElements();
        JOB_WORLDS = [...new Set([...JOB_WORLDS, ...info.worlds])].filter(w => info.worlds.includes(w));
        catalog.worlds = JOB_WORLDS;
        for (const scene of ['世界地图', ...Object.keys(info.events)]) $('scene').add(new Option(scene, scene));
        if (info.current && info.jobs.some(j => j.code === info.current)) {
            // 模型：GPT-6，思考强度：未知。等待当前作业读完再显示棋盘，以免刷新时短暂显示示例的练度。
            await open(info.current);
            if (!job) {
                const reason = $('notice').textContent;
                open('@simple');
                message('当前作业读取失败，已打开示例。' + reason, true);
            }
        } else open('@simple');
        $('save').disabled = false;
    }

    init().catch(err => {
        console.error('自动打关编辑器加载失败', err);
        message('编辑器加载失败。' + (err.message || '请检查作业集服务并刷新页面。'), true);
    });
})();
