/* Built cards Argyle composes on the fly (docs/design/argyle-home.md, piece 2).
 * Plain text only: every card string goes through textContent, never innerHTML. */

function pwaBuiltKeepable(card) {
    if (!card || !Array.isArray(card.sources) || !card.sources.length) return false;
    const parts = Array.isArray(card.parts) ? card.parts : [];
    for (const part of parts) {
        if (!part || typeof part !== 'object') continue;
        if (part.bind || part.each) return true;
        if (Array.isArray(part.rows) && part.rows.some(r => r && r.bind)) return true;
    }
    return false;
}

function pwaBuiltFormatAsOf(asOf, use24h) {
    if (!asOf) return '';
    if (typeof pwaClock === 'function') {
        const formatted = pwaClock(asOf, { use24h: !!use24h });
        if (formatted) return formatted;
    }
    const d = new Date(asOf);
    if (!Number.isFinite(d.getTime())) return '';
    const hour = use24h ? String(d.getHours()).padStart(2, '0') : (d.getHours() % 12 || 12);
    return `${hour}:${String(d.getMinutes()).padStart(2, '0')}`;
}

function pwaBuiltCardEl(card, opts) {
    const options = opts || {};
    const c = card && typeof card === 'object' ? card : {};
    const doc = (options.document) || document;
    const members = Array.isArray(options.members)
        ? options.members
        : (typeof membersData !== 'undefined' && Array.isArray(membersData) ? membersData : []);
    const memberById = id => members.find(m => m && m.id === id) || null;
    const prefix = typeof options.apiBase === 'string'
        ? options.apiBase
        : (typeof apiBase === 'string' ? apiBase : '');
    const authUrl = typeof options.authUrl === 'function'
        ? options.authUrl
        : (typeof window !== 'undefined' && typeof window.chfAuthUrl === 'function'
            ? window.chfAuthUrl
            : (u => u));
    const clock24h = options.use24h !== undefined
        ? !!options.use24h
        : (typeof use24h !== 'undefined' && !!use24h);
    const fetchFn = options.fetch || (typeof fetch === 'function' ? fetch : null);
    const safeIdRe = /^[A-Za-z0-9_.:\-]{1,120}$/;
    const boardIdRe = /^([0-9a-f]+):([0-9a-f]+):(lk_[0-9a-f]{10})$/;

    function el(tag, cls, text) {
        const node = doc.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined && text !== null) node.textContent = String(text);
        return node;
    }

    function safeColor(color) {
        if (typeof color !== 'string') return '';
        const trimmed = color.trim();
        if (/^#[0-9a-fA-F]{3,8}$/.test(trimmed)) return trimmed;
        if (/^(rgb|hsl)a?\([0-9.,%\s/]+\)$/.test(trimmed)) return trimmed;
        return '';
    }

    function contrastInk(hex) {
        const m = /^#([0-9a-f]{6})$/i.exec(hex || '');
        if (!m) return '#ffffff';
        const n = parseInt(m[1], 16);
        const lum = [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255]
            .map(v => (v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)))
            .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
        return lum > 0.36 ? '#1f1d2b' : '#ffffff';
    }

    function safeImageUrl(url) {
        if (typeof url !== 'string') return '';
        const trimmed = url.trim();
        if (!trimmed || /^\s*(javascript|data|vbscript):/i.test(trimmed)) return '';
        return trimmed;
    }

    function resolveImagePart(part) {
        const src = part.source;
        const id = typeof part.id === 'string' ? part.id.trim() : '';
        if (!id) return null;
        if (src === 'avatar') {
            const m = memberById(id);
            if (!m) return null;
            return { kind: 'avatar', member: m };
        }
        if (src === 'moment') {
            let url = null;
            if (typeof options.momentUrl === 'function') {
                url = options.momentUrl(id);
            } else if (safeIdRe.test(id)) {
                url = authUrl(prefix + 'api/moments/' + encodeURIComponent(id) + '/media');
            }
            const clean = safeImageUrl(url);
            return clean ? { kind: 'photo', url: clean } : null;
        }
        if (src === 'board') {
            let url = null;
            if (typeof options.boardUrl === 'function') {
                url = options.boardUrl(id);
            } else {
                const m = boardIdRe.exec(id);
                if (m) {
                    url = authUrl(prefix + 'api/projects/' + m[1] + '/boards/' + m[2] + '/image/' + m[3]);
                }
            }
            const clean = safeImageUrl(url);
            return clean ? { kind: 'photo', url: clean } : null;
        }
        return null;
    }

    async function runTick(ref, checked) {
        if (typeof options.onTick === 'function') {
            return await options.onTick(ref, checked);
        }
        if (!ref || !ref.kind || !ref.id) return false;
        if (ref.kind === 'chore') {
            if (!checked) return false;
            if (typeof window !== 'undefined' && typeof window.choreDone === 'function') {
                const res = await window.choreDone(ref.id);
                return res !== false;
            }
            return false;
        }
        if (ref.kind === 'task') {
            if (!checked) return false;
            if (typeof window !== 'undefined' && typeof window.completeHouseholdTask === 'function') {
                const res = await window.completeHouseholdTask(ref.id);
                return res !== false;
            }
            return false;
        }
        if (ref.kind === 'list_item') {
            if (typeof window !== 'undefined' && typeof window.houseCheckItem === 'function') {
                const res = await window.houseCheckItem(ref.id, checked);
                return res !== false;
            }
            return false;
        }
        return false;
    }

    async function runPropose(btn, buttonEl) {
        if (typeof options.onPropose === 'function') {
            return await options.onPropose(btn, buttonEl);
        }
        if (!fetchFn) {
            if (typeof options.onProposalRefusal === 'function') {
                options.onProposalRefusal("I can't reach Argyle right now.");
            }
            return;
        }
        buttonEl.disabled = true;
        try {
            const payload = {
                action_type: btn.action_type,
                summary: btn.summary,
                payload: btn.payload && typeof btn.payload === 'object' ? btn.payload : {},
            };
            if (btn.label) payload.label = btn.label;
            const res = await fetchFn(prefix + 'api/me/card_proposal', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                const msg = (data && data.detail) || 'Could not create that proposal.';
                if (typeof options.onProposalRefusal === 'function') options.onProposalRefusal(msg);
                else if (typeof window !== 'undefined' && typeof window.showGlobalAlert === 'function') {
                    window.showGlobalAlert(msg);
                }
                return;
            }
            if (data && data.card && typeof options.onProposalCard === 'function') {
                options.onProposalCard(data.card, data);
            }
        } catch (_) {
            const msg = "I can't reach Argyle right now.";
            if (typeof options.onProposalRefusal === 'function') options.onProposalRefusal(msg);
            else if (typeof window !== 'undefined' && typeof window.showGlobalAlert === 'function') {
                window.showGlobalAlert(msg);
            }
        } finally {
            if (buttonEl.isConnected) buttonEl.disabled = false;
        }
    }

    const article = el('article', 'ah-built-card');
    article.dataset.builtCard = '1';

    // Header
    const headerData = c.header && typeof c.header === 'object' ? c.header : {};
    const head = el('header', 'ah-bc-header');
    const headCopy = el('div', 'ah-bc-head-copy');
    if (headerData.label) {
        headCopy.append(el('p', 'ah-bc-kicker', headerData.label));
    }
    headCopy.append(el('h2', 'ah-bc-title', headerData.title || 'Card'));
    if (headerData.line) {
        headCopy.append(el('p', 'ah-bc-line', headerData.line));
    }
    head.append(headCopy);

    if (typeof options.onKeep === 'function' && pwaBuiltKeepable(c)) {
        const keepBtn = el('button', 'ah-bc-keep-btn', options.kept ? 'Kept' : 'Keep');
        keepBtn.type = 'button';
        keepBtn.setAttribute('aria-pressed', options.kept ? 'true' : 'false');
        if (options.kept) {
            keepBtn.classList.add('is-kept');
            keepBtn.disabled = true;
        }
        keepBtn.addEventListener('click', async () => {
            if (keepBtn.disabled) return;
            keepBtn.disabled = true;
            try {
                const ok = await options.onKeep(c, keepBtn);
                if (ok) {
                    keepBtn.textContent = 'Kept';
                    keepBtn.classList.add('is-kept');
                    keepBtn.setAttribute('aria-pressed', 'true');
                    keepBtn.disabled = true;
                } else {
                    keepBtn.disabled = false;
                }
            } catch (_) {
                keepBtn.disabled = false;
            }
        });
        head.append(keepBtn);
    }
    article.append(head);

    // Parts
    const partsWrap = el('div', 'ah-bc-parts');
    const parts = Array.isArray(c.parts) ? c.parts : [];
    for (const part of parts) {
        if (!part || typeof part !== 'object') continue;
        if (part.type === 'number') {
            const sec = el('div', 'ah-bc-part ah-bc-number');
            sec.dataset.partType = 'number';
            sec.append(el('div', 'ah-bc-number-val', part.value != null ? part.value : '—'));
            if (part.caption) sec.append(el('p', 'ah-bc-number-cap', part.caption));
            partsWrap.append(sec);
        } else if (part.type === 'facts') {
            const rows = Array.isArray(part.rows) ? part.rows : [];
            if (!rows.length) continue;
            const sec = el('div', 'ah-bc-part ah-bc-facts');
            sec.dataset.partType = 'facts';
            for (const row of rows) {
                if (!row || typeof row !== 'object') continue;
                const rowEl = el('div', 'ah-bc-fact-row');
                const m = row.member ? memberById(row.member) : null;
                const col = m ? safeColor(m.color_code) : '';
                if (row.member) rowEl.dataset.member = String(row.member);
                if (col) {
                    rowEl.style.setProperty('--bc-member-color', col);
                    const bar = el('span', 'ah-bc-member-bar');
                    bar.setAttribute('aria-hidden', 'true');
                    bar.style.background = col;
                    rowEl.append(bar);
                }
                rowEl.append(el('span', 'ah-bc-fact-label', row.label != null ? row.label : ''));
                rowEl.append(el('span', 'ah-bc-fact-value', row.value != null ? row.value : ''));
                sec.append(rowEl);
            }
            partsWrap.append(sec);
        } else if (part.type === 'list') {
            const items = Array.isArray(part.items) ? part.items : [];
            if (!items.length) continue;
            const sec = el('div', 'ah-bc-part ah-bc-list');
            sec.dataset.partType = 'list';
            for (const item of items) {
                if (!item || typeof item !== 'object') continue;
                const ref = item.ref && typeof item.ref === 'object' && item.ref.kind && item.ref.id ? item.ref : null;
                if (ref) {
                    const rowEl = el('label', 'ah-bc-list-row has-ref');
                    rowEl.dataset.refKind = String(ref.kind);
                    rowEl.dataset.refId = String(ref.id);
                    const box = el('input', 'ah-bc-tick');
                    box.type = 'checkbox';
                    box.dataset.refKind = String(ref.kind);
                    box.dataset.refId = String(ref.id);
                    const textEl = el('span', 'ah-bc-list-text', item.text != null ? item.text : '');
                    box.addEventListener('change', async () => {
                        const want = box.checked;
                        box.disabled = true;
                        let ok = false;
                        try {
                            ok = await runTick(ref, want);
                        } catch (_) {
                            ok = false;
                        }
                        if (ok) {
                            rowEl.classList.toggle('is-done', want);
                            if (ref.kind === 'list_item') {
                                box.disabled = false;
                            } else {
                                // Chores and household tasks are one-way done ticks.
                                box.checked = true;
                                box.disabled = true;
                            }
                        } else {
                            box.checked = !want;
                            rowEl.classList.toggle('is-done', box.checked);
                            box.disabled = false;
                        }
                    });
                    rowEl.append(box, textEl);
                    sec.append(rowEl);
                } else {
                    const rowEl = el('div', 'ah-bc-list-row');
                    const dot = el('span', 'ah-bc-list-bullet');
                    dot.setAttribute('aria-hidden', 'true');
                    const textEl = el('span', 'ah-bc-list-text', item.text != null ? item.text : '');
                    rowEl.append(dot, textEl);
                    sec.append(rowEl);
                }
            }
            partsWrap.append(sec);
        } else if (part.type === 'times') {
            const rows = Array.isArray(part.rows) ? part.rows : [];
            if (!rows.length) continue;
            const sec = el('div', 'ah-bc-part ah-bc-times');
            sec.dataset.partType = 'times';
            for (const row of rows) {
                if (!row || typeof row !== 'object') continue;
                const rowEl = el('div', 'ah-bc-time-row');
                rowEl.append(el('span', 'ah-bc-time-col', row.time != null ? row.time : ''));
                rowEl.append(el('span', 'ah-bc-time-title', row.title != null ? row.title : ''));
                sec.append(rowEl);
            }
            partsWrap.append(sec);
        } else if (part.type === 'people') {
            const ids = Array.isArray(part.members) ? part.members : [];
            if (!ids.length) continue;
            const sec = el('div', 'ah-bc-part ah-bc-people');
            sec.dataset.partType = 'people';
            for (const mid of ids) {
                const m = memberById(mid);
                const chip = el('span', 'ah-bc-person-chip');
                chip.dataset.member = String(mid);
                const av = el('span', 'ah-bc-person-av');
                av.setAttribute('aria-hidden', 'true');
                const col = m ? safeColor(m.color_code) : '';
                if (col) {
                    av.style.background = col;
                    av.style.color = contrastInk(col);
                }
                const imgUrl = m ? safeImageUrl(m.image) : '';
                if (imgUrl) {
                    const img = doc.createElement('img');
                    img.src = imgUrl;
                    img.alt = '';
                    img.className = 'ah-bc-person-img';
                    av.append(img);
                } else {
                    const display = (m && (m.avatar || (m.name || '').charAt(0).toUpperCase())) || String(mid).charAt(0).toUpperCase();
                    av.textContent = display;
                }
                const nameEl = el('span', 'ah-bc-person-name', (m && m.name) || String(mid));
                chip.append(av, nameEl);
                sec.append(chip);
            }
            partsWrap.append(sec);
        } else if (part.type === 'image') {
            const resolved = resolveImagePart(part);
            if (!resolved) continue;
            const sec = el('div', 'ah-bc-part ah-bc-image');
            sec.dataset.partType = 'image';
            sec.dataset.imageSource = String(part.source);
            if (resolved.kind === 'avatar') {
                sec.classList.add('is-avatar');
                const m = resolved.member;
                const av = el('span', 'ah-bc-image-av');
                av.setAttribute('aria-hidden', 'true');
                const col = safeColor(m.color_code);
                if (col) {
                    av.style.background = col;
                    av.style.color = contrastInk(col);
                }
                const imgUrl = safeImageUrl(m.image);
                if (imgUrl) {
                    const img = doc.createElement('img');
                    img.src = imgUrl;
                    img.alt = '';
                    img.className = 'ah-bc-person-img';
                    av.append(img);
                } else {
                    av.textContent = m.avatar || (m.name || '?').charAt(0).toUpperCase();
                }
                sec.append(av, el('span', 'ah-bc-image-name', m.name || m.id || ''));
            } else {
                const img = doc.createElement('img');
                img.className = 'ah-bc-photo';
                img.src = resolved.url;
                img.alt = '';
                img.loading = 'lazy';
                img.decoding = 'async';
                img.addEventListener('error', () => sec.remove());
                sec.append(img);
            }
            partsWrap.append(sec);
        } else if (part.type === 'note') {
            if (!part.text) continue;
            const sec = el('div', 'ah-bc-part ah-bc-note');
            sec.dataset.partType = 'note';
            sec.append(el('p', 'ah-bc-note-text', part.text));
            partsWrap.append(sec);
        }
    }
    article.append(partsWrap);

    // Buttons
    const buttons = Array.isArray(c.buttons) ? c.buttons : [];
    if (buttons.length) {
        const btnRow = el('div', 'ah-bc-buttons');
        buttons.forEach((b, idx) => {
            if (!b || typeof b !== 'object' || !b.kind) return;
            const isPrimary = b.kind === 'propose' || (idx === 0 && !buttons.some(x => x && x.kind === 'propose'));
            const btnEl = el('button', 'ah-bc-btn' + (isPrimary ? ' is-primary' : ''), b.label || 'Open');
            btnEl.type = 'button';
            btnEl.dataset.buttonKind = String(b.kind);
            btnEl.addEventListener('click', () => {
                if (b.kind === 'open_card') {
                    if (typeof options.onOpenCard === 'function') options.onOpenCard(b.card, b.params || {});
                    else if (typeof window !== 'undefined' && window.PwaHome && typeof window.PwaHome.showCard === 'function') {
                        window.PwaHome.showCard(b.card, b.params || {});
                    }
                } else if (b.kind === 'open_screen') {
                    if (typeof options.onOpenScreen === 'function') options.onOpenScreen(b.screen);
                    else if (typeof window !== 'undefined' && window.PwaHome && typeof window.PwaHome.openFullApp === 'function') {
                        window.PwaHome.openFullApp(b.screen);
                    } else if (typeof window !== 'undefined' && typeof window.setView === 'function') {
                        window.setView(b.screen);
                    }
                } else if (b.kind === 'reply') {
                    if (typeof options.onReply === 'function') options.onReply(b.text);
                    else if (typeof window !== 'undefined' && window.PwaHome && typeof window.PwaHome.ask === 'function') {
                        window.PwaHome.ask(b.text);
                    }
                } else if (b.kind === 'propose') {
                    void runPropose(b, btnEl);
                }
            });
            btnRow.append(btnEl);
        });
        if (btnRow.childNodes.length) article.append(btnRow);
    }

    // Footer ("as of 4:12")
    const asOfText = pwaBuiltFormatAsOf(c.as_of, clock24h);
    if (asOfText) {
        const foot = el('footer', 'ah-bc-footer');
        foot.append(el('p', 'ah-bc-asof', `as of ${asOfText}`));
        article.append(foot);
    }

    return article;
}

/* Shared standalone proposal-slot helpers for Argyle home and Messages inline Show.
 * Standalone proposals made via api/me/card_proposal have no channel, so neither
 * refreshThread() nor PwaHome.pull() redraws them after Approve/Dismiss. */
function pwaBuiltProposalSlot(propCard, opts) {
    const options = opts || {};
    const doc = options.document || document;
    const render = typeof options.renderCard === 'function'
        ? options.renderCard
        : (typeof window !== 'undefined' && typeof window.renderCard === 'function' ? window.renderCard : null);
    const slot = doc.createElement('div');
    slot.className = 'ah-built-proposal-slot';
    const pid = propCard && propCard.proposal_id ? String(propCard.proposal_id) : '';
    if (pid) slot.dataset.builtProposalId = pid;
    slot.innerHTML = render ? render(propCard) : '';
    return slot;
}

function pwaBuiltUpdateProposalSlots(proposalId, res, opts) {
    const pid = proposalId != null ? String(proposalId) : '';
    if (!pid) return false;
    const options = opts || {};
    const doc = options.document || document;
    const render = typeof options.renderCard === 'function'
        ? options.renderCard
        : (typeof window !== 'undefined' && typeof window.renderCard === 'function' ? window.renderCard : null);
    const candidates = Array.isArray(options.slots)
        ? options.slots
        : Array.from(doc.querySelectorAll('[data-built-proposal-id]'));
    const slots = candidates.filter(el => el && el.isConnected && el.dataset && el.dataset.builtProposalId === pid);
    if (!slots.length) return false;

    const isError = !res || res.status === 'error';
    for (const slot of slots) {
        if (!slot.isConnected) continue;
        if (isError) {
            let errEl = slot.querySelector('.ah-proposal-error');
            if (!errEl) {
                errEl = doc.createElement('p');
                errEl.className = 'ah-proposal-error';
                errEl.setAttribute('role', 'status');
                slot.append(errEl);
            }
            errEl.textContent = String((res && res.message) || 'Action failed');
            continue;
        }
        if (res.card && typeof res.card === 'object' && render) {
            slot.innerHTML = render(res.card);
        } else {
            const line = doc.createElement('p');
            line.className = 'ah-proposal-outcome';
            line.setAttribute('role', 'status');
            line.textContent = String(res.message || 'Done.');
            slot.replaceChildren(line);
        }
    }
    return true;
}

/* Shared beat-offer helpers for Argyle home and Messages compact cards
 * (docs/design/argyle-home.md, piece 3; services/card_talk.py). */
const _pwaOfferInFlight = new Set();
const _pwaOfferListeners = [];
const _pwaOfferClientErrors = new Map();

function pwaOnCardOfferOutcome(listener) {
    if (typeof listener === 'function' && !_pwaOfferListeners.includes(listener)) {
        _pwaOfferListeners.push(listener);
    }
}

function pwaCardOfferState(offer, messageId) {
    if (!offer || typeof offer !== 'object') return null;
    const outcome = offer.outcome;
    if (outcome && typeof outcome === 'object' && typeof outcome.status === 'string' && outcome.status.trim()) {
        const raw = outcome.status.trim().toLowerCase();
        const status = raw === 'pending' || raw === 'error' ? raw : 'done';
        const fallback = status === 'error' ? "Couldn't do that."
            : status === 'pending' ? 'Waiting on a reply.' : 'Done.';
        const msg = typeof outcome.message === 'string' && outcome.message.trim()
            ? outcome.message.trim() : fallback;
        return { kind: 'outcome', status, message: msg };
    }
    const id = messageId != null ? String(messageId).trim() : '';
    if (id && _pwaOfferClientErrors.has(id)) {
        const err = _pwaOfferClientErrors.get(id);
        return { kind: 'outcome', status: 'error', message: err.message };
    }
    if (typeof offer.label === 'string' && offer.label.trim()) {
        return { kind: 'button', label: offer.label.trim() };
    }
    return null;
}

function pwaCardOfferRenderInto(slot, offer, messageId, opts) {
    if (!slot) return false;
    const options = opts || {};
    const doc = options.document || slot.ownerDocument || document;
    const id = messageId != null ? String(messageId).trim() : '';
    const state = pwaCardOfferState(offer, id);
    slot.dataset.offerSlot = '1';
    if (id) slot.dataset.offerMsgId = id;
    else delete slot.dataset.offerMsgId;

    if (!state) {
        slot.replaceChildren();
        slot.hidden = true;
        return false;
    }
    if (state.kind === 'outcome') {
        const p = doc.createElement('p');
        p.className = 'ah-offer-outcome is-' + state.status + (state.status === 'error' ? ' pwa-warning' : '');
        p.setAttribute('role', 'status');
        p.textContent = state.message;
        slot.replaceChildren(p);
        slot.hidden = false;
        return true;
    }
    if (!id) {
        slot.replaceChildren();
        slot.hidden = true;
        return false;
    }
    const busy = _pwaOfferInFlight.has(id);
    const btn = doc.createElement('button');
    btn.type = 'button';
    btn.className = 'ah-offer-btn';
    btn.dataset.offerMsgId = id;
    btn.dataset.offerLabel = state.label;
    btn.disabled = busy;
    btn.textContent = busy ? 'Working…' : state.label;
    if (options.inlineClick) {
        btn.dataset.offerDelegated = '1';
    } else {
        btn.addEventListener('click', () => {
            void pwaRunCardOffer(id, offer, slot, options);
        });
    }
    slot.replaceChildren(btn);
    slot.hidden = false;
    return true;
}

function pwaCardOfferSlotEl(offer, messageId, opts) {
    const options = opts || {};
    const doc = options.document || document;
    const slot = doc.createElement('div');
    slot.className = 'ah-offer-slot';
    if (!pwaCardOfferRenderInto(slot, offer, messageId, options)) return null;
    return slot;
}

function pwaCardOfferHtml(offer, messageId, opts) {
    if (typeof document === 'undefined') return '';
    const slot = pwaCardOfferSlotEl(offer, messageId, Object.assign({}, opts || {}, { inlineClick: true }));
    return slot ? slot.outerHTML : '';
}

async function pwaRunCardOffer(messageId, offer, slot, opts) {
    const id = messageId != null ? String(messageId).trim() : '';
    if (!id || _pwaOfferInFlight.has(id)) return null;
    const options = opts || {};
    const doc = options.document || (slot && slot.ownerDocument) || document;
    const fetchFn = options.fetch || (typeof fetch === 'function' ? fetch : null);
    const prefix = typeof options.apiBase === 'string'
        ? options.apiBase
        : (typeof apiBase === 'string' ? apiBase : '');
    const initialBtn = slot ? slot.querySelector('.ah-offer-btn') : null;
    const label = (offer && typeof offer.label === 'string' && offer.label.trim())
        || (initialBtn && initialBtn.dataset.offerLabel)
        || (initialBtn && initialBtn.textContent)
        || 'Confirm';

    const matchingSlots = () => {
        const list = Array.from(doc.querySelectorAll('[data-offer-slot="1"]'))
            .filter(el => el.dataset && el.dataset.offerMsgId === id);
        if (slot && !list.includes(slot)) list.push(slot);
        return list;
    };

    if (_pwaOfferClientErrors.has(id)) {
        const errOutcome = _pwaOfferClientErrors.get(id);
        const errOffer = Object.assign({}, offer || {}, { outcome: errOutcome });
        for (const s of matchingSlots()) {
            pwaCardOfferRenderInto(s, errOffer, id, { document: doc });
        }
        return { ok: false, error: errOutcome.message, outcome: errOutcome, clientError: true };
    }

    if (!fetchFn) return null;

    _pwaOfferInFlight.add(id);
    for (const s of matchingSlots()) {
        const b = s.querySelector('.ah-offer-btn');
        if (b) {
            b.disabled = true;
            b.textContent = 'Working…';
        }
    }

    let res;
    try {
        res = await fetchFn(prefix + 'api/me/card_offer', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message_id: id }),
        });
    } catch (_) {
        _pwaOfferInFlight.delete(id);
        for (const s of matchingSlots()) {
            const b = s.querySelector('.ah-offer-btn');
            if (b) {
                b.disabled = false;
                b.textContent = b.dataset.offerLabel || label;
            }
        }
        return null;
    }

    const data = await res.json().catch(() => ({}));
    _pwaOfferInFlight.delete(id);

    if (!res.ok) {
        const errText = (data && typeof data.detail === 'string' && data.detail.trim())
            ? data.detail.trim()
            : "Couldn't do that.";
        const errOutcome = { status: 'error', message: errText };
        _pwaOfferClientErrors.set(id, errOutcome);
        const errOffer = Object.assign({}, offer || {}, { outcome: errOutcome });
        for (const s of matchingSlots()) {
            pwaCardOfferRenderInto(s, errOffer, id, { document: doc });
        }
        const errResult = { ok: false, status: res.status, error: errText, outcome: errOutcome, clientError: true };
        if (typeof options.onOutcome === 'function') {
            try { options.onOutcome(errResult, errOffer); } catch (_) { /* ignore */ }
        }
        for (const fn of _pwaOfferListeners.slice()) {
            try { fn(id, errResult, errOffer); } catch (_) { /* ignore */ }
        }
        return errResult;
    }

    _pwaOfferClientErrors.delete(id);
    const outcome = (data && data.outcome && typeof data.outcome === 'object')
        ? data.outcome
        : (data && data.card && data.card.offer && data.card.offer.outcome)
            || { status: 'done', message: 'Done.' };
    const resolvedOffer = Object.assign({}, offer || {}, (data && data.card && data.card.offer) || {}, { outcome });
    for (const s of matchingSlots()) {
        pwaCardOfferRenderInto(s, resolvedOffer, id, { document: doc });
    }
    if (typeof options.onOutcome === 'function') {
        try { options.onOutcome(data, resolvedOffer); } catch (_) { /* ignore */ }
    }
    for (const fn of _pwaOfferListeners.slice()) {
        try { fn(id, data, resolvedOffer); } catch (_) { /* ignore */ }
    }
    return data;
}

function pwaTapCardOffer(button) {
    if (!button || button.disabled) return;
    const id = button.dataset.offerMsgId || '';
    const slot = button.closest('[data-offer-slot="1"]');
    const label = button.dataset.offerLabel || button.textContent || '';
    void pwaRunCardOffer(id, { label }, slot, {});
}

if (typeof document !== 'undefined' && !document.__pwaCardOfferDelegated) {
    document.__pwaCardOfferDelegated = true;
    document.addEventListener('click', event => {
        const btn = event.target && event.target.closest
            ? event.target.closest('[data-offer-slot="1"] .ah-offer-btn[data-offer-delegated="1"]')
            : null;
        if (btn) pwaTapCardOffer(btn);
    });
}
