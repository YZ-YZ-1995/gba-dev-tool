(() => {
    'use strict';

    const make = window.workbenchElement;
    const slotNumber = i => String(i + 1).padStart(2, '0');
    const normalize = text => text.normalize('NFKC').trim().toLocaleLowerCase();

    function button(label, action, icon) {
        const item = make('button', label);
        item.type = 'button';
        if (icon) item.prepend(window.workbenchIcon(icon));
        item.addEventListener('click', action);
        return item;
    }

    window.createEncounterEditor = (host, detail, onChange) => {
        const {editable, slots, choices} = detail;
        const names = new Map(choices.map(({id, name}) => [id, name]));
        const nameOf = id => names.get(id) || ('编号 ' + id);
        const labelOf = id => nameOf(id) + '  #' + id;
        const original = slots.map(slot => slot.original);
        const required = new Set(original);
        const baseline = slots.map(slot => slot.species);
        let species = baseline.slice();
        const past = [];
        const future = [];
        const missing = () => [...required].filter(id => !species.includes(id));
        const protectedSlot = i => required.has(species[i]) && species.indexOf(species[i]) === species.lastIndexOf(species[i]);
        // Prefer a slot whose replacement keeps all species from the original ROM.
        let active = slots.findIndex((slot, i) => !slot.locked && !protectedSlot(i));
        if (active < 0) active = slots.findIndex(slot => !slot.locked);
        const restored = original.map((id, i) => slots[i].locked ? baseline[i] : id);

        const editor = make('div', undefined, 'enc-editor');
        const bar = make('div', undefined, 'enc-bar');
        const totals = make('strong');
        const coverage = make('span');
        const revert = button('恢复可编辑槽位', () => change(restored.slice()), 'rotate-ccw');
        revert.hidden = !editable;
        bar.append(totals, coverage, revert);
        const error = make('div', undefined, 'enc-error');
        error.setAttribute('role', 'alert');
        const body = make('div', undefined, 'enc-body');
        const head = make('div', undefined, 'enc-head');
        for (const label of ['槽位', '当前宝可梦', '等级', '原版']) head.append(make('span', label));
        body.append(head);

        const rows = slots.map(({lo, hi, original, locked}, i) => {
            const row = editable && !locked ? button('', () => select(i)) : make('div');
            row.className = 'enc-row';
            const icon = make('img');
            icon.width = icon.height = 32;
            icon.alt = '';
            icon.addEventListener('error', () => icon.style.visibility = 'hidden');
            const current = make('span', undefined, 'enc-species');
            const name = make('span');
            const number = make('small');
            const info = make('span');
            info.append(name, number);
            current.append(icon, info);
            const level = lo === hi ? String(lo) : lo + '–' + hi;
            const source = make('span', nameOf(original), 'enc-original');
            source.title = labelOf(original);
            const index = make('span', slotNumber(i), 'enc-slot');
            if (locked && editable) index.append(make('small', '锁定'));
            row.append(index, current, make('span', level, 'enc-level'), source);
            body.append(row);
            return {row, icon, name, number};
        });

        const panel = make('div', undefined, 'enc-panel');
        const titleBar = make('div', undefined, 'enc-title');
        const title = make('strong');
        const reset = button('恢复原版', () => replace(original[active]));
        titleBar.append(title, reset);
        const hint = make('small', undefined, 'enc-hint');
        const search = make('input');
        search.type = 'search';
        search.placeholder = '名称或 #内部编号';
        search.setAttribute('aria-label', '查找替换的宝可梦');
        const results = make('select');
        results.setAttribute('aria-label', '替换物种');
        results.size = 6;
        const apply = button('替换此槽位', () => replace(Number(results.value)));
        apply.className = 'primary';
        const pair = make('div', undefined, 'enc-swap');
        const target = make('select');
        target.setAttribute('aria-label', '互换槽位');
        const swap = button('互换', () => {
            if (!target.value) return;
            const next = species.slice();
            const other = Number(target.value);
            [next[active], next[other]] = [next[other], next[active]];
            change(next);
        });
        pair.append(target, swap);
        panel.append(titleBar, hint, search, results, apply, pair);
        editor.append(bar, error, body);
        host.replaceChildren(editor);

        function updateAction() {
            apply.disabled = !results.value || Number(results.value) === species[active];
        }

        const index = choices.map(({id, name}) => ({id, key: normalize(name)}));
        function filter() {
            const query = normalize(search.value);
            const numeric = /^#?\d+$/.test(query);
            const number = numeric ? Number(query.replace('#', '')) : null;
            const matches = !query ? index : index.filter(({id, key}) => numeric ? id === number : key.includes(query));
            const empty = matches.length === 0;
            const options = matches.map(({id}) => new Option(labelOf(id), id));
            if (empty) options.push(new Option('未找到匹配的宝可梦', ''));
            results.replaceChildren(...options);
            results.disabled = empty;
            const exact = matches.find(({key}) => key === query);
            results.value = String(query ? (exact ?? matches[0])?.id ?? '' : species[active]);
            updateAction();
        }

        search.addEventListener('input', filter);
        search.addEventListener('keydown', event => {
            if (event.isComposing || results.disabled) return;
            if (event.key === 'ArrowDown') {
                event.preventDefault();
                results.focus();
            } else if (event.key === 'Enter') {
                event.preventDefault();
                apply.click();
            }
        });
        results.addEventListener('change', updateAction);
        results.addEventListener('keydown', event => {
            if (event.key === 'Enter' && !event.isComposing) {
                event.preventDefault();
                apply.click();
            }
        });
        target.addEventListener('change', () => swap.disabled = !target.value);

        function select(i) {
            const changed = i !== active;
            active = i;
            rows.forEach(({row}, j) => row.setAttribute('aria-pressed', String(j === i)));
            // The same inspector sits beside the table or below the active row on narrow screens.
            if (changed || !panel.isConnected) {
                rows[i].row.after(panel);
                search.value = '';
            }
            title.textContent = '编辑槽位 ' + slotNumber(i);
            reset.disabled = species[i] === original[i];
            reset.title = '恢复为 ' + labelOf(original[i]);
            hint.textContent = protectedSlot(i)
                ? nameOf(species[i]) + ' 只剩这一个槽位。可与其他槽位互换，以保留原版物种。'
                : '选择宝可梦后替换此槽位。等级固定，每种原版宝可梦至少保留一次。';
            hint.classList.toggle('is-protected', protectedSlot(i));
            filter();
            target.replaceChildren(new Option('与其他槽位互换…', ''));
            species.forEach((id, j) => {
                if (!slots[j].locked && j !== i && id !== species[i]) target.add(new Option('槽位 ' + slotNumber(j) + ' · ' + nameOf(id), j));
            });
            target.disabled = target.length < 2;
            swap.disabled = true;
            if (changed) rows[i].row.scrollIntoView({block: 'nearest'});
        }

        function validate() {
            const absent = missing();
            return absent.length ? '原版宝可梦至少保留一个槽位，当前缺少 ' + absent.map(labelOf).join('、') + '。' : '';
        }

        function render() {
            rows.forEach(({row, icon, name, number}, i) => {
                const id = species[i];
                if (icon.dataset.id !== String(id)) {
                    icon.style.visibility = '';
                    icon.dataset.id = String(id);
                    icon.src = './api/asset?kind=icon&first=1&id=' + id;
                    name.textContent = nameOf(id);
                    number.textContent = '#' + id;
                    row.title = '槽位 ' + slotNumber(i) + ' · 当前 ' + labelOf(id) + ' · 原版 ' + labelOf(original[i]);
                }
                row.classList.toggle('is-edited', id !== baseline[i]);
            });
            totals.textContent = slots.length + ' 个槽位 · ' + new Set(species).size + ' 种';
            coverage.textContent = '原版已保留 ' + (required.size - missing().length) + ' / ' + required.size + ' 种';
            error.textContent = validate();
            error.hidden = !error.textContent;
            revert.disabled = species.every((id, i) => id === restored[i]);
            if (editable && active >= 0) select(active);
            const changes = species.filter((id, i) => id !== baseline[i]).length;
            onChange({
                dirty: !!changes, canUndo: !!past.length, canRedo: !!future.length,
                summary: changes ? changes + ' 个槽位' : '',
            });
        }

        function change(next) {
            if (!editable || next.every((id, i) => id === species[i])) return;
            past.push(species);
            if (past.length > 80) past.shift();
            future.length = 0;
            species = next;
            render();
        }

        function replace(id) {
            if (!names.has(id)) return;
            const next = species.slice();
            next[active] = id;
            change(next);
        }

        function restore(from, to) {
            if (!from.length) return;
            to.push(species);
            species = from.pop();
            render();
        }

        render();
        return {
            payload() {
                const message = validate();
                if (message) {
                    error.scrollIntoView({block: 'nearest'});
                    throw new Error(message);
                }
                return {species: species.slice()};
            },
            undo: () => restore(past, future),
            redo: () => restore(future, past),
            destroy: () => editor.remove(),
        };
    };
})();
