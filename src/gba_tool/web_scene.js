(() => {
    'use strict';
    const create = window.workbenchElement;
    const colors = {npc: '#1749b6', sign: '#8f4716', warp: '#a22661', trigger: '#5e31aa'};
    const glyphs = {npc: '人', sign: '标', warp: '门', trigger: '触'};
    const masks = {tile: 1023, collision: 3072, height: 61440};
    const shifts = {tile: 0, collision: 10, height: 12};
    function download(blob, filename) {
        const link = create('a');
        link.href = URL.createObjectURL(blob);
        link.download = filename;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    }
    window.createSceneEditor = (host, detail, onChange, {status}) => {
        const {width, height, tiles, editable, gridEditable} = detail;
        const writable = () => mode === 'event' ? editable : gridEditable;
        const stem = 'map-' + detail.key.replace('/', '-');
        const locked = new Set(detail.locked), allowed = new Set(tiles);
        const root = create('div', undefined, 'scene');
        root.innerHTML = `
          <div class="scene-bar">
            <div class="scene-modes" role="group" aria-label="编辑图层">
              <button data-mode="tile">图块</button><button data-mode="collision">碰撞</button>
              <button data-mode="height">高度</button><button data-mode="event">事件</button>
            </div>
            <div class="scene-files">
              <button class="scene-png">导出 PNG</button>
              <button class="scene-json">导出 JSON</button>
              <button class="scene-import">导入 JSON</button><input type="file" accept=".json" hidden>
            </div>
          </div>
          <div class="scene-layout">
            <div class="scene-board">
              <div class="scene-bar scene-options">
                <div class="scene-tools" role="group" aria-label="地图绘制工具">
                  <button data-tool="paint" title="画笔 (B)">画笔</button><button data-tool="fill" title="连续区域填充 (G)">填充</button>
                  <button data-tool="rect" title="拖动矩形绘制 (R)">矩形</button><button data-tool="pick" title="拾取图块或属性 (I)">取样</button>
                  <button data-tool="pan" title="拖动画布 (H)">平移</button>
                </div>
                <label><input type="checkbox" class="scene-grid">网格</label>
                <label><input type="checkbox" class="scene-markers" checked>事件点</label>
              </div>
              <div class="scene-scroll"><div class="scene-frame">
                <canvas class="scene-canvas" tabindex="0" aria-label="地图画布，方向键移动，空格绘制"></canvas>
                <div class="scene-cursor" hidden></div>
              </div></div>
              <div class="scene-footer">
                <output class="scene-coordinate"></output>
                <div class="scene-zoom"><button aria-label="缩小地图">−</button>
                  <button title="适合窗口" aria-label="适合窗口"></button><button aria-label="放大地图">＋</button></div>
              </div>
            </div>
            <div class="scene-inspector">
              <div class="scene-field">
                <div class="scene-selected"><canvas width="16" height="16"></canvas><strong></strong></div>
                <select aria-label="图块范围"><option value="used">本图已用</option><option value="all">全部图块</option></select>
              </div>
              <div class="scene-palette"></div>
              <p class="scene-hint"></p>
            </div>
          </div>`;
        host.replaceChildren(root);
        const $ = selector => root.querySelector(selector);
        const canvas = $('.scene-canvas'), frame = $('.scene-frame'), scroller = $('.scene-scroll');
        const cursor = $('.scene-cursor'), ctx = canvas.getContext('2d');
        const palette = $('.scene-palette'), hint = $('.scene-hint'), info = $('.scene-coordinate');
        const grid = $('.scene-grid'), markers = $('.scene-markers'), scope = $('.scene-field select');
        const zoom = [...root.querySelectorAll('.scene-zoom button')];
        const source = new Image();
        const cells = detail.cells.slice(), events = detail.events.map(e => ({...e}));
        const used = Array.from(new Set(cells.map(c => c & 1023).filter(t => allowed.has(t)))).sort((a, b) => a - b);
        const picks = {tile: used[0] ?? tiles[0], collision: 1, height: 3, event: 0};
        picks.event = Math.max(0, events.findIndex(e => e.movable));
        const past = [], future = [];
        let mode = 'tile', tool = editable ? 'paint' : 'pan', side = 16, automatic = true;
        let stroke = null, last = 0, loaded = false, destroyed = false, pendingWarp = null;
        canvas.width = width * 16;
        canvas.height = height * 16;
        const background = create('canvas');
        background.width = canvas.width;
        background.height = canvas.height;
        const base = background.getContext('2d');
        const tile = (context, id, x = 0, y = 0) => {
            if (loaded) context.drawImage(source, 16 * (id % 32), 16 * Math.floor(id / 32), 16, 16, x, y, 16, 16);
        };
        function renderCell(i) {
            const x = (i % width) * 16, y = Math.floor(i / width) * 16;
            tile(base, cells[i] & 1023, x, y);
        }
        function redraw(rebuild = false) {
            if (!loaded) return;
            if (rebuild) cells.forEach((_, i) => renderCell(i));
            ctx.drawImage(background, 0, 0);
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.font = 'bold 10px sans-serif';
            const overlay = mode === 'height' || mode === 'collision';
            if (overlay || locked.size) cells.forEach((word, i) => {
                const x = (i % width) * 16, y = Math.floor(i / width) * 16;
                if (overlay) {
                    const v = (word & masks[mode]) >> shifts[mode];
                    ctx.fillStyle = mode === 'height' ? `hsla(${v * 23},65%,30%,.76)` :
                        ['#00553f70', '#b41a33be', '#7132afca', '#9d5205cc'][v];
                    ctx.fillRect(x, y, 16, 16);
                    ctx.fillStyle = 'white';
                    ctx.fillText(v, x + 8, y + 8);
                }
                if (locked.has(i)) {
                    ctx.fillStyle = '#ffb200';
                    ctx.fillRect(x, y, 6, 6);
                }
            });
            function drawMarker(event, i) {
                const {x, y, kind} = event;
                ctx.fillStyle = colors[kind];
                ctx.fillRect(x * 16 + 1, y * 16 + 1, 14, 14);
                ctx.fillStyle = '#fff';
                ctx.fillText(glyphs[kind], x * 16 + 8, y * 16 + 9);
                ctx.strokeStyle = mode === 'event' && picks.event === i ? '#ffda42' : '#ffffffbd';
                ctx.lineWidth = mode === 'event' && picks.event === i ? 2 : 1;
                ctx.strokeRect(x * 16 + 1, y * 16 + 1, 14, 14);
            }
            if (markers.checked || mode === 'event') {
                // Several scripts can share the same cell. Show the selected marker on top.
                const selected = mode === 'event' ? picks.event : -1;
                events.forEach((event, i) => { if (i !== selected) drawMarker(event, i); });
                if (events[selected]) drawMarker(events[selected], selected);
            }
        }
        function size(fit = automatic) {
            automatic = fit;
            if (fit) side = Math.max(8, Math.min(48, Math.floor(Math.min(
                (scroller.clientWidth - 24) / width, (scroller.clientHeight - 24) / height))));
            frame.style.setProperty('--cell', side + 'px');
            canvas.style.width = width * side + 'px';
            canvas.style.height = height * side + 'px';
            zoom[0].disabled = side <= 8;
            zoom[2].disabled = side >= 64;
            zoom[1].textContent = Math.round(side / 16 * 100) + '%';
        }
        zoom.forEach((button, i) => button.onclick = () => {
            side = Math.min(64, Math.max(8, side + (i - 1) * 4));
            size(i === 1);
        });
        const observer = new ResizeObserver(() => size());
        observer.observe(scroller);
        grid.onchange = () => frame.classList.toggle('is-gridded', grid.checked);
        markers.onchange = () => redraw();
        function describe(i) {
            last = i;
            const c = cells[i];
            info.textContent = `(${i % width}, ${Math.floor(i / width)}) · 图块 ${c & 1023} · 碰撞 ${c >> 10 & 3} · 高度 ${c >> 12}${locked.has(i) ? ' · 锁定' : ''}`;
            cursor.hidden = false;
            cursor.style.left = `calc(${i % width} * var(--cell))`;
            cursor.style.top = `calc(${Math.floor(i / width)} * var(--cell))`;
        }
        function select(value) {
            picks[mode] = value;
            palette.querySelector('[aria-pressed="true"]')?.setAttribute('aria-pressed', 'false');
            const chosen = palette.querySelector(`[data-value="${value}"]`);
            chosen?.setAttribute('aria-pressed', 'true');
            const row = chosen?.closest('.scene-warp') || chosen;
            if (row && (row.offsetTop < palette.scrollTop ||
                row.offsetTop + row.offsetHeight > palette.scrollTop + palette.clientHeight)) {
                palette.scrollTop = row.offsetTop - 16;
            }
            const preview = $('.scene-selected canvas');
            preview.hidden = mode !== 'tile';
            if (mode === 'tile') tile(preview.getContext('2d'), value);
            $('.scene-selected strong').textContent = {tile: '图块 ' + value, collision: '碰撞值 ' + value,
                height: '高度值 ' + value, event: `事件列表 · ${events.length}`}[mode];
            const event = events[value];
            hint.textContent = {
                tile: '只改图块。右键取样，按住画笔拖动可连续绘制。',
                collision: '0 表示无碰撞限制，1–3 为碰撞值。实际通行还受地形和脚本影响。',
                height: '只改高度。请与周边地面、桥梁和入口的高度一致。',
                event: !event ? '当前地图没有可见事件。' : editable && event.movable ?
                    '在列表选中事件，再点画布移动。请检查落点是否可达。' : '此事件坐标受保护，仅供查看。',
            }[mode];
            if (!writable() && mode !== 'event') hint.textContent = '只读网格，可平移、缩放或导出。';
            if (locked.size) hint.textContent += ' 黄色角标表示受保护的格子。';
        }
        function swatches() {
            palette.dataset.mode = mode;
            scope.hidden = mode !== 'tile';
            const values = mode === 'tile' ? (scope.value === 'all' ? tiles : used) :
                Array.from({length: mode === 'collision' ? 4 : mode === 'height' ? 16 : events.length}, (_, i) => i);
            const fragment = document.createDocumentFragment();
            for (const value of values) {
                const button = create('button');
                button.dataset.value = value;
                button.setAttribute('aria-pressed', 'false');
                if (mode === 'tile') {
                    const icon = create('canvas');
                    icon.width = icon.height = 16;
                    tile(icon.getContext('2d'), value);
                    button.append(icon);
                    button.title = '图块 ' + value;
                    button.setAttribute('aria-label', button.title);
                } else if (mode === 'event') {
                    const e = events[value];
                    const badge = create('b', glyphs[e.kind]);
                    badge.style.background = colors[e.kind];
                    button.append(badge, create('span', e.label), create('small', `(${e.x}, ${e.y})${e.movable ? '' : ' 只读'}`));
                    if (e.kind === 'warp' && e.destination) {
                        const {name, key, warp} = e.destination;
                        const row = create('div', undefined, 'scene-warp');
                        const link = create('a', `→ ${name} ${key} · 落点 ${warp}`);
                        link.href = './?view=scene&key=' + encodeURIComponent(key) + '&warp=' + warp;
                        link.dataset.studioLink = '';
                        link.setAttribute('aria-label', `从传送点 ${e.index} 跳到${name} ${key} 的落点 ${warp}`);
                        row.append(button, link);
                        fragment.append(row);
                        continue;
                    }
                } else button.textContent = value;
                fragment.append(button);
            }
            palette.replaceChildren(fragment);
            if (!values.includes(picks[mode])) picks[mode] = values[0] ?? 0;
            select(picks[mode]);
        }
        palette.onclick = e => {
            const button = e.target.closest('button');
            if (!button) return;
            select(Number(button.dataset.value));
            if (mode === 'event') {
                const {x, y} = events[picks.event];
                describe(y * width + x);
                cursor.scrollIntoView({block: 'nearest', inline: 'nearest'});
                redraw();
                if (writable()) pickTool('paint');
            } else if (writable() && ['pick', 'pan'].includes(tool)) pickTool('paint');
        };
        scope.onchange = swatches;
        function pickTool(value) {
            tool = value;
            canvas.dataset.tool = tool;
            for (const button of root.querySelectorAll('[data-tool]:is(button)')) {
                const name = button.dataset.tool;
                button.hidden = mode === 'event' && !['paint', 'pan'].includes(name);
                button.disabled = !writable() && !['pan', 'pick'].includes(name);
                button.setAttribute('aria-pressed', String(name === tool));
                if (name === 'paint') button.textContent = mode === 'event' ? '移动事件' : '画笔';
            }
        }
        function pickMode(value) {
            mode = value;
            for (const button of root.querySelectorAll('button[data-mode]')) {
                button.setAttribute('aria-pressed', String(button.dataset.mode === mode));
            }
            markers.disabled = mode === 'event';
            pickTool(writable() ? 'paint' : 'pan');
            swatches();
            redraw();
        }
        function focusWarp(index) {
            if (destroyed || !Number.isInteger(index)) return false;
            const selected = events.findIndex(e => e.kind === 'warp' && e.index === index);
            if (selected < 0) return false;
            if (!loaded) {
                pendingWarp = index;
                return true;
            }
            finish();
            picks.event = selected;
            pickMode('event');
            const {x, y} = events[selected];
            describe(y * width + x);
            canvas.focus({preventScroll: true});
            cursor.scrollIntoView({block: 'center', inline: 'center'});
            return true;
        }
        for (const b of root.querySelectorAll('button[data-mode]')) b.onclick = () => pickMode(b.dataset.mode);
        for (const b of root.querySelectorAll('button[data-tool]')) b.onclick = () => pickTool(b.dataset.tool);

        const moved = () => events.filter((e, i) => e.x !== detail.events[i].x || e.y !== detail.events[i].y);
        function change() {
            const count = cells.reduce((total, word, i) => total + (word !== detail.cells[i]), 0);
            const moves = moved().length;
            onChange({dirty: Boolean(count || moves), canUndo: !!past.length, canRedo: !!future.length,
                summary: [count && `${count} 格变更`, moves && `${moves} 个事件移动`].filter(Boolean).join(' · ')});
        }
        const snapshot = () => ({cells: cells.slice(), events: events.slice()});
        function commit(before) {
            if (!cells.some((word, i) => before.cells[i] !== word) &&
                !events.some((e, i) => before.events[i].x !== e.x || before.events[i].y !== e.y)) return;
            past.push(before);
            if (past.length > 80) past.shift();
            future.length = 0;
            change();
            if (mode === 'event') swatches();
        }
        function restore(from, to) {
            if (!from.length || stroke) return;
            to.push(snapshot());
            const state = from.pop();
            cells.splice(0, cells.length, ...state.cells);
            events.splice(0, events.length, ...state.events);
            redraw(true);
            if (mode === 'event') swatches();
            change();
        }
        function setCell(i) {
            if (locked.has(i) || !allowed.has(cells[i] & 1023)) return;
            cells[i] = (cells[i] & ~masks[mode]) | (picks[mode] << shifts[mode]);
            if (mode === 'tile') renderCell(i);
        }
        function fill(i) {
            const mask = masks[mode], match = cells[i] & mask;
            const stack = [i], visited = new Uint8Array(cells.length);
            while (stack.length) {
                const at = stack.pop();
                if (visited[at] || (cells[at] & mask) !== match || locked.has(at) || !allowed.has(cells[at] & 1023)) continue;
                visited[at] = 1;
                setCell(at);
                if (at % width) stack.push(at - 1);
                if (at % width < width - 1) stack.push(at + 1);
                if (at >= width) stack.push(at - width);
                if (at < cells.length - width) stack.push(at + width);
            }
        }
        function paint(i) {
            if (mode === 'event') {
                const event = events[picks.event];
                if (event?.movable && editable) events[picks.event] = {...event, x: i % width, y: Math.floor(i / width)};
            } else if (tool === 'fill') fill(i);
            else {
                const start = tool === 'rect' ? stroke.first : stroke.prev;
                const x0 = start % width, y0 = Math.floor(start / width), x1 = i % width, y1 = Math.floor(i / width);
                if (tool === 'rect') {
                    cells.splice(0, cells.length, ...stroke.before.cells);
                    for (let y = Math.min(y0, y1); y <= Math.max(y0, y1); y++) {
                        for (let x = Math.min(x0, x1); x <= Math.max(x0, x1); x++) setCell(y * width + x);
                    }
                } else {
                    const steps = Math.max(1, Math.abs(x1 - x0), Math.abs(y1 - y0));
                    for (let n = 0; n <= steps; n++) {
                        setCell(Math.round(y0 + (y1 - y0) * n / steps) * width + Math.round(x0 + (x1 - x0) * n / steps));
                    }
                }
            }
            stroke.prev = i;
            redraw(tool === 'rect');
            describe(i);
        }
        function locate(e) {
            const rect = canvas.getBoundingClientRect();
            const x = Math.floor((e.clientX - rect.left) / side), y = Math.floor((e.clientY - rect.top) / side);
            return x < 0 || x >= width || y < 0 || y >= height ? null : y * width + x;
        }
        function sample(i) {
            const v = mode === 'event' ? events.findIndex(e => e.y * width + e.x === i) : (cells[i] & masks[mode]) >> shifts[mode];
            if (v < 0 || (mode === 'tile' && !allowed.has(v))) return;
            if (mode === 'tile' && !used.includes(v)) { scope.value = 'all'; swatches(); }
            select(v);
            if (writable()) pickTool('paint');
            redraw();
        }
        canvas.oncontextmenu = e => e.preventDefault();
        canvas.onpointerdown = e => {
            if (stroke || !loaded) return;
            const i = locate(e);
            if (i === null) return;
            canvas.focus({preventScroll: true});
            if (e.button === 2 || tool === 'pick') { sample(i); return; }
            const pan = tool === 'pan' || e.button === 1;
            if (!pan && !writable()) return;
            canvas.setPointerCapture(e.pointerId);
            stroke = {id: e.pointerId, pan, before: snapshot(), first: i, prev: i,
                x: e.clientX + scroller.scrollLeft, y: e.clientY + scroller.scrollTop};
            if (!pan) paint(i);
        };
        canvas.onpointermove = e => {
            if (stroke && e.pointerId !== stroke.id) return;
            if (stroke?.pan) { scroller.scrollTo(stroke.x - e.clientX, stroke.y - e.clientY); return; }
            const i = locate(e);
            if (i === null) { cursor.hidden = true; return; }
            if (stroke && tool !== 'fill' && stroke.prev !== i) paint(i);
            else describe(i);
        };
        const finish = () => {
            if (stroke && !stroke.pan) commit(stroke.before);
            stroke = null;
        };
        for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) {
            canvas.addEventListener(event, e => { if (stroke?.id === e.pointerId) finish(); });
        }
        canvas.onpointerleave = () => { cursor.hidden = true; };
        canvas.onkeydown = e => {
            if (e.ctrlKey || e.metaKey || e.altKey || stroke || !loaded) return;
            const shortcuts = {b: 'paint', g: 'fill', r: 'rect', i: 'pick', h: 'pan'};
            const command = shortcuts[e.key.toLowerCase()];
            if (command && gridEditable && mode !== 'event') { pickTool(command); return; }
            if (e.key === ' ') {
                e.preventDefault();
                if (tool === 'pick') sample(last);
                else if (writable() && tool !== 'pan') {
                    stroke = {first: last, prev: last, before: snapshot()};
                    paint(last);
                    finish();
                }
                return;
            }
            const next = {ArrowLeft: last % width ? -1 : 0, ArrowRight: last % width < width - 1 ? 1 : 0,
                ArrowUp: -width, ArrowDown: width}[e.key];
            if (next !== undefined) {
                e.preventDefault();
                if (last + next >= 0 && last + next < cells.length) describe(last + next);
                cursor.scrollIntoView({block: 'nearest', inline: 'nearest'});
            }
        };
        function payload() {
            finish();
            return {cells: cells.slice(), moves: moved().map(({kind, index, x, y}) => ({kind, index, x, y}))};
        }
        $('.scene-png').disabled = true;
        $('.scene-png').onclick = () => background.toBlob(blob => download(blob, stem + '.png'));
        $('.scene-json').onclick = () => {
            const json = JSON.stringify({format: 'gba-scene-1', key: detail.key, width, height, cells, events});
            download(new Blob([json], {type: 'application/json'}), stem + '.json');
        };
        const input = $('input[type=file]');
        $('.scene-import').disabled = !gridEditable;
        $('.scene-import').onclick = () => input.click();
        input.onchange = async () => {
            const file = input.files[0];
            input.value = '';
            if (!file || !gridEditable) return;
            try {
                if (file.size > 1024 * 1024) throw new Error('文件超过 1 MiB。');
                const data = JSON.parse(await file.text());
                if (destroyed) return;
                if (data.format !== 'gba-scene-1' || data.key !== detail.key || data.width !== width || data.height !== height ||
                    !Array.isArray(data.cells) || data.cells.length !== cells.length || data.cells.some((v, i) =>
                        !Number.isInteger(v) || v < 0 || v > 65535 || (v !== cells[i] && (locked.has(i) || !allowed.has(cells[i] & 1023) || !allowed.has(v & 1023))))) {
                    throw new Error('地图编号、尺寸、保护格或图块不匹配。');
                }
                if (!Array.isArray(data.events) || data.events.length !== events.length) throw new Error('事件数量不符。');
                const next = events.map((e, i) => {
                    const {kind, index, x, y} = data.events[i];
                    if (kind !== e.kind || index !== e.index || !Number.isInteger(x) || !Number.isInteger(y) ||
                        x < 0 || x >= width || y < 0 || y >= height || (!e.movable && (e.x !== x || e.y !== y))) {
                        throw new Error('事件编号、坐标或保护状态不符。');
                    }
                    return {...e, x, y};
                });
                const before = snapshot();
                cells.splice(0, cells.length, ...data.cells);
                events.splice(0, events.length, ...next);
                redraw(true);
                commit(before);
                status('地图已导入草稿，可撤销。');
            } catch (error) { status('地图导入失败。' + error.message, 'error'); }
        };
        source.onload = () => {
            if (destroyed) return;
            loaded = true;
            $('.scene-png').disabled = false;
            redraw(true);
            if (pendingWarp !== null) focusWarp(pendingWarp);
            else pickMode(!gridEditable && editable ? 'event' : 'tile');
        };
        source.onerror = () => status('地图图集解码失败。', 'error');
        source.src = detail.atlas;
        size();
        describe(0);
        cursor.hidden = true;
        change();
        return {payload, focusWarp, undo: () => restore(past, future), redo: () => restore(future, past),
            destroy() { destroyed = true; observer.disconnect(); root.remove(); }};
    };
})();
