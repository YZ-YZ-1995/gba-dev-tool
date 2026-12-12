(() => {
    const states = new WeakMap();
    const editableSources = { level_up: "升级招式", egg: "蛋招式" };
    let filterGroupId = 0;

    const element = window.workbenchElement;

    function labeled(label, control) {
        const field = element("label", label, "field");
        field.append(control);
        return field;
    }

    function button(text, action, className, iconName, iconOnly = false) {
        const node = element("button", text, className);
        node.type = "button";
        node.addEventListener("click", action);
        const icon = iconName && window.workbenchIcon?.(iconName);
        if (icon) {
            icon.classList.add("learning-tool-icon");
            if (iconOnly) {
                node.textContent = "";
                node.setAttribute("aria-label", text);
                node.title = text;
                node.classList.add("learning-icon-only");
            }
            node.prepend(icon);
        }
        return node;
    }

    function moveMatches(move, id, query) {
        const needle = query.normalize("NFKC").trim().toLowerCase()
            .replace(/^#?\s*(?:招式编号|编号|id\s+)?\s*/, "");
        return /^\d+$/.test(needle) ? Number(needle) === Number(id) : move.name.toLowerCase().includes(needle);
    }

    function unknownMove(id) {
        return { name: "未收录招式", label: `未收录招式（招式编号 ${id}）` };
    }

    function cell(row, kind) {
        const node = row.insertCell();
        node.className = `learning-${kind}`;
        node.setAttribute("role", "cell");
        return node;
    }

    window.renderLearnsets = function renderLearnsets(container, data, { onApply, openMove, onDirty } = {}) {
        if (!data) {
            container.replaceChildren(element("p", "没有学习招式", "muted"));
            return { changes: () => ({}), reset() {}, commit() {} };
        }
        if (!states.has(data)) {
            states.set(data, {
                original: data.base, draft: structuredClone(data.base), source: data.source || "",
                query: "", filter: data.source in data.catalog ? "all" : "available", form: "", busy: false,
            });
        }
        const state = states.get(data);
        const workspace = element("div", undefined, "learnset-workspace");
        const controls = element("div", undefined, "learning-filters");
        const query = element("input");
        query.type = "search";
        query.value = state.query;
        const queryField = labeled("招式名称或编号", query);
        queryField.classList.add("learning-search");
        controls.append(queryField);
        const source = element("select");
        if (!data.source) controls.append(labeled("学习方式", source));
        const form = element("select");
        if (data.forms.length) {
            form.append(new Option("默认形态", ""));
            data.forms.forEach((profile, index) => form.append(new Option(profile.name, index + 1)));
            form.value = state.form;
            controls.append(labeled("游戏形态", form));
        }
        const filterField = element("fieldset", undefined, "learning-compatibility");
        filterField.append(element("legend", "学习状态", "sr-only"));
        const filterOptions = {};
        const name = `learning-status-${++filterGroupId}`;
        for (const [value, label] of Object.entries({ all: "全部", available: "可学", unavailable: "未开放" })) {
            const radio = element("input", undefined, "sr-only");
            radio.type = "radio";
            radio.name = name;
            radio.value = value;
            radio.checked = state.filter === value;
            radio.addEventListener("change", () => {
                if (!radio.checked) return;
                state.filter = radio.value;
                render();
            });
            const option = element("label");
            option.append(radio, element("span", label));
            filterField.append(option);
            filterOptions[value] = radio;
        }
        controls.append(filterField);

        const summary = element("p", "", "learning-summary");
        summary.setAttribute("role", "status");
        const error = element("p", "", "field-error learning-error");
        error.setAttribute("role", "alert");
        error.hidden = true;
        const tableWrap = element("div", undefined, "learning-table-wrap");
        tableWrap.tabIndex = 0;
        tableWrap.setAttribute("role", "region");
        tableWrap.setAttribute("aria-label", "学习招式列表");
        const table = element("table", undefined, "learning-table");
        table.setAttribute("role", "table");
        table.setAttribute("aria-label", "学习招式");
        const tableHead = table.createTHead();
        tableHead.setAttribute("role", "rowgroup");
        const heading = tableHead.insertRow();
        heading.setAttribute("role", "row");
        const body = table.createTBody();
        body.setAttribute("role", "rowgroup");
        tableWrap.append(table);
        const actions = element("div", undefined, "learning-actions");
        const addActions = element("div", undefined, "learning-action-group");
        const applyActions = element("div", undefined, "learning-action-group");
        const add = Object.fromEntries(Object.entries(editableSources).map(([kind, label]) =>
            [kind, button(`添加${label}`, () => edit(kind), null, "plus")]));
        const reset = button("撤销学习草稿", resetDraft, null, "undo-2", true);
        const apply = button("应用学习修改", applyDraft, "primary", "check");
        addActions.append(...Object.values(add));
        applyActions.append(reset, apply);
        actions.append(addActions, applyActions);
        const tableTools = element("div", undefined, "learning-table-tools");
        tableTools.append(summary, actions);
        workspace.append(controls, tableTools, error, tableWrap);
        container.replaceChildren(workspace);
        source.addEventListener("change", () => { state.source = source.value; render(); });
        form.addEventListener("change", () => { state.form = form.value; render(); });
        query.addEventListener("input", () => { state.query = query.value; render(); });

        function changes() {
            return Object.fromEntries(Object.entries(data.fields).filter(([kind]) =>
                JSON.stringify(state.draft[kind]) !== JSON.stringify(state.original[kind]))
                .map(([kind, field]) => [kind, { [field]: structuredClone(state.draft[kind]) }]));
        }

        function resetDraft() {
            state.draft = structuredClone(state.original);
            error.hidden = true;
            render();
        }

        function commit(patches) {
            const applied = Object.fromEntries(Object.entries(patches).map(([kind, fields]) =>
                [kind, fields[data.fields[kind]]]));
            state.original = { ...state.original, ...structuredClone(applied) };
            if (container.isConnected) render();
        }

        async function applyDraft() {
            const patches = changes();
            if (state.busy || !onApply || !Object.keys(patches).length) return;
            if (patches.egg?.moves.length > data.limits.egg) {
                showError(`请先将蛋招式调整为 ${data.limits.egg} 项以内。`);
                return;
            }
            state.busy = true;
            error.hidden = true;
            render();
            try {
                if (await onApply(patches) !== false) commit(patches);
            } catch (cause) {
                showError(cause.message || String(cause));
            } finally {
                state.busy = false;
                if (container.isConnected) render();
            }
        }

        function showError(message) {
            error.textContent = message;
            error.hidden = false;
        }

        function edit(kind, position) {
            if (state.busy || !data.editable || state.form) return;
            const rows = state.draft[kind];
            const row = position === undefined ? null : rows[position];
            const levelUp = kind === "level_up";
            const current = levelUp ? row?.move : row;
            const dialog = element("dialog", undefined, "learning-dialog");
            const editor = element("form", undefined, "dialog-body");
            const title = element("h2", `${row === null ? "添加" : "调整"}${editableSources[kind]}`);
            dialog.setAttribute("aria-label", title.textContent);
            const fields = element("div", undefined, "dialog-fields");
            const moveSearch = element("input");
            moveSearch.type = "search";
            const match = element("select");
            match.size = 7;
            match.required = true;
            fields.append(labeled("招式名称或编号", moveSearch), labeled("招式", match));
            const level = element("input");
            if (levelUp) {
                level.type = "number";
                level.min = 0;
                level.max = 100;
                level.step = 1;
                level.required = true;
                level.value = row?.level ?? 1;
                fields.append(labeled(data.ue55 ? "等级（0＝进化）" : "等级", level));
            }
            function updateOptions() {
                const selected = match.value || String(current);
                const options = Object.entries(data.moves).filter(([id, move]) => moveMatches(move, id, moveSearch.value));
                match.replaceChildren(...options.map(([id, move]) => new Option(move.label, id)));
                match.value = options.length === 1 ? options[0][0] : selected;
            }
            moveSearch.addEventListener("input", updateOptions);
            updateOptions();
            const footer = element("div", undefined, "dialog-actions");
            const cancel = button("取消", () => dialog.close());
            const save = element("button", "确定", "primary");
            save.type = "submit";
            footer.append(cancel, save);
            editor.append(title, fields, footer);
            dialog.append(editor);
            dialog.addEventListener("close", () => dialog.remove(), { once: true });
            editor.addEventListener("submit", event => {
                event.preventDefault();
                const move = Number(match.value);
                let slot = position;
                if (levelUp) {
                    const entry = { move, level: level.valueAsNumber };
                    if (row?.level === entry.level) rows[position] = entry;
                    else {
                        if (row !== null) rows.splice(position, 1);
                        const next = rows.findIndex(other => other.level > entry.level);
                        slot = next === -1 ? rows.length : next;
                        rows.splice(slot, 0, entry);
                    }
                } else if (row === null) rows.push(move);
                else rows[position] = move;
                dialog.close();
                state.source = kind;
                render(row !== null && body.contains(document.activeElement) ? {kind, slot} : null);
            });
            workspace.append(dialog);
            dialog.showModal();
            moveSearch.focus();
        }

        function render(focusRow = null) {
            const profile = data.forms[Number(state.form) - 1];
            const values = { ...state.draft, ...profile?.overrides };
            const reminders = profile?.reminders ?? data.reminders;
            const mirror = profile?.mirror_herb ?? [];
            const sources = [...Object.keys(values), ...(reminders.length ? ["reminder"] : []),
                ...(mirror.length ? ["mirror_herb"] : [])];
            if (state.source && !sources.includes(state.source)) state.source = "";
            if (!data.source) {
                source.replaceChildren(new Option("全部方式", ""), ...sources.map(kind => new Option(data.sources[kind], kind)));
                source.value = state.source;
            }
            const showCompatibility = state.source ? state.source in data.catalog : Object.keys(data.catalog).length > 0;
            filterField.hidden = !showCompatibility;
            const editable = data.editable && !profile && !state.busy && !!onApply;
            const hasRowActions = editable && (!state.source || state.source in editableSources);
            const headings = [["招式"], [data.source ? "学习条件" : "学习方式与条件"], ["属性与分类"], ["招式数值"]];
            if (showCompatibility) headings.push(["学习状态", "learning-status-heading"]);
            if (hasRowActions) headings.push(["操作", "learning-action-heading"]);
            heading.replaceChildren(...headings.map(([label, className]) => {
                const header = element("th", label, className);
                header.scope = "col";
                header.setAttribute("role", "columnheader");
                return header;
            }));
            const rows = [];
            values.level_up?.forEach(({ move, level }, slot) => rows.push({ kind: "level_up", slot, move,
                condition: data.ue55 && level === 0 ? "进化时（0）" : `${level} 级` }));
            values.egg?.forEach((move, slot) => rows.push({ kind: "egg", slot, move,
                condition: `第 ${slot + 1} 项${slot < data.limits.egg ? "" : "（超限）"}` }));
            for (const [kind, entries] of Object.entries(data.catalog)) {
                entries.forEach(({ move, slot, label }) => rows.push({ kind, move, slot,
                    condition: label, compatible: values[kind][slot] }));
            }
            reminders.forEach(move => rows.push({ kind: "reminder", move, condition: "扩展回忆" }));
            mirror.forEach(move => rows.push({ kind: "mirror_herb", move, condition: "形态专属" }));

            const fragment = document.createDocumentFragment();
            let visible = 0;
            const preferredFocus = body.contains(document.activeElement) && document.activeElement.dataset.learningStatus;
            const statusControls = [];
            let nextAction;
            for (const { kind, move, slot, condition, compatible } of rows) {
                if (state.source && kind !== state.source) continue;
                if (showCompatibility && state.filter === "available" && compatible === false) continue;
                if (showCompatibility && state.filter === "unavailable" && compatible !== false) continue;
                const known = data.moves[move];
                const info = known || unknownMove(move);
                if (!moveMatches(info, move, state.query)) continue;
                visible++;
                const line = element("tr");
                line.setAttribute("role", "row");
                const number = `招式编号 ${move}`;
                const name = cell(line, "name");
                const moveName = info.name.replace(`（${number}）`, "");
                if (known && openMove) {
                    const link = button(moveName, () => openMove(move), "learning-link");
                    link.setAttribute("aria-label", `查看${info.label}`);
                    name.append(link);
                } else name.append(element("span", moveName, "learning-move-name"));
                name.append(element("small", number, "learning-secondary"));

                const route = cell(line, "route");
                const location = compatible !== undefined ? `槽位 ${slot}` : "";
                const routeMeta = [!data.source && data.sources[kind], location].filter(Boolean).join(" · ");
                route.append(element("span", condition));
                if (routeMeta) route.append(element("small", routeMeta, "learning-secondary"));

                const category = cell(line, "category");
                if (info.type) category.append(element("span", info.type, "learning-type"));
                if (info.category) category.append(element("span", info.category, "learning-category-label"));
                if (!category.hasChildNodes()) category.textContent = "—";

                const metrics = cell(line, "metrics");
                for (const stat of [info.power && `威力 ${info.power}`, info.accuracy && `命中 ${info.accuracy}%`,
                    info.pp && `使用 ${info.pp} 次`].filter(Boolean)) {
                    metrics.append(element("span", stat));
                }
                if (!metrics.hasChildNodes()) metrics.textContent = "—";

                if (showCompatibility) {
                    const statusCell = cell(line, "status-cell");
                    if (compatible !== undefined) {
                        const status = compatible ? "可学" : "未开放";
                        const chip = element(editable ? "label" : "span", status, "learning-state");
                        chip.dataset.available = String(compatible);
                        if (editable) {
                            const check = element("input");
                            check.type = "checkbox";
                            check.checked = compatible;
                            check.dataset.learningStatus = `${kind}:${slot}`;
                            check.setAttribute("aria-label", `${moveName}，${condition}，槽位 ${slot}，${status}`);
                            check.addEventListener("change", () => { state.draft[kind][slot] = check.checked; render(); });
                            chip.prepend(check);
                            statusControls.push(check);
                        }
                        statusCell.append(chip);
                    }
                }
                if (hasRowActions) {
                    const actionCell = cell(line, "action-cell");
                    if (kind in editableSources) {
                        const rowActions = element("div", undefined, "learning-row-actions");
                        const adjust = button("调整", () => edit(kind, slot), null, "pencil", true);
                        const remove = button("移除", () => {
                            state.draft[kind].splice(slot, 1);
                            render(document.activeElement === remove ? {kind, slot, remove: true} : null);
                        }, null, "x", true);
                        // Keep the edited row, or the next visible slot and finally the previous one.
                        if (focusRow?.kind === kind && (!nextAction || nextAction.slot < focusRow.slot)) {
                            nextAction = {slot, button: focusRow.remove ? remove : adjust};
                        }
                        adjust.setAttribute("aria-label", `调整${moveName}，${condition}`);
                        remove.setAttribute("aria-label", `移除${moveName}，${condition}`);
                        rowActions.append(adjust, remove);
                        actionCell.append(rowActions);
                    }
                }
                fragment.append(line);
            }
            body.replaceChildren(fragment);
            if (preferredFocus) (statusControls.find(check => check.dataset.learningStatus === preferredFocus)
                || statusControls[0] || (filterField.hidden ? query : filterOptions[state.filter])).focus({ preventScroll: true });
            tableWrap.hidden = !visible;
            summary.textContent = visible ? `${visible} 条学习记录` : "无匹配招式";
            if (profile) summary.textContent += " · 形态专属";
            if (!data.editable) summary.textContent += " · 引擎保留";
            if (data.notice) summary.textContent += ` · ${data.notice}`;
            if (values.egg?.length > data.limits.egg && (!state.source || state.source === "egg")) {
                summary.textContent += ` · 仅前 ${data.limits.egg} 项蛋招式可遗传`;
            }
            const dirty = !!Object.keys(changes()).length;
            if (dirty) summary.textContent += profile ? " · 默认形态待应用" : " · 草稿待应用";
            for (const [kind, item] of Object.entries(add)) {
                item.hidden = !data.editable || !!profile || !onApply || !(kind in values) || (!!state.source && state.source !== kind);
                item.disabled = state.busy || values[kind]?.length >= data.limits[kind];
                item.title = item.disabled && !state.busy ? `最多 ${data.limits[kind]} 项` : "";
            }
            actions.hidden = !data.editable || !onApply || !!profile;
            apply.disabled = state.busy || !dirty;
            reset.disabled = state.busy || !dirty;
            if (focusRow) (nextAction?.button ?? query).focus();
            onDirty?.(dirty);
        }

        render();
        return { changes, reset: resetDraft, commit };
    };
})();
