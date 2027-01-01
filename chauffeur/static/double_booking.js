// One question and one answer path on every schedule surface.
window.DoubleBooking = (() => {
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,
    c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const leg = id => String(id || '').replace(/_(dropoff|pickup)$/, '');
  const root = id => leg(id).split('_unrolled_')[0];
  // Tile membership is separate from the occurrence that owns a record.
  const mergedTileId = event => root(typeof event === 'object' ? event.id : event);
  function recordEventId(event, record) {
    const ids = (record.options || []).map(o => o.event_id), own = leg(event.id);
    if (ids.includes(own)) return own;
    return ids.includes(event.original_event_id) ? event.original_event_id : null;
  }
  function recordsFor(data, eventId) {
    data = data || {};
    const event = typeof eventId === 'object' ? eventId
      : (data.events || []).find(e => e.id === eventId);
    const id = event ? event.id : eventId;
    const records = data.double_bookings || [];
    // Resolve own occurrence then original separately for each record.
    // A string-only leg can still refer to a record on its unsplit parent.
    const occurrence = event || {id, original_event_id: root(id)};
    const matched = records.filter(r => recordEventId(occurrence, r) !== null);
    if (matched.length) return matched;
    if (leg(id) !== root(id)) return [];
    return records.filter(r => (r.options || []).some(o => root(o.event_id) === root(id)));
  }
  function panelHtml(record, {canAnswer = false} = {}) {
    const r = record, options = r.options || [], name = esc(r.person_name);
    const button = (action, label, id = '') => canAnswer
      ? `<button type="button" data-db-action="${action}" data-event-id="${esc(id)}" class="text-xs font-bold px-3 py-1.5 rounded-lg bg-blue-600 text-white disabled:opacity-50">${label}</button>` : '';
    let body;
    if (r.state === 'settled') {
      const picked = options.find(o => o.event_id === r.picked);
      const dropped = options.filter(o => (r.not_going || []).includes(o.event_id));
      body = `<p>${name} is going to ${esc(picked && picked.title)}${dropped.length ? ', not ' + dropped.map(o => esc(o.title)).join(', ') : ''}.</p>${button('undo', 'Undo')}`;
    } else {
      const day = new Date(r.date + 'T12:00:00').toLocaleDateString('en-US', {weekday:'long'});
      body = `<p>Which one is ${name} going to on ${esc(day)}?</p><div class="flex flex-wrap gap-2">`
        + options.map(o => {
          const time = new Date(o.start).toLocaleTimeString('en-US', {hour:'numeric', minute:'2-digit'});
          const label = `${esc(o.title)} · ${esc(time)}`;
          return canAnswer ? button('choose', 'Going to ' + label, o.event_id) : `<span>${label}</span>`;
        }).join(canAnswer ? '' : '<span>or</span>') + '</div>';
      if ((r.assumed || []).length) {
        const attending = options.filter(o => !r.assumed.includes(o.event_id));
        body += `<p>For now ${name} is down for ${attending.map(o => esc(o.title)).join(', ')}.</p>`;
      }
    }
    return `<section data-db-key="${esc(r.key)}" data-can-answer="${!!canAnswer}" class="rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 mb-4 space-y-3" aria-live="polite"><h4 class="font-bold text-amber-400">Double-booked</h4>${body}${canAnswer && r.state !== 'settled' ? `<p class="text-xs text-gray-400">Only ${name}, only this day. Drivers are planned again. If a drive today or tomorrow changes, the usual notice goes out.</p>` : ''}</section>`;
  }
  async function undoRecord(record, {base = '', headers = {}, onChange} = {}) {
    const res = await fetch(`${base}api/double-bookings/${encodeURIComponent(record.key)}/undo`, {
      method:'POST', headers:{'Content-Type':'application/json', ...(typeof headers === 'function' ? headers() : headers)}, body:'{}'
    });
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail || 'Could not save the answer.');
    if (out.message && window.showGlobalAlert) showGlobalAlert(out.message);
    if (onChange) await onChange(out.record);
    return out.record;
  }
  function bind(el, {data, base = '', headers = {}, onChange} = {}) {
    if (!el) return;
    const pending = new Set();
    el.onclick = async e => {
      const b = e.target.closest('[data-db-action]');
      if (!b || !el.contains(b)) return;
      const panel = b.closest('[data-db-key]');
      if (!panel || panel.dataset.canAnswer !== 'true' || pending.has(panel)) return;
      pending.add(panel);
      const buttons = Array.from(panel.querySelectorAll('button'));
      buttons.forEach(btn => { btn.disabled = true; });
      let record;
      const tell = msg => { if (window.showGlobalAlert) window.showGlobalAlert(msg); };
      try {
        const res = await fetch(`${base}api/double-bookings/${encodeURIComponent(panel.dataset.dbKey)}/${b.dataset.dbAction === 'undo' ? 'undo' : 'choose'}`, {
          method:'POST', headers:{'Content-Type':'application/json', ...(typeof headers === 'function' ? headers() : headers)},
          body:JSON.stringify(b.dataset.dbAction === 'undo' ? {} : {event_id:b.dataset.eventId})
        });
        const out = await res.json();
        if (!res.ok) throw new Error(out.detail || 'Could not save the answer.');
        record = out.record;
        if (data && Array.isArray(data.double_bookings)) {
          const i = data.double_bookings.findIndex(r => r.key === record.key);
          if (i >= 0) data.double_bookings[i] = record;
        }
        panel.outerHTML = panelHtml(record, {canAnswer:true});
        if (out.message) tell(out.message);
      } catch (err) { tell(err.message); }
      finally { pending.delete(panel); buttons.forEach(btn => { btn.disabled = false; }); }
      if (record && onChange) await onChange(record);
    };
  }
  function notGoing(ev, data) {
    return (ev.not_going || []).map(id => ((data || {}).passengers || []).find(p => String(p.id) === String(id)))
      .filter(Boolean).map(p => p.name);
  }
  // One tile for several per-person copies is off only when every copy is off.
  // The unsplit original stays in the payload beside its copies and says nothing.
  function tileAttendance(events) {
    const copies = events.filter(e => String(e.id).includes('_unrolled_'));
    const own = copies.length ? copies : events;
    const not_going = [...new Set(own.flatMap(e => e.not_going || []))];
    const nobodyGoing = not_going.length > 0 && own.every(e => e.optional_decision === 'skip');
    return {not_going, nobodyGoing, optional_decision: nobodyGoing ? 'skip' : null};
  }
  function explainsUnassigned(ev, data) {
    const covered = new Set();
    for (const field of ['assignments', 'ghost_assignments', 'assist_assignments']) {
      Object.entries(data[field] || {}).forEach(([id, value]) => { if (value && value !== 'unassigned') covered.add(id); });
    }
    const legs = {};
    (data.events || []).forEach(e => {
      if (['dropoff', 'pickup'].includes(e.event_type) && e.original_event_id)
        (legs[e.original_event_id] ||= []).push(e.id);
    });
    Object.entries(legs).forEach(([id, ids]) => { if (ids.every(i => covered.has(i))) covered.add(id); });
    const explained = new Set();
    (data.double_bookings || []).forEach(r => {
      const id = recordEventId(ev, r);
      if (id === null) return;
      if (r.state === 'settled' && (r.not_going || []).includes(id)) {
        explained.add(String(r.person_id));
        return;
      }
      if (r.state !== 'open') return;
      const option = r.options.find(o => o.event_id === id);
      if (option && (option.conflicts_with || []).some(id => covered.has(id)
          && !(r.assumed || []).includes(id) && !(r.not_going || []).includes(id))) explained.add(String(r.person_id));
    });
    const people = new Set((ev.calendar_ids || []).map(String));
    (data.passengers || []).forEach(p => {
      if ((p.calendar_ids || []).some(id => people.has(String(id)))) {
        (p.calendar_ids || []).forEach(id => people.delete(String(id))); people.add(String(p.id));
      }
    });
    return people.size > 0 && [...people].every(id => explained.has(id));
  }
  function canAnswer(role) {
    const q = new URLSearchParams(window.location.search);
    return ['parent', 'adult'].includes(role) && q.get('panel') !== 'true' && q.get('kiosk') !== 'true';
  }
  function pageRole(data) {
    const session = window.chfAdminSession && window.chfAdminSession();
    if (session) return session.role || ((data || {}).members || []).find(m => m.id === session.id)?.role || 'parent';
    const id = window.chfPersonId && window.chfPersonId();
    return ((data || {}).members || []).find(m => m.id === id)?.role;
  }
  return {escape:esc, recordEventId, mergedTileId, recordsFor, panelHtml, bind, notGoing, tileAttendance, canAnswer, pageRole, explainsUnassigned, undoRecord};
})();
