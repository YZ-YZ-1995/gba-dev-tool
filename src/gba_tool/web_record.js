(() => {
  "use strict";

  const sources = new Set(["level_up", "egg", "tm", "tutor"]);
  const pictures = new Set(["front_sprite", "back_sprite", "icon"]);
  const arrayNames = {
    stats: ["体力", "攻击", "防御", "速度", "特攻", "特防"],
    types: ["第一属性", "第二属性"], egg_groups: ["第一蛋群", "第二蛋群"],
    abilities: ["普通特性 1", "普通特性 2", "隐藏特性"], items: ["常见携带", "稀有携带"],
  };
  const parameterTitles = {items: "道具", moves: "招式", targets: "队伍宝可梦", types: "招式属性"};
  const evolutionKeys = ["method", "target", "parameter", "qualifier", "auxiliary"];
  let domId = 0;

  const make = (tag, className, text) => window.workbenchElement(tag, text, className);

  function toolIcon(node, name, label, iconOnly = false) {
    const icon = window.workbenchIcon?.(name);
    if (!icon) return;
    icon.classList.add("record-tool-icon");
    if (iconOnly) {
      node.textContent = "";
      node.setAttribute("aria-label", label);
      node.title = label;
      node.classList.add("record-icon-only");
    }
    if (name === "chevron-right") node.append(icon);
    else node.prepend(icon);
  }

  function button(text, className, action, icon, iconOnly = false) {
    const node = make("button", className, text);
    node.type = "button";
    if (action) node.addEventListener("click", action);
    if (icon) toolIcon(node, icon, text, iconOnly);
    return node;
  }

  function assetUrl(id, kind, options = {}) {
    return "api/asset?" + new URLSearchParams({id, kind, ...options});
  }

  function download(text, href) {
    const node = make("a", "button secondary", text);
    node.href = href;
    node.download = "";
    toolIcon(node, "download", text, true);
    return node;
  }

  function romMapLink(href, className, text = "", openRom) {
    if (typeof href !== "string" || !href.startsWith("./?") || new URLSearchParams(href.slice(3)).get("view") !== "rom") return null;
    const link = make("a", className, text);
    link.href = href;
    link.dataset.romMapLink = "";
    if (openRom) link.addEventListener("click", event => {
      if (event.button !== 0 || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return;
      event.preventDefault();
      openRom(href);
    });
    return link;
  }

  function romMapLocationGroup(records, caption, openRom) {
    const list = make("ul", "record-rom-locations");
    list.setAttribute("role", "list");
    list.setAttribute("aria-label", caption);
    const offset = value => `0x${value.toString(16).toUpperCase().padStart(8, "0")}`;
    for (const {label, start, end, href} of records) {
      if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start < 0 || end <= start || end > 0xFFFFFFFF) continue;
      const position = romMapLink(href, "record-rom-location", "", openRom) ?? make("span", "record-rom-location");
      position.append(make("span", "", label), make("code", "", `[${offset(start)}, ${offset(end)})`));
      const item = make("li");
      item.append(position);
      list.append(item);
    }
    return list;
  }

  function romMapPositions(map, openRom) {
    if (!map) return null;
    const archived = romMapLocationGroup(map.locations ?? [], map.matches ? "当前工程与标准版一致" : "next108 标准版参照", openRom);
    const current = romMapLocationGroup(map.currentLocations ?? [], "当前工程已核对");
    const count = archived.childElementCount + current.childElementCount;
    const link = romMapLink(map.href, "record-rom-map", "打开 next108 标准版地址图", openRom);
    if (!count && !link && !map.message) return null;
    const details = make("details", "record-rom-more");
    details.append(make("summary", "", count ? `ROM 位置（${count}）` : "ROM 位置"));
    if (map.message) details.append(make("p", "record-rom-scope", map.message));
    for (const list of [current, archived]) {
      if (list.childElementCount) details.append(make("p", "record-rom-scope", list.getAttribute("aria-label")), list);
    }
    if (link) details.append(link);
    return details;
  }

  function integer(text) {
    const clean = String(text).trim();
    if (!/^(?:-?\d+|0x[\da-f]+)$/i.test(clean) || !Number.isSafeInteger(Number(clean))) {
      throw new Error("请输入有效的整数。");
    }
    return Number(clean);
  }

  function choiceControl(value, choices, raw = false) {
    const selected = choices.find(choice => choice.id === value);
    const fallback = {id: value, label: `未识别（编号 ${value}）`};
    if (choices.length <= 35 && !raw) {
      const node = make("select", "record-control");
      for (const choice of selected ? choices : [...choices, fallback]) {
        const option = make("option", "", choice.label);
        option.value = String(choice.id);
        node.append(option);
      }
      node.value = String(value);
      return {node, read: () => integer(node.value), set: next => { node.value = String(next); }};
    }
    const node = make("input", "record-control");
    node.autocomplete = "off";
    node.spellcheck = false;
    node.placeholder = "输入名称或编号查找";
    node.setAttribute("role", "combobox");
    node.setAttribute("aria-autocomplete", "list");
    node.setAttribute("aria-expanded", "false");
    const picker = make("div", "record-picker");
    const toggle = button("", "record-picker-toggle");
    toggle.setAttribute("aria-label", "浏览选项");
    const menu = make("div", "record-picker-menu");
    const list = make("div", "record-picker-list");
    list.id = `record-choice-${++domId}`;
    list.setAttribute("role", "listbox");
    node.setAttribute("aria-controls", list.id);
    toggle.setAttribute("aria-controls", list.id);
    toggle.setAttribute("aria-haspopup", "listbox");
    toggle.setAttribute("aria-expanded", "false");
    const status = make("div", "record-picker-empty", "没有匹配的选项");
    status.setAttribute("role", "status");
    menu.hidden = true;
    menu.append(list, status);
    picker.append(node, toggle, menu);
    const anchored = typeof menu.showPopover === "function" && CSS.supports("position-anchor", "--choice");
    if (anchored) {
      menu.setAttribute("popover", "manual");
      picker.style.anchorName = `--${list.id}`;
      menu.style.positionAnchor = `--${list.id}`;
    }
    const display = selected?.label ?? fallback.label;
    node.value = display;
    const nameKey = text => text.normalize("NFKC").trim().toLocaleLowerCase();
    const byName = new Map(choices.map(choice => [nameKey(choice.label), choice.id]));
    const plainNames = new Map();
    for (const choice of choices) {
      const name = nameKey(choice.label.replace(/(?:\s*\[(?:ID|编号) \d+\]|（(?:内部)?编号 \d+）)$/, ""));
      plainNames.set(name, plainNames.has(name) ? null : choice.id);
    }
    byName.set(nameKey(display), value);
    const read = () => {
      const name = nameKey(node.value);
      if (byName.has(name)) return byName.get(name);
      if (plainNames.get(name) != null) return plainNames.get(name);
      let id;
      try { id = integer(name); } catch { throw new Error("请选择匹配的名称或输入编号。"); }
      if (raw || id === value || choices.some(choice => choice.id === id)) return id;
      throw new Error("目录中没有这个编号。");
    };
    let matches = [];
    let active = -1;
    const expanded = value => {
      node.setAttribute("aria-expanded", String(value));
      toggle.setAttribute("aria-expanded", String(value));
    };
    const highlight = index => {
      list.children[active]?.setAttribute("aria-selected", "false");
      active = index;
      const option = list.children[active];
      if (option) {
        option.setAttribute("aria-selected", "true");
        node.setAttribute("aria-activedescendant", option.id);
        option.scrollIntoView({block: "nearest"});
      } else {
        node.removeAttribute("aria-activedescendant");
      }
    };
    const close = () => {
      if (menu.hidden) return;
      if (anchored && menu.matches(":popover-open")) menu.hidePopover();
      menu.hidden = true;
      expanded(false);
      highlight(-1);
      list.replaceChildren();
      document.removeEventListener("pointerdown", dismissOutside);
    };
    const dismissOutside = event => {
      if (!picker.contains(event.target)) close();
    };
    const open = (text = "") => {
      const query = nameKey(text);
      let number;
      try { number = integer(query); } catch { /* A name query uses the labels. */ }
      matches = query ? choices.filter(choice =>
        number === undefined ? nameKey(choice.label).includes(query) : choice.id === number) : choices;
      active = -1;
      list.replaceChildren(...matches.map((choice, index) => {
        const option = make("div", "record-picker-option", choice.label);
        option.id = `${list.id}-${index}`;
        option.dataset.index = index;
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        return option;
      }));
      status.hidden = matches.length > 0;
      if (menu.hidden) {
        menu.hidden = false;
        if (anchored) menu.showPopover();
        expanded(true);
        document.addEventListener("pointerdown", dismissOutside);
      }
      highlight(query ? (matches.length ? 0 : -1) : matches.findIndex(choice => choice.label === node.value));
      if (active < 0) list.scrollTop = 0;
    };
    const pick = (index, focus = true) => {
      node.value = matches[index].label;
      close();
      if (focus) node.focus();
      node.dispatchEvent(new Event("change", {bubbles: true}));
    };
    toggle.addEventListener("click", event => {
      if (event.pointerType !== "touch") node.focus();
      if (menu.hidden) open();
      else close();
    });
    node.addEventListener("focus", () => node.select());
    node.addEventListener("input", () => open(node.value));
    picker.addEventListener("keydown", event => {
      if (event.isComposing) return;
      if (!menu.hidden && event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        close();
      } else if (event.target !== node) {
        return;
      } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (menu.hidden) open();
        else if (matches.length) {
          const delta = event.key === "ArrowDown" ? 1 : -1;
          highlight(active < 0 ? (delta === 1 ? 0 : matches.length - 1) :
            Math.max(0, Math.min(matches.length - 1, active + delta)));
        }
      } else if (!menu.hidden && event.key === "Enter" && active >= 0) {
        event.preventDefault();
        pick(active);
      }
    });
    picker.addEventListener("focusout", event => {
      if (!picker.contains(event.relatedTarget)) close();
    });
    list.addEventListener("mousedown", event => {
      if (event.target.closest("[data-index]")) event.preventDefault();
    });
    list.addEventListener("click", event => {
      const option = event.target.closest("[data-index]");
      if (option) pick(Number(option.dataset.index), event.pointerType !== "touch");
    });
    return {node, picker, read, set: next => {
      node.value = choices.find(choice => choice.id === next)?.label ?? String(next);
      close();
    }};
  }

  function control(value, field, rawChoices = false) {
    if (field.choices?.length && Number.isInteger(value)) return choiceControl(value, field.choices, rawChoices || field.numeric);
    if (typeof value === "boolean") {
      const node = make("input", "record-control");
      node.type = "checkbox";
      node.checked = value;
      return {node, read: () => node.checked};
    }
    if (typeof value === "number") {
      const node = make("input", "record-control");
      node.inputMode = "numeric";
      node.value = value;
      return {node, read: () => {
        const parsed = integer(node.value);
        if (field.min !== undefined && parsed < field.min) throw new Error(`最小值为 ${field.min}。`);
        if (field.max !== undefined && parsed > field.max) throw new Error(`最大值为 ${field.max}。`);
        return parsed;
      }, set: next => { node.value = String(next); }};
    }
    const structured = typeof value === "object" && value !== null;
    const node = make(structured || field.multiline || field.key === "description" ? "textarea" : "input", "record-control");
    node.value = structured ? JSON.stringify(value, null, 2) : value ?? "";
    if (node.tagName === "TEXTAREA") node.rows = 4;
    return {node, read: () => {
      if (!structured) return value === null && node.value === "" ? null : node.value;
      try { return JSON.parse(node.value); } catch { throw new Error("请输入有效的结构化数据。"); }
    }};
  }

  const fieldReaders = new WeakMap();
  function labeled(wrap, label, input) {
    const caption = make("label", "", label);
    input.node.id = `record-field-${++domId}`;
    caption.htmlFor = input.node.id;
    if (input.read) fieldReaders.set(input.node, input.read);
    wrap.append(caption, input.picker ?? input.node);
    if (input.picker) {
      caption.id = `${input.node.id}-label`;
      input.picker.querySelector("button").setAttribute("aria-label", `浏览${label}选项`);
      input.picker.querySelector('[role="listbox"]').setAttribute("aria-labelledby", caption.id);
    }
    return wrap;
  }

  function flagControl(field) {
    const node = make("div", "record-flags");
    const raw = control(field.value, {min: 0, max: 255});
    const choices = make("div", "record-flag-choices");
    choices.setAttribute("role", "group");
    choices.setAttribute("aria-label", field.label);
    const unknown = make("p", "field-hint record-flag-unknown");
    unknown.setAttribute("role", "status");
    const known = field.bits.reduce((combined, {mask}) => combined | mask, 0);
    const toggles = field.bits.map(({mask, label, description}) => {
      const row = make("label", "record-flag");
      const check = make("input");
      check.type = "checkbox";
      const text = make("span");
      text.append(make("span", "record-flag-name", label));
      if (description) text.append(make("small", "record-flag-desc", description));
      row.append(check, text);
      choices.append(row);
      check.addEventListener("change", () => {
        const value = raw.read();
        raw.set(check.checked ? value | mask : value & ~mask);
        raw.node.dispatchEvent(new Event("input", {bubbles: true}));
      });
      return {mask, check};
    });
    function sync() {
      let value;
      try { value = raw.read(); } catch { /* A partially entered byte can still be edited directly. */ }
      for (const {mask, check} of toggles) {
        check.disabled = value === undefined;
        check.checked = value !== undefined && (value & mask) === mask;
      }
      const extra = value & ~known;
      const label = extra ? `保留未识别位 0x${extra.toString(16).toUpperCase()}` : "";
      if (unknown.textContent !== label) unknown.textContent = label;
      unknown.hidden = !extra;
    }
    raw.node.addEventListener("input", sync);
    node.append(labeled(make("div", "field record-flags-raw"), "原始标志值", raw), choices, unknown);
    sync();
    return {node, read: raw.read};
  }

  function evolutionField(field, detail) {
    const data = detail.evolution ?? {};
    const methods = [{id: 0, label: "空槽"}, ...(data.methods ?? []).filter(entry => entry.id !== 0)];
    const targets = [{id: 0, label: "未设置"}, ...(data.targets ?? []).filter(entry => entry.id !== 0)];
    const formatted = (choices, id) => choices?.find(entry => entry.id === id)?.label ?? `编号 ${id}`;
    const grouped = make("div", "evolution-list");
    const firstUsed = field.value.findIndex(row => evolutionKeys.some(key => row[key]));
    const readers = field.value.map((row, index) => {
      const slot = make("details", "evolution-slot");
      slot.open = index === Math.max(firstUsed, 0);
      const summary = make("summary", "evolution-summary");
      const slotLabel = `槽位 ${index + 1}`;
      const condition = make("span", "evolution-condition");
      summary.append(make("span", "evolution-number", slotLabel), condition);
      const disclosure = window.workbenchIcon?.("chevron-right");
      if (disclosure) {
        disclosure.classList.add("evolution-disclosure-icon");
        summary.append(disclosure);
      }
      const fields = make("div", "evolution-fields");
      const method = choiceControl(row.method, methods);
      const target = choiceControl(row.target, targets);
      const qualifier = control(row.qualifier, {min: 0, max: 255});
      const makeField = (label, input) => labeled(make("div", "field"), label, input);
      const parameterBox = make("div", "field");
      const qualifierBox = makeField("条件标记", qualifier);
      const auxiliaryBox = make("div", "field");
      let parameter;
      let auxiliary;
      let parameterLabel;
      const parameterKind = id => data.parameterKinds?.[id];
      function showArguments(id, value, auxiliaryValue) {
        const kind = parameterKind(id);
        parameterLabel = parameterTitles[kind] ?? data.parameterLabels?.[id] ?? "参数";
        parameter = control(value, {choices: kind === "targets" ? targets : data[kind], min: 0, max: 65535}, true);
        parameterBox.replaceChildren();
        labeled(parameterBox, parameterLabel, parameter);
        qualifierBox.firstElementChild.textContent = data.qualifierLabels?.[id] ?? "条件标记";
        auxiliary = control(auxiliaryValue, {choices: data[data.auxiliaryKinds?.[id]], min: 0, max: 65535});
        auxiliaryBox.replaceChildren();
        labeled(auxiliaryBox, data.auxiliaryLabels?.[id] ?? "附加值", auxiliary);
      }
      showArguments(row.method, row.parameter, row.auxiliary);
      const read = () => {
        const value = parameter.read();
        if (value < 0 || value > 65535) throw new Error(`槽位 ${index + 1} 的${parameterLabel}需要填写 0–65535 的整数。`);
        return {method: method.read(), target: target.read(), parameter: value,
          qualifier: qualifier.read(), auxiliary: auxiliary.read()};
      };
      function showSummary() {
        let label = "正在编辑";
        let used = true;
        try {
          const current = read();
          const kind = parameterKind(current.method);
          const parameterText = !current.parameter && !kind ? "" : kind
            ? formatted(kind === "targets" ? targets : data[kind], current.parameter)
            : `${parameterLabel} ${current.parameter}`;
          const auxiliaryText = data.auxiliaryKinds?.[current.method];
          used = evolutionKeys.some(key => current[key]);
          label = used ? [formatted(methods, current.method), formatted(targets, current.target), parameterText,
            auxiliaryText && formatted(data[auxiliaryText], current.auxiliary)].filter(Boolean).join(" · ") : "空槽";
        } catch { /* An incomplete field is reported when the draft is applied. */ }
        slot.dataset.empty = String(!used);
        condition.textContent = label;
        summary.setAttribute("aria-label", `${slotLabel} · ${label}`);
      }
      function changeMethod() {
        let previous = row.parameter;
        try { previous = parameter.read(); } catch { /* Keep the last valid raw value when choosing a new method. */ }
        let extra = row.auxiliary;
        try { extra = auxiliary.read(); } catch { /* Preserve the original value when the draft is invalid. */ }
        showArguments(method.read(), previous, extra);
        showSummary();
      }
      method.node.addEventListener("change", changeMethod);
      fields.addEventListener("input", showSummary);
      fields.addEventListener("change", showSummary);
      const clear = button("清空槽位", "secondary evolution-clear", () => {
        method.set(0);
        target.set(0);
        qualifier.set(0);
        showArguments(0, 0, 0);
        showSummary();
        clear.dispatchEvent(new Event("input", {bubbles: true}));
      }, "x", true);
      fields.append(makeField("进化条件", method), makeField("目标宝可梦", target), parameterBox, qualifierBox, auxiliaryBox, clear);
      slot.append(summary, fields);
      grouped.append(slot);
      showSummary();
      return read;
    });
    return {node: grouped, read: () => readers.map(read => read())};
  }

  function recordField(field, detail) {
    if (field.key === "evolutions" && Array.isArray(field.value)) return evolutionField(field, detail);
    if (field.key === "types" && detail.table === "species" && field.value?.length === 2 && field.choices?.length) {
      return speciesTypesControl(field);
    }
    if (field.evYieldSlots) return evYieldControl(field);
    if (field.bits?.length) return flagControl(field);
    if (!Array.isArray(field.value) || !field.value.every(value => typeof value === "number" || typeof value === "boolean")) {
      return control(field.value, field);
    }
    const node = make("div", field.key === "stats" ? "record-choices record-stat-list" : "record-choices");
    const names = field.slotLabels ?? arrayNames[field.key] ?? [];
    const order = field.key === "stats" && field.value.length === 6 ? [0, 1, 2, 4, 5, 3] : field.value.map((_, index) => index);
    const readers = [];
    for (const index of order) {
      const input = control(field.value[index], field.key === "stats" ? {...field, min: 0, max: 255} : field);
      const slot = labeled(make("div", field.key === "stats" ? "record-stat" : "field"), names[index] ?? `第 ${index + 1} 项`, input);
      if (field.key === "stats" && typeof field.value[index] === "number") {
        const bar = make("progress");
        bar.max = 255;
        bar.value = field.value[index];
        bar.setAttribute("aria-hidden", "true");
        input.node.addEventListener("input", () => { bar.value = Number(input.node.value) || 0; });
        slot.append(bar);
      }
      readers[index] = input.read;
      node.append(slot);
    }
    if (field.key === "stats" && field.value.length === 6) {
      const total = make("output", "record-stat-total");
      const showTotal = () => {
        try { total.textContent = `总和 ${readers.reduce((sum, read) => sum + read(), 0)}`; }
        catch { total.textContent = "总和 —"; }
      };
      node.append(total);
      node.addEventListener("input", showTotal);
      showTotal();
    }
    return {node, read: () => readers.map(read => read())};
  }

  function speciesTypesControl({choices, value: [primary, secondary]}) {
    const node = make("div", "record-choices");
    const singleType = {id: -1, label: "无（单属性）"};
    const unknown = [...new Set([primary, secondary])].filter(id => !choices.some(choice => choice.id === id));
    const types = [...choices, ...unknown.map(id => ({id, label: `未识别（编号 ${id}）`}))];
    const first = choiceControl(primary, types);
    const second = choiceControl(primary === secondary ? singleType.id : secondary, [singleType, ...types]);
    const syncSecond = () => {
      const current = first.read();
      if (second.read() === current) second.set(singleType.id);
      for (const option of second.node.options) option.disabled = Number(option.value) === current;
    };
    first.node.addEventListener("input", syncSecond);
    first.node.addEventListener("change", syncSecond);
    syncSecond();
    node.append(labeled(make("div", "field"), "主属性", first), labeled(make("div", "field"), "第二属性", second));
    return {node, read: () => {
      const firstId = first.read();
      const secondId = second.read();
      return [firstId, secondId === singleType.id ? firstId : secondId];
    }};
  }

  function evYieldControl(field) {
    const node = make("div", "record-ev-yields");
    const grid = make("div", "record-ev-grid");
    const upperBits = field.value & 0xf000;
    const readers = [];
    for (const {label, shift} of field.evYieldSlots) {
      const input = control((field.value >>> shift) & 3, {min: 0, max: 3});
      input.node.type = "number";
      input.node.min = "0";
      input.node.max = "3";
      grid.append(labeled(make("div", "field"), label, input));
      readers.push({shift, read: input.read});
    }
    const note = make("p", "field-hint", field.help);
    note.id = `record-hint-${++domId}`;
    node.setAttribute("role", "group");
    node.setAttribute("aria-label", field.label);
    node.setAttribute("aria-describedby", note.id);
    node.append(grid, note);
    if (upperBits) node.append(make("p", "field-hint", `高 4 位用途未核实，保存时保留 ${hexUpperBits(upperBits)}。`));
    return {node, read: () => readers.reduce((raw, {shift, read}) => raw | (read() << shift), upperBits)};
  }

  function hexUpperBits(value) {
    return `0x${value.toString(16).toUpperCase()}`;
  }

  function readOnlyText(value) {
    if (typeof value === "boolean") return value ? "是" : "否";
    return typeof value === "object" ? JSON.stringify(value, null, 2) : String(value ?? "—");
  }

  function readOnlyField(field) {
    if (field.evYieldSlots) {
      const parts = field.evYieldSlots.map(({label, shift}) => `${label} ${(field.value >>> shift) & 3}`);
      const upperBits = field.value & 0xf000;
      if (upperBits) parts.push(`高 4 位 ${hexUpperBits(upperBits)}（用途未核实）`);
      return parts.join(" · ");
    }
    if (field.key === "types" && Array.isArray(field.value)) {
      return [...new Set(field.value)].map(id => field.choices?.find(choice => choice.id === id)?.label ?? `编号 ${id}`).join(" / ");
    }
    return readOnlyText(field.value);
  }

  function picture(url, label, caption = true) {
    const figure = make("figure", "record-media");
    const stage = make("div", "record-media-stage");
    const image = make("img", "record-image");
    image.src = url;
    image.alt = label;
    image.addEventListener("error", () => image.replaceWith(make("p", "muted", "没有可预览的图像。")), {once: true});
    stage.append(image);
    figure.append(stage);
    if (caption) figure.append(make("figcaption", "muted", label));
    return figure;
  }

  function showForms(panel, detail, openRecord) {
    const tools = make("div", "record-asset-tools");
    const select = make("select", "record-control");
    select.setAttribute("aria-label", "宝可梦形态");
    detail.forms.forEach((form, index) => {
      const option = make("option", "", form.label);
      option.value = String(index);
      select.append(option);
    });
    select.value = String(Math.max(0, detail.forms.findIndex(form => form.id === detail.id)));
    const shiny = make("input");
    shiny.type = "checkbox";
    const shinyLabel = make("label", "record-toggle", "异色");
    shinyLabel.prepend(shiny);
    const follow = button("打开形态资料", "secondary", () => openRecord?.("species", current().id), "chevron-right");
    const media = make("div", "record-assets");
    const current = () => detail.forms[Number(select.value)];
    const draw = () => {
      const form = current();
      const options = {form: form.preview, shiny: Number(shiny.checked)};
      follow.disabled = !openRecord || !form.linked || detail.id === form.id;
      media.replaceChildren(picture(assetUrl(detail.id, "front_sprite", options), "正面"),
        picture(assetUrl(detail.id, "back_sprite", options), "背面"));
    };
    select.addEventListener("change", draw);
    shiny.addEventListener("change", draw);
    tools.append(select, shinyLabel, follow);
    panel.append(tools, media);
    draw();
  }

  function resourceEdits(detail, action, kind) {
    const section = make("details", "record-resource-actions");
    section.append(make("summary", "", kind ? "替换资源" : "替换叫声"));
    const row = make("div", "record-asset-tools");
    const notice = make("p", "field-error");
    notice.setAttribute("role", "status");
    let running = false;
    async function change(verb, values, trigger) {
      if (running) return;
      notice.textContent = "";
      try {
        const params = {id: detail.id, ...values()};
        if (kind) params.kind = kind;
        running = true;
        trigger.disabled = true;
        const response = await action(`${kind ? "resource" : "cry"}_${verb}`, params);
        if (response !== false) notice.textContent = kind ? "资源已替换。" : "叫声已替换。";
      } catch (cause) {
        notice.textContent = cause.message ?? "替换资源失败。";
      } finally {
        running = false;
        trigger.disabled = false;
      }
    }
    if ((kind || detail.cryEditable) && detail.speciesOptions?.length) {
      const source = choiceControl(0, [{id: 0, label: "选择来源宝可梦"}, ...detail.speciesOptions]);
      const copy = button(kind ? "复制资源" : "复制叫声", "secondary", () => change("copy", () => {
        const id = source.read();
        if (!id || id === detail.id) throw new Error("请选择另一只宝可梦作为来源。");
        return {source: id};
      }, copy), "copy");
      row.append(labeled(make("div", "field"), "来源宝可梦", source), copy);
    }
    if (kind) {
      const path = make("input", "record-control");
      const imported = button("导入文件", "secondary", () => change("import", () => {
        if (!path.value.trim()) throw new Error("请输入本机文件路径。");
        return {path: path.value.trim()};
      }, imported), "upload");
      row.append(labeled(make("div", "field"), "文件路径", {node: path}), imported);
    }
    section.append(row, notice);
    return section;
  }

  function showAssets(panel, detail, action) {
    for (const resource of detail.resources) {
      const section = make("section", "record-resource");
      const label = resource.label ?? "资源";
      const header = make("div", "record-resource-heading");
      header.append(make("h3", "", label));
      if (resource.download !== false) header.append(download(`导出${label}`, assetUrl(detail.id, resource.kind, {download: 1})));
      section.append(header);
      const body = make("div", "record-resource-body");
      if (resource.preview ?? pictures.has(resource.kind)) body.append(picture(assetUrl(detail.id, resource.kind), label, false));
      const description = resource.details ?? resource.text;
      if (description) {
        const prefix = `${label}\n`;
        body.append(make("pre", "field-hint record-asset-meta", description.startsWith(prefix) ? description.slice(prefix.length) : description));
      }
      if (body.childElementCount) section.append(body);
      if (action && resource.canEdit) section.append(resourceEdits(detail, action, resource.kind));
      panel.append(section);
    }
  }

  function showCry(panel, detail, action) {
    const tools = make("div", "record-asset-tools");
    const reverse = make("input");
    reverse.type = "checkbox";
    const label = make("label", "record-toggle", "反向音色表");
    label.prepend(reverse);
    const audio = make("audio");
    audio.controls = true;
    audio.preload = "none";
    const link = download("导出叫声", "");
    const draw = () => {
      const options = {reverse: Number(reverse.checked)};
      audio.src = assetUrl(detail.id, "cry", options);
      link.href = assetUrl(detail.id, "cry", {...options, download: 1});
    };
    reverse.addEventListener("change", draw);
    tools.append(audio, label, link);
    panel.append(tools);
    const description = typeof detail.cry === "string" ? detail.cry : detail.cry.details;
    if (description) panel.append(make("pre", "field-hint record-asset-meta", description));
    if (action && detail.cryEditable) panel.append(resourceEdits(detail, action));
    draw();
  }

  function renderEngineReference(element, detail, {compact = false, openRecord, openRom} = {}) {
    const reference = make("article", compact ? "engine-reference engine-reference--compact" : "engine-reference");
    const header = make("header", "engine-reference-header");
    header.append(make(compact ? "h3" : "h2", compact ? "engine-reference-title" : "record-title", detail.name));
    if (detail.meta) header.append(make("p", "record-meta", detail.meta));
    const positions = romMapPositions(detail.romMap, openRom);
    if (positions) header.append(positions);
    reference.append(header);

    const facts = make("dl", "engine-reference-facts");
    for (const field of detail.fields ?? []) {
      if (field.key === "examples" || field.key.startsWith("evidence_")) continue;
      const fact = make("div");
      fact.append(make("dt", "", field.label), make("dd", "", field.summary ?? readOnlyField(field)));
      facts.append(fact);
    }
    reference.append(facts);

    const entries = detail.engineUses ?? detail.links ?? [];
    const references = make("section", "engine-reference-uses");
    references.append(make(compact ? "h4" : "h3", "", `引用条目（${entries.length}）`));
    const list = make("ul", "engine-use-list");
    list.setAttribute("role", "list");
    references.append(list);
    reference.append(references);
    if (!entries.length) {
      references.append(make("p", "record-meta", "当前工程没有引用。"));
    } else {
      let shown = 0;
      const more = button("", "secondary");
      const appendEntries = (count, focus = false) => {
        const start = shown;
        shown = Math.min(entries.length, shown + count);
        for (const entry of entries.slice(start, shown)) {
          const item = make("li", "engine-use");
          const row = make("div", "engine-use-row");
          const label = openRecord
            ? button(entry.label, "engine-use-link", () => openRecord(entry.table, entry.id))
            : make("span", "", entry.label);
          row.append(label);
          if (entry.observation) row.append(make("span", "engine-use-observation", entry.observation));
          item.append(row);
          if (entry.evidence || entry.interpretation) {
            const evidence = make("details", "engine-use-evidence");
            evidence.append(make("summary", "", entry.evidence ? "字段与字节证据" : "参数说明"));
            if (entry.interpretation) evidence.append(make("p", "", entry.interpretation));
            if (entry.evidence) evidence.append(make("p", "", entry.evidence));
            item.append(evidence);
          }
          list.append(item);
        }
        more.hidden = shown >= entries.length;
        more.textContent = `再显示 ${Math.min(20, entries.length - shown)} 条`;
        if (focus && more.hidden) list.children[start]?.querySelector("button, summary")?.focus();
      };
      more.addEventListener("click", () => appendEntries(20, true));
      references.append(more);
      appendEntries(5);
    }
    element.replaceChildren(reference);
  }

  window.renderEngineReference = renderEngineReference;

  window.renderRecord = function renderRecord(element, detail, callbacks) {
    if (detail.table.startsWith("engine_")) {
      renderEngineReference(element, detail, callbacks);
      return null;
    }
    const inspector = make("article", "record-inspector");
    const header = make("header", "record-header");
    const identity = make("div", "record-identity");
    const nameLine = make("div", "record-name-line");
    nameLine.append(make("h1", "record-title", detail.name));
    identity.append(nameLine);
    const metadata = [detail.meta, detail.readonly && "引擎保留记录（只读）"].filter(Boolean).join(" · ");
    if (metadata) identity.append(make("p", "record-meta", metadata));
    const tags = detail.badges ?? detail.types ?? [];
    if (tags.length) {
      const badges = make("div", "record-badges");
      for (const value of tags) {
        const label = typeof value === "string" ? value : value.label;
        const badge = make("span", "type-badge", label);
        badge.dataset.type = label;
        badges.append(badge);
      }
      nameLine.append(badges);
    }
    if (detail.links?.length) {
      const links = make("nav", "record-links");
      links.setAttribute("aria-label", "相关记录");
      for (const entry of detail.links) {
        links.append(button(entry.label, "secondary", () => callbacks.openRecord?.(entry.table, entry.id), "chevron-right"));
      }
      identity.append(links);
    }
    const positions = romMapPositions(detail.romMap, callbacks.openRom);
    if (positions) identity.append(positions);
    header.append(identity);
    const front = detail.resources?.some(resource => resource.kind === "front_sprite" && resource.preview);
    const species = detail.table === "species";
    const itemIcon = detail.table === "items" && detail.itemIcon;
    if (itemIcon || (species && (front || detail.portrait))) {
      const stage = make("div", "record-stage");
      const portrait = make("img", "record-portrait");
      portrait.alt = "";
      let speciesIcon = !front;
      const showIcon = () => {
        speciesIcon = true;
        portrait.classList.add("record-portrait--icon");
        portrait.src = assetUrl(detail.id, "icon");
      };
      portrait.addEventListener("error", () => {
        if (species && !speciesIcon && detail.portrait) showIcon();
        else {
          stage.remove();
          header.classList.remove("record-header--art");
        }
      });
      stage.append(portrait);
      header.append(stage);
      header.classList.add("record-header--art");
      if (itemIcon) {
        portrait.classList.add("record-portrait--item");
        portrait.src = assetUrl(detail.id, "item_icon");
      } else if (front) portrait.src = assetUrl(detail.id, "front_sprite", {first: 1});
      else showIcon();
    }

    const tabs = make("div", "record-tabs");
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", "记录内容");
    const panes = make("div");
    const allTabs = [];
    let fieldsTab;
    function showTab(selected, focus = false) {
      const scrolled = selected.panel.hidden && tabs.getBoundingClientRect().top > header.getBoundingClientRect().bottom + 12;
      for (const entry of allTabs) {
        const active = entry === selected;
        entry.tab.setAttribute("aria-selected", String(active));
        entry.tab.tabIndex = active ? 0 : -1;
        entry.panel.hidden = !active;
      }
      if (selected.draw) {
        selected.draw(selected.panel);
        selected.draw = null;
      }
      if (scrolled) panes.scrollIntoView({block: "start"});
      if (focus) selected.tab.focus({preventScroll: scrolled});
    }
    function tab(label, draw) {
      const panel = make("section", "record-panel");
      const entry = {tab: button(label, "record-tab", () => showTab(entry)), panel, draw};
      const id = ++domId;
      entry.tab.id = `record-tab-${id}`;
      panel.id = `record-panel-${id}`;
      entry.tab.setAttribute("role", "tab");
      entry.tab.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", entry.tab.id);
      entry.tab.addEventListener("keydown", event => {
        const index = allTabs.indexOf(entry);
        const target = {ArrowLeft: (index - 1 + allTabs.length) % allTabs.length,
          ArrowRight: (index + 1) % allTabs.length, Home: 0, End: allTabs.length - 1}[event.key];
        if (target !== undefined) {
          event.preventDefault();
          showTab(allTabs[target], true);
        }
      });
      tabs.append(entry.tab);
      panes.append(panel);
      allTabs.push(entry);
      return entry;
    }

    let inputs = [];
    let refreshHints = [];
    let learnsetPanel;
    let pending = false;
    let learningDirty = false;
    const baseFields = detail.fields ?? [];
    const baseline = new Map(baseFields.map(field => [field.key, JSON.stringify(field.value)]));
    const originalValues = new Map(baseFields.map(field => [field.key, field.value]));
    const error = make("div", "field-error record-feedback");
    error.setAttribute("role", "alert");
    error.tabIndex = -1;
    const form = make("form", "record-field-form");
    const content = make("div", "record-field-content");
    content.dataset.table = detail.table;
    const footer = make("div", "record-footer");
    const save = button("应用修改", "primary", undefined, "check");
    save.type = "submit";
    const reset = button("恢复本页字段", "secondary", () => {
      drawFields();
      refreshDirty();
      tabs.querySelector('[aria-selected="true"]').focus();
    }, "undo-2");
    const draft = make("span", "record-draft");
    const stagedValue = key => inputs.find(item => item.field.key === key)?.input.read() ?? originalValues.get(key);
    function validateFields(submit) {
      const failures = [];
      for (const node of content.querySelectorAll(".record-control")) {
        const read = fieldReaders.get(node);
        if (!read) continue;
        const id = node.id + "-error";
        let hint = document.getElementById(id);
        try {
          read();
          if (hint) {
            hint.remove();
            node.removeAttribute("aria-invalid");
            node.removeAttribute("aria-errormessage");
          }
        } catch (cause) {
          if (!hint) {
            hint = make("span", "field-error record-input-error");
            hint.id = id;
            (node.closest(".record-picker") ?? node).after(hint);
            node.setAttribute("aria-invalid", "true");
            node.setAttribute("aria-errormessage", id);
          }
          hint.textContent = cause.message;
          failures.push(node);
        }
      }
      if (!failures.length) {
        error.replaceChildren();
        return true;
      }
      if (submit) showTab(fieldsTab);
      const links = failures.map(node => button(node.labels[0].textContent, "record-jump", () => {
        showTab(fieldsTab);
        const slot = node.closest("details");
        if (slot) slot.open = true;
        node.focus();
      }));
      error.replaceChildren(`请修正 ${links.length} 处输入`, ...links);
      if (submit) error.focus();
      return false;
    }
    const collect = () => {
      const patch = {};
      for (const {field, input} of inputs) {
        try {
          const result = input.read();
          if (JSON.stringify(result) !== baseline.get(field.key)) patch[field.key] = result;
        } catch (cause) { throw new Error(`${field.label}：${cause.message}`); }
      }
      return patch;
    };
    function refreshDirty() {
      let count;
      try { count = Object.keys(collect()).length; } catch { count = null; }
      const dirty = count !== 0;
      draft.textContent = count === null ? "请检查输入" : [
        count && `${count} 个字段`, learningDirty && "学习招式",
      ].filter(Boolean).join("、") + "待应用";
      save.disabled = pending || !(dirty || learningDirty) || !callbacks.onApply;
      reset.disabled = pending || !dirty;
      footer.hidden = !dirty && !learningDirty;
      callbacks.onDirty?.(dirty || learningDirty);
    }
    async function apply(learnsets) {
      if (pending || !callbacks.onApply) return false;
      try {
        if (!validateFields(true)) return false;
        const fields = collect();
        const learning = learnsets ?? learnsetPanel?.changes() ?? {};
        const eggLimit = detail.learnsets?.limits?.egg;
        if (learning.egg?.moves?.length > eggLimit) throw new Error(`请先将蛋招式调整为 ${eggLimit} 项以内。`);
        if (!Object.keys(fields).length && !Object.keys(learning).length) return false;
        pending = true;
        panes.inert = true;
        tabs.inert = true;
        refreshDirty();
        const response = await callbacks.onApply(fields, learning);
        if (response === false) return false;
        for (const field of baseFields) {
          if (!Object.hasOwn(fields, field.key)) continue;
          field.value = fields[field.key];
          baseline.set(field.key, JSON.stringify(field.value));
        }
        if (Object.keys(learning).length) learnsetPanel?.commit(learning);
        return true;
      } catch (cause) {
        error.textContent = cause.message ?? "应用修改失败。";
        error.focus();
        throw cause;
      } finally {
        pending = false;
        panes.inert = false;
        tabs.inert = false;
        if (element.contains(header)) refreshDirty();
      }
    }
    const applyDraft = () => apply().catch(() => false);
    form.addEventListener("submit", event => { event.preventDefault(); void applyDraft(); });
    function refreshFieldDisplay() {
      if (error.childElementCount) validateFields(false);
      else error.textContent = "";
      for (const refresh of refreshHints) refresh();
      refreshDirty();
    }
    form.addEventListener("input", refreshFieldDisplay);
    form.addEventListener("change", refreshFieldDisplay);
    footer.append(draft, reset, save);
    form.append(content, footer);

    function drawFields() {
      inputs = [];
      refreshHints = [];
      content.replaceChildren();
      const groups = new Map();
      for (const field of baseFields) {
        const name = field.key === "evolutions" ? "进化规则" : field.group ?? "记录字段";
        if (!groups.has(name)) {
          const group = make("fieldset", "record-group");
          group.dataset.field = field.key;
          group.append(make("legend", "", name));
          const grid = make("div", "form-grid");
          group.append(grid);
          groups.set(name, grid);
          content.append(group);
        }
        const cell = make("div", "field");
        cell.dataset.field = field.key;
        let current;
        if (detail.readonly || field.readonly) {
          cell.append(make("div", "", field.label), make("pre", "record-control", readOnlyField(field)));
        } else {
          current = recordField(field, detail);
          if (["INPUT", "SELECT", "TEXTAREA"].includes(current.node.tagName)) labeled(cell, field.label, current);
          else {
            if (!["stats", "evolutions"].includes(field.key)) cell.append(make("div", "field-name", field.label));
            cell.append(current.node);
          }
          inputs.push({field, input: current});
        }
        if ((field.hint || field.hints || field.parameterHints) && (!current || !field.bits?.length)) {
          const note = make("p", "field-hint record-native-hint");
          note.id = `record-hint-${++domId}`;
          current?.node.setAttribute("aria-describedby", note.id);
          cell.append(note);
          refreshHints.push(() => {
            let text = "";
            try {
              const value = current ? current.read() : field.value;
              const original = originalValues.get(field.key);
              const unchanged = JSON.stringify(value) === JSON.stringify(original);
              if (field.parameterHints) {
                const originalEffect = originalValues.get("hold_effect");
                const effect = stagedValue("hold_effect");
                text = field.parameterHints[effect]?.replaceAll("{value}", String(value)) ??
                  (unchanged && effect === originalEffect ? field.hint : field.hintFallback ?? "由当前携带效果决定。");
              } else if (field.hints) {
                if (field.key === "item_type" && stagedValue("pocket") !== originalValues.get("pocket")) {
                  text = "用途随背包分类而变。";
                } else {
                  text = field.hints[value] ?? (unchanged ? field.hint : field.hintFallback ?? "此编号暂无已核实的用途说明。");
                }
              } else if (unchanged) text = field.hint;
            } catch { /* An incomplete draft has no current field explanation. */ }
            if (note.textContent !== (text ?? "")) note.textContent = text ?? "";
            note.hidden = !text;
          });
        }
        const openEngine = callbacks.openEngine ?? callbacks.openRecord;
        if (field.engineLookup && openEngine) {
          const {table, key, label, ids, masks} = field.engineLookup;
          const references = make("div", "record-engine-links");
          references.hidden = true;
          cell.append(references);
          let shown;
          refreshHints.push(() => {
            let value;
            try {
              value = stagedValue(key);
            } catch { /* Wait for a complete value. */ }
            if (shown === value) return;
            shown = value;
            const valid = Number.isSafeInteger(value);
            const codes = valid && masks ? masks.filter(mask => (value & mask) === mask)
              : valid && ids?.includes(value) ? [value] : [];
            references.replaceChildren(...codes.map(code => button(
              label ?? `标志 0x${code.toString(16).toUpperCase().padStart(2, "0")}`,
              "secondary", () => openEngine(table, code),
            )));
            references.hidden = !codes.length;
          });
        }
        groups.get(name).append(cell);
      }
      for (const refresh of refreshHints) refresh();
      error.textContent = "";
    }

    const learningFirst = sources.has(detail.table) && detail.learnsets;
    if (baseFields.length && !learningFirst) fieldsTab = tab("字段", panel => { panel.append(form); drawFields(); });
    if (detail.learnsets && window.renderLearnsets) tab("学习招式", panel => {
      learnsetPanel = window.renderLearnsets(panel, detail.learnsets, {
        onApply: callbacks.onApply && !detail.readonly ? apply : undefined,
        openMove: id => callbacks.openRecord?.("moves", id),
        onDirty: dirty => { learningDirty = dirty; if (element.contains(header)) refreshDirty(); },
      });
    });
    if (detail.forms?.length) tab("形态预览", panel => showForms(panel, detail, callbacks.openRecord));
    if (detail.resources?.length) tab("图像资源", panel => showAssets(panel, detail, callbacks.action));
    if (detail.cry) tab("叫声", panel => showCry(panel, detail, callbacks.action));
    inspector.append(header, error, tabs, panes);
    element.replaceChildren(inspector);
    if (allTabs.length) showTab(allTabs[0]);
    else panes.append(make("p", "muted", "此记录没有可显示的字段。"));
    refreshDirty();
    return applyDraft;
  };
})();
