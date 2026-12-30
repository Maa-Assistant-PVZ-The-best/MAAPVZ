// 玩家扩展只读写独立的界面文件。选择已有外观仍由 18 的选择入口处理。
const jobThemeEditor = (() => {
    'use strict';
    const byId = id => document.getElementById(id);
    const dialog = byId('jobFrontendPicker');
    const form = byId('jobThemeForm');
    const control = name => form.elements.namedItem(name);
    const remove = byId('jobThemeDelete');
    const input = byId('jobThemeFile');
    const preview = form.querySelector('.jt-preview');
    let renderChoices, editing, confirmRemove = false;

    function colors(id, labels) {
        for (const [name, text] of Object.entries(labels)) {
            const label = document.createElement('label');
            const field = document.createElement('input');
            field.type = 'color';
            field.name = name;
            label.append(field, text);
            byId(id).appendChild(label);
        }
    }
    colors('jobThemeColors', { accent: '主色', page: '背景', surface: '面板', ink: '文字', soft: '浅底' });
    colors('jobThemePieces', {
        once: '单次', loop: '循环', wave: '末波', plant: '植物',
        board: '工具', action: '通用', time: '计时', skill: '技能'
    });

    function message(text = '', error = false) {
        const status = byId('jobThemeStatus');
        status.textContent = text;
        status.classList.toggle('jt-error', error);
        if (text) status.scrollIntoView({ block: 'nearest' });
    }

    function showList(focusId) {
        form.hidden = true;
        byId('jobThemeList').hidden = false;
        byId('jobFrontendTitle').textContent = '选择界面';
        message();
        renderChoices(focusId);
    }

    function edit(mode) {
        editing = mode;
        const theme = mode.theme;
        byId('jobThemeList').hidden = true;
        form.hidden = false;
        form.querySelector('details').open = false;
        byId('jobFrontendTitle').textContent = '编辑界面';
        byId('jobFrontendHelp').textContent = '按钮和积木使用白字，建议选深色。导出的 JSON 可以分享给其他玩家。';
        for (const key of ['name', 'base', 'description']) control(key).value = theme[key];
        for (const [key, value] of Object.entries({ ...theme.colors, ...theme.layout })) control(key).value = value;
        confirmRemove = false;
        remove.textContent = '移除';
        byId('jobThemeSave').textContent = mode.id === jobFrontendMode() ? '保存并刷新' : '保存界面';
        jobThemes.apply(preview, theme);
        message();
        dialog.scrollTop = 0;
        control('name').select();
    }

    function readForm() {
        const draft = jobThemes.validate(jobThemes.template);
        for (const key of ['name', 'base', 'description']) draft[key] = control(key).value;
        for (const key of Object.keys(draft.colors)) draft.colors[key] = control(key).value;
        for (const key of Object.keys(draft.layout)) {
            const field = control(key);
            draft.layout[key] = field.type === 'number' ? field.valueAsNumber : field.value;
        }
        return draft;
    }

    form.oninput = () => {
        confirmRemove = false;
        remove.textContent = '移除';
        message();
        // 输入尚未完成时保留上一次有效的预览，主页面始终使用已选中的版本。
        const theme = readForm();
        try { jobThemes.apply(preview, { ...theme, name: jobThemes.template.name, description: '' }); }
        catch { /* 数值清空后等待下一次输入。 */ }
    };
    form.addEventListener('invalid', e => {
        const details = e.target.closest('details');
        if (details) details.open = true;
    }, true);

    function save(raw, id) {
        const active = id === jobFrontendMode();
        const added = jobThemes.save(raw, id);
        jobFrontendSyncThemes();
        if (active) {
            dialog.close();
            location.reload();
            return;
        }
        showList(added.id);
        message('已保存「' + added.theme.name + '」，点击名称即可使用。');
    }

    form.onsubmit = event => {
        event.preventDefault();
        try { save(readForm(), editing?.id); }
        catch (e) { message(e.message, true); }
    };
    remove.onclick = () => {
        if (!editing) return;
        const active = editing.id === jobFrontendMode();
        if (!confirmRemove) {
            confirmRemove = true;
            remove.textContent = '确认移除';
            message(active ? '移除当前界面后将刷新并返回经典界面。' : '再次点击确认移除。需要保留副本时，请先导出。');
            return;
        }
        try {
            jobThemes.remove(editing.id);
            if (localStorage.getItem(JOB_FRONTEND_KEY) === editing.id) jobFrontendSet('classic');
            jobFrontendSyncThemes();
            if (active) {
                dialog.close();
                location.reload();
            } else {
                showList(jobFrontendMode());
                message('已移除「' + editing.label + '」。');
            }
        } catch (e) { message(e.message, true); }
    };

    function download(filename, text, type) {
        const file = new Blob([text], { type });
        const link = document.createElement('a');
        link.href = URL.createObjectURL(file);
        link.download = filename;
        dialog.appendChild(link);
        link.click();
        setTimeout(() => { URL.revokeObjectURL(link.href); link.remove(); }, 500);
    }

    function downloadTheme(raw) {
        const theme = jobThemes.validate(raw);
        const filename = theme.name.replace(/[\\/:*?"<>|]/g, '_') + '.maapvz-ui.json';
        download(filename, JSON.stringify(theme, null, 4), 'application/json');
    }

    input.onchange = async () => {
        const file = input.files[0];
        input.value = '';
        if (!file) return;
        try {
            if (file.size > jobThemes.maxBytes) throw new Error('界面文件超过 64 KB，请检查是否选错了文件。');
            const text = await file.text();
            if (dialog.open && form.hidden) save(JSON.parse(text.replace(/^\uFEFF/, '')));
        } catch (e) {
            message(e instanceof SyntaxError ? '无法解析 JSON，请检查界面扩展文件。' : e.message, true);
        }
    };
    byId('jobThemeImport').onclick = () => input.click();
    byId('jobThemePrompt').onclick = () => {
        download('MaaPvz-界面扩展提示词.txt', jobThemes.prompt(), 'text/plain;charset=utf-8');
        message('把下载的提示词和想要的风格发给 AI，再点「导入扩展」选择它生成的 .maapvz-ui.json 文件。');
    };
    byId('jobThemeBack').onclick = () => showList(editing?.id || jobFrontendMode());
    byId('jobThemeTemplate').onclick = () => downloadTheme(jobThemes.template);
    byId('jobThemeExport').onclick = () => {
        try { downloadTheme(readForm()); }
        catch (e) { message(e.message, true); }
    };
    dialog.addEventListener('cancel', event => {
        if (form.hidden) return;
        event.preventDefault();
        showList(editing?.id || jobFrontendMode());
    });

    return {
        edit,
        open(render) {
            renderChoices = render;
            showList();
            dialog.scrollTop = 0;
        }
    };
})();
