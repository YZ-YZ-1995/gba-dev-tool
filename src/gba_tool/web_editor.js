(() => {
    'use strict';
    const node = (id) => document.getElementById(id);
    const create = window.workbenchElement;
    const compact = matchMedia('(max-width: 760px)');
    const toggleCatalog = node('toggle-catalog');
    const editor = node('editor');
    const editorView = node('editor-view');
    const mapElement = node('rom-view');
    const editorLink = node('editor-view-link');
    const mapLink = node('rom-map-link');
    const tableSelect = node('table');
    const typeSelect = node('type');
    const search = node('search');
    const list = node('rows');
    const dialog = node('dialog');
    const modalOpen = () => Boolean(document.querySelector('dialog[open]'));
    const engineDrawer = node('engine-drawer');
    const engineContent = node('engine-drawer-content');
    const editState = node('edit-state');
    const statusbar = node('statusbar');
    const projectPhase = node('project-loading-phase');
    const statusSize = new ResizeObserver(() => {
        document.body.style.setProperty('--status-height', `${statusbar.offsetHeight}px`);
    });
    statusSize.observe(statusbar);
    const buttons = [...document.querySelectorAll('[data-action]')];
    const saveButton = buttons.find((button) => button.dataset.action === 'save');
    const saveLabel = node('save-label');
    const saveIcon = node('save-icon');
    const projectActions = new Set(['latest', 'open', 'open-map-project', 'fork']);
    const reloadActions = new Set(['update', 'undo', 'redo', 'copy', 'import', 'patch_apply']);
    const source = {project: null, tables: [], undo: false, redo: false};
    let table = '';
    let selectedId = null;
    let rows = [];
    let dirty = false;
    let applyDraft = null;
    let engineRequest = 0;
    let busy = false;

    const studioElement = node('studio');
    const studio = window.createStudio({
        read: (kind, key) => request(query('./api/visual', {kind, ...(key ? {key} : {}), revision: source.revision})),
        changeRoute, status, ask, apply: applyAction,
        update: changed => { dirty = changed; syncEditState(); },
    });
    const query = (path, params) => `${path}?${new URLSearchParams(params)}`;
    const entryIndex = () => Number.isSafeInteger(history.state?.workbenchEntry) ? history.state.workbenchEntry : null;
    const routeFor = (href) => {
        const url = new URL(href, window.location.href);
        const view = url.searchParams.get('view');
        return {url, view: view === 'rom' || studio.isView(view) ? view : 'editor'};
    };
    const initialRoute = routeFor(window.location.href);
    let activeRoute = initialRoute;
    let activeEntry = entryIndex() ?? 0;
    let currentView = 'editor';
    let editorPosition = null;
    let mapPosition = null;
    let ready = false;
    let routing = false;
    let linkedRecord = initialRoute.view === 'editor' ? recordFromParams(initialRoute.url.searchParams) : null;
    const mapView = window.createRomMapView(mapElement, {
        loadReport: () => request('./api/rom-map'),
        openEditor: changeRoute,
    });

    function recordFromParams(params) {
        if (!params.has('table') && !params.has('id')) return null;
        const id = params.get('id');
        return {
            table: params.get('table') || '',
            id: id === null ? null : /^\d+$/.test(id) ? Number(id) : NaN,
            rom: (params.get('rom') || '').toLowerCase(),
            scope: params.get('scope') || '',
        };
    }

    async function request(path, params) {
        const response = params === undefined ? await fetch(path, {cache: 'no-store'}) : await fetch(path, {
            method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(params),
        });
        const result = await response.json().catch(() => null);
        if (!response.ok || !result) {
            const error = new Error(result?.error || `本机服务响应异常（${response.status}）。`);
            if (result?.state) error.workspace = result.state;
            throw error;
        }
        return result;
    }

    function status(text, tone = 'normal') {
        statusbar.dataset.tone = tone;
        node('status').textContent = text;
        if (document.body.hasAttribute('data-loading-project') && projectPhase.textContent !== text) {
            projectPhase.textContent = text;
        }
    }

    function readOnlyTable(identifier) {
        return source.tables.some(({id, readonly}) => id === identifier && readonly);
    }

    const hasUnsaved = () => dirty || Boolean(source.project?.dirty);

    function syncEditState() {
        const project = source.project;
        editState.hidden = !project;
        editState.dataset.state = dirty ? 'editing' : project?.dirty ? 'unsaved' : 'saved';
        const label = dirty ? '待应用' : project?.dirty ? '已应用、待保存' : '已保存';
        if (editState.textContent !== label) editState.textContent = label;
        editState.title = dirty && project?.dirty ? '工程还有已应用、待保存的修改' : '';
        const action = dirty ? '应用修改' : '保存工程';
        if (saveLabel.textContent !== action) {
            saveLabel.textContent = action;
            saveIcon.setAttribute('href', dirty ? './web_icons.svg#check' : './web_icons.svg#save');
        }
        saveButton.disabled = busy || !project || !hasUnsaved();
    }

    function setControls() {
        const project = Boolean(source.project);
        const readonly = readOnlyTable(table);
        tableSelect.disabled = busy || !project || !source.tables.length;
        search.disabled = busy || !table;
        typeSelect.disabled = busy || !table;
        for (const button of buttons) {
            const action = button.dataset.action;
            button.disabled = busy || (!projectActions.has(action) && !project)
                || (action === 'undo' && !source.undo) || (action === 'redo' && !source.redo)
                || (action === 'copy' && (readonly || selectedId === null || rows.length <= 1))
                || (action === 'import' && (readonly || !table));
        }
        for (const format of ['json', 'csv']) {
            const link = node(`export-${format}`);
            if (busy || !table || readonly) {
                link.removeAttribute('href');
                link.setAttribute('aria-disabled', 'true');
            } else {
                link.href = query('./api/export', {table, format});
                link.removeAttribute('aria-disabled');
            }
        }
        syncEditState();
    }

    function setWorkspace(result) {
        Object.assign(source, result);
        source.romMap = result.romMap || null;
        mapLink.hidden = currentView !== 'rom' && !source.romMap?.href;
        const {project} = source;
        const label = node('project-name');
        const delivery = /^ue56-(next\d+)-development$/.exec(project?.name);
        label.textContent = delivery ? `交付工程 · ${delivery[1]}`
            : project?.name === 'default' ? '默认工程' : project?.name || '尚未打开工程';
        const path = node('project-path');
        path.textContent = project?.path || '';
        path.title = path.textContent;
        const references = create('optgroup');
        references.label = '引擎资料（只读）';
        const options = [];
        for (const {id, label: title, readonly} of source.tables) {
            const option = new Option(title, id);
            if (readonly) references.append(option);
            else options.push(option);
        }
        if (references.children.length) options.push(references);
        tableSelect.replaceChildren(...options);
        if (source.tables.some(({id}) => id === table)) tableSelect.value = table;
        setControls();
    }

    function emptyEditor(title, message = '') {
        applyDraft = null;
        const empty = create('div', undefined, 'empty-editor');
        empty.append(create('h1', title));
        if (message) empty.append(create('p', message));
        editor.replaceChildren(empty);
    }

    function idLabel(identifier) {
        return table === 'tm_moves' || table === 'tutor_moves' ? String(identifier).padStart(2, '0') : `#${identifier}`;
    }

    function defaultTable() {
        return source.tables.find(({id}) => id === 'species')?.id || source.tables[0]?.id || '';
    }

    function filterRows() {
        const needle = search.value.normalize('NFKC').trim().toLocaleLowerCase();
        const idSearch = /^#\s*(\d+)$/.exec(needle) || (readOnlyTable(table) && /^#?\s*(0x[\da-f]+)$/.exec(needle));
        const dexSearch = /^图鉴\s*#?\s*(\d+)$/.exec(needle);
        return rows.filter(({id, name, national_dex: dex, types, detail, searchText}) => {
            if (typeSelect.value && !types?.includes(typeSelect.value)) return false;
            if (idSearch) return id === Number(idSearch[1]);
            if (dexSearch) return Boolean(dex) && dex === Number(dexSearch[1]);
            return !needle || name.toLocaleLowerCase().includes(needle) || String(detail ?? '').toLocaleLowerCase().includes(needle)
                || String(searchText ?? '').toLocaleLowerCase().includes(needle)
                || String(id).includes(needle) || (Boolean(dex) && dex === Number(needle));
        });
    }

    function selectVisibleRow() {
        const active = list.querySelector(`.row-item[data-id="${selectedId}"]`);
        list.querySelector('[aria-current]')?.removeAttribute('aria-current');
        const previous = list.querySelector('[tabindex="0"]');
        if (previous) previous.tabIndex = -1;
        active?.setAttribute('aria-current', 'true');
        const stop = active || list.querySelector('.row-item');
        if (stop) stop.tabIndex = 0;
        return active;
    }

    function showRows() {
        const matching = filterRows();
        node('count').textContent = matching.length === rows.length ? `${rows.length} 条` : `匹配 ${matching.length} / ${rows.length} 条`;
        const fragment = document.createDocumentFragment();
        for (const row of matching) {
            const item = create('li');
            const button = create('button', undefined, 'row-item');
            button.type = 'button';
            button.tabIndex = -1;
            button.dataset.id = row.id;
            const detail = row.detail || (row.national_dex ? String(row.national_dex).padStart(4, '0') : '');
            button.title = `${idLabel(row.id)} ${row.name}${detail ? ` · ${detail}` : ''}`;
            button.append(create('span', idLabel(row.id), 'row-id'), create('span', row.name, 'row-name'));
            if (detail) button.append(create('span', detail, 'row-detail'));
            item.append(button);
            fragment.append(item);
        }
        if (!matching.length) {
            const empty = create('li', !table ? '打开工程后可查找资料。' : '没有匹配的条目。', 'list-empty');
            if (rows.length) {
                const clear = create('button', '清除筛选');
                clear.type = 'button';
                clear.addEventListener('click', () => {
                    search.value = typeSelect.value = '';
                    showRows();
                    search.focus();
                });
                empty.append(clear);
            }
            fragment.append(empty);
        }
        list.replaceChildren(fragment);
        return selectVisibleRow();
    }

    function setFilters(nextRows, reset) {
        if (reset) search.value = '';
        const previousType = reset ? '' : typeSelect.value;
        const types = [...new Set(nextRows.flatMap((row) => row.types || []))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
        typeSelect.replaceChildren(new Option('全部属性', ''), ...types.map((type) => new Option(type, type)));
        if (types.includes(previousType)) typeSelect.value = previousType;
        node('filter-type').hidden = !types.length;
    }

    async function loadSelection(nextTable, nextId, {fresh = false, reset = false, reveal = false, requiredRom, scope} = {}) {
        if (!nextTable) {
            table = '';
            selectedId = null;
            rows = [];
            dirty = false;
            setFilters(rows, true);
            showRows();
            emptyEditor('尚未打开工程');
            return;
        }
        const changingTable = table !== nextTable || reset;
        const parameters = {table: nextTable};
        if (requiredRom) parameters.rom = requiredRom;
        if (scope) parameters.scope = scope;
        const nextRows = changingTable || fresh ? (await request(query('./api/rows', parameters))).rows : rows;
        if (nextId === null || !nextRows.some((row) => row.id === nextId)) {
            if (reveal && nextId !== null) throw new Error('这条引用没有对应的资料条目。');
            const first = readOnlyTable(nextTable) || ['tm_moves', 'tutor_moves'].includes(nextTable) ? nextRows[0]
                : nextRows.find((row) => row.id !== 0) || nextRows[0];
            nextId = first?.id ?? null;
        }
        const pane = !changingTable && selectedId === nextId
            ? editor.querySelector('.record-tab[aria-selected="true"]')?.textContent : null;
        const detail = nextId === null ? null : await request(query('./api/record', {...parameters, id: nextId}));
        table = nextTable;
        rows = nextRows;
        selectedId = nextId;
        dirty = false;
        tableSelect.value = table;
        const readonly = readOnlyTable(table);
        search.placeholder = readonly ? '名称、编号或说明' : '名称、编号或图鉴号';
        node('column-id').textContent = table === 'tm_moves' || table === 'tutor_moves' ? '槽位' : '编号';
        const detailColumn = node('column-detail');
        detailColumn.textContent = nextRows.some((row) => row.national_dex) ? '图鉴号'
            : table === 'moves' ? '属性' : nextRows.some((row) => row.detail) ? '来源' : '';
        detailColumn.hidden = !detailColumn.textContent;
        if (changingTable || fresh) setFilters(rows, changingTable);
        const active = changingTable || fresh ? showRows() : selectVisibleRow();
        if (reveal && active) active.scrollIntoView({block: 'nearest'});
        if (detail) {
            applyDraft = renderRecord(editor, detail, {
                onApply: readonly ? undefined : (fields, learnsets) => applyAction('update', {table, id: selectedId, fields, learnsets}),
                openRecord: (destination, identifier) => navigate(destination, identifier, true),
                openEngine,
                action: applyAction,
                onDirty: (changed) => { dirty = changed; syncEditState(); },
            });
            if (pane) [...editor.querySelectorAll('.record-tab')].find((tab) => tab.textContent === pane)?.click();
        } else emptyEditor('当前资料表没有条目');
        if (changingTable || reveal) editor.scrollTop = 0;
        setControls();
    }

    function showLinkNotice(message = '', canOpen = false) {
        node('rom-link-message').textContent = message;
        node('rom-link-notice').hidden = !message;
        node('open-map-project').hidden = !canOpen;
    }

    function linkedProjectPath() {
        const map = source.romMap;
        return linkedRecord && map?.sha256 === linkedRecord.rom && !map.matches && map.projectPath;
    }

    function linkProblem({table: destination, id, rom, scope}) {
        if (!destination || id !== null && !Number.isSafeInteger(id) || !/^[a-f0-9]{64}$/.test(rom)
                || scope && scope !== 'reference') {
            return '地址图定位链接的资料表、编号或 ROM 指纹无效。';
        }
        const map = source.romMap;
        if (map?.sha256 !== rom) return '本机服务未加载此链接对应的 ROM 地址图。';
        if (map.matches !== true && !(scope === 'reference' && map.compatible)) {
            const reason = source.project ? '当前工程的 ROM 指纹与地址图不一致。' : '尚未打开工程。';
            return `${reason}请打开标准 next108 工程以定位。`;
        }
        if (!source.tables.some(({id: name}) => name === destination)) {
            return '地址图链接的资料表在当前工程中不可用。';
        }
        return '';
    }

    async function openLinkedRecord({table: destination, id, rom, scope}) {
        await loadSelection(destination, id, {reset: true, reveal: true, requiredRom: rom, scope});
        linkedRecord = null;
        showLinkNotice();
        if (id === null) return `已从地址图打开${source.tables.find(({id: name}) => name === destination).label}表`;
        return `已从地址图定位 ${rows.find((row) => row.id === id).name} ${idLabel(id)}`;
    }

    async function openEngine(table, id) {
        const catalog = source.tables.find((entry) => entry.id === table && entry.readonly);
        if (!catalog || !Number.isSafeInteger(id) || id < 0 || dialog.open || busy) return;
        const sequence = ++engineRequest;
        engineContent.replaceChildren(create('p', '正在读取资料…', 'muted'));
        engineContent.setAttribute('aria-busy', 'true');
        if (!engineDrawer.open) {
            engineDrawer.showModal();
            node('engine-drawer-close').focus();
        }
        engineContent.scrollTop = 0;
        try {
            const detail = await request(query('./api/record', {table, id}));
            if (engineDrawer.open && sequence === engineRequest) {
                window.renderEngineReference(engineContent, detail, {
                    compact: true,
                    openRecord(destination, identifier) {
                        engineDrawer.close();
                        void navigate(destination, identifier, true);
                    },
                    openRom(href) {
                        engineDrawer.close();
                        void changeRoute(href);
                    },
                });
            }
        } catch (error) {
            if (engineDrawer.open && sequence === engineRequest) {
                const notice = create('p', error.message || '暂时无法读取引擎资料。', 'field-error');
                notice.setAttribute('role', 'alert');
                engineContent.replaceChildren(notice);
            }
        } finally {
            if (sequence === engineRequest) engineContent.removeAttribute('aria-busy');
        }
    }

    function revealEditor() {
        selectVisibleRow()?.scrollIntoView({block: 'nearest'});
        if (compact.matches) editor.scrollIntoView({block: 'start'});
    }

    async function selectWorkspaceRecord() {
        if (linkedRecord) {
            const problem = linkProblem(linkedRecord);
            if (problem) {
                showLinkNotice(problem, Boolean(linkedProjectPath()));
            } else {
                try {
                    const message = await openLinkedRecord(linkedRecord);
                    if (currentView === 'editor') revealEditor();
                    return message;
                } catch (error) {
                    showLinkNotice(`地址图定位失败。${error.message}`);
                }
            }
        } else {
            showLinkNotice();
        }
        await loadSelection(defaultTable(), null, {reset: true});
        return '';
    }

    function setView(view) {
        const switching = view !== currentView;
        const leavingEditor = switching && currentView === 'editor';
        const leavingMap = switching && currentView === 'rom';
        const focus = document.activeElement;
        if (leavingEditor) {
            editorPosition = {
                windowTop: window.scrollY, editorTop: editor.scrollTop, listTop: list.scrollTop,
                focus: editorView.contains(focus) ? focus : null,
            };
        }
        if (leavingMap) {
            mapPosition = {windowTop: window.scrollY, mapTop: mapElement.scrollTop};
        }
        currentView = view;
        editorView.hidden = view !== 'editor';
        studioElement.hidden = !studio.isView(view);
        node('editor-tools').hidden = view === 'rom';
        mapElement.hidden = view !== 'rom';
        for (const link of [editorLink, mapLink, ...document.querySelectorAll('[data-studio]')]) {
            if (routeFor(link.href).view === view) link.setAttribute('aria-current', 'page');
            else link.removeAttribute('aria-current');
        }
        mapLink.hidden = view !== 'rom' && ready && !source.romMap?.href;
        const skip = node('skip-view');
        skip.href = view === 'rom' ? '#rom-view' : studioElement.hidden ? '#editor' : '#studio-pane';
        skip.textContent = view === 'rom' ? '跳到 ROM 地址图' : studioElement.hidden ? '跳到记录详情' : '跳到资源详情';
        if (switching && !studioElement.hidden) window.scrollTo(0, 0);
        if (switching && view === 'editor' && editorPosition) {
            window.scrollTo(0, editorPosition.windowTop);
            editor.scrollTop = editorPosition.editorTop;
            list.scrollTop = editorPosition.listTop;
            if (mapElement.contains(focus) || document.activeElement === document.body) {
                (editorPosition.focus?.isConnected ? editorPosition.focus : editorLink).focus({preventScroll: true});
            }
        }
        if (switching && view === 'rom') {
            window.scrollTo(0, mapPosition?.windowTop ?? 0);
            mapElement.scrollTop = mapPosition?.mapTop ?? 0;
            if (editorView.contains(focus)) mapElement.focus({preventScroll: true});
        }
    }

    function showMap(route) {
        setView('rom');
        void mapView.show(route.url.searchParams).catch((error) => status(error.message, 'error'));
    }

    async function showEditor(route) {
        const link = recordFromParams(route.url.searchParams);
        if (!link) {
            setView('editor');
            return true;
        }
        const problem = linkProblem(link);
        if (problem) {
            linkedRecord = link;
            showLinkNotice(problem, Boolean(linkedProjectPath()));
            setView('editor');
            node('rom-link-notice').scrollIntoView({block: 'nearest'});
            return true;
        }
        if (link.table === table && (link.id === null || link.id === selectedId)) {
            linkedRecord = null;
            showLinkNotice();
            setView('editor');
            return true;
        }
        if (!await resolveDraft()) return false;
        return work('正在读取条目…', async () => {
            const message = await openLinkedRecord(link);
            setView('editor');
            editor.scrollTop = 0;
            revealEditor();
            status(message);
            return true;
        });
    }

    function writeRoute(route, replace = false) {
        const method = replace ? 'replaceState' : 'pushState';
        if (!replace) activeEntry += 1;
        history[method]({workbenchEntry: activeEntry}, '', route.url.href);
        activeRoute = route;
    }

    function snapshotEditorRoute() {
        const map = source.romMap;
        if (!(map?.matches || map?.compatible) || !table || selectedId === null || linkedRecord) return;
        const href = query('./', {view: 'editor', table, id: selectedId, rom: map.sha256, scope: 'reference'});
        writeRoute(routeFor(href), true);
    }

    async function openStudio(route) {
        const {view, url} = route;
        const key = url.searchParams.get('key');
        setView(view);
        try {
            await studio.show(view, key, source);
            // Remember the actual first item, so Back and reload restore it too.
            if (!key && studio.key) url.searchParams.set('key', studio.key);
            const warp = url.searchParams.get('warp');
            if (view === 'scene' && warp !== null &&
                (!/^\d{1,3}$/.test(warp) || !studio.focusWarp(Number(warp)))) {
                status('已打开地图，未找到传送落点。');
                return true;
            }
            status('就绪');
        } catch (error) {
            status(error.message, 'error');
            if (studio.kind === view) return false;
            studio.error(view, error.message);
        }
        return true;
    }

    async function changeRoute(href, fromHistory = false) {
        const route = routeFor(href);
        if (route.url.origin !== activeRoute.url.origin || route.url.pathname !== activeRoute.url.pathname) return false;
        if (fromHistory && route.url.search === activeRoute.url.search) {
            activeRoute = route;
            activeEntry = entryIndex() ?? activeEntry;
            return true;
        }
        const locating = route.view === 'editor' && recordFromParams(route.url.searchParams);
        if (modalOpen() || routing || (ready && busy) || (!ready && (locating || studio.isView(route.view)))) {
            if (fromHistory) restoreRoute();
            else if (!ready && locating) status('工程正在加载。载入后可打开对应条目。');
            return false;
        }
        if (!fromHistory && route.url.href === activeRoute.url.href) {
            if (route.view === 'rom') showMap(route);
            else if (route.view === 'scene' && route.url.searchParams.has('warp')) await openStudio(route);
            return true;
        }
        routing = true;
        try {
            const key = route.url.searchParams.get('key');
            const sameResource = studio.kind === route.view && (!key || studio.key === key);
            if (route.view !== 'rom' && !sameResource && (studio.kind || studio.isView(route.view))) {
                if (!await resolveDraft()) {
                    if (fromHistory) restoreRoute();
                    return false;
                }
                if (dirty) {
                    if (studio.kind) studio.reset();
                    else if (!await work('正在恢复资料…', async () => { await loadSelection(table, selectedId); return true; })) {
                        if (fromHistory) restoreRoute();
                        return false;
                    }
                }
                if (!studio.isView(route.view)) studio.clear();
            }
            if (studio.isView(route.view)) {
                if (!fromHistory && currentView === 'editor') snapshotEditorRoute();
                if (!await work('正在读取资源…', () => openStudio(route))) {
                    if (fromHistory) restoreRoute();
                    return false;
                }
            } else if (route.view === 'rom') {
                if (!fromHistory && currentView === 'editor') snapshotEditorRoute();
                showMap(route);
            } else if (!await showEditor(route)) {
                if (fromHistory) restoreRoute();
                return false;
            }
            if (fromHistory) {
                activeEntry = entryIndex() ?? activeEntry;
                activeRoute = route;
            } else {
                if (route.url.href !== activeRoute.url.href) writeRoute(route);
            }
            return true;
        } finally {
            routing = false;
        }
    }

    function restoreRoute() {
        const currentEntry = entryIndex();
        if (currentEntry !== null && currentEntry !== activeEntry) history.go(activeEntry - currentEntry);
        else writeRoute(activeRoute, true);
    }

    async function work(text, operation, {loadingProject = false} = {}) {
        if (busy) return false;
        const active = document.activeElement;
        const focus = loadingProject || editor.contains(active) || active === search || active === tableSelect ? active : null;
        busy = true;
        editor.inert = studioElement.inert = true;
        if (loadingProject) document.body.setAttribute('data-loading-project', '');
        setControls();
        statusbar.setAttribute('aria-busy', 'true');
        status(text);
        try {
            return await operation();
        } catch (error) {
            status(error.message || '操作未完成。', 'error');
            return false;
        } finally {
            busy = false;
            editor.inert = studioElement.inert = false;
            statusbar.removeAttribute('aria-busy');
            if (loadingProject) document.body.removeAttribute('data-loading-project');
            setControls();
            if (focus && document.activeElement === document.body) (focus.isConnected ? focus : editor).focus({preventScroll: true});
        }
    }

    function ask({title, note = '', confirm = '确认', apply = '', fields = [], content = null, cancel = true}) {
        if (modalOpen()) return Promise.resolve(null);
        node('dialog-title').textContent = title;
        node('dialog-note').textContent = note;
        node('dialog-note').hidden = !note;
        node('dialog-confirm').textContent = confirm;
        node('dialog-confirm').classList.toggle('primary', !apply);
        node('dialog-apply').textContent = apply;
        node('dialog-apply').hidden = !apply;
        node('dialog-cancel').hidden = !cancel;
        const body = node('dialog-fields');
        body.replaceChildren();
        const controls = {};
        for (const field of fields) {
            const label = create('label', field.label, 'field');
            const input = create(field.choices ? 'select' : 'input');
            if (field.choices) {
                input.append(new Option('选择目标…', ''), ...field.choices.map(({value, label: text}) => new Option(text, value)));
            } else {
                input.type = 'text';
                input.autocomplete = 'off';
                input.spellcheck = false;
                input.placeholder = field.placeholder || '';
            }
            input.required = Boolean(field.required);
            controls[field.key] = input;
            label.append(input);
            body.append(label);
        }
        if (content) body.append(content);
        dialog.returnValue = '';
        dialog.showModal();
        const focus = Object.values(controls)[0] || (cancel ? node('dialog-cancel') : node('dialog-confirm'));
        focus.focus();
        return new Promise((resolve) => {
            dialog.addEventListener('close', () => {
                if (dialog.returnValue === 'apply') resolve('apply');
                else if (dialog.returnValue === 'confirm') {
                    resolve(Object.fromEntries(Object.entries(controls).map(([key, input]) => [key, input.value.trim()])));
                } else resolve(null);
            }, {once: true});
        });
    }

    async function applyVisibleDraft() {
        if (!dirty) return true;
        if (busy || (!applyDraft && !studio.kind)) return false;
        try {
            if (studio.kind) return Boolean(await studio.apply());
            if (await applyDraft()) return true;
        } catch (error) {
            status(error.message || '未能应用草稿。', 'error');
            return false;
        }
        const feedback = editor.querySelector('.record-feedback');
        if (currentView === 'editor' && feedback?.textContent) feedback.scrollIntoView({block: 'nearest'});
        else if (statusbar.dataset.tone !== 'error') status('草稿仍未应用，请在资料编辑中检查输入。', 'error');
        return false;
    }

    async function resolveDraft(allowApply = true) {
        if (!dirty) return true;
        const answer = await ask({title: '处理未应用的草稿', note: '当前条目还有待应用的修改。',
            confirm: '放弃草稿', apply: allowApply ? '应用并继续' : ''});
        return answer === 'apply' ? applyVisibleDraft() : Boolean(answer);
    }

    async function saveProject() {
        if (!source.project || !await applyVisibleDraft()) return false;
        return !source.project.dirty || Boolean(await applyAction('save'));
    }

    async function navigate(nextTable, nextId, reveal = false) {
        if (busy || !nextTable || table === nextTable && selectedId === nextId) return false;
        if (!await resolveDraft()) {
            tableSelect.value = table;
            return false;
        }
        if (reveal && nextTable === table) {
            search.value = '';
            typeSelect.value = '';
            showRows();
        }
        return work('正在读取条目…', async () => {
            try {
                await loadSelection(nextTable, nextId, {reveal});
            } catch (error) {
                tableSelect.value = table;
                throw error;
            }
            if (currentView === 'editor') snapshotEditorRoute();
            status('就绪');
            return true;
        });
    }

    function validation(title, issues) {
        const list = create('ul', undefined, 'validation-list');
        const labels = {error: '错误', warning: '警告', info: '提示'};
        for (const issue of issues) {
            const level = labels[issue.severity] || '提示';
            list.append(create('li', `${level} · ${issue.message}`, issue.severity === 'error' ? 'field-error' : ''));
        }
        return ask({title, note: `找到 ${issues.length} 项校验信息。`, confirm: '关闭', cancel: false, content: list});
    }

    const actionText = {
        visual: '正在校验并应用资源修改…', fork: '正在创建并打开工程副本…',
        latest: '正在打开最新版…', open: '正在打开工程…', save: '正在保存工程…', build: '正在构建 ROM…',
        undo: '正在撤销…', redo: '正在重做…', validate: '正在校验工程…', update: '正在应用修改…',
        copy: '正在复制条目…', import: '正在导入表格…', patch_create: '正在生成补丁…', patch_apply: '正在导入补丁…',
    };

    async function applyAction(action, params = {}) {
        const assets = action.startsWith('resource_') || action.startsWith('cry_');
        const loadingProject = projectActions.has(action);
        if (assets && !await resolveDraft()) return false;
        return work(actionText[action] || '正在处理…', async () => {
            let result;
            try {
                result = await request('./api/action', {action, ...params, revision: source.revision});
            } catch (error) {
                if (error.workspace) setWorkspace(error.workspace);
                throw error;
            }
            setWorkspace(result);
            let message = result.message || result.output || '操作完成。';
            try {
                if (loadingProject) {
                    status('正在读取资料表和条目…');
                    studio.clear();
                    editorPosition = null;
                    await loadSelection('', null);
                    const linked = await selectWorkspaceRecord();
                    if (!linked && !linkedRecord && currentView === 'editor' && recordFromParams(activeRoute.url.searchParams)) {
                        writeRoute(routeFor('./?view=editor'), true);
                    }
                    message = linked || message;
                    if (studio.isView(currentView)) {
                        await openStudio(activeRoute);
                        writeRoute(activeRoute, true);
                    }
                } else if (action === 'visual' || (studio.kind && (reloadActions.has(action) || action === 'build'))) {
                    const view = studio.kind, key = studio.key;
                    const restoreMap = currentView === 'rom';
                    if (action !== 'visual') await loadSelection(table, selectedId, {fresh: true});
                    try {
                        await studio.show(view, key, source);
                    } catch (error) {
                        studio.error(view, error.message);
                        message += ' ' + error.message;
                    }
                    if (restoreMap) setView('rom');
                } else if (action === 'copy') {
                    search.value = '';
                    typeSelect.value = '';
                    await loadSelection(table, params.target, {fresh: true, reveal: true});
                } else if (table && (reloadActions.has(action) || assets)) {
                    await loadSelection(table, selectedId, {fresh: true});
                }
            } catch (error) {
                selectedId = null;
                dirty = false;
                if (!table) tableSelect.value = '';
                selectVisibleRow();
                emptyEditor('详情未刷新');
                status(`${message} ${error.message}`, 'error');
                return result;
            }
            status(message);
            if (action === 'validate' && result.issues?.length) await validation('校验结果', result.issues);
            return result;
        }, {loadingProject});
    }

    async function command(action) {
        if (busy || modalOpen()) return;
        if (action === 'history') {
            await work('正在读取修改记录…', async () => {
                const report = await request('./api/history');
                const list = create('div', undefined, 'validation-list');
                for (const [index, item] of report.history.entries()) {
                    const line = create('div', undefined, 'history-line');
                    const offset = item.offset === null ? '' : ' · 起点 0x' + item.offset.toString(16).toUpperCase();
                    line.append(create('strong', `#${report.count - index}  ${item.label}`),
                        create('small', `${item.count} 处写入 · ${item.size} B${offset}`));
                    list.append(line);
                }
                status('就绪');
                await ask({title: '修改记录', note: `共 ${report.count} 笔，显示最近 ${report.history.length} 笔已应用事务。`,
                    content: list, confirm: '关闭', cancel: false});
            });
            return;
        }
        if (action === 'fork') {
            const params = await ask({title: '另存为独立工程', confirm: hasUnsaved() ? '保存后创建并打开' : '创建并打开',
                note: '复制基准 ROM 和已保存的事务，之后的编辑只影响新副本。相对路径从工具目录计算。',
                fields: [{key: 'path', label: '新建工程目录', required: true, placeholder: 'workspace/我的版本'}]});
            if (params && await saveProject()) await applyAction('fork', params);
            return;
        }
        if (projectActions.has(action)) {
            const path = action === 'open-map-project' ? linkedProjectPath() : null;
            if (action === 'open-map-project' && !path) return;
            let params = path ? {path} : {};
            if (action === 'open') {
                params = await ask({title: '打开本机工程或 ROM', confirm: '打开',
                    note: '相对路径从启动脚本所在目录计算。使用原版 ROM 创建工程时，请填写新工程目录。',
                    fields: [{key: 'path', label: '工程目录、project.json 或 .gba 路径', placeholder: 'workspace/default', required: true},
                        {key: 'projectPath', label: '新工程目录（可选）', placeholder: 'workspace/我的工程'}]});
                if (!params) return;
            }
            let discard = false;
            if (hasUnsaved()) {
                const answer = await ask({title: '切换工程？', note: '当前工程有未应用的草稿或待保存的修改。',
                    confirm: '放弃修改', apply: '保存并切换'});
                if (!answer || answer === 'apply' && !await saveProject()) return;
                discard = answer !== 'apply';
            }
            await applyAction(path ? 'open' : action, {...params, discard});
            return;
        }
        if (!source.project) return;
        if (action === 'save') {
            if (dirty) await applyVisibleDraft();
            else await saveProject();
            return;
        }
        if (reloadActions.has(action) && !await resolveDraft(false)) return;
        let params = {};
        if (action === 'copy') {
            const origin = rows.find((row) => row.id === selectedId);
            if (!origin) return;
            params = await ask({title: '复制到现有条目', confirm: '复制',
                note: `将「${origin.name}」的可编辑字段复制到选定条目，目标字段会被覆盖。`,
                fields: [{key: 'target', label: '目标条目', required: true,
                    choices: rows.filter((row) => row.id !== selectedId).map((row) => ({value: row.id, label: `${row.name} · ${idLabel(row.id)}`}))}]});
            if (params) params = {table, id: selectedId, target: Number(params.target)};
        } else if (action === 'import') {
            const label = source.tables.find(({id}) => id === table)?.label;
            params = await ask({title: '从文件导入表格', confirm: '导入',
                note: `相对路径从启动脚本所在目录计算。导入内容将更新「${label}」中的相应条目。`,
                fields: [{key: 'path', label: 'JSON 或 CSV 路径', placeholder: 'outputs/招式.csv', required: true}]});
            if (params) params.table = table;
        } else if (action === 'build' || action === 'patch_create') {
            const build = action === 'build';
            const confirm = build ? '构建' : '生成';
            params = await ask({title: build ? '构建 ROM' : '生成 BPS 补丁', confirm: dirty ? '应用并' + confirm : confirm,
                note: '相对路径从当前工程目录计算。留空使用默认文件名。',
                fields: [{key: 'path', label: build ? '输出路径（.gba）' : '输出路径（.bps）',
                    placeholder: build ? '修改版.gba' : '修改版.bps'}]});
        } else if (action === 'patch_apply') {
            params = await ask({title: '导入 BPS 补丁', confirm: '导入',
                note: '相对路径从启动脚本所在目录计算。导入会更新当前工程的工作数据。',
                fields: [{key: 'path', label: '补丁路径（.bps）', placeholder: 'outputs/修改版.bps', required: true}]});
        }
        if (params && (!(action === 'build' || action === 'patch_create') || await applyVisibleDraft())) {
            await applyAction(action, params);
        }
    }

    tableSelect.addEventListener('change', () => {
        const destination = tableSelect.value;
        tableSelect.value = table;
        void navigate(destination, null);
    });
    function setCatalog(expanded, focus = false) {
        toggleCatalog.setAttribute('aria-expanded', String(expanded));
        toggleCatalog.querySelector('span').textContent = expanded ? '收起目录' : '查找条目';
        if (focus && expanded && !search.disabled) {
            search.focus();
            search.select();
        }
    }
    toggleCatalog.addEventListener('click', () => setCatalog(toggleCatalog.getAttribute('aria-expanded') !== 'true', true));
    search.addEventListener('input', showRows);
    search.addEventListener('keydown', (event) => {
        if (event.isComposing) return;
        const first = list.querySelector('.row-item');
        if (!first) return;
        if (event.key === 'Enter') first.click();
        else if (event.key === 'ArrowDown') {
            const stop = list.querySelector('[tabindex="0"]');
            if (stop) stop.tabIndex = -1;
            first.tabIndex = 0;
            first.focus();
        }
        else return;
        event.preventDefault();
    });
    typeSelect.addEventListener('change', showRows);
    list.addEventListener('click', (event) => {
        const item = event.target.closest('.row-item');
        if (!item || busy) return;
        const id = Number(item.dataset.id);
        void navigate(table, id).then((changed) => {
            if (compact.matches && (changed || id === selectedId)) {
                setCatalog(false);
                editor.focus({preventScroll: true});
                editor.scrollIntoView({block: 'start'});
            }
        });
    });
    list.addEventListener('keydown', (event) => {
        if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
        const current = event.target.closest('.row-item');
        if (!current) return;
        event.preventDefault();
        const row = current.parentElement;
        const next = event.key === 'Home' ? list.firstElementChild : event.key === 'End' ? list.lastElementChild
            : event.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling;
        if (next) {
            current.tabIndex = -1;
            next.firstElementChild.tabIndex = 0;
            next.firstElementChild.focus();
        } else if (event.key === 'ArrowUp') search.focus();
    });
    for (const button of buttons) button.addEventListener('click', () => {
        if (node('more').contains(button)) node('more').querySelector('summary').focus();
        node('more').open = false;
        void command(button.dataset.action);
    });
    node('dialog-cancel').addEventListener('click', () => dialog.close('cancel'));
    node('dialog-apply').addEventListener('click', () => dialog.close('apply'));
    document.addEventListener('click', (event) => {
        if (!node('more').contains(event.target)) node('more').open = false;
        if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const link = event.target.closest('#editor-view-link, #rom-map-link, a[data-rom-map-link], a[data-studio], a[data-studio-link]');
        if (!link) return;
        event.preventDefault();
        void changeRoute(link.href);
    });
    history.scrollRestoration = 'manual';
    writeRoute(initialRoute, true);
    if (initialRoute.view === 'rom') showMap(initialRoute);
    window.addEventListener('popstate', () => void changeRoute(window.location.href, true));
    document.addEventListener('keydown', (event) => {
        if (event.isComposing) return;
        if (modalOpen()) {
            if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') event.preventDefault();
            return;
        }
        const menu = node('more');
        if (event.key === 'Escape' && menu.open) {
            menu.open = false;
            if (menu.contains(event.target)) menu.querySelector('summary').focus();
            return;
        }
        if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
        const key = event.key.toLowerCase();
        if (!studioElement.hidden && key === 'f') {
            event.preventDefault();
            studio.focusSearch();
        } else if (!studioElement.hidden && !busy && (key === 'z' || key === 'y') &&
            !event.target.closest('input,textarea,[contenteditable]')) {
            event.preventDefault();
            studio.undo(key === 'y' || event.shiftKey);
        } else if (key === 'f' && currentView === 'rom') {
            event.preventDefault();
            mapView.focusSearch();
        } else if (key === 'f' && !search.disabled) {
            event.preventDefault();
            setCatalog(true, true);
        } else if (key === 's' && source.project) {
            event.preventDefault();
            if (!busy) void saveProject();
        }
    });
    window.addEventListener('beforeunload', (event) => {
        if (hasUnsaved()) {
            event.preventDefault();
            event.returnValue = '';
        }
    });
    window.addEventListener('DOMContentLoaded', () => {
        void work('正在连接本机修改器…', async () => {
            let result = await request('./api/state');
            while (result.loading) {
                status(result.message || '正在打开工程…');
                await new Promise((resolve) => setTimeout(resolve, 300));
                result = await request('./api/state');
            }
            setWorkspace(result);
            if (source.project) status('正在读取资料表和条目…');
            const linked = await selectWorkspaceRecord();
            if (!source.project) emptyEditor('尚未打开工程', result.message);
            ready = true;
            if (studio.isView(activeRoute.view)) {
                await openStudio(activeRoute);
                writeRoute(activeRoute, true);
                return true;
            }
            status(linked || result.message || (source.project ? '就绪' : '尚未打开工程。'),
                !source.project && result.message ? 'error' : 'normal');
            return true;
        }, {loadingProject: true}).then((loaded) => {
            ready = true;
            if (!loaded && !table) emptyEditor('暂时无法读取工程', node('status').textContent);
        });
    });
})();
