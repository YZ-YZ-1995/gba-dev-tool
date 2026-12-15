(() => {
    'use strict';
    const node = id => document.getElementById('studio-' + id);
    const create = window.workbenchElement;
    const titles = {character: '人物图片', scene: '场景地图', team: '训练家队伍', encounter: '陆地遭遇'};
    const factories = {character: 'createCharacterEditor', scene: 'createSceneEditor',
        team: 'createTeamEditor', encounter: 'createEncounterEditor'};
    const defaults = {character: 'front:0', scene: '0/9'};
    const address = offset => '0x' + offset.toString(16).padStart(8, '0').toUpperCase();
    const normalize = text => text.normalize('NFKC').toLowerCase().trim();
    const href = (view, key) => './?' + new URLSearchParams({view, key});

    window.createStudio = ({read, changeRoute, update, ask, status, apply}) => {
        let kind, detail, instance, rows = [], revision, dirty = false;
        const previous = new Map();
        const list = node('list'), search = node('search'), group = node('group'), writable = node('writable');
        const pane = node('pane'), host = node('host'), controls = pane.querySelector('.studio-actions');
        const current = key => detail?.key === key;
        const groupOf = row => row.group || row.category;
        function expand(open) {
            node('toggle').setAttribute('aria-expanded', String(open));
            node('toggle').textContent = open ? '收起目录' : '查找条目';
        }
        function filter() {
            const text = normalize(search.value);
            const items = rows.filter(row => (!writable.checked || row.editable) &&
                (!group.value || groupOf(row) === group.value) &&
                (!text || normalize([row.name, row.key, ...(row.aliases || []), ...(row.maps || [])].join(' ')).includes(text)));
            node('count').textContent = items.length === rows.length ? `${rows.length} 条` : `${items.length} / ${rows.length}`;
            const fragment = document.createDocumentFragment();
            for (const item of items) {
                const li = create('li');
                const button = create('button', undefined, 'row-item');
                button.type = 'button';
                button.dataset.key = item.key;
                button.title = item.name + (item.aliases?.length ? ' · ' + item.aliases.join('、') : '');
                const tag = item.gridEditable === false ? '仅事件' : item.width ? `${item.width}×${item.height}` : item.count ? item.count + ' 位' : '';
                if (kind === 'scene' || kind === 'encounter') button.append(create('span', item.key, 'row-id'));
                button.append(create('span', item.name, 'row-name'), create('span', item.editable ? tag : '只读', 'row-detail'));
                button.tabIndex = current(item.key) ? 0 : -1;
                if (current(item.key)) button.setAttribute('aria-current', 'true');
                li.append(button);
                fragment.append(li);
            }
            if (!items.length) {
                const li = create('li', '没有匹配的条目', 'list-empty');
                const clear = create('button', '清除筛选');
                clear.onclick = () => { search.value = group.value = ''; writable.checked = false; filter(); };
                li.append(clear);
                fragment.append(li);
            }
            list.replaceChildren(fragment);
            if (items.length && !list.querySelector('[aria-current]')) list.querySelector('button').tabIndex = 0;
        }
        function changed(state) {
            dirty = state.dirty;
            node('summary').textContent = state.summary || '';
            node('undo').disabled = !state.canUndo;
            node('redo').disabled = !state.canRedo;
            node('reset').disabled = !dirty;
            update(dirty);
        }
        function mount() {
            instance?.destroy();
            instance = null;
            changed({dirty: false});
            instance = window[factories[kind]](host, detail, changed, {changeRoute, status});
        }
        function render() {
            node('name').textContent = detail.name;
            const info = node('info');
            const dimensions = detail.width ? `${detail.width} × ${detail.height} ${kind === 'scene' ? '格' : 'px'}` : '';
            const metadata = [kind === 'scene' || kind === 'encounter' ? detail.key : '', groupOf(detail), dimensions,
                detail.codec, detail.capacity && `容量 ${detail.capacity} B`, detail.rate && `遭遇率原值 ${detail.rate}`];
            info.replaceChildren(create('span', metadata.filter(Boolean).join(' · ')));
            const link = (label, url) => {
                const a = create('a', label);
                a.href = url;
                a.dataset.studioLink = '';
                info.append(a);
            };
            link(address(detail.offset), './?view=rom&offset=' + address(detail.offset));
            if (detail.artKey) link('编辑人物图片', href('character', detail.artKey));
            if (detail.teams?.length) {
                const select = create('select');
                select.setAttribute('aria-label', '关联训练家队伍');
                select.append(new Option('关联队伍（' + detail.teams.length + '）', ''),
                    ...detail.teams.map(team => new Option(team.name, team.key)));
                select.onchange = () => {
                    const key = select.value;
                    select.value = '';
                    if (key) void changeRoute(href('team', key));
                };
                info.append(select);
            }
            if (detail.encounter) link('野外遭遇', href('encounter', detail.key));
            for (const map of detail.maps || []) link('地图 ' + map, href('scene', map));
            const notice = [detail.notice, detail.reason,
                detail.shared?.length ? '与地图 ' + detail.shared.join('、') + ' 共用布局，图块修改会同步生效。' : ''].filter(Boolean);
            node('notice').hidden = !notice.length;
            node('notice').textContent = notice.join(' ');
            controls.hidden = !detail.editable;
            mount();
        }
        function clear() {
            instance?.destroy();
            instance = detail = kind = revision = null;
            previous.clear();
            rows = [];
            list.replaceChildren();
            host.replaceChildren();
            changed({dirty: false});
        }
        async function show(view, key, source) {
            if (view === kind && (!key || current(key)) && revision === source.revision && instance) return;
            const switching = view !== kind;
            const previousKey = previous.get(view);
            const catalog = switching || revision !== source.revision ? (await read(view)).rows : rows;
            const first = catalog.find(row => row.editable) || catalog[0];
            const id = key || previousKey || catalog.find(row => row.key === defaults[view] && row.editable)?.key || first?.key;
            if (!id) throw new Error('该工程没有可查看的资源。');
            const result = await read(view, id);
            const same = !switching && current(id);
            kind = view;
            detail = result;
            revision = source.revision;
            previous.set(kind, id);
            rows = catalog;
            list.dataset.kind = kind;
            node('heading').textContent = titles[kind];
            if (switching) {
                search.value = '';
                search.placeholder = kind === 'character' ? '训练家姓名或编号' : '名称或编号';
                writable.checked = false;
                group.replaceChildren(new Option('全部分类', ''), ...Array.from(new Set(rows.map(groupOf).filter(Boolean)),
                    value => new Option(value, value)));
                group.hidden = group.options.length < 3;
            }
            filter();
            if (!list.querySelector('[aria-current]')) {
                search.value = group.value = ''; writable.checked = false; filter();
            }
            expand(false);
            if (!same) pane.scrollTop = 0;
            render();
            const selected = list.querySelector('[aria-current]');
            if (selected && list.clientHeight) {
                const top = selected.getBoundingClientRect().top - list.getBoundingClientRect().top;
                if (top < 0 || top + selected.offsetHeight > list.clientHeight) {
                    list.scrollTop += top - (list.clientHeight - selected.offsetHeight) / 2;
                }
            }
        }
        function error(view, message) {
            clear();
            node('heading').textContent = titles[view];
            node('count').textContent = '';
            node('name').textContent = '无法载入资源';
            node('info').textContent = message;
            controls.hidden = node('notice').hidden = true;
        }
        list.onclick = event => {
            const row = event.target.closest('[data-key]');
            if (row) {
                if (current(row.dataset.key)) expand(false);
                else void changeRoute(href(kind, row.dataset.key));
            }
        };
        list.onkeydown = event => {
            const li = event.target.closest('li');
            if (!li) return;
            const next = {ArrowUp: li.previousElementSibling, ArrowDown: li.nextElementSibling,
                Home: list.firstElementChild, End: list.lastElementChild}[event.key];
            if (next) {
                event.preventDefault();
                event.target.tabIndex = -1;
                next.firstElementChild.tabIndex = 0;
                next.firstElementChild.focus();
            } else if (event.key === 'ArrowUp') search.focus();
        };
        search.onkeydown = event => {
            if (event.isComposing) return;
            if (event.key === 'Enter') list.querySelector('button')?.click();
            if (event.key === 'ArrowDown') { event.preventDefault(); list.querySelector('button')?.focus(); }
        };
        function focusSearch() { expand(true); search.focus(); search.select(); }
        search.oninput = group.onchange = writable.onchange = filter;
        node('toggle').onclick = () => node('toggle').getAttribute('aria-expanded') === 'true' ? expand(false) : focusSearch();
        node('undo').onclick = () => instance?.undo();
        node('redo').onclick = () => instance?.redo();
        node('reset').onclick = async () => {
            if (dirty && await ask({title: '重置当前草稿？', note: '将恢复到最近一次应用的状态。', confirm: '重置'})) mount();
        };
        return {show, error, clear, focusSearch, reset: mount, get kind() { return kind; },
            focusWarp: index => instance?.focusWarp?.(index) || false,
            get key() { return detail?.key; }, isView: view => Object.hasOwn(titles, view),
            undo: redo => node(redo ? 'redo' : 'undo').click(),
            apply: () => apply('visual', {kind, key: detail.key, payload: instance.payload()})};
    };
})();
