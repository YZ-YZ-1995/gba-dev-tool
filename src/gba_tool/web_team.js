(() => {
    'use strict';

    const make = window.workbenchElement;
    const normalize = text => text.normalize('NFKC').trim().toLocaleLowerCase();
    const validLevel = n => Number.isInteger(n) && n >= 1 && n <= 100;
    const clone = members => members.map(member => ({...member, moves: member.moves?.slice() ?? null}));
    const same = (a, b) => a.level === b.level && a.species === b.species && a.item === b.item &&
        (!a.moves || a.moves.every((id, i) => id === b.moves[i]));

    function button(text, action, icon) {
        const item = make('button', text);
        item.type = 'button';
        if (icon) item.prepend(window.workbenchIcon(icon));
        item.addEventListener('click', action);
        return item;
    }

    function levelField(label) {
        const input = make('input');
        input.type = 'number';
        input.min = 1;
        input.max = 100;
        input.required = true;
        input.setAttribute('aria-label', label);
        return input;
    }

    window.createTeamEditor = (host, detail, onChange) => {
        const {editable, hasMoves, hasItems, choices, members: baseline} = detail;
        const names = {};
        for (const [table, rows] of Object.entries(choices)) {
            names[table] = new Map(rows.map(({id, name}) => [id, name]));
        }
        names.items.set(0, '无道具');
        names.moves.set(0, '空招式');
        const nameOf = (table, id) => names[table].get(id) || ('编号 ' + id);
        const past = [];
        const future = [];
        let members = clone(baseline);
        let typing = null;

        const editor = make('div', undefined, 'team-editor');
        const toolbar = make('div', undefined, 'team-toolbar');
        const facts = make('strong');
        const batch = make('div', undefined, 'team-batch');
        const all = levelField('全队目标等级');
        all.value = baseline[0].level;
        const set = button('统一等级', () => {
            if (all.reportValidity()) change(next => next.forEach(member => member.level = all.valueAsNumber));
        });
        function adjust(delta) {
            change(next => next.forEach(member => {
                member.level = Math.min(100, Math.max(1, member.level + delta));
            }));
        }
        const down = button('全队 −1', () => adjust(-1));
        const up = button('全队 +1', () => adjust(1));
        batch.append(down, up, all, set);
        batch.hidden = !editable;
        toolbar.append(facts, batch);
        const list = make('div', undefined, 'team-list');
        const dialog = make('dialog', undefined, 'team-picker');
        const form = make('div', undefined, 'dialog-body');
        const heading = make('h2');
        const search = make('input');
        search.type = 'search';
        search.placeholder = '名称或 #编号';
        search.setAttribute('aria-label', '筛选选项');
        const options = make('select');
        options.size = 8;
        const actions = make('div', undefined, 'dialog-actions');
        const confirm = button('确认选择', () => {
            if (options.value === '') return;
            const {slot, table, index} = editing;
            const id = Number(options.value);
            dialog.close();
            change(next => {
                if (table === 'moves') next[slot].moves[index] = id;
                else if (table === 'items') next[slot].item = id;
                else next[slot].species = id;
            });
        });
        confirm.className = 'primary';
        actions.append(button('取消', () => dialog.close()), confirm);
        form.append(heading, search, options, actions);
        dialog.append(form);
        editor.append(toolbar, list, dialog);
        host.replaceChildren(editor);

        let editing;
        function filter() {
            const {table, current} = editing;
            const query = normalize(search.value);
            const numeric = /^#?\d+$/.test(query);
            const number = numeric ? Number(query.replace('#', '')) : null;
            const results = [];
            let exact;
            for (const [id, name] of names[table]) {
                if (query && (numeric ? number !== id : !normalize(name).includes(query))) continue;
                if (normalize(name) === query) exact = id;
                const row = new Option(name + '  #' + id, id);
                if (id === 0) results.unshift(row);
                else results.push(row);
            }
            confirm.disabled = options.disabled = !results.length;
            if (!results.length) results.push(new Option('没有匹配的选项', ''));
            options.replaceChildren(...results);
            options.value = String(query ? exact ?? results[0].value : current);
        }
        function open(slot, table, index) {
            const row = members[slot];
            const current = table === 'moves' ? row.moves[index] : table === 'items' ? row.item : row.species;
            editing = {slot, table, index, current};
            const field = table === 'moves' ? '招式 ' + (index + 1) : table === 'items' ? '携带道具' : '宝可梦';
            heading.textContent = '成员 ' + (slot + 1) + ' · ' + field;
            dialog.setAttribute('aria-label', heading.textContent);
            options.setAttribute('aria-label', field);
            search.value = '';
            filter();
            dialog.showModal();
            search.focus();
        }
        search.addEventListener('input', filter);
        dialog.addEventListener('keydown', event => {
            if (event.isComposing || ![search, options].includes(event.target)) return;
            if (event.key === 'Enter') {
                event.preventDefault();
                confirm.click();
            } else if (event.target === search && event.key === 'ArrowDown') {
                event.preventDefault();
                options.focus();
            }
        });

        const cards = baseline.map((member, slot) => {
            const card = make('div', undefined, 'team-card');
            const top = make('div', undefined, 'team-title');
            const label = '成员 ' + (slot + 1);
            const icon = make('img');
            icon.width = icon.height = 32;
            icon.alt = '';
            icon.addEventListener('error', () => icon.style.visibility = 'hidden');
            const species = button('', () => open(slot, 'species'));
            species.className = 'team-species';
            const reset = button('', () => change(next => next[slot] = clone([member])[0]), 'rotate-ccw');
            reset.title = '还原' + label;
            reset.setAttribute('aria-label', reset.title);
            reset.hidden = !editable;
            top.append(make('span', String(slot + 1).padStart(2, '0')), icon, species, reset);
            const stats = make('div', undefined, 'team-stats');
            const level = levelField(label + '等级');
            level.addEventListener('input', () => change(next => next[slot].level = level.valueAsNumber, slot));
            level.addEventListener('blur', () => typing = null);
            level.disabled = species.disabled = !editable;
            const item = button('', () => open(slot, 'items'));
            item.disabled = !editable || !hasItems || member.itemLocked;
            stats.append(make('span', '等级'), level, item);
            const moves = make('div', undefined, 'team-moves');
            moves.hidden = !hasMoves;
            const fields = (member.moves ?? []).map((_, j) => {
                const field = button('', () => open(slot, 'moves', j));
                field.disabled = !editable;
                moves.append(field);
                return field;
            });
            const error = make('small', undefined, 'field-error');
            error.setAttribute('role', 'alert');
            card.append(top, stats, moves, error);
            list.append(card);
            return {card, label, icon, species, level, item, fields, error, reset};
        });

        function choice(field, label, table, id, prefix = '') {
            const name = nameOf(table, id);
            field.textContent = prefix + name;
            field.title = label + ' · ' + name + ' #' + id;
            field.setAttribute('aria-label', field.title);
        }

        function render() {
            let changed = 0;
            members.forEach((member, i) => {
                const {card, label, icon, species, level, item, fields, error, reset} = cards[i];
                const dirty = !same(member, baseline[i]);
                if (dirty) changed++;
                reset.disabled = !dirty;
                card.classList.toggle('is-edited', dirty);
                if (icon.dataset.id !== String(member.species)) {
                    icon.dataset.id = String(member.species);
                    icon.style.visibility = '';
                    icon.src = './api/asset?kind=icon&first=1&id=' + member.species;
                    choice(species, label + '宝可梦', 'species', member.species);
                }
                if (typing !== i) level.value = Number.isFinite(member.level) ? member.level : '';
                if (hasItems) choice(item, label + '道具', 'items', member.item, member.itemLocked ? '锁定 · ' : '道具 · ');
                else item.textContent = '无道具栏';
                fields.forEach((field, j) => choice(field, label + '招式 ' + (j + 1), 'moves', member.moves[j], (j + 1) + ' · '));
                let issue = '';
                if (!validLevel(member.level)) issue = '等级须为 1–100 的整数。';
                else if (member.moves && !member.moves.some(Boolean) && baseline[i].moves.some(Boolean)) issue = '请至少保留一个招式。';
                error.textContent = issue;
                error.hidden = !issue;
            });
            const levels = members.map(member => member.level);
            down.disabled = levels.some(n => !validLevel(n)) || levels.every(n => n === 1);
            up.disabled = levels.some(n => !validLevel(n)) || levels.every(n => n === 100);
            facts.textContent = members.length + ' 名成员 · ' + (hasMoves ? '自定义招式' : '默认招式');
            onChange({
                dirty: !!changed, canUndo: !!past.length, canRedo: !!future.length,
                summary: changed ? changed + ' 名成员' : '',
            });
        }

        function change(update, slot = null) {
            if (!editable) return;
            const next = clone(members);
            update(next);
            if (next.every((row, i) => same(row, members[i]))) return;
            if (slot === null || typing !== slot) past.push(members);
            typing = slot;
            if (past.length > 80) past.shift();
            future.length = 0;
            members = next;
            render();
        }

        function restore(from, to) {
            if (!from.length) return;
            typing = null;
            to.push(members);
            members = from.pop();
            render();
        }

        render();
        return {
            payload() {
                const invalid = cards.find(({error}) => !error.hidden);
                if (invalid) {
                    invalid.error.scrollIntoView({block: 'nearest'});
                    throw new Error(invalid.label + ' · ' + invalid.error.textContent);
                }
                return {members: clone(members)};
            },
            undo: () => restore(past, future),
            redo: () => restore(future, past),
            destroy() {
                if (dialog.open) dialog.close();
                editor.remove();
            },
        };
    };
})();
