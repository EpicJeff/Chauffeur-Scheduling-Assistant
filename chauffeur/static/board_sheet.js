/* Presentation boards sheet renderer and controller (Task 6).
 *
 * Pure render helpers sit at column 0 with zero DOM/window dependency so
 * tests/pwa_pure.py can extract and run them directly under node.
 * The DOM controller below is guarded by `typeof window !== 'undefined'`.
 */

function boardEscape(value) {
    return String(value == null ? '' : value)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function boardBase() {
    if (typeof window !== 'undefined' && typeof window.chfBase === 'string') {
        return window.chfBase;
    }
    return '';
}

function boardSafeHttpUrl(url) {
    if (typeof url !== 'string') return '';
    const trimmed = url.trim();
    if (!trimmed || /[\x00-\x1f\x7f\\]/.test(trimmed)) return '';
    try {
        const parsed = new URL(trimmed);
        if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return '';
        return trimmed;
    } catch (e) {
        return '';
    }
}

function boardPromptText(message) {
    const s = String(message == null ? '' : message);
    if (typeof document !== 'undefined' && document.getElementById('cc-confirm-message')) {
        return s.replace(/[&<>"'*]/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;', '*': '&#42;' }[c];
        });
    }
    return s;
}

const BOARD_IMAGE_PATH_RE = /^api\/projects\/[0-9a-f]+\/boards\/[0-9a-f]+\/image\/lk_[0-9a-f]{10}$/;
const BOARD_SEPARATOR = ' \u00b7 ';
const BOARD_FROM_SEARCH = 'from search';
const BOARD_ABOUT_WORD = 'about';
const BOARD_MISSING_PREFIX = "Couldn't find: ";
const BOARD_NOT_FOUND = 'not found';
const BOARD_PHONE_LABEL = 'Phone';

const BOARD_COPY = {
    SEARCH_LABELS: {
        room: 'Find more',
        over_child: 'Ask a parent for more',
        over_adult: "Find more (over today's limit)",
        live: 'Finding more\u2026',
        asked: 'Asked a parent',
        off: null,
    },
    FIND_MORE_CONFIRM: "Today's {n} rounds are used. Run one more?",
    DROPPED_FOLD: 'Dropped ({n})',
    BRING_BACK: 'Bring back',
    LIKE_LABEL: 'Like',
    DROP_LABEL: 'Drop',
    KEEP_LABEL: 'Keep',
    KEPT_LABEL: 'Kept',
    MORE_LIKE_THIS: 'More like this',
    ADD_NOTE: 'Add a note',
    COPY_LABEL: 'Make my own copy',
    COPIED_FROM: 'Copied from: {title}',
    COMBINE_LABEL: 'Combine with\u2026',
    COMBINE_CONFIRM: 'Combine {source} into {target}? {source} will be removed; everything on it moves to {target}.',
    BUY_LOOK: 'Buy this look',
    BUY_ONE: 'Buy this',
    BOUGHT_LABEL: 'Chosen to buy',
    ASK_BUY: 'Ask a parent to buy',
    ASKED_BUY: 'Asked a parent',
    REMOVE: 'Remove',
    SEARCH_LABEL_MONTH: "Find more (over this month's research limit)",
    FIND_MORE_CONFIRM_MONTH: "This month's research allowance is used up. Run one more round?",
    OPEN_AT: 'Open at {store}',
    SEARCHED_ON_GOOGLE: 'Searched on Google',
    STALE: 'The board changed; look again.',
    POLL_MARK: '\u2665',
    FOOTER_SANDBOX: 'allow-popups allow-popups-to-escape-sandbox',
    FOOTER_BASE: '<base target="_blank">',
};

function boardIsAdmin() {
    return typeof window !== 'undefined' && window.CHF_BOARD_ADMIN === true;
}

function boardFindMoreConfirmText(search) {
    if (search && search.reason === 'month') {
        return BOARD_COPY.FIND_MORE_CONFIRM_MONTH;
    }
    return boardFmt(BOARD_COPY.FIND_MORE_CONFIRM, { n: search ? search.cap : '' });
}

function boardFmt(template, vars) {
    return String(template == null ? '' : template).replace(/\{([a-z_]+)\}/g, function (_, k) {
        return vars && vars[k] != null ? String(vars[k]) : '';
    });
}

function boardRelativeUrl(path) {
    if (typeof path !== 'string') return '';
    const trimmed = path.trim();
    if (!trimmed) return '';
    if (/[\x00-\x1f\x7f\\]/.test(trimmed)) return '';
    if (/^[a-z][a-z0-9+.-]*:/i.test(trimmed) || trimmed.startsWith('/')) {
        return '';
    }
    const candidate = boardBase() + trimmed;
    const hasHttpLoc = typeof window !== 'undefined' && window.location
        && /^https?:$/i.test(window.location.protocol)
        && window.location.origin && window.location.origin !== 'null';
    const baseOrigin = hasHttpLoc ? window.location.origin : 'https://chauffeur.invalid';
    const baseHref = hasHttpLoc ? window.location.href : 'https://chauffeur.invalid/';
    try {
        const resolved = new URL(candidate, baseHref);
        if (resolved.origin !== baseOrigin) return '';
        if (resolved.protocol !== 'http:' && resolved.protocol !== 'https:') return '';
        return candidate;
    } catch (e) {
        return '';
    }
}

function boardImgUrl(path) {
    if (typeof path !== 'string') return '';
    const trimmed = path.trim();
    if (!BOARD_IMAGE_PATH_RE.test(trimmed)) {
        return '';
    }
    const full = boardBase() + trimmed;
    if (typeof window !== 'undefined' && typeof window.chfAuthUrl === 'function') {
        return window.chfAuthUrl(full);
    }
    return full;
}

function boardFormatMoney(money) {
    if (!money || typeof money !== 'object' || typeof money.amount !== 'number' || !Number.isFinite(money.amount)) {
        return '';
    }
    const amt = money.amount;
    const isWhole = Math.abs(amt - Math.round(amt)) < 1e-9;
    const numStr = isWhole ? String(Math.round(amt)) : amt.toFixed(2);
    const cur = String(money.currency || 'USD').toUpperCase();
    return cur === 'USD' ? '$' + numStr : numStr + ' ' + cur;
}

function boardSearchSuffixHtml() {
    return '<span class="chf-board-src">' + boardEscape(BOARD_SEPARATOR + BOARD_FROM_SEARCH) + '</span>';
}

function boardFormatTotal(total) {
    const base = boardFormatMoney(total);
    if (!base) return '';
    return (total && total.source === 'search') ? (BOARD_ABOUT_WORD + ' ' + base) : base;
}

function boardItemPriceHtml(price) {
    const priceStr = boardFormatMoney(price);
    if (!priceStr) return '';
    if (price && price.source === 'search') {
        return '<div class="chf-board-item-price is-search">' + boardEscape(priceStr) + boardSearchSuffixHtml() + '</div>';
    }
    return '<div class="chf-board-item-price">' + boardEscape(priceStr) + '</div>';
}

function boardTelHref(value) {
    if (typeof value !== 'string') return '';
    const trimmed = value.trim();
    const leadPlus = trimmed.startsWith('+') ? '+' : '';
    const digits = trimmed.replace(/[^0-9]/g, '');
    return digits ? ('tel:' + leadPlus + digits) : '';
}

function boardFactValueHtml(fact) {
    const raw = fact && fact.value;
    if (fact && fact.label === BOARD_PHONE_LABEL && fact.source === 'page') {
        const href = boardTelHref(raw);
        if (href) {
            return '<a href="' + boardEscape(href) + '" class="chf-board-tel">' + boardEscape(raw) + '</a>';
        }
    }
    return boardEscape(raw);
}

function boardInitial(store, title) {
    const sources = [store, title];
    for (let i = 0; i < sources.length; i++) {
        const s = typeof sources[i] === 'string' ? sources[i].trim() : '';
        const m = s.match(/\p{L}/u);
        if (m) return m[0].toUpperCase();
    }
    return '';
}

function boardPlaceholderHtml(title, store, compact, useInitial) {
    const label = title || store || 'No photo';
    const cls = compact
        ? 'chf-board-placeholder chf-board-placeholder-sm'
        : 'chf-board-placeholder';
    const initial = useInitial ? boardInitial(store, title) : '';
    const mark = initial
        ? '<span class="chf-board-placeholder-initial" aria-hidden="true">' + boardEscape(initial) + '</span>'
        : '<svg class="chf-board-placeholder-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">'
          + '<rect x="3" y="4" width="18" height="16" rx="3"></rect>'
          + '<circle cx="8.5" cy="9.5" r="1.5"></circle>'
          + '<path d="M21 16l-5-5-4.5 4.5L9 13l-6 6"></path>'
          + '</svg>';
    return '<div class="' + cls + '" data-board-img-placeholder="1">'
        + mark
        + (compact ? '' : '<span class="chf-board-placeholder-label">' + boardEscape(label) + '</span>')
        + '</div>';
}

function boardImgFallbackAttrs(item) {
    if (!item || item.checked == null) return '';
    const store = item.store || '';
    return ' data-board-store="' + boardEscape(store) + '" data-board-initial="1"';
}

function boardHeroHtml(option, opts) {
    const items = (option && Array.isArray(option.items)) ? option.items.slice(0, 4) : [];
    const lazy = !!(opts && opts.lazy);
    const loadAttr = lazy ? 'lazy' : 'eager';
    const oid = (option && option.id) || '';
    if (!items.length) {
        return '<div class="chf-board-hero chf-board-hero-1">'
            + '<div class="chf-board-hero-tile">'
            + boardPlaceholderHtml((option && option.title) || 'No photos', '', false)
            + '</div></div>';
    }
    const tiles = items.map(function (item) {
        const src = boardImgUrl(item && item.image);
        const title = (item && item.title) || '';
        const store = (item && item.store) || '';
        const iid = (item && item.id) || '';
        const itemAttr = iid ? (' data-board-item-id="' + boardEscape(iid) + '"') : '';
        if (!src) {
            return '<div class="chf-board-hero-tile"' + itemAttr + '>'
                + boardPlaceholderHtml(title, store, false, !!(item && item.checked != null))
                + '</div>';
        }
        return '<button type="button" class="chf-board-hero-tile chf-board-hero-btn"'
            + itemAttr
            + ' data-board-photo-open="1"'
            + (oid ? ' data-option-id="' + boardEscape(oid) + '"' : '')
            + ' data-board-tile-title="' + boardEscape(title) + '"'
            + ' aria-label="' + boardEscape('View photo: ' + (title || store || 'item')) + '">'
            + '<img src="' + boardEscape(src) + '" alt="' + boardEscape(title) + '"'
            + ' loading="' + loadAttr + '" decoding="async" data-board-img="hero"'
            + boardImgFallbackAttrs(item)
            + ' class="chf-board-hero-img">'
            + '</button>';
    }).join('');
    return '<div class="chf-board-hero chf-board-hero-' + items.length + '">' + tiles + '</div>';
}

function boardPhotoItems(option) {
    const items = (option && Array.isArray(option.items)) ? option.items : [];
    return items.filter(function (it) { return !!boardImgUrl(it && it.image); });
}

function boardPhotoViewerHtml(option, itemId, view) {
    if (!option || typeof option !== 'object') return '';
    const allItems = Array.isArray(option.items) ? option.items : [];
    const photoItems = boardPhotoItems(option);
    let list = photoItems.length ? photoItems : allItems;
    let idx = -1;
    for (let i = 0; i < list.length; i++) {
        if (list[i] && list[i].id === itemId) { idx = i; break; }
    }
    if (idx < 0 && itemId) {
        for (let i = 0; i < allItems.length; i++) {
            if (allItems[i] && allItems[i].id === itemId) {
                list = [allItems[i]];
                idx = 0;
                break;
            }
        }
    }
    if (idx < 0) idx = 0;
    const item = list[idx];
    if (!item) return '';
    const src = boardImgUrl(item.image);
    const title = item.title || '';
    const store = item.store || '';
    const href = boardSafeHttpUrl(item.url);
    const openAtLabel = boardFmt(BOARD_COPY.OPEN_AT, { store: store || 'store' });
    const openAtHtml = href
        ? '<a href="' + boardEscape(href) + '" target="_blank" rel="noopener noreferrer"'
          + ' class="chf-board-open-at" data-board-open-at="1">'
          + '<span>' + boardEscape(openAtLabel) + '</span>'
          + '<span aria-hidden="true" class="chf-board-ext">&#8599;&#xFE0E;</span>'
          + '</a>'
        : '';
    const keepHtml = boardKeepToggleHtml(item, view, { keptLabel: BOARD_COPY.REMOVE });
    const mediaHtml = src
        ? '<img src="' + boardEscape(src) + '" alt="' + boardEscape(title) + '" decoding="async" data-board-img="viewer" class="chf-board-viewer-img">'
        : boardPlaceholderHtml(title, store, false, item.checked != null);
    const navHtml = list.length > 1
        ? '<div class="chf-board-viewer-nav">'
          + '<button type="button" class="chf-board-nav-btn" data-board-viewer-prev="1" aria-label="Previous photo"' + (idx <= 0 ? ' disabled' : '') + '>&#8249;</button>'
          + '<span class="chf-board-viewer-counter" data-board-viewer-counter="1">' + (idx + 1) + ' / ' + list.length + '</span>'
          + '<button type="button" class="chf-board-nav-btn" data-board-viewer-next="1" aria-label="Next photo"' + (idx >= list.length - 1 ? ' disabled' : '') + '>&#8250;</button>'
          + '</div>'
        : '';
    return '<div class="chf-board-viewer-backdrop" data-board-viewer="1"'
        + ' data-option-id="' + boardEscape(option.id || '') + '"'
        + ' data-viewer-item-id="' + boardEscape(item.id || '') + '"'
        + ' data-viewer-index="' + idx + '"'
        + ' role="dialog" aria-modal="true" aria-label="' + boardEscape(title || 'Photo viewer') + '">'
        + '<div class="chf-board-viewer-card" data-board-viewer-card="1">'
        + '<div class="chf-board-viewer-top">'
        + '<span class="chf-board-viewer-opt">' + boardEscape(option.title || '') + '</span>'
        + '<button type="button" class="chf-board-close chf-board-viewer-close" data-board-viewer-close="1" aria-label="Close photo" title="Close">&#10005;</button>'
        + '</div>'
        + '<div class="chf-board-viewer-stage">' + mediaHtml + '</div>'
        + navHtml
        + '<div class="chf-board-viewer-meta">'
        + '<div class="chf-board-viewer-head">'
        + '<div class="chf-board-viewer-copy">'
        + '<div class="chf-board-viewer-title">' + boardEscape(title) + '</div>'
        + (store ? '<div class="chf-board-viewer-store">' + boardEscape(store) + '</div>' : '')
        + '</div>'
        + boardItemPriceHtml(item.price)
        + '</div>'
        + (openAtHtml || keepHtml ? '<div class="chf-board-viewer-actions">' + openAtHtml + keepHtml + '</div>' : '')
        + '</div>'
        + '</div>'
        + '</div>';
}

function boardSlotMap(view) {
    const map = {};
    const slots = (view && Array.isArray(view.slots)) ? view.slots : [];
    for (let i = 0; i < slots.length; i++) {
        const s = slots[i];
        if (s && s.id) map[s.id] = s.role || '';
    }
    return map;
}

function boardItemFactsHtml(item) {
    const facts = (item && Array.isArray(item.facts)) ? item.facts : [];
    if (!facts.length) return '';
    return '<div class="chf-board-facts">' + facts.map(function (f) {
        const isSearch = !!(f && f.source === 'search');
        return '<span class="chf-board-fact' + (isSearch ? ' is-search' : '') + '">'
            + '<span class="chf-board-fact-k">' + boardEscape(f && f.label) + '</span> '
            + '<span class="chf-board-fact-v">' + boardFactValueHtml(f) + '</span>'
            + (isSearch ? boardSearchSuffixHtml() : '')
            + '</span>';
    }).join('') + '</div>';
}

function boardItemNotesHtml(item) {
    if (!item || typeof item !== 'object') return '';
    const missing = Array.isArray(item.missing)
        ? item.missing.filter(function (m) { return typeof m === 'string' && m.length > 0; })
        : [];
    const checkNote = (typeof item.check_note === 'string' && item.check_note.length > 0)
        ? item.check_note
        : '';
    let out = '';
    if (missing.length) {
        out += '<p class="chf-board-option-note chf-board-item-note chf-board-missing" data-board-missing="1">'
            + boardEscape(BOARD_MISSING_PREFIX + missing.join(', ') + '.')
            + '</p>';
    }
    if (checkNote) {
        out += '<p class="chf-board-option-note chf-board-item-note chf-board-check-note" data-board-check-note="1">'
            + boardEscape(checkNote)
            + '</p>';
    }
    return out;
}

function boardStoreLinkHtml(item) {
    const store = (item && item.store) || 'View item';
    const href = boardSafeHttpUrl(item && item.url);
    if (!href) {
        return '<span class="chf-board-store-text">' + boardEscape(store) + '</span>';
    }
    return '<a href="' + boardEscape(href) + '" target="_blank" rel="noopener noreferrer" class="chf-board-store-link">'
        + '<span>' + boardEscape(store) + '</span>'
        + '<span aria-hidden="true" class="chf-board-ext">&#8599;&#xFE0E;</span>'
        + '</a>';
}

function boardIsKept(item, view) {
    if (!item || !item.id || !view) return false;
    const id = item.id;
    const keeps = view.keeps && typeof view.keeps === 'object' ? view.keeps : null;
    if (keeps) {
        for (const k in keeps) {
            if (Object.prototype.hasOwnProperty.call(keeps, k) && keeps[k] === id) return true;
        }
    }
    if (Array.isArray(view.shortlist) && view.shortlist.indexOf(id) >= 0) return true;
    return false;
}

function boardPollHtml(option, view) {
    const likes = (option && option.poll && Array.isArray(option.poll.like)) ? option.poll.like : [];
    const pollLine = likes.map(function (name) {
        return BOARD_COPY.POLL_MARK + ' ' + name;
    }).join(BOARD_SEPARATOR);
    const canReact = view === undefined ? true : !!(view && view.can && view.can.react);
    if (!pollLine && !canReact) return '';
    const oid = (option && option.id) || '';
    const mine = option ? option.mine : null;
    let out = '';
    if (canReact) {
        const liked = mine === 'like';
        const dropped = mine === 'drop';
        out += '<button type="button" class="chf-board-ctrl-btn chf-board-react-btn' + (liked ? ' is-active' : '') + '"'
            + ' data-board-react="like" data-option-id="' + boardEscape(oid) + '"'
            + ' aria-pressed="' + (liked ? 'true' : 'false') + '">'
            + '<span aria-hidden="true">' + boardEscape(BOARD_COPY.POLL_MARK) + '</span> '
            + boardEscape(BOARD_COPY.LIKE_LABEL)
            + '</button>'
            + '<button type="button" class="chf-board-ctrl-btn chf-board-react-btn chf-board-drop-btn' + (dropped ? ' is-active' : '') + '"'
            + ' data-board-react="drop" data-option-id="' + boardEscape(oid) + '"'
            + ' aria-pressed="' + (dropped ? 'true' : 'false') + '">'
            + boardEscape(BOARD_COPY.DROP_LABEL)
            + '</button>';
    }
    if (pollLine) {
        out += '<span class="chf-board-poll-line" data-board-poll="1">' + boardEscape(pollLine) + '</span>';
    }
    return '<div class="chf-board-poll-group">' + out + '</div>';
}

function boardKeepToggleHtml(item, view, opts) {
    if (!item || !item.id || !view || !view.can || !view.can.keep) return '';
    const kept = boardIsKept(item, view);
    const keptLabel = (opts && opts.keptLabel) ? opts.keptLabel : BOARD_COPY.KEPT_LABEL;
    return '<button type="button" class="chf-board-keep-btn' + (kept ? ' is-kept' : '') + '"'
        + ' data-board-keep="1" data-board-item-id="' + boardEscape(item.id) + '"'
        + ' aria-pressed="' + (kept ? 'true' : 'false') + '">'
        + boardEscape(kept ? keptLabel : BOARD_COPY.KEEP_LABEL)
        + '</button>';
}

function boardBoughtBadgeHtml(purchase) {
    const by = purchase && purchase.by_name ? (BOARD_SEPARATOR + purchase.by_name) : '';
    return '<span class="chf-board-bought-badge" data-board-bought="1">'
        + boardEscape(BOARD_COPY.BOUGHT_LABEL + by)
        + '</span>';
}

function boardOptionBuyHtml(option, view) {
    if (!option || !view) return '';
    const purchase = view.purchase && typeof view.purchase === 'object' ? view.purchase : null;
    if (purchase && purchase.option_id) {
        if (purchase.option_id !== option.id) return '';
        return boardBoughtBadgeHtml(purchase);
    }
    if (!view.can || !view.can.commit) return '';
    const multiSlot = view.layout === 'options' && Array.isArray(view.slots) && view.slots.length > 1;
    const label = multiSlot ? BOARD_COPY.BUY_LOOK : BOARD_COPY.BUY_ONE;
    return '<button type="button" class="chf-board-buy-btn" data-board-buy="1"'
        + ' data-option-id="' + boardEscape(option.id) + '">'
        + boardEscape(label)
        + '</button>';
}

function boardOptionMoreLikeHtml(option, view) {
    if (!option || !view || !view.can || !view.can.find_more) return '';
    const search = view.search && typeof view.search === 'object' ? view.search : null;
    const state = search ? search.state : 'off';
    if (!state || state === 'off') return '';
    const disabled = state === 'live' || state === 'asked';
    return '<button type="button" class="chf-board-ctrl-btn chf-board-more-like-btn"'
        + ' data-board-more-like="1" data-option-id="' + boardEscape(option.id) + '"'
        + (disabled ? ' disabled aria-disabled="true"' : '') + '>'
        + boardEscape(BOARD_COPY.MORE_LIKE_THIS)
        + '</button>';
}

function boardRoundNoteForOption(option, view) {
    if (!option || typeof option.round !== 'number' || option.round <= 0) return '';
    const rounds = (view && Array.isArray(view.rounds)) ? view.rounds : [];
    for (let i = 0; i < rounds.length; i++) {
        const r = rounds[i];
        if (r && r.index === option.round && typeof r.note === 'string' && r.note.trim().length > 0) {
            return r.note.trim();
        }
    }
    return '';
}

function boardSearchNoteInnerHtml(noteText, link) {
    const href = boardIsAdmin() ? boardRelativeUrl(link) : '';
    if (href) {
        return '<a class="chf-board-search-off-link" href="' + boardEscape(href) + '">' + boardEscape(noteText) + '</a>';
    }
    return boardEscape(noteText);
}

function boardFindMoreHtml(view) {
    if (!view || !view.search || typeof view.search !== 'object') return '';
    const search = view.search;
    const state = search.state;
    const canFind = !!(view.can && view.can.find_more);
    if (!state || state === 'off' || !canFind) {
        if (state === 'off' && typeof search.note === 'string' && search.note.trim().length > 0) {
            return '<div class="chf-board-search-off" data-board-search-off="1">'
                + boardSearchNoteInnerHtml(search.note, search.link)
                + '</div>';
        }
        return '';
    }
    const label = (typeof search.label === 'string' && search.label.length > 0)
        ? search.label
        : ((state === 'over_adult' && search.reason === 'month')
            ? BOARD_COPY.SEARCH_LABEL_MONTH
            : (BOARD_COPY.SEARCH_LABELS[state] || ''));
    if (!label) return '';
    const disabled = state === 'live' || state === 'asked';
    const disAttr = disabled ? ' disabled aria-disabled="true"' : '';
    return '<div class="chf-board-find-more-row" data-board-find-more-row="1">'
        + '<button type="button" class="chf-board-find-more-btn' + (disabled ? ' is-disabled' : '') + '"'
        + ' data-board-find-more="1" data-search-state="' + boardEscape(state) + '"' + disAttr + '>'
        + boardEscape(label)
        + '</button>'
        + '<button type="button" class="chf-board-note-btn' + (disabled ? ' is-disabled' : '') + '"'
        + ' data-board-find-more-note="1"' + disAttr + '>'
        + boardEscape(BOARD_COPY.ADD_NOTE)
        + '</button>'
        + '</div>';
}

function boardKeptEntries(view) {
    if (!view || typeof view !== 'object') return [];
    const byId = {};
    const optById = {};
    const options = Array.isArray(view.options) ? view.options : [];
    for (let i = 0; i < options.length; i++) {
        const opt = options[i];
        const items = (opt && Array.isArray(opt.items)) ? opt.items : [];
        for (let j = 0; j < items.length; j++) {
            const it = items[j];
            if (it && it.id && !byId[it.id]) {
                byId[it.id] = it;
                optById[it.id] = (opt && opt.id) || '';
            }
        }
    }
    const out = [];
    const seen = {};
    const slotMap = boardSlotMap(view);
    const multiSlot = (view.layout === 'options' || (view.keeps && typeof view.keeps === 'object' && Object.keys(view.keeps).length > 0))
        && Array.isArray(view.slots) && view.slots.length > 1;
    if (multiSlot && view.keeps && typeof view.keeps === 'object') {
        const slots = view.slots || [];
        for (let i = 0; i < slots.length; i++) {
            const s = slots[i];
            const iid = s && s.id ? view.keeps[s.id] : null;
            if (iid && !seen[iid] && byId[iid]) {
                seen[iid] = true;
                out.push({ item: byId[iid], role: s.role || '', optionId: optById[iid] || '' });
            }
        }
        for (const sid in view.keeps) {
            if (!Object.prototype.hasOwnProperty.call(view.keeps, sid)) continue;
            const iid = view.keeps[sid];
            if (iid && !seen[iid] && byId[iid]) {
                seen[iid] = true;
                out.push({ item: byId[iid], role: slotMap[sid] || '', optionId: optById[iid] || '' });
            }
        }
    } else if (Array.isArray(view.shortlist)) {
        for (let i = 0; i < view.shortlist.length; i++) {
            const iid = view.shortlist[i];
            if (iid && !seen[iid] && byId[iid]) {
                seen[iid] = true;
                out.push({ item: byId[iid], role: '', optionId: optById[iid] || '' });
            }
        }
    }
    return out;
}

function boardKeptItemIds(view) {
    return boardKeptEntries(view).map(function (entry) { return entry.item.id; });
}

function boardTrayActionHtml(view, action) {
    if (action === 'find_more') {
        return boardFindMoreHtml(view);
    }
    if (action === 'buy') {
        return '<button type="button" class="chf-board-buy-btn chf-board-tray-cta" data-board-tray-buy="1">'
            + boardEscape(BOARD_COPY.BUY_LOOK)
            + '</button>';
    }
    if (action === 'ask_buy') {
        return '<button type="button" class="chf-board-ask-buy-btn chf-board-tray-cta" data-board-ask-buy="1">'
            + boardEscape(BOARD_COPY.ASK_BUY)
            + '</button>';
    }
    if (action === 'asked_buy') {
        return '<button type="button" class="chf-board-ask-buy-btn chf-board-tray-cta is-disabled" data-board-ask-buy="1" disabled aria-disabled="true">'
            + boardEscape(BOARD_COPY.ASKED_BUY)
            + '</button>';
    }
    if (action === 'bought') {
        return boardBoughtBadgeHtml(view && view.purchase);
    }
    return '';
}

function boardTrayHtml(view) {
    const entries = boardKeptEntries(view);
    const tray = (view && view.tray && typeof view.tray === 'object') ? view.tray : null;
    const hasTrayLine = !!(tray && typeof tray.line === 'string' && tray.line.length > 0
        && tray.state !== 'none' && tray.state !== 'shortlist');
    const canKeep = !!(view && view.can && view.can.keep);
    let itemsHtml = '';
    if (entries.length) {
        const tiles = entries.map(function (entry) {
            const item = entry.item;
            const src = boardImgUrl(item.image);
            const title = item.title || '';
            const store = item.store || '';
            const thumb = src
                ? '<span class="chf-board-tray-thumb"><img src="' + boardEscape(src) + '" alt="" loading="lazy" decoding="async" data-board-img="tray" class="chf-board-thumb-img"></span>'
                : '<span class="chf-board-tray-thumb">' + boardPlaceholderHtml(title, store, true, item.checked != null) + '</span>';
            const openLabel = title || entry.role || 'View item';
            const openBtn = '<button type="button" class="chf-board-tray-open"'
                + ' data-board-tray-open="1"'
                + (entry.optionId ? ' data-option-id="' + boardEscape(entry.optionId) + '"' : '')
                + ' data-board-item-id="' + boardEscape(item.id) + '"'
                + ' aria-label="' + boardEscape(openLabel) + '">'
                + thumb
                + '<span class="chf-board-tray-copy">'
                + (entry.role ? '<span class="chf-board-tray-role">' + boardEscape(entry.role) + '</span>' : '')
                + '<span class="chf-board-tray-title">' + boardEscape(title) + '</span>'
                + '</span>'
                + '</button>';
            const removeBtn = canKeep
                ? '<button type="button" class="chf-board-tray-rm" data-board-unkeep="1" data-board-item-id="' + boardEscape(item.id) + '" aria-label="' + boardEscape('Remove ' + title) + '" title="Remove">&#10005;</button>'
                : '';
            return '<div class="chf-board-tray-tile" data-board-tray-item="' + boardEscape(item.id) + '">'
                + openBtn
                + removeBtn
                + '</div>';
        }).join('');
        itemsHtml = '<div class="chf-board-tray-items" data-board-tray-items="1">' + tiles + '</div>';
    }
    if (hasTrayLine) {
        const isBlocked = tray.state === 'blocked';
        const lineInner = isBlocked
            ? boardSearchNoteInnerHtml(tray.line, view && view.search && view.search.link)
            : boardEscape(tray.line);
        const actionHtml = boardTrayActionHtml(view, tray.action);
        const headHtml = '<div class="chf-board-tray-head' + (tray.action === 'find_more' ? ' has-find-more' : '') + '" data-board-tray-head="1">'
            + '<div class="chf-board-tray-line' + (isBlocked ? ' is-blocked' : '') + '" data-board-tray-line="1"'
            + (isBlocked ? ' data-board-search-off="1"' : '') + '>'
            + lineInner
            + '</div>'
            + (actionHtml ? '<div class="chf-board-tray-action" data-board-tray-action="' + boardEscape(tray.action) + '">' + actionHtml + '</div>' : '')
            + '</div>';
        return '<div class="chf-board-tray" data-board-tray="1" data-tray-state="' + boardEscape(tray.state) + '">'
            + headHtml + itemsHtml
            + '</div>';
    }
    const findMore = boardFindMoreHtml(view);
    if (!entries.length && !findMore) return '';
    const stateAttr = (tray && tray.state) ? (' data-tray-state="' + boardEscape(tray.state) + '"') : '';
    return '<div class="chf-board-tray" data-board-tray="1"' + stateAttr + '>' + itemsHtml + findMore + '</div>';
}

function boardDroppedFoldHtml(droppedOptions, view) {
    if (!Array.isArray(droppedOptions) || !droppedOptions.length) return '';
    const canRestore = !!(view && view.can && view.can.react);
    const summaryText = boardFmt(BOARD_COPY.DROPPED_FOLD, { n: droppedOptions.length });
    const cards = droppedOptions.map(function (opt) {
        const oid = (opt && opt.id) || '';
        const title = (opt && opt.title) || 'Option';
        const note = (opt && opt.note) || '';
        const items = (opt && Array.isArray(opt.items)) ? opt.items : [];
        const itemSummary = items.map(function (it) {
            return (it && it.title ? it.title : '') + (it && it.store ? ' (' + it.store + ')' : '');
        }).filter(Boolean).join(BOARD_SEPARATOR);
        const restoreBtn = canRestore
            ? '<button type="button" class="chf-board-ctrl-btn chf-board-restore-btn"'
              + ' data-board-restore="1" data-option-id="' + boardEscape(oid) + '">'
              + boardEscape(BOARD_COPY.BRING_BACK)
              + '</button>'
            : '';
        return '<div class="chf-board-dropped-card" data-board-dropped-option="' + boardEscape(oid) + '">'
            + '<div class="chf-board-dropped-copy">'
            + '<div class="chf-board-dropped-title">' + boardEscape(title) + '</div>'
            + (note ? '<div class="chf-board-dropped-note">' + boardEscape(note) + '</div>' : '')
            + (itemSummary ? '<div class="chf-board-dropped-items">' + boardEscape(itemSummary) + '</div>' : '')
            + '</div>'
            + restoreBtn
            + '</div>';
    }).join('');
    return '<details class="chf-board-dropped" data-board-dropped-fold="1">'
        + '<summary class="chf-board-dropped-summary" data-board-dropped-toggle="1">' + boardEscape(summaryText) + '</summary>'
        + '<div class="chf-board-dropped-list">' + cards + '</div>'
        + '</details>';
}

function boardHeaderMenuHtml(view) {
    const canCopy = !!(view && view.can && view.can.copy);
    const combineTargets = (view && view.can && view.can.combine && Array.isArray(view.combine_with))
        ? view.combine_with.filter(function (t) { return t && t.id && t.title; })
        : [];
    const canCombine = combineTargets.length > 0;
    if (!canCopy && !canCombine) return '';
    let items = '';
    if (canCopy) {
        items += '<button type="button" role="menuitem" class="chf-board-menu-item" data-board-copy="1">'
            + boardEscape(BOARD_COPY.COPY_LABEL)
            + '</button>';
    }
    if (canCombine) {
        items += '<div class="chf-board-menu-heading">' + boardEscape(BOARD_COPY.COMBINE_LABEL) + '</div>';
        items += combineTargets.map(function (t) {
            return '<button type="button" role="menuitem" class="chf-board-menu-item chf-board-menu-combine"'
                + ' data-board-combine="1" data-target-id="' + boardEscape(t.id) + '"'
                + ' data-target-title="' + boardEscape(t.title) + '">'
                + boardEscape(t.title)
                + '</button>';
        }).join('');
    }
    return '<button type="button" class="chf-board-menu-btn" data-board-menu="1"'
        + ' aria-label="Board menu" aria-haspopup="menu" aria-expanded="false" title="More">&#8943;</button>'
        + '<div class="chf-board-menu-pop" data-board-menu-pop="1" role="menu" hidden>' + items + '</div>';
}

function boardCopiedFromHtml(view) {
    const cf = view && view.copied_from && typeof view.copied_from === 'object' ? view.copied_from : null;
    if (!cf || typeof cf.title !== 'string' || !cf.title.trim()) return '';
    const text = boardFmt(BOARD_COPY.COPIED_FROM, { title: cf.title });
    if (cf.board_id && cf.project_id) {
        return '<div class="chf-board-copied-from" data-board-copied-from="1">'
            + '<button type="button" class="chf-board-copied-link" data-board-open="1"'
            + ' data-project-id="' + boardEscape(cf.project_id) + '"'
            + ' data-board-id="' + boardEscape(cf.board_id) + '">'
            + boardEscape(text)
            + '</button></div>';
    }
    return '<div class="chf-board-copied-from" data-board-copied-from="1">' + boardEscape(text) + '</div>';
}

function boardInitialActiveIndex(nextView, prevView, prevOptionId, prevIndex) {
    const options = (nextView && Array.isArray(nextView.options)) ? nextView.options : [];
    const active = options.filter(function (o) { return !(o && o.dropped); });
    if (!active.length) return 0;
    if (prevView && nextView && prevView.id === nextView.id) {
        const prevRounds = Array.isArray(prevView.rounds) ? prevView.rounds.length : 0;
        const nextRounds = Array.isArray(nextView.rounds) ? nextView.rounds.length : 0;
        if (nextRounds > prevRounds) {
            let maxRound = -1;
            for (let i = 0; i < active.length; i++) {
                const r = typeof active[i].round === 'number' ? active[i].round : 0;
                if (r > maxRound) maxRound = r;
            }
            for (let i = 0; i < active.length; i++) {
                const r = typeof active[i].round === 'number' ? active[i].round : 0;
                if (r === maxRound) return i;
            }
        }
        if (prevOptionId) {
            for (let i = 0; i < active.length; i++) {
                if (active[i] && active[i].id === prevOptionId) return i;
            }
        }
        if (typeof prevIndex === 'number' && Number.isFinite(prevIndex)) {
            return Math.max(0, Math.min(active.length - 1, prevIndex));
        }
    }
    return 0;
}

function boardOptionScreenHtml(option, index, totalCount, slotMap, view) {
    const isOffscreen = index > 0;
    const loadAttr = isOffscreen ? 'lazy' : 'eager';
    const totalStr = boardFormatTotal(option && option.total);
    const totalIsSearch = !!(option && option.total && option.total.source === 'search');
    const items = (option && Array.isArray(option.items)) ? option.items : [];
    const showSlot = Object.keys(slotMap).length > 1;

    const rowsHtml = items.map(function (item) {
        const src = boardImgUrl(item && item.image);
        const title = (item && item.title) || '';
        const store = (item && item.store) || '';
        const role = showSlot && item && item.slot_id ? (slotMap[item.slot_id] || '') : '';
        const thumb = src
            ? '<div class="chf-board-thumb" data-board-tile-title="' + boardEscape(title) + '">'
              + '<img src="' + boardEscape(src) + '" alt="' + boardEscape(title) + '"'
              + ' loading="' + loadAttr + '" decoding="async" data-board-img="thumb"'
              + boardImgFallbackAttrs(item) + ' class="chf-board-thumb-img">'
              + '</div>'
            : '<div class="chf-board-thumb">' + boardPlaceholderHtml(title, store, true, !!(item && item.checked != null)) + '</div>';
        const priceHtml = boardItemPriceHtml(item && item.price);
        const keepHtml = boardKeepToggleHtml(item, view);
        const asideHtml = keepHtml
            ? '<div class="chf-board-item-aside">' + priceHtml + keepHtml + '</div>'
            : priceHtml;
        return '<div class="chf-board-item" data-board-item-id="' + boardEscape(item && item.id) + '">'
            + thumb
            + '<div class="chf-board-item-body">'
            + (role ? '<div class="chf-board-slot-role">' + boardEscape(role) + '</div>' : '')
            + '<div class="chf-board-item-title">' + boardEscape(title) + '</div>'
            + '<div class="chf-board-item-meta">' + boardStoreLinkHtml(item) + '</div>'
            + boardItemFactsHtml(item)
            + boardItemNotesHtml(item)
            + '</div>'
            + asideHtml
            + '</div>';
    }).join('');

    const roundNote = boardRoundNoteForOption(option, view);
    const pollHtml = view ? boardPollHtml(option, view) : '';
    const moreLikeHtml = view ? boardOptionMoreLikeHtml(option, view) : '';
    const buyHtml = view ? boardOptionBuyHtml(option, view) : '';
    const barInner = pollHtml + (moreLikeHtml || buyHtml ? '<div class="chf-board-option-cta">' + moreLikeHtml + buyHtml + '</div>' : '');
    const barHtml = barInner ? '<div class="chf-board-option-bar">' + barInner + '</div>' : '';

    return '<section class="chf-board-screen" data-board-screen="' + index + '"'
        + ' data-option-id="' + boardEscape(option && option.id) + '"'
        + ' aria-label="' + boardEscape((option && option.title) || ('Option ' + (index + 1))) + '"'
        + (isOffscreen ? ' hidden' : '') + '>'
        + boardHeroHtml(option, { lazy: isOffscreen })
        + '<div class="chf-board-option-head">'
        + '<div class="chf-board-option-copy">'
        + (roundNote ? '<div class="chf-board-round-note" data-board-round-note="1">' + boardEscape(roundNote) + '</div>' : '')
        + '<h3 class="chf-board-option-title">' + boardEscape((option && option.title) || ('Option ' + (index + 1))) + '</h3>'
        + (option && option.note ? '<p class="chf-board-option-note">' + boardEscape(option.note) + '</p>' : '')
        + '</div>'
        + (totalStr ? '<div class="chf-board-option-total' + (totalIsSearch ? ' is-search' : '') + '" data-board-total="1">' + boardEscape(totalStr) + '</div>' : '')
        + '</div>'
        + barHtml
        + '<div class="chf-board-items">' + rowsHtml + '</div>'
        + '</section>';
}

function boardOptionsHtml(view) {
    const allOptions = (view && Array.isArray(view.options)) ? view.options : [];
    if (!allOptions.length) {
        return '<div class="chf-board-empty">No options on this board yet.</div>';
    }
    const options = allOptions.filter(function (o) { return !(o && o.dropped); });
    const dropped = allOptions.filter(function (o) { return !!(o && o.dropped); });
    const slotMap = boardSlotMap(view);
    const screens = options.length
        ? options.map(function (opt, idx) {
            return boardOptionScreenHtml(opt, idx, options.length, slotMap, view);
        }).join('')
        : '<div class="chf-board-empty">All options are dropped.</div>';

    let pager = '';
    if (options.length > 1) {
        const dots = options.map(function (opt, idx) {
            const active = idx === 0;
            return '<button type="button" class="chf-board-dot' + (active ? ' is-active' : '') + '"'
                + ' data-board-dot="' + idx + '"'
                + ' aria-label="' + boardEscape((opt && opt.title) || ('Option ' + (idx + 1))) + '"'
                + ' aria-pressed="' + (active ? 'true' : 'false') + '"></button>';
        }).join('');
        pager = '<div class="chf-board-pager" data-board-pager="1">'
            + '<button type="button" class="chf-board-nav-btn" data-board-prev="1" aria-label="Previous option" disabled>&#8249;</button>'
            + '<div class="chf-board-dots" role="group" aria-label="Options">' + dots + '</div>'
            + '<span class="chf-board-counter" data-board-counter="1">1 / ' + options.length + '</span>'
            + '<button type="button" class="chf-board-nav-btn" data-board-next="1" aria-label="Next option">&#8250;</button>'
            + '</div>';
    }
    return '<div class="chf-board-options" data-board-layout="options">' + pager + screens + boardDroppedFoldHtml(dropped, view) + '</div>';
}

function boardItemMisses(item, label) {
    return !!(item && Array.isArray(item.missing) && item.missing.indexOf(label) >= 0);
}

function boardIsPriceFact(fact) {
    if (!fact || typeof fact !== 'object') return false;
    if (typeof fact.key === 'string' && fact.key.length > 0) {
        return fact.key === 'price';
    }
    return fact.label === 'Price';
}

function boardPriceFact(item) {
    const facts = (item && Array.isArray(item.facts)) ? item.facts : [];
    for (let k = 0; k < facts.length; k++) {
        if (boardIsPriceFact(facts[k]) && facts[k].value) {
            return facts[k];
        }
    }
    return null;
}

function boardCompareThumbHtml(item, title) {
    const src = boardImgUrl(item && item.image);
    return src
        ? '<div class="chf-board-cmp-thumb" data-board-tile-title="' + boardEscape(title) + '">'
          + '<img src="' + boardEscape(src) + '" alt="' + boardEscape(title) + '"'
          + ' loading="eager" decoding="async" data-board-img="compare"'
          + boardImgFallbackAttrs(item) + ' class="chf-board-cmp-img">'
          + '</div>'
        : '<div class="chf-board-cmp-thumb">' + boardPlaceholderHtml(title, (item && item.store) || '', true, !!(item && item.checked != null)) + '</div>';
}

function boardCompareMultiSlotHtml(view) {
    const allOptions = (view && Array.isArray(view.options)) ? view.options : [];
    const options = allOptions.filter(function (o) { return !(o && o.dropped); });
    const dropped = allOptions.filter(function (o) { return !!(o && o.dropped); });
    if (!options.length) {
        if (dropped.length) {
            return '<div class="chf-board-compare" data-board-layout="compare">'
                + '<div class="chf-board-empty">All options are dropped.</div>'
                + boardDroppedFoldHtml(dropped, view)
                + '</div>';
        }
        return '<div class="chf-board-empty">Nothing to compare yet.</div>';
    }
    const usedSlotIds = {};
    for (let i = 0; i < options.length; i++) {
        const items = (options[i] && Array.isArray(options[i].items)) ? options[i].items : [];
        for (let j = 0; j < items.length; j++) {
            const sid = items[j] && items[j].slot_id;
            if (sid) usedSlotIds[sid] = true;
        }
    }
    const slots = (view && Array.isArray(view.slots)) ? view.slots : [];
    const usedSlots = slots.filter(function (s) { return s && s.id && usedSlotIds[s.id]; });

    const headerCells = options.map(function (opt, idx) {
        const title = (opt && opt.title) || ('Option ' + (idx + 1));
        const totalStr = boardFormatTotal(opt && opt.total);
        const totalIsSearch = !!(opt && opt.total && opt.total.source === 'search');
        const pollHtml = boardPollHtml(opt, view);
        const moreLikeHtml = boardOptionMoreLikeHtml(opt, view);
        const buyHtml = boardOptionBuyHtml(opt, view);
        const actionsHtml = (pollHtml || moreLikeHtml || buyHtml)
            ? '<div class="chf-board-cmp-actions">' + pollHtml + moreLikeHtml + buyHtml + '</div>'
            : '';
        return '<th scope="col" class="chf-board-cmp-col" data-option-id="' + boardEscape(opt && opt.id) + '">'
            + '<div class="chf-board-cmp-opt-title">' + boardEscape(title) + '</div>'
            + (opt && opt.note ? '<div class="chf-board-cmp-opt-note">' + boardEscape(opt.note) + '</div>' : '')
            + (totalStr ? '<div class="chf-board-cmp-opt-total' + (totalIsSearch ? ' is-search' : '') + '">' + boardEscape(totalStr) + '</div>' : '')
            + actionsHtml
            + '</th>';
    }).join('');

    const slotRows = usedSlots.map(function (slot) {
        const cells = options.map(function (opt) {
            const items = (opt && Array.isArray(opt.items)) ? opt.items : [];
            const matched = items.filter(function (it) { return !!(it && it.slot_id === slot.id); });
            if (!matched.length) {
                return '<td class="chf-board-cmp-cell chf-board-cmp-blank" data-board-slot-blank="1"></td>';
            }
            const cardsHtml = matched.map(function (item) {
                const title = item.title || '';
                const href = boardSafeHttpUrl(item.url);
                const thumb = boardCompareThumbHtml(item, title);
                const titleHtml = href
                    ? '<a href="' + boardEscape(href) + '" target="_blank" rel="noopener noreferrer" class="chf-board-cmp-link">'
                      + '<span>' + boardEscape(title) + '</span>'
                      + '<span aria-hidden="true" class="chf-board-ext">&#8599;&#xFE0E;</span>'
                      + '</a>'
                    : '<span class="chf-board-cmp-title">' + boardEscape(title) + '</span>';
                const keepHtml = boardKeepToggleHtml(item, view);
                return '<div class="chf-board-cmp-slot-card" data-board-item-id="' + boardEscape(item.id || '') + '">'
                    + thumb
                    + '<div class="chf-board-cmp-slot-title">' + titleHtml + '</div>'
                    + '<div class="chf-board-cmp-slot-meta">' + boardStoreLinkHtml(item) + '</div>'
                    + boardItemPriceHtml(item.price)
                    + boardItemFactsHtml(item)
                    + boardItemNotesHtml(item)
                    + (keepHtml ? '<div class="chf-board-cmp-keep">' + keepHtml + '</div>' : '')
                    + '</div>';
            }).join('');
            const tdItemAttr = matched.length === 1
                ? ' data-board-item-id="' + boardEscape(matched[0].id || '') + '"'
                : '';
            return '<td class="chf-board-cmp-cell chf-board-cmp-slot-item"' + tdItemAttr + '>'
                + cardsHtml
                + '</td>';
        }).join('');
        return '<tr data-board-slot-row="' + boardEscape(slot.id) + '">'
            + '<th scope="row" class="chf-board-cmp-rowlbl">' + boardEscape(slot.role || '') + '</th>'
            + cells
            + '</tr>';
    }).join('');

    const scrollHint = options.length > 1
        ? '<div class="chf-board-scroll-hint" data-board-scroll-hint="1" hidden>Swipe to see all ' + options.length + '</div>'
        : '';

    return '<div class="chf-board-compare" data-board-layout="compare">'
        + scrollHint
        + '<div class="chf-board-compare-stage" data-board-compare-stage="1">'
        + '<div class="chf-board-table-wrap" data-board-table-wrap="1">'
        + '<table class="chf-board-table">'
        + '<thead><tr><th scope="col" class="chf-board-cmp-corner"></th>' + headerCells + '</tr></thead>'
        + '<tbody>' + slotRows + '</tbody>'
        + '</table>'
        + '</div>'
        + '</div>'
        + boardDroppedFoldHtml(dropped, view)
        + '</div>';
}

function boardCompareHtml(view) {
    if (view && Array.isArray(view.slots) && view.slots.length > 1) {
        return boardCompareMultiSlotHtml(view);
    }
    const allOptions = (view && Array.isArray(view.options)) ? view.options : [];
    const options = allOptions.filter(function (o) { return !(o && o.dropped); });
    const dropped = allOptions.filter(function (o) { return !!(o && o.dropped); });
    const cols = [];
    for (let i = 0; i < options.length; i++) {
        const opt = options[i];
        const items = (opt && Array.isArray(opt.items)) ? opt.items : [];
        for (let j = 0; j < items.length; j++) {
            cols.push({ option: opt, item: items[j] });
        }
    }
    if (!cols.length) {
        if (dropped.length) {
            return '<div class="chf-board-compare" data-board-layout="compare">'
                + '<div class="chf-board-empty">All options are dropped.</div>'
                + boardDroppedFoldHtml(dropped, view)
                + '</div>';
        }
        return '<div class="chf-board-empty">Nothing to compare yet.</div>';
    }

    const factLabels = [];
    const seen = {};
    for (let i = 0; i < cols.length; i++) {
        const facts = (cols[i].item && Array.isArray(cols[i].item.facts)) ? cols[i].item.facts : [];
        for (let k = 0; k < facts.length; k++) {
            if (boardIsPriceFact(facts[k])) continue;
            const lbl = facts[k] && facts[k].label;
            if (lbl && !seen[lbl]) {
                seen[lbl] = true;
                factLabels.push(lbl);
            }
        }
    }

    const headerCells = cols.map(function (c) {
        const item = c.item || {};
        const title = item.title || (c.option && c.option.title) || '';
        const href = boardSafeHttpUrl(item.url);
        const thumb = boardCompareThumbHtml(item, title);
        const titleHtml = href
            ? '<a href="' + boardEscape(href) + '" target="_blank" rel="noopener noreferrer" class="chf-board-cmp-link">'
              + '<span>' + boardEscape(title) + '</span>'
              + '<span aria-hidden="true" class="chf-board-ext">&#8599;&#xFE0E;</span>'
              + '</a>'
            : '<span class="chf-board-cmp-title">' + boardEscape(title) + '</span>';
        const keepHtml = boardKeepToggleHtml(item, view);
        const pollHtml = boardPollHtml(c.option, view);
        const moreLikeHtml = boardOptionMoreLikeHtml(c.option, view);
        const buyHtml = boardOptionBuyHtml(c.option, view);
        const actionsHtml = (pollHtml || moreLikeHtml || buyHtml)
            ? '<div class="chf-board-cmp-actions">' + pollHtml + moreLikeHtml + buyHtml + '</div>'
            : '';
        return '<th scope="col" class="chf-board-cmp-col" data-option-id="' + boardEscape(c.option && c.option.id) + '">'
            + thumb + titleHtml
            + (keepHtml ? '<div class="chf-board-cmp-keep">' + keepHtml + '</div>' : '')
            + actionsHtml
            + '</th>';
    }).join('');

    const priceRow = '<tr><th scope="row" class="chf-board-cmp-rowlbl">Price</th>'
        + cols.map(function (c) {
            const price = c.item && c.item.price;
            const p = boardFormatMoney(price);
            if (p && price && price.source === 'search') {
                return '<td class="chf-board-cmp-cell chf-board-cmp-price is-search">' + boardEscape(p) + boardSearchSuffixHtml() + '</td>';
            }
            if (p) {
                return '<td class="chf-board-cmp-cell chf-board-cmp-price">' + boardEscape(p) + '</td>';
            }
            const pf = boardPriceFact(c.item);
            if (pf) {
                const isSearch = pf.source === 'search';
                return '<td class="chf-board-cmp-cell chf-board-cmp-price' + (isSearch ? ' is-search' : '') + '">'
                    + boardFactValueHtml(pf)
                    + (isSearch ? boardSearchSuffixHtml() : '')
                    + '</td>';
            }
            if (boardItemMisses(c.item, 'Price')) {
                return '<td class="chf-board-cmp-cell chf-board-cmp-price chf-board-cmp-missing">' + boardEscape(BOARD_NOT_FOUND) + '</td>';
            }
            return '<td class="chf-board-cmp-cell chf-board-cmp-price">&mdash;</td>';
        }).join('') + '</tr>';

    const storeRow = '<tr><th scope="row" class="chf-board-cmp-rowlbl">Store</th>'
        + cols.map(function (c) {
            return '<td class="chf-board-cmp-cell">' + boardStoreLinkHtml(c.item) + '</td>';
        }).join('') + '</tr>';

    const factRows = factLabels.map(function (lbl) {
        return '<tr><th scope="row" class="chf-board-cmp-rowlbl">' + boardEscape(lbl) + '</th>'
            + cols.map(function (c) {
                const facts = (c.item && Array.isArray(c.item.facts)) ? c.item.facts : [];
                let fact = null;
                for (let k = 0; k < facts.length; k++) {
                    if (facts[k] && !boardIsPriceFact(facts[k]) && facts[k].label === lbl) { fact = facts[k]; break; }
                }
                if (fact && fact.value) {
                    const isSearch = fact.source === 'search';
                    return '<td class="chf-board-cmp-cell' + (isSearch ? ' is-search' : '') + '">'
                        + boardFactValueHtml(fact)
                        + (isSearch ? boardSearchSuffixHtml() : '')
                        + '</td>';
                }
                if (boardItemMisses(c.item, lbl)) {
                    return '<td class="chf-board-cmp-cell chf-board-cmp-missing">' + boardEscape(BOARD_NOT_FOUND) + '</td>';
                }
                return '<td class="chf-board-cmp-cell">&mdash;</td>';
            }).join('') + '</tr>';
    }).join('');

    const hasNotes = cols.some(function (c) { return c.option && c.option.note; });
    const noteRow = hasNotes
        ? '<tr><th scope="row" class="chf-board-cmp-rowlbl">Note</th>'
          + cols.map(function (c) {
              const n = c.option && c.option.note;
              return '<td class="chf-board-cmp-cell">' + (n ? boardEscape(n) : '&mdash;') + '</td>';
          }).join('') + '</tr>'
        : '';

    const colNotes = cols.map(function (c) { return boardItemNotesHtml(c.item); });
    const hasColNotes = colNotes.some(function (h) { return h.length > 0; });
    const footerRow = hasColNotes
        ? '<tfoot><tr><th scope="row" class="chf-board-cmp-rowlbl">Notes</th>'
          + colNotes.map(function (h) {
              return '<td class="chf-board-cmp-cell chf-board-cmp-notes">' + (h || '&mdash;') + '</td>';
          }).join('') + '</tr></tfoot>'
        : '';

    const scrollHint = cols.length > 1
        ? '<div class="chf-board-scroll-hint" data-board-scroll-hint="1" hidden>Swipe to see all ' + cols.length + '</div>'
        : '';

    return '<div class="chf-board-compare" data-board-layout="compare">'
        + scrollHint
        + '<div class="chf-board-compare-stage" data-board-compare-stage="1">'
        + '<div class="chf-board-table-wrap" data-board-table-wrap="1">'
        + '<table class="chf-board-table">'
        + '<thead><tr><th scope="col" class="chf-board-cmp-corner"></th>' + headerCells + '</tr></thead>'
        + '<tbody>' + priceRow + storeRow + factRows + noteRow + '</tbody>'
        + footerRow
        + '</table>'
        + '</div>'
        + '</div>'
        + boardDroppedFoldHtml(dropped, view)
        + '</div>';
}

function boardListHtml(view) {
    const options = (view && Array.isArray(view.options)) ? view.options : [];
    const multiGroup = options.length > 1;
    const sections = [];
    for (let i = 0; i < options.length; i++) {
        const opt = options[i];
        const items = (opt && Array.isArray(opt.items)) ? opt.items : [];
        if (!items.length) continue;
        const rows = items.map(function (item) {
            const src = boardImgUrl(item && item.image);
            const title = (item && item.title) || '';
            const store = (item && item.store) || '';
            const thumb = src
                ? '<div class="chf-board-list-thumb" data-board-tile-title="' + boardEscape(title) + '">'
                  + '<img src="' + boardEscape(src) + '" alt="' + boardEscape(title) + '"'
                  + ' loading="eager" decoding="async" data-board-img="list"'
                  + boardImgFallbackAttrs(item) + ' class="chf-board-thumb-img">'
                  + '</div>'
                : '<div class="chf-board-list-thumb">' + boardPlaceholderHtml(title, store, true, !!(item && item.checked != null)) + '</div>';
            const priceHtml = boardItemPriceHtml(item && item.price);
            const keepHtml = boardKeepToggleHtml(item, view);
            const asideHtml = keepHtml
                ? '<div class="chf-board-item-aside">' + priceHtml + keepHtml + '</div>'
                : priceHtml;
            return '<div class="chf-board-list-item" data-board-list-item="1" data-board-item-id="' + boardEscape(item && item.id) + '">'
                + '<span class="chf-board-check" aria-hidden="true"></span>'
                + thumb
                + '<div class="chf-board-item-body">'
                + '<div class="chf-board-item-title">' + boardEscape(title) + '</div>'
                + '<div class="chf-board-item-meta">' + boardStoreLinkHtml(item) + '</div>'
                + boardItemFactsHtml(item)
                + boardItemNotesHtml(item)
                + '</div>'
                + asideHtml
                + '</div>';
        }).join('');
        const buyHtml = boardOptionBuyHtml(opt, view);
        sections.push(
            '<div class="chf-board-list-group" data-option-id="' + boardEscape(opt && opt.id) + '">'
            + (multiGroup && opt && opt.title ? '<h3 class="chf-board-list-heading">' + boardEscape(opt.title) + '</h3>' : '')
            + (opt && opt.note ? '<p class="chf-board-option-note">' + boardEscape(opt.note) + '</p>' : '')
            + (buyHtml ? '<div class="chf-board-list-buy">' + buyHtml + '</div>' : '')
            + '<div class="chf-board-list-rows">' + rows + '</div>'
            + '</div>'
        );
    }
    if (!sections.length) {
        return '<div class="chf-board-empty">Nothing on this list yet.</div>';
    }
    return '<div class="chf-board-list" data-board-layout="list">' + sections.join('') + '</div>';
}

function boardSearchFootersHtml(view) {
    const list = (view && Array.isArray(view.search_footers))
        ? view.search_footers.filter(function (s) { return typeof s === 'string' && s.trim().length > 0; })
        : [];
    if (!list.length) return '';
    const frames = list.map(function (raw, idx) {
        return '<iframe class="chf-board-footer-frame" data-board-search-footer="' + idx + '"'
            + ' title="Search suggestions"'
            + ' sandbox="' + boardEscape(BOARD_COPY.FOOTER_SANDBOX) + '"'
            + ' referrerpolicy="no-referrer"'
            + ' srcdoc="' + boardEscape(BOARD_COPY.FOOTER_BASE + raw) + '"></iframe>';
    }).join('');
    return '<div class="chf-board-footers" data-board-search-footers="1">'
        + '<div class="chf-board-footers-label" data-board-search-footers-label="1">'
        + boardEscape(BOARD_COPY.SEARCHED_ON_GOOGLE)
        + '</div>'
        + frames
        + '</div>';
}

function boardSheetHtml(view, embedded = false) {
    if (!view || typeof view !== 'object') {
        return '<div class="chf-board-empty">This board is no longer available.</div>';
    }
    const layout = view.layout;
    let bodyHtml;
    if (layout === 'options') {
        bodyHtml = boardOptionsHtml(view);
    } else if (layout === 'compare') {
        bodyHtml = boardCompareHtml(view);
    } else {
        bodyHtml = boardListHtml(view);
    }
    const title = view.title || 'Board';
    const summary = view.summary_line || '';
    const copiedHtml = boardCopiedFromHtml(view);
    const menuHtml = boardHeaderMenuHtml(view);
    const closeBtnHtml = embedded ? '' : '<button type="button" class="chf-board-close" data-board-close="1" aria-label="Close board" title="Close">&#10005;</button>';
    const actionsHtml = menuHtml
        ? '<div class="chf-board-header-actions">' + menuHtml + closeBtnHtml + '</div>'
        : closeBtnHtml;
    const trayHtml = boardTrayHtml(view);
    const traySlotHtml = trayHtml
        ? '<div class="chf-board-tray-slot has-tray" data-board-tray-slot="1">' + trayHtml + '</div>'
        : '<div class="chf-board-tray-slot" data-board-tray-slot="1"></div>';
    return '<div class="chf-board-chrome" data-board-view-id="' + boardEscape(view.id) + '">'
        + '<div class="chf-board-header">'
        + '<div class="chf-board-header-copy">'
        + '<h2 class="chf-board-title">' + boardEscape(title) + '</h2>'
        + (summary ? '<div class="chf-board-summary">' + boardEscape(summary) + '</div>' : '')
        + copiedHtml
        + '</div>'
        + actionsHtml
        + '</div>'
        + '<div class="chf-board-body" data-board-body="1">' + bodyHtml + boardSearchFootersHtml(view) + '</div>'
        + traySlotHtml
        + '</div>';
}

function parseBoardHash(hash) {
    if (typeof hash !== 'string') return null;
    const m = /^#board-([0-9a-f]+)-([0-9a-f]+)$/.exec(hash.trim());
    if (!m) return null;
    return { projectId: m[1], boardId: m[2] };
}

let _boardSheetReqSeq = 0;
let _boardSheetOpener = null;
let _boardBoardToken = null;
let _boardSheetEntrySeq = 0;
let _boardHashChangeActive = false;
let _boardCurrentView = null;
let _boardWriteOwner = null;
let _boardWriteSeq = 0;
let _boardViewerState = null; // null | { optionId, itemId }
let _boardViewerOpener = null; // null | { optionId, itemId }
let _boardPhotoToken = null;
const _boardSheetSessionId = Math.random().toString(36).slice(2);

function boardStateMatchesSheet(st) {
    return !!(st && _boardBoardToken
        && (st.pwaOverlay === 'board' || st.pwaOverlay === 'board-photo')
        && st.boardToken === _boardBoardToken);
}

function boardStateMatchesPhoto(st) {
    return !!(st && _boardBoardToken && _boardPhotoToken
        && st.pwaOverlay === 'board-photo'
        && st.boardToken === _boardBoardToken
        && st.photoToken === _boardPhotoToken);
}

function boardOptionById(view, optionId) {
    const options = (view && Array.isArray(view.options)) ? view.options : [];
    for (let i = 0; i < options.length; i++) {
        if (options[i] && options[i].id === optionId) return options[i];
    }
    return null;
}

function boardResolveViewerOpener(overlay, opener) {
    if (!overlay) return null;
    const panel = overlay.querySelector('[data-board-panel]') || overlay;
    const isUsable = function (el) {
        return !!(el && el.isConnected && !el.closest('[hidden], [inert]') && typeof el.focus === 'function');
    };
    if (opener && opener.fromTray) {
        const trayBtns = panel.querySelectorAll('[data-board-tray-open]');
        for (let i = 0; i < trayBtns.length; i++) {
            const btn = trayBtns[i];
            if (isUsable(btn) && opener.itemId && btn.getAttribute('data-board-item-id') === opener.itemId) {
                return btn;
            }
        }
        for (let i = 0; i < trayBtns.length; i++) {
            if (isUsable(trayBtns[i])) return trayBtns[i];
        }
        return isUsable(panel) ? panel : null;
    }
    if (opener && opener.optionId) {
        const btns = panel.querySelectorAll('[data-board-photo-open]');
        let optMatch = null;
        for (let i = 0; i < btns.length; i++) {
            const btn = btns[i];
            if (!isUsable(btn)) continue;
            const screenEl = btn.closest('[data-board-screen]');
            const oid = btn.getAttribute('data-option-id')
                || (screenEl && screenEl.getAttribute('data-option-id')) || '';
            if (oid !== opener.optionId) continue;
            if (opener.itemId && btn.getAttribute('data-board-item-id') === opener.itemId) {
                return btn;
            }
            if (!optMatch) optMatch = btn;
        }
        if (optMatch) return optMatch;
        const screens = panel.querySelectorAll('[data-board-screen]');
        for (let i = 0; i < screens.length; i++) {
            if (screens[i].getAttribute('data-option-id') !== opener.optionId) continue;
            const heading = screens[i].querySelector('.chf-board-option-title');
            if (heading && heading.isConnected && !heading.closest('[hidden], [inert]')) {
                if (!heading.hasAttribute('tabindex')) heading.setAttribute('tabindex', '-1');
                return heading;
            }
        }
    }
    return isUsable(panel) ? panel : null;
}

function renderBoardPhotoViewer() {
    const overlay = boardSheetOverlay();
    if (!overlay) return;
    const existing = overlay.querySelector('[data-board-viewer]');
    if (!_boardViewerState || !_boardCurrentView) {
        if (existing) existing.remove();
        return;
    }
    const opt = boardOptionById(_boardCurrentView, _boardViewerState.optionId);
    if (!opt) {
        closeBoardPhotoViewer();
        return;
    }
    const html = boardPhotoViewerHtml(opt, _boardViewerState.itemId, _boardCurrentView);
    if (!html) {
        closeBoardPhotoViewer();
        return;
    }
    const activeInside = !!(existing && typeof document !== 'undefined'
        && document.activeElement && existing.contains(document.activeElement));
    const activeWasKeep = !!(activeInside && document.activeElement.hasAttribute('data-board-keep'));
    const tmp = document.createElement('div');
    tmp.innerHTML = html;
    const nextEl = tmp.firstElementChild;
    if (existing) existing.replaceWith(nextEl);
    else overlay.appendChild(nextEl);
    if (activeInside && nextEl) {
        const target = (activeWasKeep && nextEl.querySelector('[data-board-keep]'))
            || nextEl.querySelector('[data-board-viewer-close]');
        if (target && typeof target.focus === 'function') {
            try { target.focus({ preventScroll: true }); } catch (e) { target.focus(); }
        }
    }
}

function openBoardPhotoViewer(optionId, itemId, openerEl) {
    const overlay = boardSheetOverlay();
    if (!overlay || overlay.hidden || !_boardCurrentView || !optionId) return;
    const opt = boardOptionById(_boardCurrentView, optionId);
    if (!opt) return;
    const wasOpen = !!_boardViewerState;
    if (!wasOpen) {
        let openerItemId = itemId || '';
        if (!openerItemId && openerEl && typeof openerEl.getAttribute === 'function') {
            openerItemId = openerEl.getAttribute('data-board-item-id') || '';
        }
        if (!openerItemId) {
            const photos = boardPhotoItems(opt);
            if (photos.length && photos[0] && photos[0].id) openerItemId = photos[0].id;
        }
        const fromTray = !!(openerEl && typeof openerEl.hasAttribute === 'function'
            && openerEl.hasAttribute('data-board-tray-open'));
        _boardViewerOpener = { optionId: optionId, itemId: openerItemId, fromTray: fromTray };
    }
    _boardViewerState = { optionId: optionId, itemId: itemId || '' };
    if (!wasOpen) {
        const token = _boardSheetSessionId + ':p:' + (++_boardSheetEntrySeq);
        _boardPhotoToken = token;
        if (!overlay.hasAttribute('data-board-embedded') && typeof window !== 'undefined' && window.history) {
            const nextState = { pwaOverlay: 'board-photo', boardToken: _boardBoardToken, photoToken: token };
            const cur = window.history.state;
            const reusePhotoSlot = !!(cur && _boardBoardToken
                && cur.pwaOverlay === 'board-photo' && cur.boardToken === _boardBoardToken);
            if (reusePhotoSlot && typeof window.history.replaceState === 'function') {
                window.history.replaceState(nextState, '');
            } else if (typeof window.history.pushState === 'function') {
                window.history.pushState(nextState, '');
            }
        }
    }
    renderBoardPhotoViewer();
    const closeBtn = overlay.querySelector('[data-board-viewer-close]');
    if (closeBtn && typeof closeBtn.focus === 'function') {
        try { closeBtn.focus({ preventScroll: true }); } catch (e) { closeBtn.focus(); }
    }
}

function closeBoardPhotoViewer(reason) {
    const overlay = boardSheetOverlay();
    const wasOpen = !!_boardViewerState;
    const st = (typeof window !== 'undefined' && window.history) ? window.history.state : null;
    const onLivePhoto = boardStateMatchesPhoto(st);
    _boardViewerState = null;
    _boardPhotoToken = null;
    if (overlay) {
        const el = overlay.querySelector('[data-board-viewer]');
        if (el) el.remove();
    }
    const opener = _boardViewerOpener;
    _boardViewerOpener = null;
    if (wasOpen && overlay && !overlay.hidden) {
        const target = boardResolveViewerOpener(overlay, opener);
        if (target && typeof target.focus === 'function') {
            try { target.focus({ preventScroll: true }); } catch (e) { target.focus(); }
        }
    }
    if (wasOpen && reason !== 'back' && onLivePhoto
        && typeof window !== 'undefined' && window.history && typeof window.history.back === 'function') {
        window.history.back();
    }
}

function stepBoardPhotoViewer(delta) {
    if (!_boardViewerState || !_boardCurrentView) return;
    const opt = boardOptionById(_boardCurrentView, _boardViewerState.optionId);
    if (!opt) return;
    const list = boardPhotoItems(opt);
    if (list.length < 2) return;
    let cur = 0;
    for (let i = 0; i < list.length; i++) {
        if (list[i] && list[i].id === _boardViewerState.itemId) { cur = i; break; }
    }
    const next = Math.max(0, Math.min(list.length - 1, cur + delta));
    if (next === cur) return;
    _boardViewerState = { optionId: _boardViewerState.optionId, itemId: list[next].id };
    renderBoardPhotoViewer();
    const overlay = boardSheetOverlay();
    if (overlay) {
        const targetSel = delta > 0 ? '[data-board-viewer-next]:not([disabled])' : '[data-board-viewer-prev]:not([disabled])';
        const focusTarget = overlay.querySelector(targetSel) || overlay.querySelector('[data-board-viewer-close]');
        if (focusTarget && typeof focusTarget.focus === 'function') {
            try { focusTarget.focus({ preventScroll: true }); } catch (e) { focusTarget.focus(); }
        }
    }
}

function boardRequestHeaders() {
    const h = { 'Content-Type': 'application/json' };
    if (typeof window !== 'undefined') {
        let token = null;
        if (typeof window.chfPersonToken === 'function') {
            token = window.chfPersonToken();
        } else {
            try { token = window.localStorage && window.localStorage.getItem('chauffeur_member_token'); } catch (e) { /* ignore */ }
        }
        if (token) h['X-Member-Token'] = token;
    }
    return h;
}

function boardAlert(msg) {
    if (typeof window !== 'undefined' && typeof window.showGlobalAlert === 'function') {
        window.showGlobalAlert(msg);
    }
}

function boardRenderView(view, opts) {
    const overlay = boardSheetOverlay();
    if (!overlay || !view || typeof view !== 'object') return;
    const panel = overlay.querySelector('[data-board-panel]') || overlay;
    const prevView = _boardCurrentView;
    const prevIdx = parseInt(overlay.getAttribute('data-active-index') || '0', 10) || 0;
    const activeScreen = overlay.querySelector('[data-board-screen]:not([hidden])');
    const prevOptionId = activeScreen ? activeScreen.getAttribute('data-option-id') : null;
    const prevDroppedOpen = !!(overlay.querySelector('[data-board-dropped-fold]') && overlay.querySelector('[data-board-dropped-fold]').open);
    _boardCurrentView = view;
    panel.innerHTML = boardSheetHtml(view, overlay.hasAttribute('data-board-embedded'));
    if (prevDroppedOpen && prevView && prevView.id === view.id) {
        const fold = overlay.querySelector('[data-board-dropped-fold]');
        if (fold) fold.open = true;
    }
    if (view.layout === 'options') {
        const targetIdx = (opts && typeof opts.activeIndex === 'number')
            ? opts.activeIndex
            : boardInitialActiveIndex(view, prevView, prevOptionId, prevIdx);
        boardSheetSetActive(targetIdx);
    } else if (view.layout === 'compare') {
        boardSyncCompareScroll(overlay);
        if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
            window.requestAnimationFrame(function () { boardSyncCompareScroll(overlay); });
        }
    }
    if (_boardViewerState) {
        renderBoardPhotoViewer();
    }
}

async function boardPostAction(actionPath, payload, targetIds, heldToken) {
    const view = _boardCurrentView;
    if (!view) return null;
    if (heldToken != null) {
        if (_boardWriteOwner !== heldToken) return null;
    } else if (_boardWriteOwner !== null) {
        return null;
    }
    const overlay = boardSheetOverlay();
    const seq = _boardSheetReqSeq;
    const pid = encodeURIComponent(String((targetIds && targetIds.projectId) || view.project_id));
    const bid = encodeURIComponent(String((targetIds && targetIds.boardId) || view.id));
    const url = boardBase() + 'api/projects/' + pid + '/boards/' + bid + '/' + actionPath;
    const lockToken = heldToken != null ? heldToken : (++_boardWriteSeq);
    _boardWriteOwner = lockToken;
    try {
        const res = await fetch(url, {
            method: 'POST',
            headers: boardRequestHeaders(),
            body: JSON.stringify(payload),
        });
        if (seq !== _boardSheetReqSeq || !overlay || overlay.hidden) return null;
        let data = null;
        try { data = await res.json(); } catch (e) { /* non-JSON */ }
        if (seq !== _boardSheetReqSeq || !overlay || overlay.hidden) return null;
        if (res.status === 409) {
            if (data && data.board) boardRenderView(data.board);
            boardAlert(BOARD_COPY.STALE);
            return { stale: true, data: data };
        }
        if (!res.ok) {
            boardAlert((data && (data.detail || data.message)) || 'Could not update this board.');
            return null;
        }
        if (data && data.board) {
            boardRenderView(data.board);
        }
        return data;
    } catch (e) {
        if (seq === _boardSheetReqSeq && overlay && !overlay.hidden) {
            boardAlert('Could not reach the server.');
        }
        return null;
    } finally {
        if (heldToken == null && _boardWriteOwner === lockToken) {
            _boardWriteOwner = null;
        }
    }
}

async function boardHandleFindMore(opts) {
    const view = _boardCurrentView;
    if (!view || !view.search || !view.can || !view.can.find_more) return;
    const state = view.search.state;
    if (!state || state === 'off' || state === 'live' || state === 'asked') return;
    const body = { version: view.version };
    if (opts && opts.note) body.note = opts.note;
    if (opts && opts.anchorOptionId) body.anchor_option_id = opts.anchorOptionId;
    if (state === 'over_adult') {
        const msg = boardPromptText(boardFindMoreConfirmText(view.search));
        const ok = (typeof window !== 'undefined' && typeof window.promptConfirm === 'function')
            ? await window.promptConfirm(BOARD_COPY.SEARCH_LABELS.room, msg, 'Run one more', 'Cancel')
            : false;
        if (!ok) return;
        body.over_limit = true;
    }
    await boardPostAction('find_more', body);
}

async function boardHandleCombine(targetId, targetTitle) {
    const view = _boardCurrentView;
    if (!view || !targetId) return;
    const msg = boardPromptText(boardFmt(BOARD_COPY.COMBINE_CONFIRM, { source: view.title || 'Board', target: targetTitle || 'Board' }));
    const ok = (typeof window !== 'undefined' && typeof window.promptConfirm === 'function')
        ? await window.promptConfirm(BOARD_COPY.COMBINE_LABEL, msg, 'Combine', 'Cancel')
        : false;
    if (!ok) return;
    if (_boardWriteOwner !== null) return;
    const seq = _boardSheetReqSeq;
    const overlay = boardSheetOverlay();
    const lockToken = ++_boardWriteSeq;
    _boardWriteOwner = lockToken;
    try {
        let targetVersion = null;
        const targets = Array.isArray(view.combine_with) ? view.combine_with : [];
        for (let i = 0; i < targets.length; i++) {
            if (targets[i] && targets[i].id === targetId && typeof targets[i].version === 'number') {
                targetVersion = targets[i].version;
                break;
            }
        }
        if (targetVersion == null) {
            try {
                const getUrl = boardBase() + 'api/projects/' + encodeURIComponent(String(view.project_id))
                    + '/boards/' + encodeURIComponent(String(targetId));
                const r = await fetch(getUrl);
                if (seq !== _boardSheetReqSeq || !overlay || overlay.hidden) return;
                if (!r.ok) {
                    boardAlert('Could not load the target board.');
                    return;
                }
                const targetView = await r.json();
                if (seq !== _boardSheetReqSeq || !overlay || overlay.hidden) return;
                targetVersion = targetView && typeof targetView.version === 'number' ? targetView.version : 1;
            } catch (e) {
                boardAlert('Could not load the target board.');
                return;
            }
        }
        const res = await boardPostAction(
            'combine',
            { source_id: view.id, version: targetVersion, source_version: view.version },
            { projectId: view.project_id, boardId: targetId },
            lockToken
        );
        if (res && !res.stale && Array.isArray(res.left_behind) && res.left_behind.length) {
            const names = res.left_behind.map(function (x) { return typeof x === 'string' ? x : (x && x.title) || ''; }).filter(Boolean);
            if (names.length) {
                boardAlert('Combined. Kept the target\'s picks over: ' + names.join(', ') + '.');
            }
        }
    } finally {
        if (_boardWriteOwner === lockToken) {
            _boardWriteOwner = null;
        }
    }
}

function boardCloseMenu(overlay) {
    if (!overlay) return;
    const pop = overlay.querySelector('[data-board-menu-pop]');
    const btn = overlay.querySelector('[data-board-menu]');
    if (pop) pop.hidden = true;
    if (btn) btn.setAttribute('aria-expanded', 'false');
}

function boardSheetOverlay() {
    if (typeof document === 'undefined') return null;
    return document.querySelector('[data-board-sheet]');
}

function boardSyncCompareScroll(overlay) {
    if (!overlay || overlay.hidden) return;
    const stage = overlay.querySelector('[data-board-compare-stage]');
    const wrap = overlay.querySelector('[data-board-table-wrap]');
    if (!stage || !wrap) return;
    const overflow = wrap.scrollWidth - wrap.clientWidth;
    const hasOverflow = overflow > 2;
    const hasMoreRight = hasOverflow && wrap.scrollLeft < overflow - 2;
    stage.classList.toggle('has-more-right', hasMoreRight);
    const hint = overlay.querySelector('[data-board-scroll-hint]');
    if (hint) hint.hidden = !hasOverflow;
}

function boardSheetSetActive(index) {
    const overlay = boardSheetOverlay();
    if (!overlay) return;
    const screens = overlay.querySelectorAll('[data-board-screen]');
    if (!screens.length) return;
    const clamped = Math.max(0, Math.min(screens.length - 1, index));
    overlay.setAttribute('data-active-index', String(clamped));
    for (let i = 0; i < screens.length; i++) {
        screens[i].hidden = (i !== clamped);
    }
    const dots = overlay.querySelectorAll('[data-board-dot]');
    for (let i = 0; i < dots.length; i++) {
        const on = i === clamped;
        dots[i].classList.toggle('is-active', on);
        dots[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    const counter = overlay.querySelector('[data-board-counter]');
    if (counter) counter.textContent = (clamped + 1) + ' / ' + screens.length;
    const prev = overlay.querySelector('[data-board-prev]');
    const next = overlay.querySelector('[data-board-next]');
    if (prev) prev.disabled = clamped <= 0;
    if (next) next.disabled = clamped >= screens.length - 1;
    const body = overlay.querySelector('[data-board-body]');
    if (body) body.scrollTop = 0;
}

function closeBoardSheet(reason) {
    const overlay = boardSheetOverlay();
    if (!overlay || overlay.hidden) return;
    const st = (typeof window !== 'undefined' && window.history) ? window.history.state : null;
    const onLivePhoto = !!(st && _boardBoardToken
        && st.pwaOverlay === 'board-photo' && st.boardToken === _boardBoardToken);
    const onLiveBoard = !!(st && _boardBoardToken
        && st.pwaOverlay === 'board' && st.boardToken === _boardBoardToken);
    _boardSheetReqSeq += 1;
    _boardCurrentView = null;
    _boardWriteOwner = null;
    _boardViewerState = null;
    _boardViewerOpener = null;
    _boardPhotoToken = null;
    _boardBoardToken = null;
    const existingViewer = overlay.querySelector('[data-board-viewer]');
    if (existingViewer) existingViewer.remove();
    overlay.hidden = true;
    overlay.removeAttribute('data-open');
    overlay.removeAttribute('data-active-index');

    const opener = _boardSheetOpener;
    _boardSheetOpener = null;
    if (opener && opener.isConnected && !opener.closest('[hidden], [inert]') && typeof opener.focus === 'function') {
        try { opener.focus({ preventScroll: true }); } catch (e) { opener.focus(); }
    }

    if (!overlay.hasAttribute('data-board-embedded') && typeof window !== 'undefined' && window.history) {
        const hadBoardHash = !!parseBoardHash(window.location.hash);
        if (hadBoardHash && typeof window.history.replaceState === 'function') {
            window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
        }
        if (reason !== 'back') {
            if (onLivePhoto && typeof window.history.go === 'function') {
                window.history.go(-2);
            } else if (onLiveBoard && typeof window.history.back === 'function') {
                window.history.back();
            }
        }
    }
    overlay.dispatchEvent(new CustomEvent('chf-board-closed'));
}

function boardStateShellHtml(title, message, isLoading, embedded = false) {
    return '<div class="chf-board-chrome">'
        + '<div class="chf-board-header">'
        + '<div class="chf-board-header-copy">'
        + '<h2 class="chf-board-title">' + boardEscape(title) + '</h2>'
        + '</div>'
        + (embedded ? '' : '<button type="button" class="chf-board-close" data-board-close="1" aria-label="Close board" title="Close">&#10005;</button>')
        + '</div>'
        + '<div class="chf-board-body chf-board-state" role="status">'
        + (isLoading ? '<div class="chf-board-spinner" aria-hidden="true"></div>' : '')
        + '<p class="chf-board-state-text">' + boardEscape(message) + '</p>'
        + '</div>'
        + '<div class="chf-board-tray-slot" data-board-tray-slot="1"></div>'
        + '</div>';
}

async function openBoardSheet(projectId, boardId, opts) {
    const overlay = boardSheetOverlay();
    if (!overlay || !projectId || !boardId) return;
    const panel = overlay.querySelector('[data-board-panel]') || overlay;
    const embedded = overlay.hasAttribute('data-board-embedded') || !!opts?.embedded;
    const wasClosed = overlay.hidden;
    const seq = ++_boardSheetReqSeq;

    const fromHashChange = !!(opts && opts.fromHashChange) || _boardHashChangeActive;
    _boardHashChangeActive = false;

    if (wasClosed && !embedded) {
        _boardSheetOpener = (typeof document !== 'undefined' && document.activeElement
            && document.activeElement !== document.body && !overlay.contains(document.activeElement))
            ? document.activeElement : null;
        const token = _boardSheetSessionId + ':b:' + (++_boardSheetEntrySeq);
        _boardBoardToken = token;
        if (typeof window !== 'undefined' && window.history) {
            const hasDeepHash = !!parseBoardHash(window.location.hash);
            const cleanUrl = window.location.pathname + window.location.search;
            if (fromHashChange && hasDeepHash) {
                if (typeof window.history.replaceState === 'function') {
                    const baseState = (window.history.state && typeof window.history.state === 'object')
                        ? window.history.state : {};
                    window.history.replaceState(Object.assign({}, baseState, { pwaOverlay: 'board', boardToken: token }), '');
                }
            } else if (hasDeepHash && typeof window.history.pushState === 'function') {
                const hashUrl = cleanUrl + window.location.hash;
                if (typeof window.history.replaceState === 'function') {
                    window.history.replaceState(window.history.state, '', cleanUrl);
                }
                window.history.pushState({ pwaOverlay: 'board', boardToken: token }, '', hashUrl);
            } else if (typeof window.history.pushState === 'function') {
                window.history.pushState({ pwaOverlay: 'board', boardToken: token }, '');
            }
        }
    }

    overlay.hidden = false;
    overlay.setAttribute('data-open', 'true');
    overlay.setAttribute('data-active-index', '0');
    panel.innerHTML = boardStateShellHtml('Board', 'Loading board\u2026', true, embedded);
    if (!embedded && typeof panel.focus === 'function') panel.focus();

    const pid = encodeURIComponent(String(projectId));
    const bid = encodeURIComponent(String(boardId));
    const url = boardBase() + 'api/projects/' + pid + '/boards/' + bid;
    try {
        const res = await fetch(url);
        if (seq !== _boardSheetReqSeq || overlay.hidden) return;
        if (res.status === 404) {
            panel.innerHTML = boardStateShellHtml('Board', 'This board is no longer available.', false, embedded);
            return false;
        }
        if (!res.ok) {
            let detail = 'Could not load this board.';
            try {
                const err = await res.json();
                if (err && err.detail) detail = String(err.detail);
            } catch (e) { /* non-JSON error */ }
            if (seq !== _boardSheetReqSeq || overlay.hidden) return;
            panel.innerHTML = boardStateShellHtml('Board', detail, false, embedded);
            return false;
        }
        const view = await res.json();
        if (seq !== _boardSheetReqSeq || overlay.hidden) return;
        boardRenderView(view);
        if (!embedded && typeof panel.focus === 'function') panel.focus();
        return true;
    } catch (e) {
        if (seq !== _boardSheetReqSeq || overlay.hidden) return;
        panel.innerHTML = boardStateShellHtml('Board', 'Could not load this board.', false, embedded);
        return false;
    }
}

// Argyle borrows the same interactive board surface; no second board renderer.
function mountBoardCard(host, projectId, boardId, onEmpty) {
    const overlay = boardSheetOverlay();
    if (!overlay) { onEmpty?.(); return null; }
    if (!overlay.hidden && !overlay.hasAttribute('data-board-embedded')) closeBoardSheet();
    const panel = overlay.querySelector('[data-board-panel]') || overlay;
    const home = document.createComment('board home');
    const savedStyle = overlay.getAttribute('style'), panelStyle = panel.getAttribute('style');
    const role = panel.getAttribute('role'), modal = panel.getAttribute('aria-modal');
    const embedded = overlay.getAttribute('data-board-embedded');
    overlay.before(home);
    host.append(overlay);
    overlay.style.position = 'relative'; overlay.style.inset = 'auto'; overlay.style.zIndex = 'auto';
    overlay.style.background = 'transparent'; overlay.style.height = 'auto';
    overlay.style.padding = '0';
    panel.style.height = 'auto'; panel.style.maxHeight = 'none'; panel.style.width = '100%';
    panel.style.maxWidth = 'none';
    panel.setAttribute('role', 'region'); panel.removeAttribute('aria-modal');
    overlay.setAttribute('data-board-embedded', 'true');
    let cancelled = false;
    const closed = () => { if (!cancelled) onEmpty?.(); };
    overlay.addEventListener('chf-board-closed', closed);
    openBoardSheet(projectId, boardId, {embedded:true}).then(ok => {
        if (!cancelled && ok === false) { overlay.hidden = true; onEmpty?.(); }
    });
    return () => {
        if (cancelled) return;
        cancelled = true;
        overlay.removeEventListener('chf-board-closed', closed);
        closeBoardSheet();
        home.replaceWith(overlay);
        for (const [node, name, value] of [[overlay,'style',savedStyle], [panel,'style',panelStyle],
                [panel,'role',role], [panel,'aria-modal',modal], [overlay,'data-board-embedded',embedded]]) {
            if (value === null) node.removeAttribute(name); else node.setAttribute(name,value);
        }
    };
}

function boardSheetBindEvents() {
    if (typeof window === 'undefined' || typeof document === 'undefined') return;
    if (window.__chfBoardSheetBound) return;
    window.__chfBoardSheetBound = true;

    window.openBoardSheet = openBoardSheet;
    window.mountBoardCard = mountBoardCard;
    window.closeBoardSheet = closeBoardSheet;
    window.parseBoardHash = parseBoardHash;
    window.boardSheetHtml = boardSheetHtml;
    window.boardCompareHtml = boardCompareHtml;
    window.boardListHtml = boardListHtml;
    window.boardHeroHtml = boardHeroHtml;
    window.boardPollHtml = boardPollHtml;
    window.boardKeepToggleHtml = boardKeepToggleHtml;
    window.boardTrayHtml = boardTrayHtml;
    window.boardFindMoreHtml = boardFindMoreHtml;
    window.boardFindMoreConfirmText = boardFindMoreConfirmText;
    window.boardPhotoViewerHtml = boardPhotoViewerHtml;
    window.openBoardPhotoViewer = openBoardPhotoViewer;
    window.closeBoardPhotoViewer = closeBoardPhotoViewer;
    window.boardSheetSetActive = boardSheetSetActive;

    window.addEventListener('hashchange', function () {
        if (!parseBoardHash(window.location.hash)) return;
        _boardHashChangeActive = true;
        setTimeout(function () { _boardHashChangeActive = false; }, 0);
    }, true);

    window.addEventListener('chf-board-open', function (ev) {
        const d = ev && ev.detail;
        if (d && d.projectId && d.boardId) {
            openBoardSheet(d.projectId, d.boardId, { fromHashChange: !!d.fromHashChange });
        }
    });

    document.addEventListener('click', function (ev) {
        const overlay = boardSheetOverlay();
        if (!overlay || overlay.hidden) return;
        if (ev.target === overlay) {
            if (_boardViewerState) { closeBoardPhotoViewer(); return; }
            if (overlay.hasAttribute('data-board-embedded')) return;
            closeBoardSheet();
            return;
        }
        if (!overlay.contains(ev.target)) return;
        const viewerBackdrop = ev.target.closest('[data-board-viewer]');
        if (viewerBackdrop && ev.target === viewerBackdrop) {
            closeBoardPhotoViewer();
            return;
        }
        const viewerClose = ev.target.closest('[data-board-viewer-close]');
        if (viewerClose) { closeBoardPhotoViewer(); return; }
        const viewerPrev = ev.target.closest('[data-board-viewer-prev]');
        if (viewerPrev && !viewerPrev.disabled) { stepBoardPhotoViewer(-1); return; }
        const viewerNext = ev.target.closest('[data-board-viewer-next]');
        if (viewerNext && !viewerNext.disabled) { stepBoardPhotoViewer(1); return; }
        const trayOpen = ev.target.closest('[data-board-tray-open]');
        if (trayOpen) {
            const oid = trayOpen.getAttribute('data-option-id') || '';
            const iid = trayOpen.getAttribute('data-board-item-id') || '';
            if (oid && iid) openBoardPhotoViewer(oid, iid, trayOpen);
            return;
        }
        const photoOpen = ev.target.closest('[data-board-photo-open]');
        if (photoOpen) {
            const screenEl = photoOpen.closest('[data-board-screen]');
            const oid = photoOpen.getAttribute('data-option-id') || (screenEl && screenEl.getAttribute('data-option-id')) || '';
            const iid = photoOpen.getAttribute('data-board-item-id') || '';
            if (oid) openBoardPhotoViewer(oid, iid, photoOpen);
            return;
        }
        const closeBtn = ev.target.closest('[data-board-close]');
        if (closeBtn) { closeBoardSheet(); return; }
        const menuBtn = ev.target.closest('[data-board-menu]');
        if (menuBtn) {
            const pop = overlay.querySelector('[data-board-menu-pop]');
            if (pop) {
                const opening = pop.hidden;
                pop.hidden = !opening;
                menuBtn.setAttribute('aria-expanded', opening ? 'true' : 'false');
            }
            return;
        }
        if (!ev.target.closest('[data-board-menu-pop]')) {
            boardCloseMenu(overlay);
        }
        const openInside = ev.target.closest('[data-board-open]');
        if (openInside) {
            const pid = openInside.getAttribute('data-project-id');
            const bid = openInside.getAttribute('data-board-id');
            if (pid && bid) openBoardSheet(pid, bid);
            return;
        }
        const copyBtn = ev.target.closest('[data-board-copy]');
        if (copyBtn) {
            boardCloseMenu(overlay);
            if (_boardCurrentView) boardPostAction('copy', { version: _boardCurrentView.version });
            return;
        }
        const combineBtn = ev.target.closest('[data-board-combine]');
        if (combineBtn) {
            boardCloseMenu(overlay);
            boardHandleCombine(
                combineBtn.getAttribute('data-target-id'),
                combineBtn.getAttribute('data-target-title')
            );
            return;
        }
        const reactBtn = ev.target.closest('[data-board-react]');
        if (reactBtn) {
            if (!_boardCurrentView) return;
            const kind = reactBtn.getAttribute('data-board-react');
            const oid = reactBtn.getAttribute('data-option-id');
            const pressed = reactBtn.getAttribute('aria-pressed') === 'true';
            boardPostAction('react', {
                option_id: oid,
                reaction: pressed ? null : kind,
                version: _boardCurrentView.version,
            });
            return;
        }
        const keepBtn = ev.target.closest('[data-board-keep]');
        if (keepBtn) {
            if (!_boardCurrentView) return;
            const iid = keepBtn.getAttribute('data-board-item-id');
            const pressed = keepBtn.getAttribute('aria-pressed') === 'true';
            boardPostAction('keep', {
                item_id: iid,
                keep: !pressed,
                version: _boardCurrentView.version,
            });
            return;
        }
        const unkeepBtn = ev.target.closest('[data-board-unkeep]');
        if (unkeepBtn) {
            if (!_boardCurrentView) return;
            const iid = unkeepBtn.getAttribute('data-board-item-id');
            boardPostAction('keep', {
                item_id: iid,
                keep: false,
                version: _boardCurrentView.version,
            });
            return;
        }
        const restoreBtn = ev.target.closest('[data-board-restore]');
        if (restoreBtn) {
            if (!_boardCurrentView) return;
            const oid = restoreBtn.getAttribute('data-option-id');
            boardPostAction('restore', {
                option_id: oid,
                version: _boardCurrentView.version,
            });
            return;
        }
        const findMoreBtn = ev.target.closest('[data-board-find-more]');
        if (findMoreBtn && !findMoreBtn.disabled) {
            boardHandleFindMore({ note: '', anchorOptionId: null });
            return;
        }
        const findNoteBtn = ev.target.closest('[data-board-find-more-note]');
        if (findNoteBtn && !findNoteBtn.disabled) {
            if (!_boardCurrentView || !_boardCurrentView.search) return;
            const okText = _boardCurrentView.search.label || BOARD_COPY.SEARCH_LABELS.room;
            if (typeof window !== 'undefined' && typeof window.promptInput === 'function') {
                window.promptInput(BOARD_COPY.ADD_NOTE, boardPromptText('What should Argyle look for?'), {
                    placeholder: 'e.g. cheaper shoes, dress options',
                    okText: okText,
                }).then(function (val) {
                    if (val == null) return;
                    boardHandleFindMore({ note: String(val).trim(), anchorOptionId: null });
                });
            }
            return;
        }
        const moreLikeBtn = ev.target.closest('[data-board-more-like]');
        if (moreLikeBtn && !moreLikeBtn.disabled) {
            const oid = moreLikeBtn.getAttribute('data-option-id');
            boardHandleFindMore({ note: '', anchorOptionId: oid });
            return;
        }
        const trayBuyBtn = ev.target.closest('[data-board-tray-buy]');
        if (trayBuyBtn && !trayBuyBtn.disabled) {
            if (!_boardCurrentView) return;
            boardPostAction('buy', {
                option_id: null,
                items: boardKeptItemIds(_boardCurrentView),
                version: _boardCurrentView.version,
            });
            return;
        }
        const askBuyBtn = ev.target.closest('[data-board-ask-buy]');
        if (askBuyBtn && !askBuyBtn.disabled) {
            if (!_boardCurrentView) return;
            boardPostAction('ask-buy', {
                version: _boardCurrentView.version,
            });
            return;
        }
        const buyBtn = ev.target.closest('[data-board-buy]');
        if (buyBtn) {
            if (!_boardCurrentView) return;
            const oid = buyBtn.getAttribute('data-option-id');
            boardPostAction('buy', {
                option_id: oid,
                version: _boardCurrentView.version,
            });
            return;
        }
        const prevBtn = ev.target.closest('[data-board-prev]');
        if (prevBtn && !prevBtn.disabled) {
            const cur = parseInt(overlay.getAttribute('data-active-index') || '0', 10) || 0;
            boardSheetSetActive(cur - 1);
            return;
        }
        const nextBtn = ev.target.closest('[data-board-next]');
        if (nextBtn && !nextBtn.disabled) {
            const cur = parseInt(overlay.getAttribute('data-active-index') || '0', 10) || 0;
            boardSheetSetActive(cur + 1);
            return;
        }
        const dot = ev.target.closest('[data-board-dot]');
        if (dot) {
            const idx = parseInt(dot.getAttribute('data-board-dot') || '0', 10);
            if (!Number.isNaN(idx)) boardSheetSetActive(idx);
        }
    });

    window.addEventListener('popstate', function (ev) {
        const overlay = boardSheetOverlay();
        if (!overlay || overlay.hidden) return;
        if (overlay.hasAttribute('data-board-embedded')) return;
        const st = ev.state;
        if (!boardStateMatchesSheet(st)) {
            closeBoardSheet('back');
            return;
        }
        if (_boardViewerState && !boardStateMatchesPhoto(st)) {
            closeBoardPhotoViewer('back');
        }
    });

    document.addEventListener('scroll', function (ev) {
        if (!ev.target || !ev.target.hasAttribute || !ev.target.hasAttribute('data-board-table-wrap')) return;
        boardSyncCompareScroll(boardSheetOverlay());
    }, true);

    window.addEventListener('resize', function () {
        boardSyncCompareScroll(boardSheetOverlay());
    });

    document.addEventListener('keydown', function (ev) {
        const overlay = boardSheetOverlay();
        if (!overlay || overlay.hidden) return;
        // Inline cards share the page's tab order; only their photo viewer is modal.
        if (overlay.hasAttribute('data-board-embedded') && !_boardViewerState
            && (ev.key === 'Tab' || ev.key === 'Escape' || !overlay.contains(ev.target))) return;
        if (ev.key === 'Escape') {
            if (typeof window.chfPromptOpen === 'function' && window.chfPromptOpen()) return;
            if (document.querySelector('.pwa-prompt-overlay')) return;
            ev.preventDefault();
            ev.stopPropagation();
            if (_boardViewerState) {
                closeBoardPhotoViewer('escape');
            } else {
                closeBoardSheet('escape');
            }
            return;
        }
        if (ev.key === 'Tab') {
            const viewer = _boardViewerState ? overlay.querySelector('[data-board-viewer]') : null;
            const panel = viewer || overlay.querySelector('[data-board-panel]') || overlay;
            const list = Array.from(panel.querySelectorAll(
                'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
            )).filter(function (el) { return !el.closest('[hidden]'); });
            if (!list.length) {
                ev.preventDefault();
                if (typeof panel.focus === 'function') panel.focus();
                return;
            }
            const first = list[0];
            const last = list[list.length - 1];
            const active = document.activeElement;
            if (ev.shiftKey) {
                if (active === first || active === panel || !panel.contains(active)) {
                    ev.preventDefault();
                    last.focus();
                }
            } else if (active === last || !panel.contains(active)) {
                ev.preventDefault();
                first.focus();
            }
            return;
        }
        if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') {
            if (_boardViewerState) {
                ev.preventDefault();
                stepBoardPhotoViewer(ev.key === 'ArrowRight' ? 1 : -1);
                return;
            }
            const screens = overlay.querySelectorAll('[data-board-screen]');
            if (screens.length < 2) return;
            const cur = parseInt(overlay.getAttribute('data-active-index') || '0', 10) || 0;
            boardSheetSetActive(cur + (ev.key === 'ArrowRight' ? 1 : -1));
        }
    }, true);

    // Touch swipe between options on phone (horizontal-dominant gesture >= 48px).
    let swipeStart = null;
    document.addEventListener('touchstart', function (ev) {
        const overlay = boardSheetOverlay();
        if (!overlay || overlay.hidden || !ev.touches || ev.touches.length !== 1) return;
        if (!overlay.contains(ev.target)) return;
        if (ev.target.closest('.chf-board-table-wrap, .chf-board-tray-items')) return;
        swipeStart = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
    }, { passive: true });

    document.addEventListener('touchend', function (ev) {
        if (!swipeStart) return;
        const start = swipeStart;
        swipeStart = null;
        const overlay = boardSheetOverlay();
        if (!overlay || overlay.hidden || !ev.changedTouches || !ev.changedTouches.length) return;
        const t = ev.changedTouches[0];
        const dx = t.clientX - start.x;
        const dy = t.clientY - start.y;
        if (Math.abs(dx) < 48 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
        if (_boardViewerState) {
            stepBoardPhotoViewer(dx < 0 ? 1 : -1);
            return;
        }
        const screens = overlay.querySelectorAll('[data-board-screen]');
        if (screens.length < 2) return;
        const cur = parseInt(overlay.getAttribute('data-active-index') || '0', 10) || 0;
        boardSheetSetActive(cur + (dx < 0 ? 1 : -1));
    }, { passive: true });

    // Delegated capture-phase image error fallback: swaps any 404 image for a neutral placeholder tile.
    document.addEventListener('error', function (ev) {
        const img = ev.target;
        if (!img || img.tagName !== 'IMG' || !img.hasAttribute('data-board-img')) return;
        const host = img.parentElement;
        if (!host) return;
        const kind = img.getAttribute('data-board-img');
        const title = host.getAttribute('data-board-tile-title') || img.getAttribute('alt') || '';
        const store = img.getAttribute('data-board-store') || '';
        const compact = kind !== 'hero' && kind !== 'viewer';
        const useInitial = img.getAttribute('data-board-initial') === '1';
        if (host.hasAttribute('data-board-photo-open')) {
            host.removeAttribute('data-board-photo-open');
        }
        host.innerHTML = boardPlaceholderHtml(title, store, compact, useInitial);
    }, true);
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
    boardSheetBindEvents();
}
