// 模型：GPT-6，思考强度：未知。拖拽只负责命中与预览，投放后由编辑器统一修改作业。
window.bindAutoPlayDrag = function (root, onDrop) {
    const selector = '[data-block-kind], [data-step]';
    let drag = null, swallowClick = false, frame = 0;

    function overlay(el, className) {
        el.classList.add(className);
        el.inert = true;
        el.setAttribute('aria-hidden', 'true');
        Object.assign(el.style, {position: 'fixed', pointerEvents: 'none', margin: '0'});
        root.append(el);
        return el;
    }

    function start() {
        const {source, id} = drag;
        const ghost = source.cloneNode(true);
        ghost.removeAttribute('id');
        ghost.querySelectorAll('[id]').forEach(el => el.removeAttribute('id'));
        ghost.style.width = source.getBoundingClientRect().width + 'px';
        drag.ghost = overlay(ghost, 'ap-drag-ghost');
        drag.line = overlay(document.createElement('div'), 'ap-drop-line');
        source.classList.add('ap-drag-source');
        root.classList.add('ap-dragging');
        source.setPointerCapture(id);
        swallowClick = true;
    }

    function locate(hit, y) {
        const cell = hit?.closest('#gridEarly [data-ap-cell]');
        if (cell && root.contains(cell)) return {target: null, after: false, cell};
        const orders = root.querySelector('#orders');
        if (!orders || !root.querySelector('#apCanvas')?.contains(hit)) return null;

        let target = hit.closest('[data-step]');
        if (!target || !orders.contains(target)) {
            // 留白处按最近的积木边缘定位，兼容嵌套的分支和不同高度的积木。
            target = null;
            let best = Infinity;
            for (const el of orders.querySelectorAll('[data-step]')) {
                const {top, bottom, height} = el.getBoundingClientRect();
                if (!height) continue;
                const distance = Math.min(Math.abs(y - top), Math.abs(y - bottom));
                if (distance < best) {
                    target = el;
                    best = distance;
                }
            }
        }
        const {left, width, top, bottom} = (target || orders).getBoundingClientRect();
        const after = !!target && y >= (top + bottom) / 2;
        Object.assign(drag.line.style, {
            left: left + 'px', width: width + 'px', top: (after ? bottom : top) + 'px'
        });
        return {target, after, cell: null};
    }

    function scrollEdge(el, y, top, bottom) {
        const margin = Math.min(48, (bottom - top) / 4);
        const delta = Math.min(0, y - top - margin) + Math.max(0, y - bottom + margin);
        if (!delta) return false;
        const before = el.scrollTop;
        el.scrollTop += Math.sign(delta) * Math.ceil(Math.abs(delta) / 3);
        return el.scrollTop !== before;
    }

    function preview() {
        frame = 0;
        const {x, y, ghost, line, source} = drag;
        if (!source.isConnected) return cancel();
        ghost.style.left = Math.max(0, Math.min(x + 12, innerWidth - ghost.offsetWidth)) + 'px';
        ghost.style.top = Math.max(0, Math.min(y + 12, innerHeight - ghost.offsetHeight)) + 'px';
        const hit = document.elementFromPoint(x, y);
        const canvas = root.querySelector('#apCanvas');
        let scrolled = false;
        if (canvas?.contains(hit)) {
            const {top, bottom} = canvas.getBoundingClientRect();
            scrolled = scrollEdge(canvas, y, Math.max(0, top), Math.min(innerHeight, bottom));
        }
        scrolled = scrolled || scrollEdge(document.scrollingElement, y, 0, innerHeight);
        if (scrolled) frame = requestAnimationFrame(preview);
        const drop = locate(scrolled ? document.elementFromPoint(x, y) : hit, y);
        line.hidden = !drop || !!drop.cell;
        if (drag.cell !== drop?.cell) {
            drag.cell?.classList.remove('ap-cell-target');
            drag.cell = drop?.cell;
            drag.cell?.classList.add('ap-cell-target');
        }
    }

    function cancel() {
        if (!drag) return;
        const {source, id, ghost, line, cell} = drag;
        drag = null;
        cancelAnimationFrame(frame);
        frame = 0;
        if (source.hasPointerCapture(id)) source.releasePointerCapture(id);
        source.classList.remove('ap-drag-source');
        root.classList.remove('ap-dragging');
        cell?.classList.remove('ap-cell-target');
        ghost?.remove();
        line?.remove();
    }

    // 捕获拖拽完成后浏览器补发的点击，保留正常轻点和键盘激活。
    document.addEventListener('pointerdown', () => { swallowClick = false; }, true);
    document.addEventListener('click', e => {
        if (!swallowClick || !e.detail) return;
        swallowClick = false;
        e.preventDefault();
        e.stopImmediatePropagation();
    }, true);
    root.addEventListener('dragstart', e => {
        if (e.target.closest(selector)) e.preventDefault();
    });
    root.addEventListener('pointerdown', e => {
        if (drag || !e.isPrimary || e.button !== 0) return;
        const source = e.target.closest(selector);
        if (!source || source.matches(':disabled') || !root.contains(source)) return;
        const control = e.target.closest('input, select, textarea, button, a, [contenteditable]');
        if (control && control !== source) return;
        if (e.pointerType === 'touch' && !e.target.closest('.ap-grip')) return;
        drag = {source, id: e.pointerId, x: e.clientX, y: e.clientY};
    });
    document.addEventListener('pointermove', e => {
        if (drag?.id !== e.pointerId) return;
        if (!drag.source.isConnected || !(e.buttons & 1)) return cancel();
        if (!drag.ghost) {
            if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 5) return;
            start();
        }
        e.preventDefault();
        drag.x = e.clientX;
        drag.y = e.clientY;
        if (!frame) frame = requestAnimationFrame(preview);
    }, {capture: true, passive: false});
    document.addEventListener('pointerup', e => {
        if (drag?.id !== e.pointerId) return;
        const {source, ghost} = drag;
        const drop = ghost && source.isConnected && locate(document.elementFromPoint(e.clientX, e.clientY), e.clientY);
        cancel();
        if (drop) onDrop({source, ...drop});
    }, true);
    document.addEventListener('pointercancel', e => { if (drag?.id === e.pointerId) cancel(); }, true);
    root.addEventListener('lostpointercapture', e => {
        if (drag?.id === e.pointerId && drag.source === e.target) cancel();
    });
    document.addEventListener('keydown', e => {
        if (drag && e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            cancel();
        }
    }, true);
    window.addEventListener('blur', cancel);
};
