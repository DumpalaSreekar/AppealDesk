/* AppealDesk front end: inbox, memory switch, playbook, draft, outcome capture. */

const state = {
  status: null,
  denials: [],
  stats: null,
  currentId: null,
  memoryOn: true,
  draft: null,
  draftError: null,
  loadToken: 0,
  busy: false,
};

const $ = (id) => document.getElementById(id);

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
}

function money(n) {
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(Number(n) || 0);
}

async function fetchJSON(url, opts) {
  const res = await fetch(url, opts);
  let json = null;
  try { json = await res.json(); } catch (err) { /* empty body */ }
  if (!res.ok) {
    const detail = json && json.detail ? (typeof json.detail === 'string' ? json.detail : 'Invalid request.') : ('Request failed (' + res.status + ').');
    throw new Error(detail);
  }
  return json;
}

function current() {
  return state.denials.find((d) => d.id === state.currentId) || null;
}

/* ---------- toast ---------- */
let toastTimer = null;
function showToast(message, isError) {
  const el = $('toast');
  if (!el) return;
  el.textContent = message;
  el.className = 'toast show' + (isError ? ' error' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = 'toast'; }, 4200);
}

/* ---------- chrome ---------- */
function renderChrome() {
  const s = state.status;
  if (!s) return;
  $('clinic-line').textContent = s.clinic.name + ' · ' + s.clinic.city;

  const mp = $('memory-pill');
  if (s.memory_error) {
    mp.className = 'pill pill-warn';
    mp.innerHTML = '<span class="dot"></span><span>Memory error</span>';
    mp.title = s.memory_error;
  } else if (s.memory_mode === 'hindsight') {
    mp.className = 'pill pill-live';
    mp.innerHTML = '<span class="dot"></span><span>Hindsight Cloud · live</span>';
    mp.title = 'Bank: ' + s.bank_id;
  } else {
    mp.className = 'pill pill-local';
    mp.innerHTML = '<span class="dot"></span><span>Memory · local fallback</span>';
    mp.title = 'Add a Hindsight Cloud key to .env to use Hindsight.';
  }

  const model = String(s.model || '');
  const shortModel = model.includes('/') ? model.split('/').pop() : model;
  $('llm-pill').textContent = s.llm_mode === 'groq' ? 'Groq · ' + shortModel : 'Template writer';
}

/* ---------- inbox + stats ---------- */
function badge(status) {
  if (status === 'paid') return '<span class="badge badge-paid">Paid</span>';
  if (status === 'rejected') return '<span class="badge badge-rejected">Rejected</span>';
  return '<span class="badge badge-open">Open</span>';
}

function renderInbox() {
  const list = $('denial-list');
  list.innerHTML = state.denials.map((d) => {
    const selected = d.id === state.currentId ? ' is-selected' : '';
    const resolved = d.status !== 'open' ? ' is-resolved' : '';
    return '<button type="button" class="denial-card' + selected + resolved + '" data-id="' + esc(d.id) + '">' +
      '<div class="dc-top"><span class="dc-patient">' + esc(d.patient) + '</span>' + badge(d.status) + '</div>' +
      '<div class="dc-payer">' + esc(d.payer) + '</div>' +
      '<div class="dc-reason">' + esc(d.reason_short) + '</div>' +
      '<div class="dc-bottom"><span class="dc-claim">' + esc(d.claim_no) + '</span><span class="dc-amount">' + esc(d.billed_display) + '</span></div>' +
      '</button>';
  }).join('');
  list.querySelectorAll('.denial-card').forEach((btn) => {
    btn.addEventListener('click', () => selectDenial(btn.dataset.id));
  });
}

function renderStats() {
  const s = state.stats || { won: 0, lost: 0, recovered_display: '₹0' };
  $('stat-won').textContent = s.won;
  $('stat-lost').textContent = s.lost;
  $('stat-recovered').textContent = s.recovered_display || money(s.recovered);
  const open = state.denials.filter((d) => d.status === 'open').length;
  $('inbox-count').textContent = open + ' open · ' + state.denials.length + ' total';
}

/* ---------- work column ---------- */
function denialHead(d) {
  return '<section class="denial-head">' +
    '<div class="dh-top"><span class="eyebrow">' + (d.status === 'open' ? 'Step 2 · Denied claim' : 'Step 2 · Resolved claim') + '</span>' + badge(d.status) + '</div>' +
    '<h1 class="dh-title">' + esc(d.patient) + ' <span class="dh-amount">' + esc(d.billed_display) + '</span></h1>' +
    '<p class="dh-meta">' + esc(d.payer) + ' · ' + esc(d.service) + ' · Claim ' + esc(d.claim_no) + ' · Denied ' + esc(d.denied_display) + '</p>' +
    '<p class="dh-quote"><span>Payer\'s note</span>“' + esc(d.denial_text) + '”</p>' +
    '</section>';
}

function agentBar() {
  const on = state.memoryOn;
  return '<div class="agent-bar ' + (on ? 'on' : 'off') + '">' +
    '<div class="ab-text">' +
      '<div class="eyebrow">Hindsight memory</div>' +
      '<div class="ab-title">' + (on ? 'On — the agent recalls past appeals' : 'Off — the agent sees no past appeals') + '</div>' +
      '<div class="ab-sub">' + (on ? 'It reads this clinic’s appeal history before it writes.' : 'It writes from the denial text only. Same model, no memory.') + '</div>' +
    '</div>' +
    '<button type="button" class="switch" id="mem-switch" role="switch" aria-checked="' + (on ? 'true' : 'false') + '" aria-label="Use Hindsight memory">' +
      '<span class="knob"></span>' +
    '</button>' +
    '</div>';
}

function caseDots(memories) {
  return memories.map((m) => {
    const won = m.outcome === 'paid';
    return '<span class="case-dot ' + (won ? 'win' : 'loss') + '" title="' + esc(m.case_id + ' · ' + (won ? 'paid ' + m.paid_display : 'rejected')) + '"></span>';
  }).join('');
}

function playbookCard(pb, memories) {
  if (!pb || pb.cases === 0) {
    return '<section class="card playbook-card">' +
      '<div class="card-top"><span class="eyebrow accent">Playbook from memory</span><span class="mini-tag live">0 past appeals recalled</span></div>' +
      '<h3>' + esc(pb ? pb.payer : '') + ' <span class="sep">·</span> ' + esc(pb ? pb.reason : '') + '</h3>' +
      '<p class="pb-empty">No earlier appeal was found for this payer and reason. The agent has nothing to learn from here, so it falls back to a fresh approach and marks it as unproven.</p>' +
      '</section>';
  }

  const winning = pb.winning.map((a) =>
    '<div class="play-item">' +
      '<div class="pi-head"><span class="pi-title">' + esc(a.label) + '</span><span class="pi-score">' + a.wins + ' paid · ' + a.losses + ' lost</span></div>' +
      '<div class="pi-detail">' + esc(a.detail) + '</div>' +
    '</div>'
  ).join('') || '<p class="pb-empty">No winning approach on record yet.</p>';

  const docs = pb.docs.length
    ? pb.docs.map((doc) =>
        '<span class="doc-chip' + (doc.essential ? '' : ' soft') + '">' + (doc.essential ? '✓ ' : '') + esc(doc.label) +
        '<em>in ' + doc.in_wins + ' of ' + doc.of + ' paid</em></span>'
      ).join('')
    : '<p class="pb-empty">No proven document list yet.</p>';

  const dead = pb.dead_ends.length
    ? '<div class="pb-dead"><div class="pb-label">Dead ends — do not repeat</div><div class="dead-list">' +
        pb.dead_ends.map((a) => '<span class="dead-item"><b>' + esc(a.label) + '</b><em>' + a.losses + ' lost, 0 paid</em></span>').join('') +
      '</div></div>'
    : '';

  const fallback = pb.fallback_used
    ? '<div class="fallback-note">No paid appeal is on record for this payer and reason. The agent marks its main argument as a fresh approach, not a proven one.</div>'
    : '';

  return '<section class="card playbook-card">' +
    '<div class="card-top"><span class="eyebrow accent">Playbook from memory</span><span class="mini-tag live">' + pb.cases + ' past appeal' + (pb.cases === 1 ? '' : 's') + ' recalled</span></div>' +
    '<h3>' + esc(pb.payer) + ' <span class="sep">·</span> ' + esc(pb.reason) + '</h3>' +
    '<div class="record-row">' +
      '<div class="record-big"><b>' + pb.wins + ' of ' + pb.cases + '</b><span>earlier appeals paid</span></div>' +
      '<div class="case-dots" aria-hidden="true">' + caseDots(memories) + '</div>' +
      '<div class="record-rate">' + pb.win_rate + '%<span>win rate so far</span></div>' +
    '</div>' +
    '<div class="pb-grid">' +
      '<div class="pb-block"><div class="pb-label">What wins</div>' + winning + '</div>' +
      '<div class="pb-block"><div class="pb-label">' + (pb.fallback_used ? 'Enclose (new approach)' : 'Attach these') + '</div><div class="doc-row">' + docs + '</div></div>' +
    '</div>' +
    dead +
    fallback +
    '</section>';
}

function draftCard(draft) {
  const plan = draft.plan;
  const model = String((state.status && state.status.model) || '');
  const shortModel = model.includes('/') ? model.split('/').pop() : model;
  const writerLabel = draft.writer === 'groq' ? 'Written by ' + esc(shortModel) : 'Built-in template';
  const approachLabel = plan.generic ? 'Approach' : (plan.is_fallback ? 'Fresh approach (unproven)' : 'Main argument');
  const docs = plan.docs.map((doc) => '<span class="doc-chip">' + esc(doc) + '</span>').join('');

  return '<section class="card draft-card">' +
    '<div class="card-top"><span class="eyebrow">Appeal draft</span><span class="mini-tag">' + writerLabel + '</span></div>' +
    '<div class="plan-strip">' +
      '<div class="ps-main"><span class="ps-label">' + approachLabel + '</span><b>' + esc(plan.argument_label) + '</b></div>' +
      '<div class="ps-docs"><span class="ps-label">Enclose</span><div class="doc-row">' + docs + '</div></div>' +
    '</div>' +
    '<div class="letter" id="letter-text">' + esc(draft.letter) + '</div>' +
    (draft.writer_note ? '<div class="writer-note">' + esc(draft.writer_note) + '</div>' : '') +
    '<div class="draft-actions"><button type="button" class="btn ghost" id="copy-btn">Copy letter</button></div>' +
    (!draft.memory_on ? '<p class="hint">This draft uses only the denial text. Turn memory on to see the playbook and to record the payer’s reply.</p>' : '') +
    '</section>';
}

function outcomeCard(d) {
  return '<section class="outcome-card">' +
    '<div><div class="eyebrow accent">Close the loop</div><h4>Did the payer respond?</h4>' +
    '<p>Save the real result. It goes into memory, and the playbook changes for the next denial.</p></div>' +
    '<div class="outcome-actions">' +
      '<button type="button" class="btn paid" data-outcome="paid">Mark as paid · ' + esc(d.billed_display) + '</button>' +
      '<button type="button" class="btn rejected" data-outcome="rejected">Mark as rejected</button>' +
    '</div>' +
    '</section>';
}

function resolvedBanner(d) {
  const o = d.outcome || {};
  const paid = d.status === 'paid';
  const label = paid ? 'Paid ' + money(o.paid_amount != null ? o.paid_amount : d.billed_amount) : 'Rejected';
  return '<div class="resolved-banner ' + (paid ? 'paid' : 'rejected') + '">' +
    '<b>Recorded: ' + esc(label) + '. Saved to memory.</b>' +
    '<span>This result is recalled next time, so the playbook learns from it.</span>' +
    '</div>';
}

function renderWork(loading) {
  const d = current();
  const col = $('work-col');
  if (!d) { col.innerHTML = ''; return; }

  let html = denialHead(d) + agentBar();

  if (loading) {
    html += '<div class="card loading-card"><span class="spinner"></span><div><b>' +
      (state.memoryOn ? 'Recalling past appeals and writing the draft…' : 'Writing a draft with memory off…') +
      '</b><span>' + (state.memoryOn ? 'Hindsight recall, playbook, then the letter.' : 'No recall. The model sees only the denial.') + '</span></div></div>';
    col.innerHTML = html;
    bindWork();
    return;
  }

  if (state.draftError) {
    html += '<div class="card error-card"><b>Could not finish the draft</b><p>' + esc(state.draftError) + '</p>' +
      '<button type="button" class="btn ghost" id="retry-btn">Try again</button></div>';
    col.innerHTML = html;
    bindWork();
    return;
  }

  const draft = state.draft;
  if (!draft) { col.innerHTML = html; bindWork(); return; }

  if (draft.memory_on) {
    html += playbookCard(draft.playbook, draft.memories);
    html += draftCard(draft);
    if (d.status === 'open') {
      html += outcomeCard(d);
    } else {
      html += resolvedBanner(d);
    }
  } else {
    html += draftCard(draft);
    if (d.status !== 'open') {
      html += resolvedBanner(d);
    } else {
      html += '<div class="outcome-card"><div><div class="eyebrow accent">Close the loop</div><h4>Memory is off</h4>' +
        '<p>Turn memory on to see the playbook and to record the payer’s reply. Results are saved to memory with the argument that was used.</p></div></div>';
    }
  }

  col.innerHTML = html;
  bindWork();
}

function bindWork() {
  const sw = $('mem-switch');
  if (sw) sw.addEventListener('click', () => { state.memoryOn = !state.memoryOn; loadDraft(); });
  const copy = $('copy-btn');
  if (copy) copy.addEventListener('click', copyLetter);
  const retry = $('retry-btn');
  if (retry) retry.addEventListener('click', () => loadDraft());
  document.querySelectorAll('[data-outcome]').forEach((btn) => {
    btn.addEventListener('click', () => markOutcome(btn.dataset.outcome, btn));
  });
}

/* ---------- memory panel ---------- */
function memoryPanelShell(inner) {
  return '<div class="mp-head"><span class="eyebrow">Step 3 · Memory</span><span class="mini-tag live">' + esc(memoryLabel()) + '</span></div>' + inner;
}

function memoryLabel() {
  if (state.draft && state.draft.memory_mode) {
    return state.draft.memory_mode === 'hindsight' ? 'Hindsight Cloud' : 'Local fallback';
  }
  return state.status && state.status.memory_mode === 'hindsight' ? 'Hindsight Cloud' : 'Local fallback';
}

function renderMemoryPanel() {
  const panel = $('memory-panel');
  const s = state.status;
  if (!s) { panel.innerHTML = ''; return; }

  if (!state.draft) {
    const msg = state.draftError
      ? 'The draft failed, so no memories were read.'
      : (state.memoryOn ? 'Recalling memories for this denial…' : 'Waiting for the draft…');
    panel.innerHTML = memoryPanelShell('<div class="mp-loading"><span class="spinner"></span><span>' + esc(msg) + '</span></div>');
    return;
  }

  const draft = state.draft;

  if (!draft.memory_on) {
    panel.innerHTML = memoryPanelShell(
      '<div class="mp-empty">' +
        '<div class="mp-empty-mark">∅</div>' +
        '<h3>No memories recalled</h3>' +
        '<p>Memory is off. The agent cannot see the ' + s.past_appeals + ' past appeals in this clinic’s bank.</p>' +
        '<p class="mp-hint">Turn memory on to watch it recall similar cases and build a playbook.</p>' +
      '</div>'
    );
    return;
  }

  const tags = (draft.recall_tags || []).map((t) => '<code class="tag">' + esc(t) + '</code>').join('');
  const cards = draft.memories.map((m) => {
    const paid = m.outcome === 'paid';
    const badgeHtml = paid
      ? '<span class="badge badge-paid">Paid ' + esc(m.paid_display) + '</span>'
      : '<span class="badge badge-rejected">Rejected</span>';
    let fact = (m.facts && m.facts[0]) ? String(m.facts[0]).trim() : '';
    if (fact.length > 190) fact = fact.slice(0, 187).trimEnd() + '…';
    return '<article class="mem-card">' +
      '<div class="mc-top"><span class="mc-id">' + esc(m.case_id) + '</span>' + badgeHtml + '</div>' +
      '<div class="mc-service">' + esc(m.service) + ' · ' + esc(m.appeal_date_display) + '</div>' +
      '<div class="mc-arg">' + esc(m.argument_label) + '</div>' +
      (fact ? '<p class="mc-fact">“' + esc(fact) + '”</p>' : '') +
      '<div class="mc-foot">' + (m.source === 'live' ? 'Recorded in this session' : 'Past appeal') + '</div>' +
      '</article>';
  }).join('');

  const list = draft.memories.length
    ? '<div class="mp-count"><b>' + draft.memories.length + '</b> past appeal' + (draft.memories.length === 1 ? '' : 's') + ' recalled and used</div><div class="mem-list">' + cards + '</div>'
    : '<div class="mp-empty small"><div class="mp-empty-mark">∅</div><h3>No match in memory</h3>' +
      '<p>The bank has ' + s.past_appeals + ' past appeals, but none for this payer and reason. The agent uses a fresh approach and marks it as unproven.</p></div>';

  const foot = draft.memory_mode === 'hindsight'
    ? 'Read from and written to this clinic’s own bank in Hindsight Cloud (' + esc(s.bank_id) + ').'
    : 'Local fallback memory is on. Add a Hindsight Cloud key in .env to run this same flow on Hindsight.';

  panel.innerHTML = memoryPanelShell(
    '<div class="mp-bank"><span>Bank</span><code>' + esc(s.bank_id) + '</code></div>' +
    '<div class="mp-query"><span class="mp-q-label">Hindsight recall</span><p>' + esc(draft.recall_query) + '</p><div class="tag-row">' + tags + '</div></div>' +
    list +
    '<div class="mp-foot">' + foot + '</div>'
  );
}

/* ---------- actions ---------- */
function selectDenial(id) {
  if (state.currentId === id) return;
  state.currentId = id;
  renderInbox();
  loadDraft();
}

async function loadDraft() {
  const d = current();
  if (!d) return;
  const token = ++state.loadToken;
  state.draft = null;
  state.draftError = null;
  renderWork(true);
  renderMemoryPanel();
  try {
    const result = await fetchJSON('/api/denials/' + encodeURIComponent(d.id) + '/draft', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ memory: state.memoryOn }),
    });
    if (token !== state.loadToken) return;
    state.draft = result;
    state.draftError = null;
    renderWork(false);
    renderMemoryPanel();
    if (result.writer_note) showToast(result.writer_note);
  } catch (err) {
    if (token !== state.loadToken) return;
    state.draft = null;
    state.draftError = err.message || 'Request failed.';
    renderWork(false);
    renderMemoryPanel();
  }
}

async function copyLetter() {
  if (!state.draft) return;
  try {
    await navigator.clipboard.writeText(state.draft.letter);
    showToast('Letter copied to the clipboard.');
  } catch (err) {
    showToast('Could not copy. Select the letter text and copy it by hand.', true);
  }
}

async function markOutcome(result, btn) {
  if (state.busy) return;
  state.busy = true;
  const buttons = document.querySelectorAll('[data-outcome]');
  buttons.forEach((b) => { b.disabled = true; });
  if (btn) btn.textContent = result === 'paid' ? 'Saving to memory…' : 'Saving…';
  try {
    const res = await fetchJSON('/api/denials/' + encodeURIComponent(state.currentId) + '/outcome', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ result }),
    });
    const fresh = await fetchJSON('/api/denials');
    state.denials = fresh.denials;
    state.stats = fresh.stats;
    state.memoryOn = true;
    renderInbox();
    renderStats();
    showToast(result === 'paid'
      ? 'Paid ' + money(res.denial.outcome.paid_amount) + ' saved to memory. Watch the playbook change.'
      : 'Rejection saved to memory. The playbook now counts it.');
    await loadDraft();
  } catch (err) {
    showToast(err.message || 'Could not save the result.', true);
    buttons.forEach((b) => { b.disabled = false; });
  } finally {
    state.busy = false;
  }
}

async function resetDemo() {
  if (!window.confirm('Reset the demo? This clears recorded results and reloads all past appeals into memory.')) return;
  const btn = $('reset-btn');
  btn.disabled = true;
  try {
    await fetchJSON('/api/reset', { method: 'POST' });
    state.memoryOn = true;
    state.currentId = null;
    await init(false);
    showToast('Demo reset. All past appeals are back in memory.');
  } catch (err) {
    showToast(err.message || 'Reset failed.', true);
  } finally {
    btn.disabled = false;
  }
}

/* ---------- guide + help ---------- */
const GUIDE_KEY = 'appealdesk-guide-hidden';

function applyGuide() {
  let hidden = false;
  try { hidden = window.localStorage.getItem(GUIDE_KEY) === '1'; } catch (err) { hidden = false; }
  $('guide').hidden = hidden;
  $('guide-compact').hidden = !hidden;
}

function setGuideHidden(hidden) {
  try {
    if (hidden) window.localStorage.setItem(GUIDE_KEY, '1');
    else window.localStorage.removeItem(GUIDE_KEY);
  } catch (err) { /* storage blocked: just toggle for this visit */ }
  $('guide').hidden = hidden;
  $('guide-compact').hidden = !hidden;
}

function openHelp() {
  $('help-modal').hidden = false;
  $('help-close').focus();
}

function closeHelp() {
  $('help-modal').hidden = true;
  $('guide-btn').focus();
}

$('guide-hide').addEventListener('click', () => setGuideHidden(true));
$('guide-show').addEventListener('click', () => setGuideHidden(false));
$('guide-btn').addEventListener('click', openHelp);
$('help-close').addEventListener('click', closeHelp);
$('help-modal').addEventListener('click', (event) => {
  if (event.target === $('help-modal')) closeHelp();
});
document.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return;
  if (!$('help-modal').hidden) closeHelp();
  else if (!$('add-modal').hidden) closeAdd();
});

/* ---------- add a denial note ---------- */
function openAdd() {
  $('add-error').hidden = true;
  $('add-error').textContent = '';
  $('add-modal').hidden = false;
  $('add-note').focus();
}

function closeAdd() {
  $('add-modal').hidden = true;
  $('add-denial-btn').focus();
}

async function submitAdd(event) {
  event.preventDefault();
  const errEl = $('add-error');
  errEl.hidden = true;
  const note = $('add-note').value.trim();
  if (note.length < 12) {
    errEl.textContent = "Paste the payer's denial note first.";
    errEl.hidden = false;
    $('add-note').focus();
    return;
  }
  const body = {
    note,
    payer_key: $('add-payer').value,
    reason_key: $('add-reason').value,
    patient: $('add-patient').value.trim(),
    service: $('add-service').value.trim(),
  };
  const amountRaw = $('add-amount').value.trim();
  if (amountRaw !== '') body.billed_amount = Math.round(Number(amountRaw));
  const btn = $('add-submit');
  const oldLabel = btn.textContent;
  btn.disabled = true;
  btn.textContent = 'Reading the note…';
  try {
    const res = await fetchJSON('/api/denials', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const fresh = await fetchJSON('/api/denials');
    state.denials = fresh.denials;
    state.stats = fresh.stats;
    state.currentId = res.denial.id;
    renderInbox();
    renderStats();
    $('add-form').reset();
    $('add-modal').hidden = true;
    showToast('Added ' + res.denial.patient + '. Reason ' + (res.auto_detected ? 'read from the note: ' : 'set to: ') + res.reason + '.');
    await loadDraft();
  } catch (err) {
    errEl.textContent = err.message || 'Could not add the denial.';
    errEl.hidden = false;
  } finally {
    btn.disabled = false;
    btn.textContent = oldLabel;
  }
}

$('add-denial-btn').addEventListener('click', openAdd);
$('add-close').addEventListener('click', closeAdd);
$('add-cancel').addEventListener('click', closeAdd);
$('add-modal').addEventListener('click', (event) => {
  if (event.target === $('add-modal')) closeAdd();
});
$('add-form').addEventListener('submit', submitAdd);

/* ---------- boot ---------- */
function renderFatal(message) {
  $('work-col').innerHTML = '<div class="card error-card"><b>The app could not start</b><p>' + esc(message) + '</p>' +
    '<button type="button" class="btn ghost" onclick="location.reload()">Reload</button></div>';
  $('denial-list').innerHTML = '';
  $('memory-panel').innerHTML = '';
}

async function init(firstLoad) {
  try {
    const out = await Promise.all([fetchJSON('/api/status'), fetchJSON('/api/denials')]);
    state.status = out[0];
    state.denials = out[1].denials;
    state.stats = out[1].stats;
    if (firstLoad || !state.currentId) {
      const open = state.denials.find((d) => d.status === 'open') || state.denials[0];
      state.currentId = open ? open.id : null;
    }
    renderChrome();
    renderInbox();
    renderStats();
    await loadDraft();
  } catch (err) {
    renderFatal(err.message || 'The server did not answer.');
  }
}

$('reset-btn').addEventListener('click', resetDemo);
applyGuide();
init(true);
