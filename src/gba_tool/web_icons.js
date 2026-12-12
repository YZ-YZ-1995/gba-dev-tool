(() => {
    'use strict';
    window.workbenchElement = (tag, text, className) => {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        if (className) node.className = className;
        return node;
    };
    const svgNamespace = 'http://www.w3.org/2000/svg';
    window.workbenchIcon = (name) => {
        const icon = document.createElementNS(svgNamespace, 'svg');
        icon.classList.add('icon');
        icon.setAttribute('aria-hidden', 'true');
        icon.setAttribute('focusable', 'false');
        const use = document.createElementNS(svgNamespace, 'use');
        use.setAttribute('href', './web_icons.svg#' + name);
        icon.append(use);
        return icon;
    };
})();
