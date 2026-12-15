(() => {
    'use strict';

    const make = window.workbenchElement;
    const tools = [
        ['brush', '画笔', 'B'],
        ['erase', '橡皮', 'E', 'M3 13 13 3a2 2 0 0 1 3 0l5 5a2 2 0 0 1 0 3L11 21H8l-5-5a2 2 0 0 1 0-3ZM8 8l9 9M11 21h10'],
        ['fill', '填充', 'G', 'M8 3 2 12l9 9 9-9L10 2M3 12h16M4 2l7 7M21 16s-2 2-2 4a2 2 0 0 0 4 0c0-2-2-4-2-4Z'],
        ['pick', '取色', 'I', 'M10 5l9 9M13 8l5-5a2.1 2.1 0 0 1 3 3l-5 5M11 7l-8 9v5h5l9-9'],
    ];

    function button(text, action, icon) {
        const item = make('button', text);
        item.type = 'button';
        item.addEventListener('click', action);
        if (icon) item.prepend(window.workbenchIcon(icon));
        return item;
    }

    function toolIcon(path) {
        if (!path) return window.workbenchIcon('pencil');
        const ns = 'http://www.w3.org/2000/svg';
        const icon = document.createElementNS(ns, 'svg');
        icon.setAttribute('viewBox', '0 0 24 24');
        icon.setAttribute('aria-hidden', 'true');
        icon.classList.add('icon');
        const line = document.createElementNS(ns, 'path');
        line.setAttribute('d', path);
        icon.append(line);
        return icon;
    }

    const rgb = hex => hex.slice(1).match(/../g).map(channel => parseInt(channel, 16));

    // Use the same five-bit rounding and expansion as the ROM encoder/decoder.
    function gbaColor(hex) {
        return '#' + rgb(hex).map(channel => {
            const v = Math.round(channel * 31 / 255);
            return ((v << 3) | (v >> 2)).toString(16).padStart(2, '0');
        }).join('');
    }

    function mapPixels(data, palette, current) {
        const colors = palette.map(rgb);
        const next = new Uint8Array(current.length);
        for (let i = 0; i < next.length; i++) {
            const [r, g, b, a] = data.subarray(i * 4, i * 4 + 4);
            if (a < 128) continue;
            let best = Infinity;
            for (let n = 1; n < colors.length; n++) {
                const [red, green, blue] = colors[n];
                const distance = (red - r) ** 2 + (green - g) ** 2 + (blue - b) ** 2;
                // Retain the original index when identical palette entries are tied.
                if (distance < best || (distance === best && current[i] === n)) {
                    next[i] = n;
                    best = distance;
                }
            }
        }
        return next;
    }

    async function readPng(file, width, height) {
        const header = new DataView(await file.slice(0, 24).arrayBuffer());
        if (header.byteLength < 24 || header.getUint32(0) !== 0x89504e47 || header.getUint32(4) !== 0x0d0a1a0a) {
            throw new Error('文件格式有误，请选择 PNG 图片。');
        }
        const sizeError = '图片尺寸不符，请选择 ' + width + ' × ' + height + ' 像素的 PNG。';
        if (header.getUint32(16) !== width || header.getUint32(20) !== height) throw new Error(sizeError);
        const bitmap = await createImageBitmap(file).catch(() => null);
        if (!bitmap) throw new Error('无法读取图片，请检查 PNG 是否损坏。');
        try {
            if (bitmap.width !== width || bitmap.height !== height) throw new Error(sizeError);
            const canvas = make('canvas');
            canvas.width = width;
            canvas.height = height;
            const ctx = canvas.getContext('2d');
            ctx.drawImage(bitmap, 0, 0);
            return ctx.getImageData(0, 0, width, height).data;
        } finally {
            bitmap.close();
        }
    }

    window.createCharacterEditor = (host, detail, onChange) => {
        const {width, height, editable, paletteEditable} = detail;
        const editor = make('div', undefined, 'char-editor');
        const bar = make('div', undefined, 'char-toolbar');
        const drawingTools = make('div', undefined, 'char-tools');
        const files = make('div', undefined, 'char-files');
        const layout = make('div', undefined, 'char-layout');
        const board = make('div', undefined, 'char-board');
        const viewport = make('div', undefined, 'char-viewport');
        const frame = make('div', undefined, 'char-frame');
        const cursor = make('span', undefined, 'char-cursor');
        const inspector = make('div', undefined, 'char-inspector');
        const status = make('div', undefined, 'char-hint');
        status.setAttribute('role', 'status');

        let selected = 1;
        let tool = editable ? 'brush' : 'pick';
        let stroke = null;
        let zoom = 1;
        let revision = 0;
        let destroyed = false;
        let pixels = Uint8Array.from(detail.pixels);
        let palette = detail.palette.slice();
        const past = [];
        const future = [];
        const snapshot = () => ({pixels: pixels.slice(), palette: palette.slice()});
        const different = (a, b) => a.reduce((n, value, i) => n + Number(value !== b[i]), 0);

        function surface(label) {
            const canvas = make('canvas');
            canvas.setAttribute('aria-label', label);
            canvas.width = width;
            canvas.height = height;
            return canvas;
        }

        const canvas = surface('人物像素画布，方向键移动光标，空格使用工具');
        const preview = surface('当前图片');
        const source = surface('原始图片');
        canvas.tabIndex = 0;
        const context = canvas.getContext('2d');
        const image = context.createImageData(width, height);

        function paint() {
            const colors = palette.map((hex, i) => [...rgb(hex), i ? 255 : 0]);
            pixels.forEach((value, i) => image.data.set(colors[value], i * 4));
            context.putImageData(image, 0, 0);
            preview.getContext('2d').putImageData(image, 0, 0);
        }

        function report() {
            const changed = different(pixels, detail.pixels);
            const colors = different(palette, detail.palette);
            const summary = [changed && (changed + ' 个像素'), colors && (colors + ' 个色位')].filter(Boolean).join('、');
            onChange({dirty: Boolean(summary), canUndo: !!past.length, canRedo: !!future.length, summary});
        }

        function commit(before) {
            if (!different(pixels, before.pixels) && !different(palette, before.palette)) return;
            past.push(before);
            if (past.length > 80) past.shift();
            future.length = 0;
            refresh();
        }

        function restore(from, to) {
            endStroke();
            if (!from.length) return;
            to.push(snapshot());
            ({pixels, palette} = from.pop());
            refresh();
        }

        function refresh() {
            revision++;
            status.textContent = '';
            paint();
            showPalette();
            report();
        }

        function selectTool(next) {
            tool = next;
            frame.classList.toggle('is-picking', next === 'pick');
            for (const item of drawingTools.children) item.setAttribute('aria-pressed', String(item.dataset.tool === tool));
        }

        for (const [name, label, key, path] of tools) {
            const item = button(label, () => selectTool(name));
            item.prepend(toolIcon(path));
            item.dataset.tool = name;
            item.title = label + ' (' + key + ')';
            item.disabled = !editable && name !== 'pick';
            drawingTools.append(item);
        }
        selectTool(tool);

        const flip = button('水平翻转', () => {
            const before = snapshot();
            for (let y = 0; y < height; y++) pixels.subarray(y * width, (y + 1) * width).reverse();
            commit(before);
        });
        const picker = make('input');
        picker.type = 'file';
        picker.accept = 'image/png';
        picker.hidden = true;
        const open = button('导入 PNG', () => picker.click(), 'upload');
        open.title = '导入同尺寸 PNG，按当前调色板匹配最近颜色';
        open.disabled = flip.disabled = !editable;
        picker.addEventListener('change', async () => {
            const file = picker.files[0];
            picker.value = '';
            if (!file || !editable) return;
            const originalRevision = revision;
            open.disabled = true;
            try {
                const data = await readPng(file, width, height);
                if (destroyed) return;
                if (stroke || revision !== originalRevision) throw new Error('编辑内容已更改，请重新导入。');
                const before = snapshot();
                pixels = mapPixels(data, palette, pixels);
                commit(before);
                status.classList.remove('field-error');
                status.textContent = '已按当前调色板匹配颜色，透明度低于 50% 的像素已设为透明。';
            } catch (error) {
                status.classList.add('field-error');
                status.textContent = error.message;
            } finally {
                open.disabled = false;
            }
        });
        const save = button('导出 PNG', () => {
            const link = make('a');
            link.download = 'trainer-' + detail.key.replaceAll(':', '-') + '.png';
            link.href = canvas.toDataURL('image/png');
            link.click();
        }, 'download');
        files.append(flip, picker, open, save);
        bar.append(drawingTools, files);

        const swatches = make('div', undefined, 'char-swatches');
        const colorLabel = make('label', undefined, 'char-current');
        const colorName = make('code');
        const color = make('input');
        color.type = 'color';
        color.setAttribute('aria-label', '修改选中色位');
        const colorAction = make('span');
        colorLabel.append(color, colorName, colorAction);
        color.addEventListener('change', () => {
            if (!selected || !editable || !paletteEditable) return;
            const before = snapshot();
            palette[selected] = gbaColor(color.value);
            color.value = palette[selected];
            commit(before);
        });
        for (let i = 0; i < palette.length; i++) {
            const swatch = button('', () => selectColor(i));
            swatch.className = 'char-swatch';
            swatches.append(swatch);
        }

        function showPalette() {
            palette.forEach((hex, i) => {
                const swatch = swatches.children[i];
                if (i) swatch.style.backgroundColor = hex;
                swatch.title = '色位 ' + i + (i ? ' · ' + hex.toUpperCase() : ' · 透明');
                swatch.setAttribute('aria-label', swatch.title);
                swatch.setAttribute('aria-pressed', String(i === selected));
            });
            color.value = palette[selected];
            color.disabled = !editable || !paletteEditable || !selected;
            color.hidden = !selected;
            colorName.textContent = String(selected).padStart(2, '0') + '  ' + (selected ? palette[selected].toUpperCase() : '透明');
            colorAction.textContent = !selected ? '固定色位' : color.disabled ? '只读' : '改色';
        }

        function selectColor(index) {
            selected = index;
            if (editable && (tool === 'pick' || tool === 'erase')) selectTool('brush');
            showPalette();
        }

        const compare = make('div', undefined, 'char-compare');
        for (const [label, target] of [['原图', source], ['当前', preview]]) {
            const figure = make('figure');
            figure.append(target, make('figcaption', label));
            compare.append(figure);
        }
        const paletteTitle = make('div', undefined, 'char-title');
        paletteTitle.append(make('strong', '调色板'), make('small', palette.length + ' 色 · RGB555'));
        inspector.append(paletteTitle, swatches, colorLabel, compare,
            make('small', editable ? '右键或按住 Alt 点击取色。导入同尺寸 PNG 时，颜色会自动匹配到当前调色板。' : '只读资源，可取色或导出图片。'));

        const footer = make('div', undefined, 'char-footer');
        const position = make('code');
        const gridLabel = make('label', '网格');
        const grid = make('input');
        grid.type = 'checkbox';
        gridLabel.prepend(grid);
        grid.addEventListener('change', () => frame.classList.toggle('has-grid', grid.checked));
        const size = make('select');
        size.setAttribute('aria-label', '画布缩放');
        size.add(new Option('适应', '0'));
        for (const n of [1, 2, 4, 6, 8, 10, 12, 16]) size.add(new Option(n + '×', n));
        footer.append(position, gridLabel, size);

        function resize() {
            const fit = Math.max(1, Math.floor(Math.min((viewport.clientWidth - 20) / width, (viewport.clientHeight - 20) / height)));
            zoom = Number(size.value) || fit;
            size.options[0].text = '适应 ' + fit + '×';
            frame.style.setProperty('--pixel', zoom + 'px');
            canvas.style.width = zoom * width + 'px';
            canvas.style.height = zoom * height + 'px';
        }
        size.addEventListener('change', resize);
        const observer = new ResizeObserver(resize);

        let point = {x: Math.floor(width / 2), y: Math.floor(height / 2)};
        function display(at) {
            cursor.hidden = !at;
            if (!at) {
                position.textContent = width + ' × ' + height + ' px';
                return;
            }
            point = at;
            cursor.style.left = (at.x * 100 / width) + '%';
            cursor.style.top = (at.y * 100 / height) + '%';
            position.textContent = at.x + ', ' + at.y + ' · 色位 ' + pixels[at.y * width + at.x];
        }

        function locate(event) {
            const box = canvas.getBoundingClientRect();
            const x = Math.floor((event.clientX - box.left) / zoom);
            const y = Math.floor((event.clientY - box.top) / zoom);
            return x >= 0 && x < width && y >= 0 && y < height ? {x, y} : null;
        }

        function fill(start) {
            const old = pixels[start];
            if (old === selected) return;
            const queue = [start];
            while (queue.length) {
                const i = queue.pop();
                if (pixels[i] !== old) continue;
                pixels[i] = selected;
                if (i % width) queue.push(i - 1);
                if ((i + 1) % width) queue.push(i + 1);
                if (i >= width) queue.push(i - width);
                if (i + width < pixels.length) queue.push(i + width);
            }
        }

        function drawTo(at) {
            if (!at) {
                stroke.last = null;
                return;
            }
            const {x, y} = stroke.last ?? at;
            const dx = at.x - x;
            const dy = at.y - y;
            const steps = Math.max(Math.abs(dx), Math.abs(dy), 1);
            for (let i = 0; i <= steps; i++) {
                pixels[Math.round(y + dy * i / steps) * width + Math.round(x + dx * i / steps)] = stroke.index;
            }
            stroke.last = at;
            paint();
        }

        function start(at, pick, pointerId) {
            const i = at.y * width + at.x;
            if (!editable || pick || tool === 'pick') {
                selectColor(pixels[i]);
            } else if (tool === 'fill' || pointerId === undefined) {
                const before = snapshot();
                if (tool === 'fill') fill(i);
                else pixels[i] = tool === 'erase' ? 0 : selected;
                commit(before);
            } else {
                stroke = {pointerId, before: snapshot(), index: tool === 'erase' ? 0 : selected};
                canvas.setPointerCapture(pointerId);
                drawTo(at);
            }
            display(at);
        }

        function endStroke() {
            if (!stroke) return;
            const {before} = stroke;
            stroke = null;
            commit(before);
        }

        canvas.addEventListener('contextmenu', event => event.preventDefault());
        canvas.addEventListener('pointerdown', event => {
            const at = locate(event);
            if (!at || stroke || ![0, 2].includes(event.button)) return;
            event.preventDefault();
            canvas.focus({preventScroll: true});
            start(at, event.altKey || event.button === 2, event.pointerId);
        });
        canvas.addEventListener('pointermove', event => {
            if (stroke && event.pointerId !== stroke.pointerId) return;
            const at = locate(event);
            if (stroke) drawTo(at);
            display(at);
        });
        for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
            canvas.addEventListener(type, event => {
                if (stroke?.pointerId === event.pointerId) endStroke();
            });
        }
        canvas.addEventListener('pointerleave', () => display(null));
        canvas.addEventListener('blur', () => display(null));
        canvas.addEventListener('focus', () => display(point));
        editor.addEventListener('keydown', event => {
            if (event.isComposing || event.metaKey || event.ctrlKey || event.altKey || stroke || !editable ||
                event.target.matches('input,select')) return;
            const shortcut = tools.find(([, , key]) => key === event.key.toUpperCase());
            if (shortcut) {
                event.preventDefault();
                selectTool(shortcut[0]);
                return;
            }
            if (event.target !== canvas) return;
            const {x, y} = point;
            const arrows = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
            if (event.key === ' ') {
                event.preventDefault();
                start(point, false);
            } else if (arrows[event.key]) {
                event.preventDefault();
                const [dx, dy] = arrows[event.key];
                display({x: Math.min(width - 1, Math.max(0, x + dx)), y: Math.min(height - 1, Math.max(0, y + dy))});
                cursor.scrollIntoView({block: 'nearest', inline: 'nearest'});
            }
        });

        frame.append(canvas, cursor);
        viewport.append(frame);
        board.append(viewport, footer);
        layout.append(board, inspector);
        editor.append(bar, status, layout);
        host.replaceChildren(editor);
        observer.observe(viewport);
        resize();
        display(null);
        refresh();
        source.getContext('2d').putImageData(image, 0, 0);

        return {
            payload() {
                endStroke();
                const payload = {pixels: Array.from(pixels)};
                if (paletteEditable && different(palette, detail.palette)) payload.palette = palette.slice();
                return payload;
            },
            undo: () => restore(past, future),
            redo: () => restore(future, past),
            destroy() {
                destroyed = true;
                observer.disconnect();
                editor.remove();
            },
        };
    };
})();
