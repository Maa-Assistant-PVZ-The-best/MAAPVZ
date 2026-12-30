// 玩家界面的文件只包含外观参数。本机标识独立保存，不随文件导入或导出。
const jobThemes = (() => {
    'use strict';

    const storageKey = 'maapvz_job_themes_v1';
    const template = Object.freeze({
        format: 'maapvz-ui', version: 1, name: '鸢尾蓝',
        description: '蓝紫色积木，浅色点阵画布', base: 'classic',
        colors: Object.freeze({
            accent: '#5347BF', page: '#F3F4FC', surface: '#FFFFFF', ink: '#242447', soft: '#E6E7FB',
            once: '#4157B7', loop: '#7951B4', wave: '#B63467', plant: '#147764',
            board: '#A83978', action: '#2864B8', time: '#08758C', skill: '#6E43BD'
        }),
        layout: Object.freeze({ size: 14, radius: 12, gap: 8, palette: 'left', blocks: 'fit', canvas: 'dots' })
    });
    const ranges = { size: [12, 17], radius: [0, 18], gap: [4, 14] };
    const choices = { palette: ['left', 'right'], blocks: ['fit', 'wide'], canvas: ['dots', 'plain', 'grid'] };
    const reserved = new Set(['classic', '经典', 'organic', '有机', '新', 'new', '1', 'on']);
    const maxBytes = 65536;

    // 提示词使用导入器的字段、取值范围和完整模板，便于离线交给其他 AI。
    function prompt() {
        const dimensions = Object.entries(ranges).map(([key, [min, max]]) => key + ' ' + min + '–' + max);
        const options = Object.entries(choices).map(([key, values]) => key + ' 选 ' + values.join(' / '));
        return `请为 MaaPvz 无尽挑战作业集编辑器生成一个可直接导入的前端界面扩展包。
优先采用我随附的风格要求或参考图。如果没有指定风格，请自行设计一套清晰、易读、配色有辨识度的界面，直接交付成品。

交付要求
请提供一个可下载的 UTF-8 文件，命名为「界面名称.maapvz-ui.json」，不超过 ${maxBytes} 字节。如无法提供文件，只输出完整 JSON 原文，不加 Markdown 代码围栏或说明。
扩展包只配置作业集外观和积木布局。不要修改项目代码、作业数据或执行逻辑，不要添加 HTML、CSS、脚本或外部资源。

设计与格式
1. 沿用下方示例的全部字段、层级和类型。format 固定为 "${template.format}"，version 固定为数字 ${template.version}。根对象直接放这些字段，不加 id、theme 等额外字段。
2. 为新设计起名。name 去除首尾空格后为 1–24 个字符，不能使用 ${[...reserved].join('、')}（忽略大小写）。description 用不超过 80 个字符简述风格。两者都用单行纯文本，不含尖括号或控制字符。
3. base 选 classic（经典网格）或 organic（有机界面，带植物轮盘和链条星图）。
4. colors 的每项必须为六位十六进制色值 "#RRGGBB"。page 是页面背景，surface 是面板，soft 是辅助底色，ink 是正文，accent 是主按钮和强调色。正文与底色要有足够对比。
5. once、loop、wave 分别用于单次、循环、末波链条。plant、board、action、time、skill 分别用于植物、棋盘工具、通用动作、计时、技能积木。主按钮、链条和积木上有白字，请选足够深且容易区分的底色。
6. layout 的字号、圆角、间距依次为 ${dimensions.join('，')}，包含边界，用数字，不带 px。桌面积木库位置、桌面积木宽度、画布背景依次为 ${options.join('，')}。fit 跟随内容，wide 铺满链条。

交付前请检查 JSON 能直接解析，无注释、尾随逗号或额外字段，并逐项核对类型、取值范围和文字可读性。
以下是完整的格式示例。请按新设计替换名称、说明、配色和布局。

${JSON.stringify(template, null, 4)}
`;
    }

    function checkFields(value, schema, label) {
        if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(label + '应为 JSON 对象。');
        const proto = Object.getPrototypeOf(value);
        if (proto && Object.getPrototypeOf(proto) !== null) throw new Error(label + '只能使用普通对象。');
        for (const key of Object.keys(value)) {
            if (!Object.prototype.hasOwnProperty.call(schema, key)) throw new Error(label + '包含不支持的字段「' + key + '」。');
        }
    }

    function validate(raw) {
        checkFields(raw, template, '界面文件');
        const { format, version, base, description = '', colors = {}, layout = {} } = raw;
        if (format !== template.format) throw new Error('请选择 MaaPvz 界面文件。');
        if (version !== template.version) throw new Error('当前仅支持版本 1 的界面文件。');
        if (!['classic', 'organic'].includes(base)) throw new Error('基础界面应为 classic 或 organic。');
        const name = typeof raw.name === 'string' ? raw.name.trim() : '';
        if (!name || [...name].length > 24) throw new Error('界面名称应为 1 至 24 个字符。');
        if (reserved.has(name.toLowerCase())) throw new Error('这个名称已被内置界面使用，请换一个名称。');
        if (typeof description !== 'string' || [...description].length > 80) throw new Error('界面说明最多 80 个字符。');
        if (/[<>\u0000-\u001F\u007F]/.test(name + description)) throw new Error('名称和说明请使用单行纯文本。');

        checkFields(colors, template.colors, '配色');
        checkFields(layout, template.layout, '布局');
        for (const [key, color] of Object.entries(colors)) {
            if (typeof color !== 'string' || !/^#[\da-f]{6}$/i.test(color)) throw new Error(key + ' 的颜色格式应为 #RRGGBB。');
        }
        const settings = { ...template.layout, ...layout };
        for (const [key, [min, max]] of Object.entries(ranges)) {
            const value = settings[key];
            if (!Number.isFinite(value) || value < min || value > max) throw new Error(key + ' 应为 ' + min + ' 至 ' + max + ' 之间的数字。');
        }
        for (const [key, options] of Object.entries(choices)) {
            if (!options.includes(settings[key])) throw new Error(key + ' 只支持 ' + options.join('、') + '。');
        }
        return { format, version, name, description: description.trim(), base, colors: { ...template.colors, ...colors }, layout: settings };
    }

    function load() {
        const entries = [];
        let rows;
        try { rows = JSON.parse(localStorage.getItem(storageKey)); } catch { return entries; }
        if (!Array.isArray(rows)) return entries;
        const ids = new Set();
        for (const row of rows) {
            const id = row?.id;
            if (typeof id !== 'string' || !/^theme-[a-z0-9-]+$/.test(id) || ids.has(id)) continue;
            try {
                entries.push({ id, theme: validate(row.theme) });
                ids.add(id);
            } catch { /* 单条损坏不影响其他界面。 */ }
        }
        return entries;
    }

    function write(entries) {
        try { localStorage.setItem(storageKey, JSON.stringify(entries)); }
        catch { throw new Error('无法保存界面，请允许浏览器使用本地存储并检查剩余空间。'); }
    }

    function save(raw, id = '') {
        const theme = validate(raw);
        const entries = load();
        const index = entries.findIndex(item => item.id === id);
        if (id && index < 0) throw new Error('要编辑的界面已不存在，请重新选择。');
        const names = new Set(entries.filter(item => item.id !== id).map(item => item.theme.name.toLowerCase()));
        const original = [...theme.name];
        for (let n = 2; names.has(theme.name.toLowerCase()); n++) {
            const suffix = ' (' + n + ')';
            theme.name = original.slice(0, 24 - suffix.length).join('') + suffix;
        }
        if (!id) {
            let stamp = Date.now();
            do { id = 'theme-' + (stamp++).toString(36); } while (entries.some(item => item.id === id));
        }
        const entry = { id, theme };
        entries[index < 0 ? entries.length : index] = entry;
        write(entries);
        return entry;
    }

    function remove(id) {
        const entries = load();
        const remaining = entries.filter(item => item.id !== id);
        if (remaining.length !== entries.length) write(remaining);
    }

    function apply(element, theme) {
        const { colors, layout } = validate(theme);
        for (const [key, value] of Object.entries({ ...colors, ...layout })) {
            element.style.setProperty('--jt-' + key, typeof value === 'number' ? value + 'px' : value);
        }
        for (const key of Object.keys(choices)) element.dataset[key] = layout[key];
    }

    return { template, prompt, maxBytes, validate, load, save, remove, apply };
})();
