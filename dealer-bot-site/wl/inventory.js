// Inventory feed import (read-only copy): upload a CSV / XML file or give a feed URL, confirm the column mapping, see the preview and
// the error rows, then import the valid rows for THIS store only. Dealer Bot never changes live prices or writes anything back.
import { $, $$, esc, fmtTime, api, tag } from '/wl/common.js?v=2';

const MAXF = 5 * 1024 * 1024;
const money = v => v === null || v === undefined ? '<span class="src">not listed</span>' : '$' + Number(v).toLocaleString('en-US', { maximumFractionDigits: 0 });
const num = v => v === null || v === undefined ? '—' : Number(v).toLocaleString('en-US');

export function inventoryUI(el, o) {
  // o: { tid, demo, toast, onImported(summary), current }
  const st = { src: null, mapping: null, res: null, mode: 'file' };
  const label = o.demo ? 'DEMO' : 'ACTUAL';
  el.innerHTML = `<div class="colorbox" data-testid="invimport">
    <h3>Inventory feed import ${tag(label === 'DEMO' ? 'DEMO DATA' : 'ACTUAL')} <span class="autobadge">Read-only</span></h3>
    <p class="sub">${o.demo ? 'DEMO walkthrough on the fictional Example Motors store: load the DEMO sample file (fictional units, with a few rows that have deliberate mistakes). Nothing is saved.'
      : 'Upload your inventory export (CSV or XML) or give your feed URL. Confirm which column is which, check the error rows, then import. Stored for your store only.'}</p>
    <div class="note ok">Dealer Bot never changes live prices and never writes back to your website, feed, DMS or inventory tools. This is a read-only copy.</div>
    <div class="seg" role="group" aria-label="Source"><button type="button" data-m="file" aria-pressed="true">Upload a file</button><button type="button" data-m="url" aria-pressed="false">Feed URL</button></div>
    <div id="ivFile" class="mt"><div class="drop" id="ivDrop"><b>Drop a CSV or XML file here</b><span class="src">or</span>
      <div class="row mt"><label class="btn" for="ivInput">Choose file…</label><input type="file" id="ivInput" accept=".csv,.tsv,.txt,.xml,text/csv,text/xml,application/xml" class="hide">
      ${o.demo ? '<button class="btn accent" type="button" id="ivSample">Load the DEMO sample file</button><a class="btn" href="/wl/samples/example-motors-demo-feed.csv" download>Download the sample</a>' : ''}</div>
      <div class="src mt">CSV (comma, tab, pipe or semicolon) or XML with one record per vehicle. Up to 5 MB / 5,000 vehicles.</div></div></div>
    <div id="ivUrl" class="mt hide">${o.demo ? '<div class="note">The DEMO store cannot read feed URLs. Create your store to read your own feed.</div>' : ''}
      <label class="f" for="ivFeed">Feed URL (CSV or XML)</label><div class="row"><input type="url" id="ivFeed" maxlength="500" placeholder="https://…/inventory.csv"${o.demo ? ' disabled' : ''}><button class="btn accent" type="button" id="ivRead"${o.demo ? ' disabled' : ''}>Read feed</button></div>
      <div class="src">Public addresses only (private / internal IPs are refused). 10 s timeout, 8 MB cap. Read only when you press the button.</div></div>
    <div id="ivOut" aria-live="polite"></div></div>
    <div id="ivCur"></div>`;
  const out = $('#ivOut', el);
  $$('.seg button', el).forEach(b => b.addEventListener('click', () => { st.mode = b.dataset.m; $$('.seg button', el).forEach(x => x.setAttribute('aria-pressed', x === b)); $('#ivFile', el).classList.toggle('hide', st.mode !== 'file'); $('#ivUrl', el).classList.toggle('hide', st.mode !== 'url'); }));
  const takeFile = async f => {
    if (!f) return; if (f.size > MAXF) return o.toast && o.toast('File is larger than 5 MB.', false);
    st.src = { text: await f.text(), file_name: f.name }; st.mapping = null; preview();
  };
  $('#ivInput', el).addEventListener('change', e => takeFile(e.target.files[0]));
  const drop = $('#ivDrop', el);
  ['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('on'); }));
  ['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('on'); }));
  drop.addEventListener('drop', e => takeFile(e.dataTransfer.files[0]));
  if ($('#ivSample', el)) $('#ivSample', el).addEventListener('click', async () => {
    const r = await fetch('/wl/samples/example-motors-demo-feed.csv', { cache: 'no-store' }); st.src = { text: await r.text(), file_name: 'example-motors-demo-feed.csv (DEMO sample)' }; st.mapping = null; preview();
  });
  if (!o.demo) $('#ivRead', el).addEventListener('click', () => { st.src = { feed_url: $('#ivFeed', el).value.trim() }; st.mapping = null; preview(); });

  async function preview() {
    out.innerHTML = '<div class="note"><span class="spin"></span> Reading and checking every row…</div>';
    try { st.res = await api(`/api/wl/t/${o.tid}/inventory/preview`, { tid: o.tid, method: 'POST', body: { ...st.src, mapping: st.mapping } }); st.mapping = { ...st.res.mapping }; render(); }
    catch (e) { out.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  }
  function render() {
    const r = st.res, miss = new Set(r.missing_required), first = r.sample[0] || {};
    const srcTxt = r.source.kind === 'feed_url' ? 'feed ' + r.source.url : 'file ' + r.source.name;
    out.innerHTML = `<div class="kpis"><div class="kpi"><div class="v">${num(r.total_rows)}</div><div class="l">Rows in ${esc(r.format)}</div></div>
        <div class="kpi good"><div class="v" data-testid="iv-valid">${r.missing_required.length ? '—' : num(r.valid_rows)}</div><div class="l">Valid, ready to import</div></div>
        <div class="kpi bad"><div class="v" data-testid="iv-errors">${r.error_rows === null ? '—' : num(r.error_rows)}</div><div class="l">Error rows (not imported)</div></div>
        <div class="kpi warn"><div class="v">${r.warning_rows === null || r.warning_rows === undefined ? '—' : num(r.warning_rows)}</div><div class="l">Rows with warnings</div></div></div>
      <div class="src">Source: ${esc(srcTxt)} · ${tag(r.label === 'DEMO' ? 'DEMO DATA' : 'ACTUAL')} ${r.demo_note ? esc(r.demo_note) : 'Values exactly as they appear in your file.'}</div>
      <h3 class="mt2">Map your columns</h3><p class="sub">Dealer Bot matched columns by name. Check each one; fields marked * are required.</p>
      <div class="mapgrid">${r.fields.map(f => { const cur = st.mapping[f.key], auto = cur && cur === r.suggested[f.key];
        return `<div class="mf${f.required ? ' req' : ''}${miss.has(f.key) ? ' miss' : ''}"><div class="lab"><span>${esc(f.label)}</span>${auto ? '<span class="auto">AUTO-MATCHED</span>' : cur ? '<span class="auto">SET BY YOU</span>' : ''}</div>
          <select data-f="${esc(f.key)}" aria-label="Column for ${esc(f.label)}"><option value="">— not in file —</option>${r.columns.map(c => `<option${c === cur ? ' selected' : ''}>${esc(c)}</option>`).join('')}</select>
          <div class="src mono">${cur ? 'e.g. ' + esc(String(first[cur] || '').slice(0, 40) || '(blank)') : miss.has(f.key) ? 'required: pick a column' : ''}</div></div>`; }).join('')}</div>
      ${r.missing_required.length ? `<div class="note warn">Map the required field(s) first: ${esc(r.missing_required.join(', '))}.</div>` : `
      <h3 class="mt2">Preview <span class="src">(first ${Math.min(25, r.valid_rows)} of ${num(r.valid_rows)} valid rows)</span></h3>
      <div class="tablewrap"><table data-testid="iv-preview"><thead><tr><th>Row</th><th>VIN</th><th>Stock #</th><th>Year</th><th>Make</th><th>Model</th><th>Trim</th><th>Price</th><th>Miles</th><th>Status</th></tr></thead>
        <tbody>${r.preview.map(u => `<tr><td>${u.row}</td><td class="mono">${esc(u.vin)}</td><td>${esc(u.stock_number || '—')}</td><td>${u.year}</td><td>${esc(u.make)}</td><td>${esc(u.model)}</td><td>${esc(u.trim || '—')}</td><td>${money(u.price)}</td><td>${num(u.miles)}</td><td>${esc(u.status || '—')}</td></tr>`).join('') || '<tr><td colspan="10">No valid rows.</td></tr>'}</tbody></table></div>
      <h3 class="mt2">Error rows <span class="src">(${num(r.error_rows)} not imported: fix them in your file and re-upload)</span></h3>
      ${r.errors.length ? `<div class="tablewrap"><table data-testid="iv-errors-table"><thead><tr><th>Row</th><th>VIN</th><th>Problem</th><th>Values in the file</th></tr></thead><tbody>
        ${r.errors.map(e => `<tr class="errrow"><td>${e.row}</td><td class="mono">${esc(e.vin || '—')}</td><td><ul class="err-list">${e.problems.map(p => `<li>${esc(p.message)}</li>`).join('')}</ul></td><td class="src mono">${esc(Object.entries(e.values).map(([k, v]) => k + ': ' + v).join(' · '))}</td></tr>`).join('')}</tbody></table></div>` : '<div class="note ok">No error rows.</div>'}
      ${r.warnings.length ? `<details class="tips mt"><summary>${num(r.warning_rows)} row(s) imported with a warning</summary><ul class="warn-list">${r.warnings.map(w => `<li>Row ${w.row} (${esc(w.vin)}): ${esc(w.problems.map(p => p.message).join('; '))}</li>`).join('')}</ul></details>` : ''}
      <div class="row mt2">${o.demo ? '<button class="btn" type="button" disabled>Import (DEMO: preview only, nothing saved)</button><a class="btn primary" href="/signup/">Create your store to import yours</a>'
        : `<button class="btn primary" type="button" id="ivImport"${r.valid_rows ? '' : ' disabled'}>Import ${num(r.valid_rows)} valid row(s) · read-only copy</button>`}</div>`}
      <div class="src mt">${esc(r.read_only_note)}</div><div id="ivMsg"></div>`;
    $$('select[data-f]', out).forEach(s => s.addEventListener('change', () => {
      for (const x of $$('select[data-f]', out)) if (x !== s && s.value && x.value === s.value) x.value = '';   // one column per field
      st.mapping = Object.fromEntries($$('select[data-f]', out).map(x => [x.dataset.f, x.value || null])); preview();
    }));
    if ($('#ivImport', out)) $('#ivImport', out).addEventListener('click', async () => {
      $('#ivImport', out).disabled = true;
      try { const j = await api(`/api/wl/t/${o.tid}/inventory/import`, { tid: o.tid, method: 'POST', body: { ...st.src, mapping: st.mapping } });
        $('#ivMsg', out).innerHTML = `<div class="okmsg">Imported ${num(j.import.counts.imported)} vehicle(s) for this store (read-only). ${num(j.import.counts.errors)} error row(s) skipped.</div>`;
        current(j.import); o.onImported && o.onImported(j.import); o.toast && o.toast('Inventory imported (read-only copy).'); }
      catch (e) { $('#ivMsg', out).innerHTML = `<div class="err">${esc(e.message)}</div>`; $('#ivImport', out).disabled = false; }
    });
  }
  function current(s) {
    const c = $('#ivCur', el);
    if (!s) { c.innerHTML = ''; return; }
    const src = s.source.kind === 'feed_url' ? 'feed ' + s.source.url : 'file ' + s.source.name;
    c.innerHTML = `<div class="note ok" data-testid="iv-current">${tag(s.label)} Current inventory copy: <b>${num(s.counts.imported)}</b> vehicle(s) from ${esc(src)} · imported ${fmtTime(s.imported_at)} by ${esc(s.imported_by)} · ${num(s.counts.errors)} error row(s) skipped. Read-only.</div>`;
  }
  current(o.current);
  return st;
}
