// 界面包只在内存中拆装。这里检查文件格式和大小，不执行扩展代码。
const jobUiPackage = (() => {
    'use strict';
    const maxBytes = 1024 * 1024;
    const manifestKeys = ['format', 'version', 'name', 'description'];
    const sources = { html: 'index.html', css: 'style.css', js: 'app.js' };
    const files = ['manifest.json', ...Object.values(sources)];
    const encoder = new TextEncoder();
    const decoder = new TextDecoder('utf-8', { fatal: true });

    function checkKeys(value, keys) {
        if (!value || typeof value !== 'object' || Array.isArray(value)
            || Object.keys(value).some(key => !keys.includes(key))) {
            throw new Error('界面包字段不符，请对照模板检查文件。');
        }
    }

    function validate(raw) {
        checkKeys(raw, [...manifestKeys, ...Object.keys(sources)]);
        const { format, version, html, css, js } = raw;
        if (format !== 'maapvz-ui' || version !== 2) throw new Error('请选择 MaaPvz 版本 2 界面包。');
        const { name, description } = jobThemes.validate({
            format, version: 1, base: 'classic', name: raw.name, description: raw.description
        });
        let size = encoder.encode(JSON.stringify({ format, version, name, description })).length;
        for (const [key, filename] of Object.entries(sources)) {
            const value = raw[key];
            if (typeof value !== 'string' || !value.trim() || value.includes('\0')) {
                throw new Error(filename + ' 必须是非空文本。');
            }
            size += encoder.encode(value).length;
        }
        if (size > maxBytes) throw new Error('界面包内容超过 1 MiB。');
        if (/<(?:!doctype|\/?(?:html|head|body|base|link|meta|script|style|iframe|object|embed))(?=[\s/>])/i.test(html)) {
            throw new Error('index.html 只放页面主体片段，样式和脚本请放在 style.css 和 app.js。');
        }
        return { format, version, name, description, html, css, js };
    }

    function description() {
        return [
            '交付「界面名称.maapvz-ui.zip」。用普通 ZIP（存储或 Deflate，不加密），根目录只放以下四个 UTF-8 非空文本文件，解压后合计不超过 1 MiB。',
            'manifest.json 只写 {"format":"maapvz-ui","version":2,"name":"新界面名称","description":"简述功能与风格"}。name 为 1–24 字符，不能是 classic、经典、organic、有机、新、new、1、on（忽略大小写）。description 最多 80 字符。两者均用单行纯文本，不含尖括号或控制字符。',
            'index.html 只写 body 内的 HTML 片段。不要写 DOCTYPE、html、head、body、base、link、meta、script、style、iframe、object、embed 标签或内联事件。',
            'style.css 写完整 CSS。app.js 写普通浏览器 JavaScript 并用 addEventListener 绑定事件。宿主负责组装页面。图片和字体如有需要请内嵌为 data: URL，不依赖外链或其他文件。',
            '若无法输出 ZIP，可交付单个 UTF-8 的 .maapvz-ui.json 文件（最多 1 MiB）。在上述 manifest 的同一根对象内添加 html、css、js 三个字符串字段，分别存放完整源码。用 JSON 序列化正确转义，不能有注释、代码围栏或额外字段。'
        ].join('\n');
    }

    function crc32(bytes) {
        let crc = -1;
        for (const byte of bytes) {
            crc ^= byte;
            for (let i = 0; i < 8; i++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
        }
        return ~crc >>> 0;
    }

    // 固定四文件、无压缩的标准 ZIP，老 WebView 也能直接回读。
    function zip(raw) {
        const { html, css, js, ...manifest } = validate(raw);
        const entries = [JSON.stringify(manifest), html, css, js];
        const local = [], central = [];
        let offset = 0, length = 0;
        files.forEach((filename, index) => {
            const name = encoder.encode(filename), data = encoder.encode(entries[index]);
            const header = new DataView(new ArrayBuffer(30));
            header.setUint32(0, 0x04034b50, true);
            header.setUint16(4, 20, true);
            header.setUint16(6, 0x800, true);
            header.setUint16(12, 33, true); // DOS 日期 1980-01-01
            header.setUint32(14, crc32(data), true);
            header.setUint32(18, data.length, true);
            header.setUint32(22, data.length, true);
            header.setUint16(26, name.length, true);
            local.push(header, name, data);

            const record = new DataView(new ArrayBuffer(46));
            record.setUint32(0, 0x02014b50, true);
            record.setUint16(4, 20, true);
            new Uint8Array(record.buffer).set(new Uint8Array(header.buffer, 4), 6);
            record.setUint32(42, offset, true);
            central.push(record, name);
            offset += header.byteLength + name.length + data.length;
            length += record.byteLength + name.length;
        });
        const end = new DataView(new ArrayBuffer(22));
        end.setUint32(0, 0x06054b50, true);
        end.setUint16(8, files.length, true);
        end.setUint16(10, files.length, true);
        end.setUint32(12, length, true);
        end.setUint32(16, offset, true);
        return new Blob([...local, ...central, end], { type: 'application/zip' });
    }

    function expect(ok) {
        if (!ok) throw new Error('ZIP 损坏或格式不支持，请使用未加密的普通 ZIP。');
    }

    async function inflate(data, size) {
        let stream;
        try { stream = new DecompressionStream('deflate-raw'); }
        catch { throw new Error('当前浏览器不支持 Deflate，请使用不压缩的 ZIP 或 JSON 包。'); }
        // 小块输入，输出不得超过已检查的声明长度，避免先把整个压缩流展开。
        let start = 0;
        const reader = new ReadableStream({
            pull(controller) {
                if (start >= data.length) return controller.close();
                controller.enqueue(data.subarray(start, start + 4096));
                start += 4096;
            }
        }).pipeThrough(stream).getReader();
        const result = new Uint8Array(size);
        let position = 0;
        try {
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                expect(position + value.length <= size);
                result.set(value, position);
                position += value.length;
            }
        } catch {
            await reader.cancel().catch(() => {});
            throw new Error('ZIP 解压失败，请检查文件是否完整。');
        }
        expect(position === size);
        return result;
    }

    function decode(bytes) {
        try { return decoder.decode(bytes); }
        catch { throw new Error('界面包文件请使用 UTF-8 编码。'); }
    }

    // 只接受四个固定文件，可共用一层目录。校验中央目录、本地文件头和实际内容。
    async function unzip(bytes) {
        const view = new DataView(bytes.buffer);
        const u16 = offset => view.getUint16(offset, true);
        const u32 = offset => view.getUint32(offset, true);
        let end = bytes.length - 22;
        const min = Math.max(0, end - 65535);
        while (end >= min && (u32(end) !== 0x06054b50 || end + 22 + u16(end + 20) !== bytes.length)) end--;
        expect(end >= min && u32(end + 4) === 0);
        const count = u16(end + 10), central = u32(end + 16);
        expect(count === u16(end + 8) && central + u32(end + 12) === end);
        const entries = new Map();
        const badFiles = 'ZIP 请只包含 ' + files.join('、') + '，且放在同一目录。';
        if (count !== files.length && count !== files.length + 1) throw new Error(badFiles);
        const spans = [];
        let position = central, total = 0, root;
        for (let i = 0; i < count; i++) {
            const p = position;
            expect(p + 46 <= end && u32(p) === 0x02014b50 && u16(p + 34) === 0);
            const flags = u16(p + 8), method = u16(p + 10);
            expect(!(flags & ~0x080e) && (method === 0 || method === 8));
            const crc = u32(p + 16), packed = u32(p + 20), size = u32(p + 24);
            total += size;
            if (total > maxBytes) throw new Error('界面包解压后超过 1 MiB。');
            const n = u16(p + 28);
            position = p + 46 + n + u16(p + 30) + u16(p + 32);
            expect(position <= end);
            const path = decode(bytes.subarray(p + 46, p + 46 + n));
            const slash = path.lastIndexOf('/');
            const dir = path.slice(0, slash + 1), name = path.slice(slash + 1);
            if (root === undefined) root = dir;
            if (dir !== root || (dir && !/^(?!\.{1,2}\/)[^\\/:<>"|?*\x00-\x1f]+\/$/.test(dir))
                || entries.has(name) || !(files.includes(name) || (!name && dir && !size))) throw new Error(badFiles);

            const local = u32(p + 42);
            expect(local + 30 <= central && u32(local) === 0x04034b50);
            expect(u16(local + 6) === flags && u16(local + 8) === method && u16(local + 26) === n);
            const start = local + 30 + n + u16(local + 28);
            expect(start + packed <= central && decode(bytes.subarray(local + 30, local + 30 + n)) === path);
            // 流式打包器把 CRC 和长度放在正文之后的数据描述符里，签名可省略。
            let endOfEntry = start + packed;
            let lengths = local + 14;
            if (flags & 8) {
                lengths = endOfEntry + (u32(endOfEntry) === 0x08074b50 ? 4 : 0);
                endOfEntry = lengths + 12;
                expect(endOfEntry <= central);
            }
            expect(u32(lengths) === crc && u32(lengths + 4) === packed && u32(lengths + 8) === size);
            spans.push({ local, endOfEntry });
            const data = bytes.subarray(start, start + packed);
            const plain = method === 8 ? await inflate(data, size) : data;
            expect(plain.length === size && crc32(plain) === crc);
            entries.set(name, decode(plain));
        }
        expect(position === end);
        // 目录记录可乱序，但本地文件不能重叠或夹带未登记内容。
        let next = 0;
        for (const span of spans.sort((a, b) => a.local - b.local)) {
            expect(span.local === next);
            next = span.endOfEntry;
        }
        expect(next === central);
        if (!files.every(name => entries.has(name))) throw new Error(badFiles);
        const raw = JSON.parse(entries.get('manifest.json'));
        checkKeys(raw, manifestKeys);
        for (const [key, file] of Object.entries(sources)) raw[key] = entries.get(file);
        return validate(raw);
    }

    async function read(file) {
        // ZIP 额外预留目录和压缩头部开销，正文仍受 1 MiB 限制。
        if (file.size > maxBytes + 65536) throw new Error('界面包过大，请将内容控制在 1 MiB 以内。');
        const bytes = new Uint8Array(await file.arrayBuffer());
        if (/\.zip$/i.test(file.name) || (bytes[0] === 80 && bytes[1] === 75)) return unzip(bytes);
        if (bytes.length > maxBytes) throw new Error('界面 JSON 文件超过 1 MiB。');
        const raw = JSON.parse(decode(bytes));
        if (raw?.version === 1) {
            if (bytes.length > jobThemes.maxBytes) throw new Error('界面文件超过 64 KB，请检查是否选错了文件。');
            return raw;
        }
        return validate(raw);
    }

    return { validate, read, zip, description };
})();
