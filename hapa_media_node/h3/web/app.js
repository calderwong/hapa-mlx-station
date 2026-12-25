const $ = id => document.getElementById(id);
const base = '/v1/media/h3';
const state = {csrf: null, bootstrap: null, presets: {}, selected: null, job: null, inputs: {first_frame: null, last_frame: null, references: []}, parent: null, busy: false, handoff: null, lastHealth: 0, queueSignature: null};
const terminal = new Set(['succeeded', 'failed', 'cancelled', 'interrupted']);
function notice(text, error = false) {$('notice').textContent = text; $('notice').dataset.error = String(error);}
async function bootstrap() {
  if (!state.bootstrap) state.bootstrap = (async () => {
    const response = await fetch(base + '/session', {method: 'POST', headers: {'X-Hapa-Intent': 'first-party-ui'}});
    const value = await response.json();
    if (!response.ok) throw new Error(value.error?.message || 'Local session could not be established');
    state.csrf = value.csrf;
  })().finally(() => {state.bootstrap = null;});
  return state.bootstrap;
}
async function api(route, options = {}, retry = true) {
  const response = await fetch(base + route, {...options, headers: {'X-Hapa-CSRF': state.csrf || '', ...options.headers}});
  if (response.status === 401) {
    const error = await response.json();
    // Only a typed rejection before dispatch can trigger one coalesced retry.
    if (retry && error.error?.code === 'auth_required') {await bootstrap(); return api(route, options, false);}
    throw new Error(error.error?.message || 'Session expired');
  }
  if (!response.ok) {const error = await response.json(); throw new Error(error.error?.message || JSON.stringify(error.detail || error));}
  return response.headers.get('content-type')?.includes('application/json') ? response.json() : response.text();
}
function mode() {return document.querySelector('input[name=mode]:checked').value;}
function changeMode() {$('keyframe-inputs').hidden = mode() !== 'keyframes'; $('reference-inputs').hidden = mode() !== 'reference';}
function presetInfo() {
  const p = state.presets[$('preset').value]; if (!p) return;
  for (const name of ['width','height','frames','steps']) $(name).placeholder = p[name];
  const effective = Object.fromEntries(['width','height','frames','steps'].map(name => [name, $(name).value === '' ? p[name] : Number($(name).value)]));
  const custom = Object.keys(effective).some(name => effective[name] !== p[name]);
  $('preset-info').textContent = `${effective.width} × ${effective.height} · ${effective.frames} frames · ${(effective.frames / 24).toFixed(2)} seconds · ${effective.steps} steps.${custom ? ' Custom overrides are active.' : ''} Presets are starting settings; model performance is measured per job.`;
}
function showInputs() {
  const inputs = [state.inputs.first_frame, state.inputs.last_frame, ...state.inputs.references].filter(Boolean);
  $('saved-inputs').textContent = inputs.length ? 'Stored inputs: ' + inputs.map(x => `${x.kind} ${x.asset_id.slice(0,8)}`).join(' · ') : '';
}
async function upload(id, kind) {
  const results = [];
  for (const file of $(id).files) {
    notice(`Importing ${file.name}…`);
    const value = await api('/inputs?kind=' + kind, {method: 'POST', body: file, headers: {'Content-Type': 'application/octet-stream'}});
    results.push({asset_id: value.asset_id, kind});
  }
  $(id).value = '';
  return results;
}
async function bodyFromForm() {
  if (mode() === 'keyframes') {
    for (const [id,name] of [['first-frame','first_frame'],['last-frame','last_frame']]) {
      const values = await upload(id,'image'); if (values.length) state.inputs[name] = values[0];
    }
  } else if (mode() === 'reference') {
    for (const kind of ['image','video','audio']) state.inputs.references.push(...await upload('ref-' + kind,kind));
  }
  showInputs();
  const body = {contract_version: 'hapa.media.h3.job.v1', prompt: $('prompt').value, preset: $('preset').value, backend: $('backend').value, audio: $('audio').checked, acceleration: $('acceleration').value, attention: $('attention').value, reference_image_short_edge: Number($('reference_image_short_edge').value)};
  for (const name of ['width','height','frames','steps','seed']) if ($(name).value !== '') body[name] = Number($(name).value);
  if (mode() === 'keyframes') {body.first_frame = state.inputs.first_frame; body.last_frame = state.inputs.last_frame;}
  if (mode() === 'reference') body.references = state.inputs.references;
  if (state.parent) body.parent_job_id = state.parent;
  return body;
}
async function guarded(work) {
  if (state.busy) return;
  state.busy = true; $('submit').disabled = true; $('validate').disabled = true;
  try {await work();} catch(error) {notice(error.message,true);} finally {state.busy = false; $('submit').disabled = false; $('validate').disabled = false;}
}
async function submit(validate) {
  return guarded(async () => {
    notice(validate ? 'Inspecting the job…' : 'Preparing the job…');
    const body = await bodyFromForm();
    $('payload').textContent = JSON.stringify(body,null,2);
    const key = crypto.randomUUID();
    const result = await api(validate ? '/validate' : '/jobs', {method:'POST', headers:{'Content-Type':'application/json','Idempotency-Key':key}, body:JSON.stringify(body)});
    if (validate) {$('payload').textContent = JSON.stringify(result,null,2); notice('Job validated. Inspect job imports selected files but does not run generation.');}
    else {state.selected = result.job_id; notice(`Queued ${result.job_id}. The job continues if you close this page.`); await refresh(); $('inspector').scrollIntoView({block:'nearest'});}
  });
}
async function refresh() {
  if (Date.now() - state.lastHealth > 30000) await health();
  const list = await api('/jobs');
  $('queue-count').textContent = `${list.total} jobs · showing ${list.jobs.length} most recent · 1 generation at a time`;
  const signature = JSON.stringify([state.selected, list.jobs.map(job => [job.job_id,job.status,job.stage])]);
  if (signature !== state.queueSignature) {
    state.queueSignature = signature;
    $('jobs').replaceChildren();
    if (!list.jobs.length) {$('jobs').textContent = 'No generations yet. Compose your first clip.';}
    for (const job of list.jobs) {
    const button = document.createElement('button'); button.className = 'job'; button.setAttribute('aria-pressed', String(state.selected === job.job_id));
    const title = document.createElement('strong'); title.textContent = job.request.prompt;
    const detail = document.createElement('span'); detail.textContent = `${job.status} / ${job.stage} · ${job.request.width}×${job.request.height}`;
    button.append(title,detail); button.onclick = () => guarded(async () => {state.selected = job.job_id; await refresh(); $('inspector').scrollIntoView({block:'nearest'});}); $('jobs').append(button);
    }
  }
  if (state.selected) await renderJob(await api('/jobs/' + state.selected));
}
async function renderJob(job) {
  const previous = state.job;
  state.job = job;
  if(previous?.job_id === job.job_id && !terminal.has(previous.status) && terminal.has(job.status)) notice(`Generation ${job.job_id.slice(0,8)} ${job.status}.`,job.status !== 'succeeded');
  $('job-title').textContent = 'Generation ' + job.job_id.slice(0,8);
  const elapsed = job.started_at ? ((Date.parse(job.finished_at || new Date().toISOString()) - Date.parse(job.started_at)) / 1000).toFixed(0) + ' seconds' : 'Awaiting worker';
  $('job-status').textContent = `${job.status} / ${job.stage} · ${elapsed}${job.error ? ' · ' + job.error.message : ''}`;
  $('inspector').dataset.state = job.status === 'running' ? 'channeling' : job.status === 'succeeded' ? 'triumphant' : job.status === 'failed' ? 'blocked' : 'idle';
  $('progress').hidden = terminal.has(job.status) || job.status === 'queued';
  $('progress').removeAttribute('value');
  $('cancel').disabled = terminal.has(job.status); $('reuse').disabled = false;
  $('handoff').disabled = !job.artifact; $('use-reference').disabled = !job.artifact;
  $('artifact-drag').hidden = !job.artifact; $('preview').hidden = !job.artifact; $('download').hidden = !job.artifact;
  if (job.artifact) {
    const path = job.artifact.download_url;
    if ($('preview').getAttribute('src') !== path) $('preview').src = path;
    $('download').href = path; $('download').download = job.artifact.asset_id + '.mp4';
    $('provenance').textContent = `${job.artifact.producer} · ${job.artifact.execution.model || job.artifact.execution.backend} · seed ${job.request.seed} · SHA-256 ${job.artifact.sha256}`;
    if (state.handoff?.artifact?.job_id !== job.job_id) state.handoff = await api('/jobs/' + job.job_id + '/handoff');
  } else {$('preview').removeAttribute('src'); $('provenance').textContent = 'Progress is indeterminate until the backend reports completion. Backend output is available below.'; state.handoff = null;}
  $('job-json').textContent = JSON.stringify(job,null,2);
  if ($('log-details').open) $('log').textContent = await api('/jobs/' + job.job_id + '/log');
}
async function health() {
  const doctor = await api('/doctor'); $('health').textContent = doctor.ok ? 'Backend ready · local' : 'Setup incomplete · inspect Doctor';
  const selectedBackend = $('backend').value;
  if (JSON.stringify([...$('backend').options].map(option => option.value)) !== JSON.stringify(doctor.backends.map(b => b.backend))) {
    $('backend').replaceChildren(...doctor.backends.map(b => {const option = document.createElement('option'); option.value=b.backend; option.textContent=b.backend.toUpperCase(); return option;}));
    if (doctor.backends.some(b => b.backend === selectedBackend)) $('backend').value = selectedBackend;
  }
  state.lastHealth = Date.now();
  return doctor;
}
function dialog(title,content) {$('dialog-title').textContent=title; $('docs-content').textContent=typeof content==='string'?content:JSON.stringify(content,null,2); $('docs').showModal();}
$('composer').onsubmit = e => {e.preventDefault(); submit(false);};
$('validate').onclick = () => submit(true);
$('refresh').onclick = () => guarded(async () => {notice('Refreshing jobs…'); await refresh(); notice('Jobs refreshed.');});
$('doctor').onclick = () => guarded(async () => {notice('Checking backend…'); dialog('H3 doctor',await health()); notice('Backend check complete.');});
$('docs-button').onclick = () => guarded(async () => {notice('Loading documentation…'); dialog('H3 documentation',await api('/docs')); notice('Documentation ready.');});
$('close-dialog').onclick = () => $('docs').close();
$('preset').onchange = presetInfo;
$('acceleration').onchange = () => {const profile=$('acceleration').value; if(profile !== 'none') $('steps').value=({'ref-turbo4':4,'ref-turbo8':8,'pi-h3-2step-dwd':2,'pi-h3-4step-dwd':4})[profile]; presetInfo();};
for (const name of ['width','height','frames','steps']) $(name).oninput = presetInfo;
document.querySelectorAll('input[name=mode]').forEach(input => input.onchange=changeMode);
$('clear-inputs').onclick = () => {state.inputs={first_frame:null,last_frame:null,references:[]}; document.querySelectorAll('input[type=file]').forEach(input=>input.value=''); showInputs();};
$('cancel').onclick = () => guarded(async () => {notice('Cancelling job and stopping its backend…'); await api('/jobs/' + state.selected + '/cancel',{method:'POST'}); await refresh(); notice('Cancellation requested. Final status appears after cleanup.');});
$('reuse').onclick = () => {
  const job=state.job.request;
  for (const name of ['prompt','preset','backend','width','height','frames','steps','seed']) $(name).value=job[name]??'';
  $('acceleration').value=job.acceleration || 'none'; $('attention').value=job.attention || 'exact'; $('reference_image_short_edge').value=job.reference_image_short_edge || 1024;
  $('audio').checked=job.audio; state.inputs={first_frame:job.first_frame,last_frame:job.last_frame,references:[...job.references]}; state.parent=state.selected;
  const selected=job.references.length?'reference':job.first_frame||job.last_frame?'keyframes':'text'; document.querySelector(`input[name=mode][value=${selected}]`).checked=true;
  changeMode(); showInputs(); presetInfo(); $('prompt').focus(); $('composer').scrollIntoView({block:'start'}); notice('Parameters restored, including the seed. Submission creates a new job with parent lineage.');
};
$('handoff').onclick = () => guarded(async () => {
  const value=await api('/jobs/' + state.selected + '/handoff'); const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
  const a=document.createElement('a'); a.href=url; a.download=`${state.selected}.hapa-media.json`; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  notice('Hapa artifact handoff exported. Compatible nodes can consume its media URL and frame timing; no receiver acceptance is implied.');
});
$('use-reference').onclick = () => {
  state.inputs={first_frame:null,last_frame:null,references:[{asset_id:state.job.artifact.asset_id,kind:'video'}]}; state.parent=state.selected;
  document.querySelector('input[name=mode][value=reference]').checked=true; changeMode(); showInputs(); $('prompt').focus(); notice('Completed artifact connected as a video reference for the next H3 job.');
};
$('artifact-drag').ondragstart = event => {if(state.handoff){event.dataTransfer.setData('application/vnd.hapa.media+json',JSON.stringify(state.handoff));event.dataTransfer.setData('text/plain',JSON.stringify(state.handoff));}};
$('log-details').ontoggle = () => {if($('log-details').open&&state.selected) guarded(async()=>{$('log').textContent=await api('/jobs/'+state.selected+'/log');});};
(async()=>{try{await bootstrap(); const schema=await api('/schema'); state.presets=schema.presets; presetInfo(); await health(); await refresh(); notice('Local session ready. Jobs, inputs and artifacts stay on this machine.');}catch(error){notice(error.message,true);}})();
setInterval(()=>{if(!document.hidden&&!state.busy) guarded(refresh);},3000);
