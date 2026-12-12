(() => {
    'use strict';

    const mapNode = (root, id) => root.querySelector('#rom-' + id);

    function renderMap(root, data) {
        const byId = (id) => mapNode(root, id);
        const element = window.workbenchElement;
        const addIcon = (node, name) => {
            const icon = window.workbenchIcon?.(name);
            if (icon) node.prepend(icon);
        };
        for (const control of root.querySelectorAll('[data-rom-icon]')) {
            if (!control.querySelector('.icon')) addIcon(control, control.dataset.romIcon);
        }
        const compactQuery = matchMedia('(max-width: 760px)');
        const queryFilters = byId('query-filters');
        const updateQueryLayout = () => { queryFilters.open = !compactQuery.matches; };
        compactQuery.addEventListener('change', updateQueryLayout);
        updateQueryLayout();
        const {rom, usable, candidates, ranges, sources, notes = [], editor} = data;
        const editorData = editor?.sha256 === rom.sha256 ? editor : null;
        const base = rom.base ?? 0x08000000;
        const bankSize = 0x02000000;
        const gamePakEnd = base + 3 * bankSize;
        const formatOnly = (range) => range.audit === '压缩格式' || range.audit === '压缩流扫描'
            || range.confidence === 'layout';
        const structural = ['code', 'data', 'assets', 'padding'];
        const known = (range) => structural.includes(range.kind) && range.kind !== 'padding' && !formatOnly(range);
        const labels = {
            code: '代码', data: '表和数据', assets: '图像和音频', patched: '工程改动',
            padding: '连续 00/FF', unknown: '用途待核验', free: '可分配', candidate: 'FF 候选',
        };
        const families = {maps: '地图', images: '图片', text: '文本', audio: '音频', scripts: '脚本'};
        const familyOf = (range) => Object.hasOwn(families, range.family) ? range.family : range.kind;
        const mapsOf = (range) => Array.isArray(range.maps) ? range.maps.filter((map) => map && Number.isSafeInteger(map.group) && Number.isSafeInteger(map.id)) : [];
        const mapLabel = ({group, id, name}) => name ? `${name}（地图 ${group}.${id}）` : `地图 ${group}.${id}`;
        const number = new Intl.NumberFormat('zh-CN');
        const hex = (value) => '0x' + value.toString(16).toUpperCase().padStart(8, '0');
        function copyButton(label, value, code) {
            const button = element('button', undefined, 'rom-copy');
            const caption = element('span', '复制');
            button.type = 'button';
            button.setAttribute('aria-label', '复制' + label);
            button.title = '复制' + label;
            button.append(caption);
            addIcon(button, 'copy');
            button.addEventListener('click', async () => {
                try {
                    await navigator.clipboard.writeText(value);
                    caption.textContent = '已复制';
                    byId('hit-copy-status').textContent = '已复制' + label;
                } catch {
                    const selected = document.createRange();
                    selected.selectNodeContents(code);
                    const selection = window.getSelection();
                    selection.removeAllRanges();
                    selection.addRange(selected);
                    caption.textContent = '已选中';
                    button.title = '按 Ctrl+C 复制';
                    byId('hit-copy-status').textContent = '已选中' + label + '，按 Ctrl+C 复制';
                }
            });
            return button;
        }
        const bytes = (value) => number.format(value) + ' B';
        const mib = (value) => number.format(value / 1048576) + ' MiB';
        const description = (range) => range.label || labels[range.kind];
        const addSpaceRanges = (segments, kind) => segments.map((segment) => ({...segment, kind}));
        const free = addSpaceRanges(usable.segments, 'free');
        const byCapacity = [...free].sort((a, b) => (b.end - b.start) - (a.end - a.start) || a.start - b.start);
        const pending = addSpaceRanges(candidates.segments, 'candidate');
        const all = [...ranges, ...free, ...pending].sort((a, b) => a.start - b.start || a.end - b.end);
        const atAddress = indexRanges(all);

        function indexRanges(sorted) {
            const ends = [];
            for (const span of sorted) ends.push(Math.max(span.end, ends.at(-1) ?? 0));
            return function* (start, end) {
                let left = 0;
                let right = sorted.length;
                while (left < right) {
                    const middle = Math.floor((left + right) / 2);
                    if (ends[middle] <= start) left = middle + 1;
                    else right = middle;
                }
                for (let index = left; index < sorted.length && sorted[index].start < end; index++) {
                    if (sorted[index].end > start) yield sorted[index];
                }
            };
        }
        const sourceValues = (range) => {
            const value = range.source ?? range.sources;
            return (Array.isArray(value) ? value : [value]).filter(Boolean);
        };
        byId('size').textContent = mib(rom.bytes);
        byId('free-largest').textContent = bytes(usable.largest);
        byId('path').textContent = rom.file;
        byId('sha').textContent = rom.sha256;
        byId('mapping').textContent = '规范 GBA 地址 ＝ ' + hex(base) + ' ＋ 文件偏移';
        const breakdown = byId('breakdown');
        const stats = data.stats;
        if (stats && [stats.knownBytes, stats.encodedBytes, stats.classifiedBytes, stats.unknownBytes].every(Number.isSafeInteger)) {
            const groups = [
                ['known', '已确认用途', stats.knownBytes],
                ['format', '仅识别格式', stats.encodedBytes],
                ['padding', '连续 00/FF', stats.classifiedBytes - stats.knownBytes - stats.encodedBytes],
                ['unknown', '用途待核验', stats.unknownBytes],
                ['candidate', 'FF 候选', candidates.bytes],
                ['free', '可分配', usable.bytes],
            ];
            const bar = element('div', undefined, 'rom-proportions');
            byId('unverified-count').textContent = number.format(stats.unknownRanges) + ' 段';
            bar.setAttribute('aria-hidden', 'true');
            breakdown.append(bar);
            for (const [kind, label, size] of groups) {
                const segment = element('span');
                segment.dataset.kind = kind;
                segment.style.flexGrow = size;
                bar.append(segment);
                const button = element('button');
                button.type = 'button';
                button.dataset.kind = kind;
                const percent = (size / rom.bytes).toLocaleString('zh-CN', {style: 'percent', maximumFractionDigits: 2});
                button.title = '查看「' + label + '」区段';
                button.append(element('span', label, 'kind'), element('strong', bytes(size), 'numeric'),
                    element('span', percent, 'rom-share'));
                button.addEventListener('click', () => {
                    order.value = kind === 'unknown' || kind === 'format' ? 'size' : 'address';
                    openFilter(kind);
                });
                breakdown.append(button);
            }
            breakdown.hidden = false;
        }
        const percentage = (usable.bytes / rom.bytes * 100).toLocaleString('zh-CN', {maximumFractionDigits: 4});
        const alignment = Number.isInteger(usable.aligned4Bytes) && Number.isInteger(usable.aligned4Holes)
            ? '。按 4 字节对齐后剩 ' + bytes(usable.aligned4Bytes) + '，分布在 '
                + number.format(usable.aligned4Holes) + ' 段'
            : '';
        byId('space-summary').textContent = number.format(free.length) + ' 段 · ' + bytes(usable.bytes)
            + ' · ROM 的 ' + percentage + '%' + alignment + '。';
        byId('candidate-summary').textContent = 'FF 候选 ' + number.format(pending.length) + ' 段 · '
            + bytes(candidates.bytes) + ' · 单段至少 ' + bytes(candidates.minimum);
        if (!pending.length) byId('show-candidates').hidden = true;

        function endpoints(start, end, shift = 0) {
            const item = element('span', undefined, 'endpoints');
            item.textContent = hex(start + shift) + ' 至 ' + hex(end + shift);
            return item;
        }

        const space = byId('space');
        const fitSize = byId('fit-size');
        const fitAlignment = byId('fit-alignment');
        const fitMore = byId('fit-more');
        const fitStatus = byId('fit-status');
        const freeBody = byId('free-table').tBodies[0];
        let visible = 6;
        let requestedSize = 0;
        let fitting = byCapacity;

        function fillFreeTable() {
            const rows = document.createDocumentFragment();
            for (const range of fitting.slice(0, visible)) {
                const row = element('tr');
                const file = element('td');
                const gba = element('td');
                file.append(endpoints(range.start, range.end));
                gba.append(endpoints(range.start, range.end, base));
                const context = element('td', range.note || description(range));
                if (requestedSize) {
                    const bounds = element('div', undefined, 'rom-allocation');
                    const value = hex(range.start) + ' 至 ' + hex(range.start + requestedSize);
                    const code = element('code', value);
                    bounds.append(element('span', '建议占用'), code, copyButton('建议占用区间', value, code));
                    context.append(bounds);
                }
                for (const value of sourceValues(range)) context.append(element('span', value, 'fine'));
                row.append(file, gba, element('td', bytes(range.end - range.start), 'number'), context);
                rows.append(row);
            }
            freeBody.replaceChildren(rows);
            byId('free-table').parentElement.hidden = !fitting.length;
            fitMore.hidden = visible >= fitting.length;
            fitMore.textContent = '显示更多空段（还有 ' + number.format(Math.max(0, fitting.length - visible)) + ' 段）';
        }
        function initialFreeTable() {
            if (!space.open) return;
            fillFreeTable();
            space.removeEventListener('toggle', initialFreeTable);
        }
        space.addEventListener('toggle', initialFreeTable);
        initialFreeTable();
        fitMore.addEventListener('click', () => { visible += 24; fillFreeTable(); });
        byId('fit-form').addEventListener('submit', (event) => {
            event.preventDefault();
            const size = fitSize.valueAsNumber;
            const alignment = fitAlignment.valueAsNumber;
            if (!Number.isSafeInteger(size) || size < 1 || !Number.isSafeInteger(alignment) || alignment < 1
                    || 2 ** Math.floor(Math.log2(alignment)) !== alignment) {
                fitStatus.textContent = '资源大小填写正整数。起点对齐填写 2 的幂，例如 4、16 或 32。';
                fitStatus.dataset.invalid = 'true';
                fitting = [];
                fillFreeTable();
                return;
            }
            requestedSize = size;
            visible = 6;
            const aligned = free.map((range) => ({...range, start: Math.ceil(range.start / alignment) * alignment}));
            const maximum = Math.max(0, ...aligned.map((range) => range.end - range.start));
            fitting = aligned.filter((range) => range.end - range.start >= size)
                .sort((a, b) => (b.end - b.start) - (a.end - a.start) || a.start - b.start);
            fitStatus.dataset.invalid = 'false';
            fitStatus.textContent = (fitting.length
                ? number.format(fitting.length) + ' 段可容纳 ' + bytes(size)
                : '没有核准空段可连续容纳 ' + bytes(size))
                + '。标准版按 ' + bytes(alignment) + ' 对齐后，单段最大 ' + bytes(maximum) + '。';
            fillFreeTable();
        });
        byId('fit-reset').addEventListener('click', () => {
            byId('fit-form').reset();
            fitStatus.textContent = '';
            delete fitStatus.dataset.invalid;
            requestedSize = 0;
            visible = 6;
            fitting = byCapacity;
            fillFreeTable();
            fitSize.focus();
        });

        for (const note of notes) byId('notes').append(element('li', note));
        for (const source of sources) {
            const entry = element('li');
            const publicUrl = typeof source.url === 'string' && /^https:\/\//i.test(source.url);
            const title = element(publicUrl ? 'a' : 'strong', source.label);
            if (publicUrl) {
                title.href = source.url;
                title.target = '_blank';
                title.rel = 'noopener';
            }
            entry.append(title);
            if (source.path) entry.append(element('code', source.path, 'fine numeric'));
            if (source.note) entry.append(element('span', source.note, 'fine'));
            byId('sources').append(entry);
        }
        const presentKinds = new Set(all.map(({kind}) => kind));
        const familyOptions = element('optgroup');
        familyOptions.label = '按用途';
        const presentFamilies = new Set(ranges.map(familyOf));
        for (const [family, label] of Object.entries(families)) {
            if (presentFamilies.has(family)) familyOptions.append(new Option(label, 'family:' + family));
        }
        if (familyOptions.childElementCount) byId('kind').append(familyOptions);
        const kindOptions = element('optgroup');
        kindOptions.label = '按类型';
        for (const [kind, label] of Object.entries(labels)) {
            if (presentKinds.has(kind)) kindOptions.append(new Option(label, kind));
        }
        byId('kind').append(kindOptions);

        function renderAtlas() {
            const blockBytes = 0x10000;
            const blocks = Array.from({length: Math.ceil(rom.bytes / blockBytes)}, (_, index) => {
                const start = index * blockBytes;
                const end = Math.min(start + blockBytes, rom.bytes);
                const coverage = {};
                const coveredTo = {};
                let annotatedBytes = 0;
                let annotatedTo = start;
                for (const range of atAddress(start, end)) {
                    const kind = range.kind;
                    if (!structural.includes(kind)) continue;
                    const from = Math.max(start, range.start);
                    const last = Math.min(end, range.end);
                    const first = Math.max(from, coveredTo[kind] ?? start);
                    if (first < last) {
                        coverage[kind] = (coverage[kind] || 0) + last - first;
                        coveredTo[kind] = last;
                    }
                    if (annotatedTo < last) {
                        annotatedBytes += last - Math.max(from, annotatedTo);
                        annotatedTo = last;
                    }
                }
                const color = structural.reduce((best, kind) =>
                    (coverage[kind] || 0) > (coverage[best] || 0) ? kind : best, null);
                return {start, end, color, annotatedBytes, categoryBytes: coverage[color] || 0};
            });
            const legend = byId('legend');
            const filledKinds = new Set(blocks.map(({color}) => color));
            for (const kind of structural) {
                if (!filledKinds.has(kind)) continue;
                const swatch = element('li', labels[kind]);
                swatch.dataset.kind = kind;
                legend.append(swatch);
            }
            const background = element('li', '未标注部分（含空段与候选）');
            background.dataset.kind = 'unknown';
            legend.append(background);
            const atlas = byId('block-atlas');
            const canvas = byId('block-canvas');
            const brush = canvas.getContext('2d');
            const styles = getComputedStyle(atlas);
            const colors = Object.fromEntries(Object.keys(labels).map((kind) => [kind, styles.getPropertyValue('--rom-' + kind).trim()]));
            const highlight = styles.getPropertyValue('--ink').trim();
            const anchor = element('span', undefined, 'rom-atlas-anchor');
            anchor.setAttribute('aria-hidden', 'true');
            atlas.append(anchor);
            atlas.dataset.blockBytes = blockBytes;
            atlas.dataset.blockCount = blocks.length;
            const maximum = byId('largest-block');
            const largest = byCapacity[0];
            if (largest) {
                maximum.hidden = false;
                maximum.addEventListener('click', () => {
                    openFilter('free', hex(largest.start));
                    showAddress(largest);
                });
            }

            let columns = 1;
            let side = 0;
            let drawnWidth = 0;
            let drawnRatio = 0;
            let cursor = 0;
            let hover = null;
            let drag = null;
            let selected = null;
            const tileAt = (offset) => Math.floor(offset / blockBytes);

            function paint() {
                if (!brush || !side) return;
                brush.clearRect(0, 0, canvas.width / drawnRatio, canvas.height / drawnRatio);
                const active = hover ?? (document.activeElement === atlas ? cursor : null);
                for (const [index, block] of blocks.entries()) {
                    const x = index % columns * side;
                    const y = Math.floor(index / columns) * side;
                    brush.fillStyle = colors.unknown;
                    brush.fillRect(x + 1, y + 1, side - 2, side - 2);
                    if (block.color) {
                        const height = (side - 2) * block.annotatedBytes / (block.end - block.start);
                        brush.fillStyle = colors[block.color];
                        brush.fillRect(x + 1, y + side - 1 - height, side - 2, height);
                    }
                    const duringDrag = drag?.rest !== undefined
                        && Math.min(drag.first, drag.rest) <= index && index <= Math.max(drag.first, drag.rest);
                    if (duringDrag || selected && block.start < selected.end && selected.start < block.end) {
                        brush.strokeStyle = highlight;
                        brush.lineWidth = 2;
                        brush.strokeRect(x + 1, y + 1, side - 2, side - 2);
                    }
                    if (active === index) {
                        brush.strokeStyle = '#fff';
                        brush.lineWidth = 1;
                        brush.strokeRect(x + 3.5, y + 3.5, side - 7, side - 7);
                        brush.strokeStyle = highlight;
                        brush.strokeRect(x + 2.5, y + 2.5, side - 5, side - 5);
                    }
                }
            }

            function resize() {
                const width = atlas.clientWidth;
                const ratio = window.devicePixelRatio || 1;
                if (!width || width === drawnWidth && ratio === drawnRatio) return;
                drawnWidth = width;
                drawnRatio = ratio;
                // A power-of-two column count keeps each row on a whole MiB boundary.
                columns = Math.min(blocks.length, width >= 1088 ? 64 : width >= 544 ? 32 : 16);
                atlas.dataset.columns = columns;
                side = width / columns;
                const rows = Math.ceil(blocks.length / columns);
                const height = rows * side;
                const axis = byId('axis');
                axis.replaceChildren();
                for (let row = 0; row < rows; row++) {
                    const tick = element('span', hex(row * columns * blockBytes).slice(2));
                    tick.style.height = side + 'px';
                    axis.append(tick);
                }
                canvas.style.height = height + 'px';
                canvas.width = Math.round(width * ratio);
                canvas.height = Math.round(height * ratio);
                brush?.setTransform(ratio, 0, 0, ratio, 0, 0);
                paint();
            }
            new ResizeObserver(resize).observe(atlas);

            function readout(index, through = index) {
                const [first, last] = [Math.min(index, through), Math.max(index, through)];
                const block = blocks[first];
                const address = '文件偏移 ' + hex(block.start) + ' 至 ' + hex(blocks[last].end);
                const details = first === last ? [
                    '方块 ' + (first + 1) + ' / ' + blocks.length,
                    address,
                    '已标注 ' + bytes(block.annotatedBytes),
                    block.color ? '主要类别 ' + labels[block.color] + ' ' + bytes(block.categoryBytes) : '',
                ] : ['选中 ' + (last - first + 1) + ' 格', address];
                byId('map-readout').textContent = details.filter(Boolean).join(' · ');
            }

            function query(first, last = first) {
                const start = blocks[Math.min(first, last)].start;
                const end = blocks[Math.max(first, last)].end;
                openFilter('', hex(start) + ' 至 ' + hex(end));
            }

            function point(event) {
                if (!side) return null;
                const box = canvas.getBoundingClientRect();
                const column = Math.floor((event.clientX - box.left) / side);
                const row = Math.floor((event.clientY - box.top) / side);
                const index = row * columns + column;
                return column >= 0 && column < columns && row >= 0 && index < blocks.length ? index : null;
            }

            atlas.addEventListener('focus', () => { readout(cursor); paint(); });
            atlas.addEventListener('blur', paint);
            atlas.addEventListener('keydown', (event) => {
                if (event.altKey || event.ctrlKey || event.metaKey) return;
                const steps = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns,
                    Home: -blocks.length, End: blocks.length};
                if (Object.hasOwn(steps, event.key)) {
                    event.preventDefault();
                    hover = null;
                    cursor = Math.max(0, Math.min(blocks.length - 1, cursor + steps[event.key]));
                    anchor.style.top = Math.floor(cursor / columns) * side + 'px';
                    anchor.scrollIntoView({block: 'nearest'});
                    readout(cursor);
                    paint();
                } else if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    query(cursor);
                }
            });
            atlas.addEventListener('pointerdown', (event) => {
                const index = point(event);
                if (!event.isPrimary || event.button !== 0 || index === null) return;
                drag = {id: event.pointerId, first: index, mouse: event.pointerType === 'mouse'};
                if (drag.mouse) atlas.setPointerCapture(event.pointerId);
            });
            atlas.addEventListener('pointermove', (event) => {
                if (event.pointerType === 'touch') return;
                const index = point(event);
                if (index === null || hover === index) return;
                hover = index;
                if (drag?.id === event.pointerId && drag.mouse) drag.rest = index;
                readout(drag?.rest === undefined ? index : drag.first, index);
                paint();
            });
            atlas.addEventListener('pointerleave', () => {
                hover = null;
                readout(cursor);
                paint();
            });
            atlas.addEventListener('pointerup', (event) => {
                if (drag?.id !== event.pointerId) return;
                const last = point(event);
                const first = drag.mouse ? drag.first : last;
                drag = null;
                if (last !== null) query(first, last);
                else paint();
            });
            atlas.addEventListener('pointercancel', () => { drag = null; paint(); });
            readout(cursor);
            function showAddress(address) {
                selected = address;
                hover = null;
                if (address) {
                    cursor = tileAt(address.start);
                    readout(cursor, tileAt(address.end - 1));
                } else {
                    readout(cursor);
                }
                paint();
            }
            return showAddress;
        }
        const showAtlasAddress = renderAtlas();

        const input = byId('search');
        const kindSelect = byId('kind');
        const coordinate = byId('coordinate');
        const order = byId('sort');
        const table = byId('record-table');
        const editorTable = byId('editor-table');
        const regions = [];
        const references = [];
        const validSpan = ({start, end}) => Number.isSafeInteger(start) && Number.isSafeInteger(end)
            && 0 <= start && start < end && end <= rom.bytes;
        const validTable = (name) => typeof name === 'string' && /^[a-z][a-z0-9_]*$/.test(name);
        const validId = (id) => Number.isSafeInteger(id) && id >= 0;
        const addReference = (record, table, label) => {
            if (record && validTable(table) && validId(record.id) && validSpan(record)) {
                references.push({...record, table, label: record.label || label});
            }
        };
        for (const [name, segments] of Object.entries(editorData?.tables ?? {})) {
            if (!validTable(name) || !Array.isArray(segments)) continue;
            for (const segment of segments) {
                if (!segment || !validSpan(segment)) continue;
                regions.push({...segment, table: name});
                if (Array.isArray(segment.records)) {
                    for (const record of segment.records) addReference(record, name, segment.label);
                }
            }
        }
        if (Array.isArray(editorData?.references)) {
            for (const reference of editorData.references) addReference(reference, reference?.table);
        }
        const exactReferences = new Map();
        const extentKey = ({start, end}) => start + ':' + end;
        for (const entry of references) {
            const key = extentKey(entry);
            if (!exactReferences.has(key)) exactReferences.set(key, []);
            exactReferences.get(key).push(entry);
        }
        const referencesFor = (row) => exactReferences.get(extentKey(row)) ?? [];
        const scopes = [...regions, ...references];
        const byTable = new Map();
        for (const entry of scopes) {
            if (!byTable.has(entry.table)) byTable.set(entry.table, []);
            byTable.get(entry.table).push(entry);
        }
        const tableIndex = new Map();
        for (const [name, entries] of byTable) {
            tableIndex.set(name, indexRanges(entries.sort((a, b) => a.start - b.start)));
        }
        const linkable = (range) => !['candidate', 'free', 'padding', 'unknown'].includes(range.kind);
        const ownersByRange = new Map();
        const rangesByOwner = new Map();
        const ownerKey = ({table, id}) => `${table}:${id}`;
        const knownTables = new Set([...byTable.keys(), ...Object.keys(editorData?.tableLabels ?? {})]);
        const ownerCanOpen = (owner) => owner.editorVisible !== false && !owner.placeholder;
        for (const range of ranges) {
            if (!editorData || !linkable(range) || !Array.isArray(range.owners)) continue;
            const owners = range.owners.filter((entry) => entry && knownTables.has(entry.table) && validId(entry.id));
            if (!owners.length) continue;
            ownersByRange.set(range, owners);
            for (const owner of owners) {
                if (!ownerCanOpen(owner)) continue;
                if (!byTable.has(owner.table)) byTable.set(owner.table, []);
                const key = ownerKey(owner);
                if (!rangesByOwner.has(key)) rangesByOwner.set(key, new Set());
                rangesByOwner.get(key).add(range);
            }
        }
        const ownersFor = (range) => ownersByRange.get(range) ?? [];
        const tableName = (name) => editorData?.tableLabels?.[name] || byTable.get(name)?.[0]?.label || name;
        for (const name of byTable.keys()) editorTable.append(new Option(tableName(name), name));
        byId('editor-filter').hidden = !byTable.size;

        const intersects = (left, right) => left.start < right.end && right.start < left.end;
        const contains = (entry, offset) => entry.start <= offset && offset < entry.end;
        const fixedRows = (entry) => validId(entry.firstId) && Number.isSafeInteger(entry.stride) && entry.stride > 0;
        const tableOnly = (entry) => ({table: entry.table});

        function linksAt(offset, name, matching = atAddress(offset, offset + 1)) {
            const selected = references.filter((entry) => (!name || entry.table === name) && contains(entry, offset));
            for (const range of matching) {
                for (const owner of ownersFor(range)) {
                    if (ownerCanOpen(owner) && (!name || owner.table === name)) selected.push(owner);
                }
            }
            const explicitTables = new Set(selected.map((entry) => entry.table));
            const links = [...selected];
            for (const region of regions) {
                if ((name && region.table !== name) || explicitTables.has(region.table) || !contains(region, offset)) continue;
                if (fixedRows(region)) {
                    const index = Math.floor((offset - region.start) / region.stride);
                    const start = region.start + index * region.stride;
                    const id = region.firstId + index;
                    if (validId(id) && start + region.stride <= region.end) {
                        links.push({table: region.table, id});
                        continue;
                    }
                }
                links.push(tableOnly(region));
            }
            return distinctLinks(links);
        }

        function recordSpans(name, id) {
            const spans = references.filter((entry) => entry.table === name && entry.id === id);
            for (const range of rangesByOwner.get(ownerKey({table: name, id})) ?? []) spans.push(range);
            for (const region of regions) {
                if (region.table !== name || !fixedRows(region) || id < region.firstId) continue;
                const start = region.start + (id - region.firstId) * region.stride;
                const end = start + region.stride;
                if (end <= region.end) spans.push({start, end});
            }
            return spans;
        }

        function distinctLinks(links) {
            const exactTables = new Set(links.filter(({id}) => validId(id)).map(({table}) => table));
            const seen = new Set();
            return links.filter(({table, id}) => {
                const key = table + ':' + (validId(id) ? id : '');
                if (seen.has(key) || !validId(id) && exactTables.has(table)) return false;
                seen.add(key);
                return true;
            });
        }

        function editorHref(entry) {
            const params = new URLSearchParams({view: 'editor', rom: rom.sha256});
            if (entry?.table) {
                params.set('table', entry.table);
                params.set('scope', 'reference');
            }
            if (validId(entry?.id)) params.set('id', entry.id);
            return './?' + params;
        }

        function editorEntryLabel(entry) {
            const table = tableName(entry.table);
            if (!validId(entry.id)) return table + '表';
            const records = editorData?.recordNames;
            const sharesSpecies = ['evolutions', 'level_up', 'egg', 'tm', 'tutor'].includes(entry.table);
            const name = records?.[entry.table]?.[entry.id] ?? (sharesSpecies ? records?.species?.[entry.id] : '');
            return name ? `${table} · ${name}（编号 ${entry.id}）` : `${table} · 编号 ${entry.id}`;
        }

        const searchText = new WeakMap();
        function searchable(range) {
            if (!searchText.has(range)) {
                searchText.set(range, [
                    description(range), range.note, ...sourceValues(range), labels[range.kind], families[familyOf(range)],
                    range.codec, range.preview, range.glyphs, ...mapsOf(range).map(mapLabel),
                    ...ownersFor(range).filter(ownerCanOpen).map(editorEntryLabel),
                    ...referencesFor(range).map(editorEntryLabel),
                ].filter(Boolean).join(' ').normalize('NFKC').toLocaleLowerCase());
            }
            return searchText.get(range);
        }

        function glyphLabel(row, index) {
            const code = (row.firstCode + index).toString(16).padStart(4, '0').toUpperCase();
            return '「' + row.glyphs[index] + '」 · 编码 ' + code;
        }

        function editorAnchor(entry) {
            const link = element('a', editorEntryLabel(entry));
            link.href = editorHref(entry);
            link.dataset.romEditor = '';
            if (entry.label) link.title = entry.label;
            return link;
        }

        function appendLimited(container, entries, render) {
            let shown = Math.min(entries.length, 4);
            container.append(...entries.slice(0, shown).map(render));
            if (shown === entries.length) return;
            const more = element('button', '另有 ' + (entries.length - shown) + ' 项', 'rom-more');
            more.type = 'button';
            container.append(more);
            more.addEventListener('click', () => {
                const added = entries.slice(shown, shown + 20).map(render);
                more.before(...added);
                shown += added.length;
                if (shown === entries.length) {
                    (added[0].matches('a') ? added[0] : added[0].querySelector('a')
                        || container.closest('details')?.querySelector('summary') || byId('records-title')).focus();
                    more.remove();
                } else more.textContent = '另有 ' + (entries.length - shown) + ' 项';
            });
        }

        const pageSize = 48;
        let page = 0;
        let match = [];
        let activeOffset = null;
        let activeLinks = [];
        let pinned = null;

        function parseAddress(value) {
            const address = /^(0x[\da-f]+|\d+)(?:\s*(?:[-–—~至]|\.\.)\s*(0x[\da-f]+|\d+))?$/i.exec(value);
            if (!address) return null;
            const rawStart = Number(address[1]);
            const rawEnd = address[2] ? Number(address[2]) : null;
            const isGamePak = (raw) => base <= raw && raw < gamePakEnd;
            const offsetOf = (raw) => isGamePak(raw) ? (raw - base) % bankSize : raw;
            const start = offsetOf(rawStart);
            let end = rawEnd === null ? start + 1 : offsetOf(rawEnd);
            if (rawEnd !== null && base <= rawEnd && rawEnd <= gamePakEnd) {
                if (isGamePak(rawStart)) {
                    const bankBase = rawStart - start;
                    if (rawEnd < bankBase || rawEnd > bankBase + bankSize) {
                        return {error: '查询范围须位于同一个卡带地址窗口。'};
                    }
                    end = rawEnd - bankBase;
                } else if (rawEnd === base + bankSize) {
                    end = bankSize;
                }
            }
            if (!validSpan({start, end})) return {error: '请填写 ROM 内的地址。查询范围时，终点须大于起点。'};
            return {start, end, rawStart};
        }

        function showHit(address, addressRows) {
            const hit = byId('hit');
            hit.hidden = !addressRows;
            if (hit.hidden) return;
            const single = activeOffset !== null;
            const priorities = {assets: 0, data: 0, code: 0, free: 1, candidate: 1, padding: 2, unknown: 3, patched: 4};
            const best = single ? [...addressRows].sort((a, b) =>
                (priorities[a.kind] ?? 4) - (priorities[b.kind] ?? 4) || (a.end - a.start) - (b.end - b.start))[0] : null;
            byId('hit-title').textContent = single ? (best ? description(best) : 'ROM 地址') : 'ROM 查询区间';
            const details = best ? [
                best.kind === 'unknown' ? '已读回标准 ROM 字节' : families[familyOf(best)] || labels[best.kind],
                '文件偏移 ' + hex(best.start) + ' 至 ' + hex(best.end),
                bytes(best.end - best.start),
            ] : [bytes(address.end - address.start)];
            if (best?.glyphs) {
                const index = Math.floor((address.start - best.start) / best.stride);
                byId('hit-title').textContent = glyphLabel(best, index);
                details.unshift(best.label, '字形偏移 ' + hex(best.start + index * best.stride));
            }
            if (best?.confidence === 'layout' && best.frameCount === 2) details.unshift('图标帧结构已核对，槽位归属为推测');
            else if (best && formatOnly(best)) details.unshift('仅确认格式，资源用途待核验');
            if (best?.literalClues) details.push(number.format(best.literalClues.length) + ' 处字面量线索');
            if (best && address.start > best.start) details.push('距区段起点 ' + bytes(address.start - best.start));
            if (best?.kind === 'padding') details.push('分配空间以工程清单为准');
            const hiddenCount = addressRows.length - match.length;
            if (!single || addressRows.length > 1) details.push('共命中 ' + number.format(addressRows.length) + ' 个区段');
            byId('hit-meta').textContent = details.join(' · ');
            const explanation = byId('hit-note');
            explanation.textContent = best?.note ?? '';
            explanation.hidden = !explanation.textContent;
            byId('hit-copy-status').textContent = '';
            const coordinates = [['文件偏移', 0], ['规范 GBA 地址', base]];
            if (address.rawStart >= base + bankSize) coordinates.push(['输入的镜像地址', address.rawStart - address.start]);
            byId('hit-addresses').replaceChildren(...coordinates.map(([label, shift]) => {
                const group = element('div');
                const data = element('dd');
                const start = hex(address.start + shift);
                const formatted = single ? start : start + ' 至 ' + hex(address.end + shift);
                const code = element('code', formatted);
                data.append(code, copyButton(label, formatted, code));
                group.append(element('dt', label), data);
                return group;
            }));
            const evidence = byId('hit-evidence');
            evidence.hidden = !best?.preview;
            evidence.replaceChildren();
            if (best?.preview) {
                const code = element('code', best.preview);
                evidence.append(element('span', '区段起点 ' + hex(best.start) + ' 的字节', 'fine'),
                    code, copyButton('区段起始字节', best.preview, code));
            }
            const neighbors = byId('neighbors');
            neighbors.replaceChildren();
            neighbors.hidden = best?.kind !== 'unknown';
            if (!neighbors.hidden) {
                neighbors.append(element('span', '用途未确认，不可直接分配。'));
                for (const [offset, label] of [[best.start - 1, '前段'], [best.end, '后段']]) {
                    if (offset < 0 || offset >= rom.bytes) continue;
                    const adjacent = [...atAddress(offset, offset + 1)].find((row) => row.kind !== 'patched');
                    if (adjacent) neighbors.append(addressLink(adjacent.start, label + ' · ' + description(adjacent)));
                }
            }
            byId('filter-conflict').hidden = !hiddenCount;
            byId('filter-conflict-text').textContent = '当前筛选隐藏了 ' + number.format(hiddenCount) + ' 个命中区段。';
        }

        function showCorrespondence(address) {
            const name = editorTable.value;
            const link = byId('open-editor');
            const context = byId('editor-context');
            const label = byId('editor-context-label');
            const links = byId('editor-context-links');
            let message = '';
            let choices = [];
            if (activeOffset !== null && activeLinks.length) {
                message = '对应修改器条目';
                choices = activeLinks;
            } else if (pinned?.spans.length) {
                message = '修改器条目';
                choices = [{table: name, id: pinned.id}];
            } else if (name) {
                message = pinned ? tableName(name) + '编号 ' + pinned.id + ' 的地址未登记' : '修改器资料表';
                choices = [{table: name}];
            }
            context.hidden = !message || Boolean(address?.error);
            label.textContent = message;
            links.replaceChildren();
            appendLimited(links, choices, editorAnchor);
            links.hidden = !choices.length;
            const selected = choices.length === 1 ? choices[0] : name ? {table: name} : null;
            link.href = editorHref(selected);
            link.title = selected ? editorEntryLabel(selected) : '返回修改器';
        }

        function linksForRow(range) {
            if (!linkable(range)) return [];
            const name = editorTable.value;
            const selected = activeOffset !== null && contains(range, activeOffset) ? activeLinks : [];
            const exact = referencesFor(range).filter((entry) => !name || entry.table === name);
            const owners = ownersFor(range).filter((entry) => ownerCanOpen(entry) && (!name || entry.table === name));
            const tables = (name ? byTable.get(name) : scopes).filter((entry) => intersects(entry, range)).map(tableOnly);
            return distinctLinks([...owners, ...selected, ...exact, ...tables]);
        }

        function rowEvidence(range, maps) {
            const values = sourceValues(range);
            const owners = ownersFor(range);
            const image = imageDetails(range);
            if (!range.note && !values.length && !owners.length && !maps.length && !image.length) return null;
            const details = element('details', undefined, 'row-evidence');
            const name = values.length ? String(values[0]).split(/[\\/]/).at(-1) : owners.length ? '资源引用' : '区段说明';
            const title = values.length > 1 ? name + ' 等 ' + values.length + ' 项' : name;
            details.append(element('summary', title));
            function fillEvidence() {
                if (!details.open) return;
                if (range.note) details.append(element('p', range.note, 'fine'));
                for (const value of image) details.append(element('p', value, 'fine'));
                for (const value of values) details.append(element('code', value, 'fine'));
                if (maps.length) {
                    const list = element('div', undefined, 'rom-evidence-list');
                    appendLimited(list, maps, (map) => element('span', mapLabel(map)));
                    details.append(list);
                }
                if (owners.length) {
                    const list = element('div', undefined, 'rom-evidence-list');
                    appendLimited(list, owners, ownerEvidence);
                    details.append(list);
                }
                details.removeEventListener('toggle', fillEvidence);
            }
            details.addEventListener('toggle', fillEvidence);
            return details;
        }

        function imageDetails(range) {
            const details = [];
            if (range.frameCount > 1 && dimensions(range.frameWidth, range.frameHeight)) {
                details.push('每帧 ' + dimensions(range.frameWidth, range.frameHeight) + ' 像素');
            }
            if (validId(range.streamEnd) && range.start < range.streamEnd && range.streamEnd <= range.end) {
                const shift = coordinate.value === 'gba' ? base : 0;
                details.push('编码流长 ' + bytes(range.streamEnd - range.start) + '，流终点 ' + hex(range.streamEnd + shift));
            }
            return details;
        }

        function dimensions(width, height) {
            return validId(width) && width && validId(height) && height ? `${width} × ${height}` : '';
        }

        function addressLink(offset, label) {
            const shift = coordinate.value === 'gba' ? base : 0;
            const link = element('a', (label ? label + ' ' : '') + hex(offset + shift));
            link.href = './?' + new URLSearchParams({view: 'rom', offset: hex(offset)});
            link.addEventListener('click', (event) => {
                if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                openFilter('', hex(offset));
            });
            return link;
        }

        function ownerEvidence(owner) {
            const names = {
                front_sprite: '正面图', back_sprite: '背面图', icon: '图标', item_icon: '道具图标',
                palette: '调色板', normal_palette: '普通调色板', shiny_palette: '异色调色板',
                icon_palette: '小图标调色板', footprint: '脚印图', item_art: '道具图标', item_palette: '道具调色板',
            };
            const row = element('div', undefined, 'rom-owner');
            row.append(ownerCanOpen(owner) ? editorAnchor(owner) : element('span',
                editorEntryLabel(owner) + (owner.placeholder ? ' · 占位引用' : ' · 隐藏槽位')));
            if (owner.kind) row.append(element('span', names[owner.kind] || owner.kind));
            if (validId(owner.pointerOffset) && owner.pointerOffset < rom.bytes) {
                row.append(addressLink(owner.pointerOffset, '指针位置'));
            }
            if (validId(owner.pointerValue) && owner.pointerValue <= 0xFFFFFFFF) {
                const value = hex(owner.pointerValue);
                const code = element('code', value);
                row.append(element('span', 'ROM 原始指针值'), code, copyButton('ROM 原始指针值', value, code));
            }
            if (validId(owner.selectorOffset) && owner.selectorOffset < rom.bytes) {
                row.append(addressLink(owner.selectorOffset, '索引位置'));
                if (validId(owner.selectorValue)) row.append(element('code', '调色板索引 ' + owner.selectorValue));
            }
            return row;
        }

        function literalEvidence(range) {
            const clues = range.literalClues;
            const details = element('details', undefined, 'row-evidence');
            details.append(element('summary', number.format(clues.length) + ' 处字面量线索'));
            details.addEventListener('toggle', () => {
                const list = element('div', undefined, 'rom-evidence-list');
                list.append(element('p', '下列 Thumb 指令读取的常量可换算成本区间的地址，实际用途待核验。'));
                appendLimited(list, clues, ([cell, value]) => {
                    const row = element('div', undefined, 'rom-clue');
                    row.append(addressLink(cell, '字面量位置'), element('code', hex(value)),
                        addressLink((value - base) % bankSize, '对应位置'));
                    return row;
                });
                details.append(list);
            }, {once: true});
            return details;
        }

        function pageRows() {
            const shift = coordinate.value === 'gba' ? base : 0;
            const query = input.value.normalize('NFKC').trim().toLocaleLowerCase();
            const mapQuery = query && !parseAddress(query) ? query : '';
            byId('address-heading').textContent = shift ? 'GBA 地址' : '文件偏移';
            const body = table.tBodies[0];
            const fragment = document.createDocumentFragment();
            for (const range of match.slice(page * pageSize, (page + 1) * pageSize)) {
                const row = element('tr');
                const kind = element('span', labels[range.kind] || labels.unknown, 'kind');
                kind.dataset.kind = range.kind in labels ? range.kind : 'unknown';
                const type = element('td');
                type.append(kind);
                const address = element('td');
                const bounds = element('span', undefined, 'endpoints');
                bounds.append(addressLink(range.start, ''), ' 至 ' + hex(range.end + shift));
                address.append(bounds);
                const summary = element('td');
                if (range.kind === 'unknown') {
                    if (range.literalClues?.length) summary.append(literalEvidence(range));
                    else summary.append(element('span', '暂无能确认用途的引用。', 'fine'));
                    if (range.preview) {
                        summary.append(element('span', '区段起始字节', 'fine'), element('code', range.preview, 'fine'));
                    }
                } else {
                    summary.append(element('strong', description(range)));
                    const maps = mapsOf(range);
                    if (mapQuery && maps.length > 1) {
                        const index = maps.findIndex((map) => mapLabel(map).normalize('NFKC').toLocaleLowerCase().includes(mapQuery));
                        if (index > 0) maps.unshift(...maps.splice(index, 1));
                    }
                    if (range.glyphs && mapQuery.length === 1) {
                        const index = range.glyphs.indexOf(mapQuery);
                        if (index >= 0) summary.append(addressLink(range.start + index * range.stride, glyphLabel(range, index)));
                    }
                    const metadata = [formatOnly(range) ? '仅识别格式' : families[familyOf(range)], range.codec];
                    const size = dimensions(range.width, range.height);
                    if (size) metadata.push(size + ' 像素');
                    if (validId(range.frameCount) && range.frameCount > 1) metadata.push(range.frameCount + ' 帧');
                    if (validId(range.decodedBytes)) metadata.push('解码后 ' + bytes(range.decodedBytes));
                    if (maps.length) metadata.push(mapLabel(maps[0]) + (maps.length > 1 ? ' 等 ' + maps.length + ' 张' : ''));
                    const ownerCount = ownersFor(range).length;
                    if (ownerCount > 1) metadata.push(number.format(ownerCount) + ' 条引用');
                    const more = metadata.filter(Boolean).join(' · ');
                    if (more) summary.append(element('span', more, 'fine rom-range-meta'));
                    const evidence = rowEvidence(range, maps);
                    if (evidence) summary.append(evidence);
                }
                const destinations = linksForRow(range);
                if (destinations.length) {
                    const links = element('div', undefined, 'editor-links');
                    appendLimited(links, destinations, editorAnchor);
                    summary.append(links);
                }
                row.append(type, address, summary, element('td', bytes(range.end - range.start), 'number'));
                fragment.append(row);
            }
            if (!match.length) {
                const row = element('tr');
                const cell = element('td', '无匹配记录', 'muted');
                cell.colSpan = 4;
                row.append(cell);
                fragment.append(row);
            }
            body.replaceChildren(fragment);
            const totalPages = Math.ceil(match.length / pageSize);
            byId('pagination').hidden = totalPages < 2;
            byId('page-count').textContent = '第 ' + (page + 1) + ' / ' + totalPages + ' 页';
            byId('previous').disabled = page === 0;
            byId('next').disabled = page + 1 >= totalPages;
        }

        let searchTimer;
        function filter() {
            clearTimeout(searchTimer);
            searchTimer = null;
            const text = input.value.normalize('NFKC').trim().toLocaleLowerCase();
            const address = parseAddress(text);
            const category = kindSelect.value;
            const family = category.startsWith('family:') ? category.slice(7) : '';
            const tableName = editorTable.value;
            byId('query-scope').textContent = [category ? kindSelect.selectedOptions[0]?.textContent : '',
                tableName ? editorTable.selectedOptions[0]?.textContent : ''].filter(Boolean).join(' · ');
            const tableRanges = tableIndex.get(tableName);
            for (const button of breakdown.querySelectorAll('button')) {
                button.setAttribute('aria-pressed', String(button.dataset.kind === category));
            }
            const addressRows = address && !address.error ? [...atAddress(address.start, address.end)] : null;
            const pinnedRows = pinned?.spans.length ? new Set() : null;
            if (pinnedRows) {
                for (const span of pinned.spans) {
                    for (const row of atAddress(span.start, span.end)) pinnedRows.add(row);
                }
            }
            const pool = addressRows ?? (pinnedRows ? [...pinnedRows].sort((a, b) => a.start - b.start || a.end - b.end) : all);
            const status = byId('result-status');
            if (address?.error) match = [];
            else match = pool.filter((range) => {
                if (category === 'annotated') {
                    if (!structural.includes(range.kind)) return false;
                } else if (category === 'known') {
                    if (!known(range)) return false;
                } else if (category === 'format') {
                    if (!formatOnly(range)) return false;
                } else if (family ? familyOf(range) !== family : category && category !== range.kind) return false;
                if (tableRanges && !pinnedRows && !ownersFor(range).some((entry) => entry.table === tableName)
                        && tableRanges(range.start, range.end).next().done) return false;
                return !text || pool !== all || searchable(range).includes(text);
            });
            if (order.value === 'size') match.sort((a, b) => (b.end - b.start) - (a.end - a.start) || a.start - b.start);
            activeOffset = address?.end === address?.start + 1 ? address.start : null;
            activeLinks = activeOffset === null ? [] : linksAt(activeOffset, '', addressRows);
            showHit(address, addressRows);
            showCorrespondence(address);
            status.dataset.invalid = String(Boolean(address?.error));
            status.textContent = address?.error || number.format(match.length) + ' 条记录'
                + (category ? ' · ' + kindSelect.selectedOptions[0].textContent : '');
            input.setAttribute('aria-invalid', String(Boolean(address?.error)));
            byId('query-error').hidden = !address?.error;
            byId('query-error').textContent = address?.error || '';
            showAtlasAddress(address && !address.error ? address : null);
            page = 0;
            pageRows();
        }

        function applyFilter(kind = '', text = '', name = '') {
            pinned = null;
            editorTable.value = name;
            kindSelect.value = kind;
            input.value = text;
            filter();
        }

        function focusResults(focus = true) {
            const summary = !byId('hit').hidden;
            byId(summary ? 'hit' : 'records').scrollIntoView({block: 'start'});
            if (focus) byId(summary ? 'hit-title' : 'records-title').focus({preventScroll: true});
        }

        function openFilter(kind, text, name) {
            applyFilter(kind, text, name);
            focusResults();
        }

        function queueSearch(event) {
            pinned = null;
            clearTimeout(searchTimer);
            if (!event.isComposing) searchTimer = setTimeout(filter, 140);
        }
        input.addEventListener('input', queueSearch);
        input.addEventListener('compositionend', queueSearch);
        kindSelect.addEventListener('change', filter);
        editorTable.addEventListener('change', () => { pinned = null; filter(); });
        coordinate.addEventListener('change', () => {
            if (searchTimer) return filter();
            pageRows();
            const address = parseAddress(input.value.normalize('NFKC').trim());
            if (address && !address.error) showHit(address, [...atAddress(address.start, address.end)]);
        });
        order.addEventListener('change', filter);
        function focusSearch() {
            byId('query').scrollIntoView({block: 'start'});
            input.focus({preventScroll: true});
            input.select();
        }
        byId('back-search').addEventListener('click', focusSearch);
        byId('query-form').addEventListener('submit', (event) => {
            event.preventDefault();
            if (searchTimer) filter();
            if (input.getAttribute('aria-invalid') === 'true') return input.focus();
            focusResults();
        });
        byId('reset').addEventListener('click', () => {
            order.value = 'address';
            applyFilter();
            input.focus();
        });
        byId('clear-filters').addEventListener('click', () => {
            applyFilter('', input.value);
            byId('hit-title').focus({preventScroll: true});
        });
        byId('show-candidates').addEventListener('click', () => openFilter('candidate'));
        for (const [id, step] of [['previous', -1], ['next', 1]]) {
            byId(id).addEventListener('click', () => {
                page += step;
                pageRows();
                byId('records').scrollIntoView({block: 'start'});
                byId('records-title').focus({preventScroll: true});
            });
        }
        const examples = byId('editor-examples');
        if (Array.isArray(editorData?.examples)) {
            for (const example of editorData.examples) {
                const {offset, table: name, id, name: text} = example ?? {};
                if (!byTable.has(name) || !validId(id) || !validSpan({start: offset, end: offset + 1})
                        || !linksAt(offset, name).some((entry) => entry.id === id)) continue;
                const button = element('button', text || tableName(name) + ' · 编号 ' + id);
                button.type = 'button';
                button.addEventListener('click', () => openFilter('', hex(offset), name));
                examples.append(button);
                examples.hidden = false;
            }
        }
        function select(params) {
            pinned = null;
            kindSelect.value = '';
            const requested = params.get('table');
            editorTable.value = byTable.has(requested) ? requested : '';
            input.value = params.get('offset') ?? '';
            const id = params.get('id');
            if (!input.value && editorTable.value && /^\d+$/.test(id ?? '') && validId(Number(id))) {
                pinned = {id: Number(id), spans: recordSpans(editorTable.value, Number(id))};
            }
            filter();
            focusResults(false);
        }

        filter();
        return {select, focusSearch};
    }

    window.createRomMapView = function createRomMapView(root, {loadReport, openEditor}) {
        const status = mapNode(root, 'load-state');
        const content = mapNode(root, 'content');
        mapNode(root, 'open-editor').dataset.romEditor = '';
        root.addEventListener('click', (event) => {
            if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            const link = event.target.closest('a[data-rom-editor], .rom-toc a');
            if (!link) return;
            event.preventDefault();
            if (!link.hasAttribute('data-rom-editor')) {
                const section = root.querySelector(link.getAttribute('href'));
                if (section.matches('details')) section.open = true;
                section.scrollIntoView({block: 'start'});
                section.querySelector('summary, h2')?.focus({preventScroll: true});
                return;
            }
            void openEditor(link.href);
        });

        let pending;
        let view;
        let selection;
        async function show(params) {
            if (params && ['table', 'id', 'offset'].some((key) => params.has(key))) selection = params;
            if (!pending) {
                status.hidden = false;
                status.textContent = '正在读取 ROM 报告…';
                status.classList.remove('field-error');
                root.setAttribute('aria-busy', 'true');
                pending = Promise.resolve().then(loadReport).then((report) => {
                    if (!report?.rom || !Array.isArray(report.usable?.segments) || !Array.isArray(report.candidates?.segments)
                            || !Array.isArray(report.ranges) || !Array.isArray(report.sources)) {
                        throw new Error('ROM 地址数据格式无效。');
                    }
                    view = renderMap(root, report);
                    status.hidden = true;
                    content.hidden = false;
                }).finally(() => root.removeAttribute('aria-busy'));
            }
            const loading = pending;
            try {
                await loading;
            } catch (error) {
                if (pending === loading) pending = undefined;
                status.hidden = false;
                status.classList.add('field-error');
                status.textContent = error.message || 'ROM 地址数据读取失败。';
                return false;
            }
            if (selection) {
                view.select(selection);
                selection = undefined;
            }
            return true;
        }
        return {show, focusSearch: () => view?.focusSearch()};
    };
})();
