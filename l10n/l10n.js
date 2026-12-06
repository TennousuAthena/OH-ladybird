// Shows the browser's own pages (about:, error and directory pages) in the language of the website language list
// (navigator.languages, which follows the system unless the user picks others in Settings), from the catalogs that
// Ladybird's interface uses. Installed as resource://ladybird/l10n/l10n.js; scripts/l10n/mark-ui-strings.py loads it
// first in every page. Text without a translation, and text that comes from websites, stays as it is.
(() => {
    "use strict";

    const pickLanguage = tags => {
        for (const tag of tags) {
            const subtags = String(tag).toLowerCase().replaceAll("_", "-").split("-");
            if (subtags[0] === "en") return null;
            if (subtags[0] !== "zh") continue;
            if (subtags.includes("hans")) return "zh-Hans";
            return subtags.some(subtag => ["hant", "tw", "hk", "mo"].includes(subtag)) ? "zh-Hant" : "zh-Hans";
        }
        return null;
    };

    const language = pickLanguage(navigator.languages?.length ? navigator.languages : [navigator.language ?? "en"]);
    if (!language) return;

    let strings;
    try {
        const request = new XMLHttpRequest();
        request.open("GET", `resource://ladybird/l10n/${language}.json`, false);
        request.send();
        strings = JSON.parse(request.responseText).strings;
    } catch {
        return;
    }
    if (!strings) return;
    document.documentElement.lang = language;

    // The pages format dates, sizes and language names with the default locale (Intl.DateTimeFormat([])), which is the
    // engine's own; here it is the page's language instead.
    const withPageLocale = locales => (locales === undefined || (Array.isArray(locales) && locales.length === 0) ? [language] : locales);
    for (const name of ["Collator", "DateTimeFormat", "DisplayNames", "ListFormat", "NumberFormat", "PluralRules", "RelativeTimeFormat"]) {
        if (typeof Intl[name] !== "function") continue;
        Intl[name] = new Proxy(Intl[name], {
            construct: (target, [locales, ...rest], newTarget) => Reflect.construct(target, [withPageLocale(locales), ...rest], newTarget),
            apply: (target, self, [locales, ...rest]) => Reflect.apply(target, self, [withPageLocale(locales), ...rest]),
        });
    }
    const localeArgument = { localeCompare: 1 };
    for (const [prototype, names] of [[Date.prototype, ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"]], [Number.prototype, ["toLocaleString"]], [String.prototype, ["localeCompare"]]]) {
        for (const name of names) {
            const original = prototype[name];
            const index = localeArgument[name] ?? 0;
            Object.defineProperty(prototype, name, {
                value: { [name](...args) { args[index] = withPageLocale(args[index]); return original.apply(this, args); } }[name],
                writable: true,
                configurable: true,
            });
        }
    }

    // Texts with %name% placeholders are filled in before the page loads ("Can’t reach %failed_host%").
    const patterns = [];
    for (const [english, translation] of Object.entries(strings)) {
        const names = english.match(/%[a-z_]+%/g);
        if (!names) continue;
        const source = english.split(/%[a-z_]+%/).map(part => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("(.*?)");
        patterns.push({ expression: new RegExp(`^${source}$`, "s"), names, translation });
    }

    const translate = text => {
        const key = text.replace(/\s+/g, " ").trim();
        if (!key) return null;
        if (Object.hasOwn(strings, key)) return strings[key];
        for (const { expression, names, translation } of patterns) {
            const match = expression.exec(key);
            // What fills a placeholder is translated too when the catalogs have it, such as a search engine's name or
            // the reason inside "Load failed: …". Each part is shorter than the text, so this ends.
            if (match) return names.reduce((result, name, index) => result.replaceAll(name, () => translate(match[index + 1]) ?? match[index + 1]), translation);
        }
        return null;
    };

    // Pages that build a text from parts, such as a search engine's initial, ask for the translation of a part.
    Object.defineProperty(window, "ladybirdTranslate", { value: text => translate(text) ?? text });

    // Website titles, addresses and the user's own words are not interface text.
    const SKIPPED = "script, style, textarea, code, pre, [contenteditable], [translate=no], .notranslate";
    const isUserContent = element => {
        if (!element) return false;
        if (element.closest(SKIPPED)) return true;
        const link = element.closest("a[href]");
        return !!link && !/^(about|resource|javascript):|^#/.test(link.getAttribute("href"));
    };

    const written = new WeakMap();
    const translateText = node => {
        if (written.get(node) === node.data || isUserContent(node.parentElement)) return;
        const translation = translate(node.data);
        if (translation === null) return;
        const [, leading, , trailing] = /^(\s*)([\s\S]*?)(\s*)$/.exec(node.data);
        node.data = leading + translation + trailing;
        written.set(node, node.data);
    };

    // data-title holds the headings that the settings page shows with CSS (content: attr(data-title)).
    const ATTRIBUTES = ["title", "placeholder", "aria-label", "aria-description", "alt", "label", "data-title"];
    const translateAttributes = element => {
        if (isUserContent(element)) return;
        const names = [...ATTRIBUTES];
        if (element.localName === "input" && ["button", "submit", "reset"].includes(element.type)) names.push("value");
        for (const name of names) {
            const value = element.getAttribute(name);
            if (value === null || written.get(element)?.[name] === value) continue;
            const translation = translate(value);
            if (translation === null) continue;
            element.setAttribute(name, translation);
            written.set(element, { ...written.get(element), [name]: translation });
        }
    };

    const translateTree = root => {
        if (root.nodeType === Node.TEXT_NODE) {
            translateText(root);
            return;
        }
        if (root.nodeType !== Node.ELEMENT_NODE && root.nodeType !== Node.DOCUMENT_NODE) return;
        if (root.nodeType === Node.ELEMENT_NODE) translateAttributes(root);
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            if (node.nodeType === Node.TEXT_NODE) translateText(node);
            else translateAttributes(node);
        }
    };

    new MutationObserver(records => {
        for (const record of records) {
            if (record.type === "childList") record.addedNodes.forEach(translateTree);
            else if (record.type === "characterData") translateText(record.target);
            else translateAttributes(record.target);
        }
    }).observe(document, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: [...ATTRIBUTES, "value"] });

    translateTree(document);
    document.addEventListener("DOMContentLoaded", () => translateTree(document), { once: true });
})();
