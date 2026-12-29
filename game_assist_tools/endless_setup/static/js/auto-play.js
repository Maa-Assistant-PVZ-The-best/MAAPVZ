// 模型：GPT-6，思考强度：未知。普通关卡编辑原生 AutoPlay 作业，共用无尽的动作注册表和素材。
(() => {
    'use strict';
    const $ = id => document.getElementById(id);
    const api = '/auto-play/';
    const plantsByName = new Map();
    let focusBeforeModal, selectedStep = -1, inserting = false, resumePick = false;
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
    const challengeAllows = key => key === 'deploy' || key === 'tapcell' || memoryActions.has(key);
    const boardTools = () => memoryChallenge() || vases() ? [] : tools;
    const plantCount = () => steps().filter(s => s.op === 'deploy').length;
    const belt = () => rule()?.cards === 'belt';
    const fixed = () => rule()?.cards === 'fixed';
    const partial = () => rule()?.cards === 'partial';
    const formation = () => rule()?.board === 'formation';
    const canCool = () => !scripted() && rule()?.board === 'cooldown';
    const multiCool = () => canCool() && job.battle.multi_cooldown === true;
    const branching = () => !scripted() && (belt() || multiCool());
    const supplied = i => belt() || fixed() || i < (job.level.locked_slots || 0);
    const any = () => ({plant:'任意'});
    const clone = obj => JSON.parse(JSON.stringify(obj));
    // 模型：GPT-6，思考强度：未知。切回积木后，未保存的脚本草稿仍需触发离开页面提醒。
    const fingerprint = () => JSON.stringify([job, $('battleScript').value, $('cardScript').value]);
    const changed = () => baseline !== fingerprint();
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
        jobClosePicker();
        jobCloseWorldPicker();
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

    async function busy(fn, inspectScript = false) {
        const typing = inspectScript && document.activeElement.closest('#advanced textarea');
        $('editor').inert = true;
        $('save').disabled = true;
        try {
            await fn();
        } catch (err) {
            if (inspectScript && scripted() && err.message.includes('脚本')) {
                window.AutoPlayCode.report(err.message);
                message('请检查脚本编辑区标出的错误。', true);
            } else message(err.message, true);
        } finally {
            $('editor').inert = false;
            $('save').disabled = !job;
            if (typing && !typing.hidden) typing.focus({preventScroll:true});
        }
    }

    function updateState() {
        // 模型：GPT-6，思考强度：未知。旧作业补齐前不提示可直接运行。
        const incomplete = code && catalog.jobs.some(item => item.code === code && item.needsSetup);
        const dirty = changed();
        $('state').dataset.dirty = String(dirty);
        $('state').textContent = dirty ? '有未保存的修改' :
            incomplete ? '待编排战斗步骤' : code && code === catalog.current ? '当前作业 · 已保存' : '尚未设为当前';
        $('undo').disabled = !undo.length;
        $('redo').disabled = !redo.length;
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
    // 模型：GPT-6，思考强度：未知。旧作业补全战斗步骤并保存后才能加入作业链。
    const playable = item => item?.level?.world && !item.needsSetup;
    function chainLevel(item) {
        if (!playable(item)) return '作业已失效';
        const {world, scene, level, mode} = item.level;
        const unit = scene && scene !== '世界地图' ? '天' : '关';
        return world + ' · ' + mode + '第 ' + level + ' ' + unit;
    }

    function chainChoices() {
        const select = $('chainJob');
        select.replaceChildren();
        for (const item of catalog.jobs) {
            if (!playable(item)) continue;
            const label = (item.code === code ? '正在编辑 · ' : '') + item.name + '（' + chainLevel(item) + '）';
            const option = new Option(label, item.code);
            select.add(option);
            if (item.code === code) option.selected = true;
        }
        $('chainAdd').disabled = select.disabled = !select.options.length;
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
        const error = (!dirty && catalog.chainError) || (missing && '请先移除链中已失效的作业。') ||
            (invalid && '每项局数请填 1 至 99 的整数。');
        $('jobChainSummary').textContent = dirty ? '未保存 · ' + (error ? '待修正' : total + ' 局') :
            error ? '待修正' : chain.length ? stats : '连续打关';
        $('chainState').textContent = error || (dirty ? '未保存 · ' + stats : chain.length ? '已保存 · ' + stats :
            $('chainAdd').disabled ? '先在下方编排并保存一份作业。' : '选一份作业加入，可重复添加、分别设置局数。');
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

    // 模型：GPT-6，思考强度：未知。世界和活动都直接展示战斗编排。
    function setJob(raw, id = '', info = '') {
        modeDrafts.clear();
        job = clone(raw);
        // 模型：GPT-6，思考强度：未知。示例名称便于在作业列表中识别。
        if (id === '@simple') job.name = '神秘埃及 · 第 1 关 · 向日葵与豌豆';
        if (id === '@script') job.name = '神秘埃及 · 第 1 关 · 高级脚本';
        source = id;
        code = id.startsWith('@') ? '' : id;
        job.level.gameplay ||= '常规';
        job.artifact ||= '';
        job.cards ||= [];
        while (job.cards.length < 8) job.cards.push(any());
        job.battle.steps ||= [];
        for (const step of job.battle.steps) {
            if (step.op === 'generic') step.params ||= {};
        }
        undo = [];
        redo = [];
        active = Math.max(0, job.cards.findIndex(c => c.plant !== '任意'));
        selectedStep = -1;
        $('jobsetPanel').hidden = false;
        inserting = resumePick = false;
        $('targetsField').hidden = !memoryScene();
        window.AutoPlayCode.report('');
        $('apCanvas').scrollTop = $('apPalette').scrollTop = 0;
        $('cardScript').value = job.card_script || '';
        $('battleScript').value = job.battle?.script || '';
        for (const area of [$('cardScript'), $('battleScript')]) {
            area.setSelectionRange(0, 0);
            area.scrollTop = area.scrollLeft = 0;
        }
        baseline = fingerprint();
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
        worldArt();
        library();
        // 模型：GPT-6，思考强度：未知。切换正在编辑的作业时，默认选中它的已保存版本。
        chainChoices();
        redraw();
        message(info);
    }

    // 模型：GPT-6，思考强度：未知。新作业默认正常关卡，可直接切换玩法、选卡和编排。
    function create(scene) {
        const data = {name:'我的普通关卡', level:{world:'神秘埃及', level:1, mode:'简单', gameplay:'常规'},
            cards:[], battle:{steps:[], multi_cooldown:true}};
        if (scene !== '世界地图') {
            data.action = scene === '回忆之旅' ? 'memory_battle' : 'realm_battle';
            Object.assign(data.level, {scene, world:catalog.eventWorlds[scene][0], mode:'普通'});
            data.name = eventName(data.level);
        }
        setJob(data, '', '选关卡和玩法，点 ✎ 选植物和阶数，再点棋盘布阵。保存后可加入作业链。');
    }

    function eventName({world, mode, level}) {
        return world + ' · ' + mode + '第' + level + '天';
    }

    function showDestination() {
        const {scene, world, mode, level} = job.level;
        $('level').max = activity() ? catalog.events[scene][world] ?? 99 : 200;
        $('memorySample').hidden = !(catalog.examples.memory1 && memoryScene() &&
            mode === '普通' && level === 1 && source !== '@memory1');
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
                const {job:data, needsSetup} = await request('job?code=' + encodeURIComponent(id));
                if (needsSetup) return setJob(data, id, '这份旧作业只有关卡信息，请选择玩法、编排步骤后保存。');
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
        inserting = false;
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
        const target = rule(from.at(-1).gameplay);
        if (scripted() && (from.at(-1).action === 'memory_challenge' || target.board === 'tapcell' ||
            (pickScript() && target.cards !== 'select'))) return message('请先切回积木再撤销或重做这次玩法变更。', true);
        const current = snapshot(), saved = from.pop();
        inserting = false;
        to.push(current);
        if (current.gameplay !== saved.gameplay) modeDrafts.set(current.gameplay, current);
        if (saved.action) job.action = saved.action;
        job.artifact = saved.artifact;
        restoreMode(saved);
        redraw();
    }

    // 模型：GPT-6，思考强度：未知。切玩法时把不适用的动作和调阶一起纳入撤销记录。
    function switchGameplay(next) {
        const target = rule(next);
        const smash = target.board === 'tapcell';
        const direct = ['belt','fixed'].includes(target.cards);
        $('gameplay').value = job.level.gameplay;
        if (scripted() && smash) return message('砸罐子请用棋盘编排。', true);
        if (pickScript() && target.cards !== 'select') return message('带选卡脚本的作业只能用正常关卡或坚不可摧。请先关闭脚本选卡。', true);
        const previous = job.level.gameplay;
        const draft = next !== previous && modeDrafts.get(next);
        if (draft) {
            if (memoryChallenge() && (!draft.steps.every(s => challengeAllows(kindOf(s))) ||
                draft.steps.filter(s => s.op === 'deploy').length > catalog.memoryPlantLimit)) {
                return message('「' + playName(next) + '」草稿不符合三目标限制，请先把挑战目标改为「不选」，再切换玩法调整。', true);
            }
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
        const useCode = scripted();
        $('apStudio').hidden = false;
        $('apStudio').classList.toggle('ap-script', useCode);
        $('advanced').hidden = !useCode;
        $('colBoard').hidden = $('apLibrary').hidden = $('apProgram').hidden = useCode;
        $('apStage').hidden = useCode && pickScript();
        $('blocksTab').setAttribute('aria-pressed', String(!useCode));
        $('scriptTab').setAttribute('aria-pressed', String(useCode));
        $('scriptTab').disabled = vases() || memoryChallenge();
        $('scriptTab').title = $('scriptTab').disabled ? '当前玩法只支持积木作业' : '编辑战斗脚本';
        $('scriptPickField').hidden = !useCode || rule().cards !== 'select';
        $('scriptPick').checked = pickScript();
        $('targets').querySelector('[value=memory_challenge]').disabled = useCode;
        const hint = vases() ? '直接点棋盘砸罐子，可插入等待。仅支持积木。' :
            belt() ? (useCode ? '用 ready 判断来卡后再种植。' : beltHint) :
            formation() ? (useCode ? '布阵后调用 start() 开战。' : startHint) :
            fixed() ? '从第 1 槽起，按游戏里的顺序填写固定植物，空槽留在末尾。' :
            partial() ? '点「锁定」选关卡给的植物，再填自选卡。锁卡自动排在前面。' :
            pickScript() ? '选卡脚本会代替手动选卡。' : useCode ? '在右侧选卡，战斗脚本可用 slot(1) 读取第 1 槽。' :
            multiCool() ? cooldownHint : '按顺序种植，自动等冷却和阳光。';
        $('playHint').textContent = hint + (memoryChallenge() && !vases() ? ' 三目标只支持积木。' : '');
        $('boardTitle').textContent = vases() ? '砸罐棋盘' : '布阵棋盘';
        $('slotTitle').textContent = belt() ? '传送带植物' : fixed() ? '全锁卡' : partial() ? '部分锁卡' : '槽位植物';
        $('slotHelp').textContent = belt() || fixed() ? '保持原阶' : partial() ? '自选卡可调阶' : '点 ✎ 换卡或调阶';
        $('slotTip').textContent = belt() ? '只填要使用的植物，每种填一次。' :
            fixed() ? '卡槽编号要与局内一致。' : '「任意」槽会在开战前自动补齐。';
        $('boardTip').textContent = vases() ? '点格子添加砸罐步骤，右键移除或查看。' :
            '选植物，再点格子。右键移除或查看步骤。' + (belt() ? '来卡后自动种植。' : formation() ? '布阵后再开战。' : readyHint);
        $('scriptHelp').textContent = formation() ? '布阵后用 start(); 开始战斗' :
            belt() ? 'ready("豌豆射手") 判断来卡，deploy 按行列种植' : 'slot 读取卡槽，deploy 按行列种植';
    }

    // 模型：GPT-6，思考强度：未知。两种编排独立留在页面中。空脚本不会自动生成或执行示例动作。
    function switchFormat(useCode) {
        if (useCode === scripted() || (useCode && $('scriptTab').disabled)) return;
        if (useCode) {
            job.battle.script = $('battleScript').value;
            if (resumePick && rule().cards === 'select') job.card_script = $('cardScript').value;
        } else {
            resumePick = pickScript();
            delete job.card_script;
            delete job.battle.script;
        }
        selectedStep = -1;
        inserting = false;
        redraw();
        message('积木和脚本分别编辑，切回来可继续修改。保存和导出只包含当前编排。');
    }

    function syncCode() {
        window.AutoPlayCode.sync({gameplay:job.level.gameplay, pickScript:pickScript(),
            plants:catalog.plants, cards:job.cards, world:job.level.world});
    }

    async function checkCode() {
        if (!scripted() || $('editor').inert) return;
        await busy(async () => {
            await request('check', {job:payload()});
            window.AutoPlayCode.report('');
            message('脚本语法检查通过。未运行作业。');
        }, true);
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
        $('tools').replaceChildren();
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

    function showPicker(i, lockAfterPick = false, onPick) {
        picker = i;
        const card = job.cards[i];
        const given = lockAfterPick || supplied(i);
        $('slotLabel').textContent = lockAfterPick ? '选择第 ' + ((job.level.locked_slots || 0) + 1) + ' 张锁卡' : slotLabel(i);
        // 模型：GPT-6，思考强度：未知。空槽点锁定后只有真正选到植物才算锁卡，取消不改草稿。
        $('tier').hidden = given;
        // 模型：GPT-6，思考强度：未知。原阶时隐藏条件，选定具体阶数后默认使用该阶。
        $('tierHint').textContent = given ? '关卡提供的植物保持原阶。' : card.plant === '任意' ?
            '先选阶数再点植物，默认保持原阶。' : '阶数随作业保存，选好后直接关闭即可。';
        $('any').textContent = given ? '清空' : '设为任意';
        $('tierOp').value = card.tier?.op || '==';
        $('tier').value = card.tier?.value || 0;
        $('any').disabled = card.plant === '任意';
        drawTierChoices();
        setStatus('');
        // 仅向无尽选卡器提供查重快照，写入由普通关作业自己的 assign 完成。
        jobTables[0] = {slots:['', ...job.cards.map(c => c.plant)]};
        jobOpenPicker(i + 1, name => {
            if (assign(name, lockAfterPick)) onPick?.();
        });
        $('plantGrid').scrollTop = 0;
        enterModal(matchMedia('(pointer: coarse)').matches ? $('plantPickerClose') : $('plantSearch'));
    }

    // 模型：GPT-6，思考强度：未知。排除高于五阶、低于一阶，空槽在点选植物后才写入。
    function drawTierChoices() {
        const value = Number($('tier').value);
        if (!value) $('tierOp').value = '==';
        $('tierOp').hidden = $('tier').hidden || !value;
        const op = $('tierOp').value;
        for (const option of $('tierOp').options) {
            option.disabled = (option.value === '>' && value === 5) || (option.value === '<' && value === 1);
        }
        for (const option of $('tier').options) {
            option.disabled = (op === '>' && option.value === '5') || (op === '<' && option.value === '1');
        }
    }

    function assign(name, lockAfterPick = false, keepOpen = false) {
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
        if (!keepOpen) leaveModal();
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
        if (keepOpen) focusBeforeModal = $('jobSlots').children[picker].querySelector('[data-act=pick]');
        return true;
    }

    function place(cell) {
        // 模型：GPT-6，思考强度：未知。沿用无尽「点击格子」注册项，后端按本关棋盘换算位置。
        if (vases()) return append({op:'tapcell', cell});
        if (typeof active === 'string') return append({op:active, cell});
        if (job.cards[active].plant === '任意') {
            const index = inserting ? selectedStep + 1 : steps().length;
            return showPicker(active, false, () => addBlock('deploy', index, cell));
        }
        append({op:'deploy', plant:job.cards[active].plant, cell});
    }

    // 模型：GPT-6，思考强度：未知。复用无尽通用动作的参数定义、数字控件和摘要。
    function loadActions(actions) {
        for (const spec of actions) generic.set('ga:' + spec.id, spec);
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
                input.onblur = () => { input.value = values[p.key] ?? p.def; };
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
            cell.dataset.apCell = r + ',' + c;
            if (items.some(item => item.index === selectedStep)) cell.classList.add('ap-cell-selected');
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
                if (items.length > 1 && !e.ctrlKey) return selectStep(items[(items.findIndex(item => item.index === selectedStep) + 1) % items.length].index, true);
                edit(() => {
                    for (const {index} of items.slice().reverse()) steps().splice(index, 1);
                    selectedStep = -1;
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

    // 模型：GPT-6，思考强度：未知。积木库和已有作业使用同一组动作键，避免拖入时绕过玩法限制。
    function kindOf(s) {
        if (s.op === 'generic') return 'ga:' + s.action;
        if (s.op === 'wait') return s.until?.type || 'time';
        return s.op === 'bean' ? 'feed' : s.op;
    }

    function allowed(key) {
        if (vases() && key !== 'tapcell' && !vaseActions.has(key)) return false;
        if (!vases() && key === 'tapcell') return false;
        if (memoryChallenge() && !challengeAllows(key)) return false;
        if (key === 'start' && !formation()) return false;
        return !belt() || (key !== 'sun' && key !== 'ga:form');
    }

    function colorOf(key) {
        if (generic.has(key)) return 'utility';
        if (['time','bean','sun','deploy_ready','image'].includes(key)) return 'wait';
        if (['restart','start'].includes(key)) return 'control';
        if (['click','swipe'].includes(key)) return 'pointer';
        return 'plant';
    }

    function drawPalette() {
        const palette = $('apPalette');
        palette.replaceChildren();
        const groups = new Map();
        const titles = {plant:'棋盘', wait:'等待', control:'流程', utility:'通用动作', pointer:'屏幕操作'};
        function entry(key, name, icon, desc) {
            if (!allowed(key)) return;
            const color = colorOf(key);
            if (!groups.has(color)) {
                const group = el('section');
                group.append(el('h3', titles[color]));
                groups.set(color, group);
                palette.append(group);
            }
            const b = button('', name, () => addBlock(key));
            b.title = desc || name;
            b.className = 'ap-block ap-library-block';
            b.dataset.blockKind = key;
            b.dataset.color = color;
            b.append(el('span', '⠿', 'ap-grip'), icon, name);
            groups.get(color).append(b);
        }
        entry('deploy', '种植植物', plantArt('向日葵'), '选植物后点棋盘，或拖到格子上。会自动等冷却。');
        for (const tool of tools) entry(tool.id, tool.name, picture(jobBoardActionImg(tool)), tool.desc);
        entry('tapcell', '砸罐子', picture(jobBoardActionImg(actionFor('tapcell'))), vaseHint);
        entry('start', '开始战斗', el('i','▶'), startHint);
        entry('restart', '重开本局', el('i','↻'), restartHint);
        entry('time', '等待秒数', el('i','◷'));
        entry('sun', '等阳光', el('i','☀'));
        entry('bean', '等能量豆', picture('static/button/能量豆绿底.webp'));
        entry('deploy_ready', belt() ? '等植物到达' : '等植物就绪', el('i','◴'));
        for (const [key, spec] of generic) {
            entry(key, spec.name, spec.img ? picture(spec.img) : el('i', spec.icon),
                spec.id === 'artifact' ? '点击当前神器，若要指定目标请另加点击或滑动。' : spec.desc);
        }
        entry('click', '点击坐标', el('i', '⊕'), '按 1280 × 720 坐标点击');
        entry('swipe', '滑动', el('i', '⤴'), '按 1280 × 720 坐标滑动');
    }

    function addBlock(key, at, cell) {
        if (!allowed(key)) return;
        if (cell && colorOf(key) !== 'plant') return message('这块积木没有棋盘落点，请拖到操作顺序里。', true);
        const step = {op:key};
        if (key === 'deploy' || key === 'deploy_ready') {
            const card = [job.cards[active], ...job.cards].find(c => c && c.plant !== '任意');
            if (!card) {
                const index = at ?? (inserting ? selectedStep + 1 : steps().length);
                return showPicker(typeof active === 'number' ? active : 0, false, () => addBlock(key, index, cell));
            }
            if (key === 'deploy') step.plant = card.plant;
            else Object.assign(step, {op:'wait', until:{type:key, plant:card.plant}});
        }
        if (colorOf(key) === 'plant') {
            step.cell = cell || [1,1];
            if (key === 'feed') step.op = 'bean';
        } else if (generic.has(key)) {
            const spec = generic.get(key);
            Object.assign(step, {op:'generic', action:spec.id, params:jobApplyParamsToSeg({}, spec)});
        } else if (key === 'time') Object.assign(step, {op:'wait', ms:1000});
        else if (key === 'bean' || key === 'sun') {
            Object.assign(step, {op:'wait', until:{type:key, op:'>=', value:key === 'sun' ? 100 : 1}});
        } else if (key === 'click') step.point = [640,360];
        else if (key === 'swipe') Object.assign(step, {points:[[640,360],[920,360]], segment_ms:[300]});
        append(step, at);
    }

    // 模型：GPT-6，思考强度：未知。把插入、移动、删除、复制都按新次序核对，防止重开被移走后重复开战。
    function replaceSteps(list, index) {
        if (memoryChallenge() && list.filter(s => s.op === 'deploy').length > catalog.memoryPlantLimit) {
            return message('三目标最多种植 ' + catalog.memoryPlantLimit + ' 次，请先移除一个落点。', true);
        }
        if (formation()) {
            let started = false;
            for (const step of list) {
                if (step.op === 'restart') started = false;
                if (step.op !== 'start') continue;
                if (started) return message('每次布阵只能开始战斗一次。请调整「开始战斗」或「重开本局」的位置。', true);
                started = true;
            }
        }
        const selected = list[index];
        if (selected?.cell) {
            const [r,c] = selected.cell;
            jobLastDrop = {r:r-1, c:c-1, id:selected.plant || actionFor(selected.op).id};
        }
        edit(() => {
            job.battle.steps = list;
            selectedStep = index;
        });
        revealStep(index);
    }

    function append(step, at = inserting ? selectedStep + 1 : steps().length) {
        const list = steps().slice();
        list.splice(at, 0, step);
        replaceSteps(list, at);
    }

    function moveStep(i, to, after) {
        const step = steps()[i], target = steps()[to];
        if (!step || !target || step === target) return;
        jobApplyDrop({which:'once', step}, {which:'once', step:target, after}, {
            steps:steps(), commit:ordered => replaceSteps(ordered, ordered.indexOf(step))
        });
    }

    function dropBlock({source, target, after, cell}) {
        const position = cell?.dataset.apCell.split(',').map(Number);
        const index = target ? Number(target.dataset.step) : steps().length - 1;
        if (source.dataset.blockKind) {
            return addBlock(source.dataset.blockKind, cell ? undefined : index + Number(after || !target), position);
        }
        const i = Number(source.dataset.step);
        if (!position) return moveStep(i, index, after || !target);
        if (!steps()[i].cell) return message('这块积木没有棋盘落点。', true);
        edit(() => {
            steps()[i].cell = position;
            selectedStep = i;
        });
        revealStep(i);
    }

    // 模型：GPT-6，思考强度：未知。只滚动积木画布，窄屏点棋盘时不把整页拉到下方。
    function revealStep(i) {
        const block = $('orders').querySelector('[data-step="' + i + '"]');
        if (!block) return;
        const canvas = $('apCanvas');
        const outer = canvas.getBoundingClientRect(), inner = block.getBoundingClientRect();
        if (inner.bottom > outer.bottom - 12) canvas.scrollTop += inner.bottom - outer.bottom + 12;
        if (inner.top < outer.top + 12) canvas.scrollTop -= outer.top - inner.top + 12;
    }

    function selectStep(i, scroll = false) {
        if (inserting) message('');
        inserting = false;
        selectedStep = i;
        updateSelection();
        drawBoard();
        if (scroll) revealStep(i);
    }

    function updateSelection() {
        const i = selectedStep, step = steps()[i];
        $('orders').querySelector('[aria-current]')?.removeAttribute('aria-current');
        $('apEdit').hidden = !step;
        if (!step) return;
        $('orders').querySelector('[data-step="' + i + '"]').setAttribute('aria-current', 'step');
        $('apSelected').textContent = '第 ' + (i + 1) + ' 步';
        $('stepUp').disabled = i === 0;
        $('stepDown').disabled = i === steps().length - 1;
        $('stepCopy').disabled = step.op === 'start';
        $('stepInsert').setAttribute('aria-pressed', String(inserting));
        $('stepInsert').textContent = inserting ? '取消插入' : '在后面插入';
    }

    // 模型：GPT-6，思考强度：未知。参数就地编辑，保留输入焦点。输入越界时先提示，离开后恢复最近有效值。
    function blockFor(s, i, number) {
        const block = el('div', null, 'ap-block');
        block.dataset.step = i;
        block.dataset.color = colorOf(kindOf(s));
        block.tabIndex = 0;
        block.setAttribute('role', 'group');
        block.setAttribute('aria-label', '第 ' + (i + 1) + ' 步');
        block.append(el('span', '⠿', 'ap-grip'), el('small', i + 1, 'ap-number'));
        const img = stepImage(s);
        if (img) block.append(img);
        block.onclick = () => { if (selectedStep !== i) selectStep(i); };
        block.onfocusin = () => { if (selectedStep !== i) selectStep(i); };
        block.onkeydown = e => {
            if (e.target !== block) return;
            if (e.key === 'Delete') $('stepRemove').click();
            if (e.altKey && e.key.startsWith('Arrow')) {
                e.preventDefault();
                if (e.key === 'ArrowUp') $('stepUp').click();
                if (e.key === 'ArrowDown') $('stepDown').click();
                $('orders').querySelector('[aria-current]')?.focus();
            }
        };
        const update = (obj, key, value) => edit(() => { obj[key] = value; }, true);
        function field(title, obj, key, min, max, scale = 1) {
            const input = el('input');
            Object.assign(input, {type:'number', min, max, step:1 / scale, value:obj[key] / scale, required:true});
            input.setAttribute('aria-label', title);
            input.title = title;
            input.style.width = max < 10 ? '3ch' : max < 10000 ? '5.5ch' : '7ch';
            input.oninput = () => {
                const value = Math.round(input.valueAsNumber * scale);
                if (input.validity.valid && obj[key] !== value) update(obj, key, value);
            };
            input.onblur = () => { input.value = obj[key] / scale; };
            return input;
        }
        function select(title, obj, key, options) {
            const control = el('select');
            control.setAttribute('aria-label', title);
            for (const value of options) control.add(new Option(value, value));
            control.value = obj[key] || '>=';
            control.style.width = key === 'plant' ? Math.min(10, control.value.length + 2.5) + 'em' : '4em';
            control.onchange = () => edit(() => { obj[key] = control.value; });
            return control;
        }
        const plants = () => job.cards.map(c => c.plant).filter(name => name !== '任意');
        if (s.op === 'generic') {
            const spec = generic.get('ga:' + s.action);
            block.append(spec.name);
            block.title = spec.desc;
            paramFields(block, spec, s.params, update);
        } else if (s.cell) {
            if (s.op === 'deploy') {
                block.append('种', select('种植植物', s, 'plant', plants()));
                if (number) block.append(el('span', '第' + number + '株', 'ap-ordinal'));
            } else block.append(s.op === 'tapcell' ? '砸罐子' : actionFor(s.op).name);
            const cell = el('span', '', 'ap-coords');
            cell.append(field('行', s.cell, 0, 1, rows), '行', field('列', s.cell, 1, 1, cols), '列');
            block.append(cell);
            if (s.op === 'deploy' && multiCool()) {
                const label = el('label', '', 'ap-try-next');
                label.title = '种不上就试下一格，适合噬碑藤连续尝试多个落点';
                const check = el('input');
                Object.assign(check, {type:'checkbox', checked:s.try_next === true});
                check.onchange = () => update(s, 'try_next', check.checked);
                label.append(check, '种不上就跳过');
                block.append(label);
            }
        } else if (s.op === 'wait') {
            const u = s.until;
            if (!u) block.append('等待', field('等待秒数', s, 'ms', 0, 3600, 1000), '秒');
            else if (u.type === 'deploy_ready') block.append('等待', select('等待植物', u, 'plant', plants()), belt() ? '到达' : '就绪');
            else if (u.type === 'image') block.append(describe(s));
            else block.append(u.type === 'sun' ? '等待阳光' : '等待能量豆',
                select('比较方式', u, 'op', ['>=','>','==','<','<=']), field('数量', u, 'value', 0, 99999));
        } else if (s.op === 'click' || s.op === 'swipe') {
            block.append(s.op === 'click' ? '点击' : '滑动');
            block.title = '坐标按 1280 × 720 填写';
            (s.points || [s.point]).forEach((point, n) => {
                if (n) block.append('→');
                block.append('X', field('横坐标', point, 0, 0, 1279), 'Y', field('纵坐标', point, 1, 0, 719));
                if (n && s.segment_ms) block.append(field('滑动毫秒', s.segment_ms, n-1, 0, 60000), '毫秒');
            });
        } else {
            block.title = s.op === 'start' ? startHint : restartHint;
            block.append(describe(s), el('span', s.op === 'start' ? '结束布阵' : '从下一步继续', 'ap-ordinal'));
        }
        return block;
    }

    function drawOrders() {
        const items = steps(), box = $('orders');
        $('count').textContent = items.length + ' 步' + (memoryChallenge() && !vases() ?
            ' · 种植 ' + plantCount() + '/' + catalog.memoryPlantLimit : '');
        $('clear').disabled = !items.length;
        $('apHat').textContent = formation() ? '⚑  进入布阵' : '⚑  进入战斗';
        $('apTail').textContent = !items.length ? (vases() ? '点棋盘上的格子开始砸罐子' : '从积木库拖到这里，或选植物后点棋盘') :
            '拖到这里继续添加';
        box.replaceChildren();
        // 连续种植显示为一组。组内按卡编号，保留同一时刻多张卡都能种时的原始优先级。
        const numbers = branchNumbers();
        let group;
        items.forEach((s, i) => {
            if (!numbers[i]) group = null;
            else if (!group) {
                group = el('div', null, 'ap-batch');
                group.append(el('strong', belt() ? '随机来卡 · 哪张先来先种哪张' : '多冷却 · 哪张先好先种哪张'));
                box.append(group);
            }
            (group || box).append(blockFor(s, i, numbers[i]));
        });
        updateSelection();
    }

    function redraw() {
        showDestination();
        drawGameplay();
        drawSlots();
        if (scripted()) syncCode();
        else {
            drawPalette();
            drawBoard();
            drawOrders();
        }
        updateState();
    }

    function payload() {
        if (!$('level').reportValidity()) throw new Error('请填写正确的关卡号。');
        const data = clone(job);
        if (!data.name?.trim()) throw new Error('给作业取个名字，再保存或导出。');
        data.name = data.name.trim();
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
        if (scripted()) {
            if (!data.battle.script?.trim()) throw new Error('战斗脚本不能为空。');
            if (pickScript() && !data.card_script?.trim()) throw new Error('选卡脚本不能为空。');
            delete data.battle.steps;
        } else if (!data.battle.steps.length) {
            throw new Error('请先在棋盘上添加一步操作。');
        }
        return data;
    }

    // 模型：GPT-6，思考强度：未知。全部入口共用卡组和步骤校验。
    function save(asCopy) {
        busy(async () => {
            const data = payload();
            if (asCopy && catalog.jobs.find(j => j.code === code)?.name === data.name) data.name += '（副本）';
            const result = await request('job', {code:asCopy ? '' : code, job:data});
            // 模型：GPT-6，思考强度：未知。另存后可直接把刚保存的练度版本加入链。
            syncCatalog(result);
            source = code = result.code;
            job.name = $('title').value = data.name;
            if (scripted()) window.AutoPlayCode.report('');
            baseline = fingerprint();
            library();
            chainChoices();
            updateState();
            message('已将「' + data.name + '」设为当前作业。回到 MaaPVZ 选「运行当前作业」，填写打关次数后启动。');
        }, true);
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
        }, true);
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
        for (const id of ['jpClose','worldPickerClose','plantPickerClose']) {
            $(id).onclick = leaveModal;
        }
        for (const id of ['jobPickModal','worldPicker','plantPicker']) {
            $(id).addEventListener('click', e => { if (e.target === $(id)) leaveModal(); });
        }
        bindAutoPlayDrag($('apStudio'), dropBlock);
        $('blocksTab').onclick = () => switchFormat(false);
        $('scriptTab').onclick = () => switchFormat(true);
        $('scriptPick').onchange = () => {
            if ($('scriptPick').checked) job.card_script = $('cardScript').value;
            else delete job.card_script;
            redraw();
            if (pickScript()) $('advanced').querySelector('[aria-controls=cardScript]').click();
        };
        document.addEventListener('auto-play-check', checkCode);
        $('stepUp').onclick = () => moveStep(selectedStep, selectedStep - 1, false);
        $('stepDown').onclick = () => moveStep(selectedStep, selectedStep + 1, true);
        $('stepCopy').onclick = () => append(clone(steps()[selectedStep]), selectedStep + 1);
        $('stepRemove').onclick = () => replaceSteps(steps().filter((_, i) => i !== selectedStep), -1);
        $('stepInsert').onclick = () => {
            inserting = !inserting;
            updateSelection();
            message(inserting ? '点一块积木或点棋盘，将它插在第 ' + (selectedStep + 1) + ' 步后。' : '');
        };
        $('gameplay').onchange = () => switchGameplay($('gameplay').value);
        $('targets').onchange = () => {
            const next = $('targets').value;
            if (next === 'memory_challenge') {
                $('targets').value = job.action;
                const blocked = steps().findIndex(s => !challengeAllows(kindOf(s)));
                if (blocked >= 0) {
                    selectStep(blocked, true);
                    return message('三目标不支持第 ' + (blocked + 1) + ' 步「' + describe(steps()[blocked]) + '」，请先删除。', true);
                }
                if (plantCount() > catalog.memoryPlantLimit) return message('三目标最多种植 ' + catalog.memoryPlantLimit + ' 次。', true);
            }
            edit(() => {
                job.action = next;
                if (memoryChallenge() && typeof active === 'string') active = 0;
            });
        };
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
        // 模型：GPT-6，思考强度：未知。已选植物改阶与换卡走同一条撤销、重绘和保存路径。
        $('tier').onchange = $('tierOp').onchange = () => {
            drawTierChoices();
            const card = job.cards[picker];
            if (!$('tier').hidden && card.plant !== '任意') assign(card.plant, false, true);
        };
        $('plantSearch').oninput = jobRenderPlantGrid;
        $('undo').onclick = () => travel(undo, redo);
        $('redo').onclick = () => travel(redo, undo);
        $('clear').onclick = () => replaceSteps([], -1);
        document.addEventListener('keydown', e => {
            if (!job || e.isComposing || e.defaultPrevented) return;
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
            if (!jobAnyModalOpen() && (e.ctrlKey || e.metaKey) && key === 's') {
                e.preventDefault();
                $('save').click();
                return;
            }
            const historyKey = (e.ctrlKey || e.metaKey) && (key === 'z' || key === 'y');
            const playHistory = historyKey && ['gameplay', 'targets', 'artifact', 'multiCooldown', 'tryNext'].includes(e.target.id);
            if (!playHistory && jobIsTypingTarget(e.target)) return;
            if (!playHistory && jobHotkeyBlocked(e)) return;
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
        $('editor').oninput = e => {
            // 模型：GPT-6，思考强度：未知。玩法选项由各自的 change 事件处理。
            const {id, value} = e.target;
            const autoName = activity() && job.name === eventName(job.level);
            switch (id) {
                case 'title': job.name = value; break;
                case 'level': job.level.level = Number(value); break;
                case 'mode': job.level.mode = value; break;
                case 'world': job.level.world = value; worldArt(); break;
                case 'cardScript': job.card_script = value; break;
                case 'battleScript': job.battle.script = value; break;
                default: return;
            }
            if (['level', 'mode', 'world'].includes(id)) {
                showDestination();
                if (scripted()) syncCode();
                if (autoName) job.name = $('title').value = eventName(job.level);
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
        // 模型：GPT-6，思考强度：未知。两种选卡器共用整卡和超装的可用状态。
        const [info, plants, art] = await Promise.all([request('api'), jobLoadPlants(), read('artifact'), jobLoadWorlds(), jobLoadRefs()]);
        if (!plants.length) throw new Error('未读到植物名录，请检查作业集服务和选卡资源');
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
