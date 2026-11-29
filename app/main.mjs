import {STATE_LABELS, emptyMachines, expireMachines, availableCount, safeSnapshotURL} from './state.mjs';
import {simulationSnapshot} from './simulation.mjs';
import {RealSource} from './real-source.mjs';

const $ = id => document.getElementById(id);
let mode = 'real', machines = emptyMachines(), selected = 'dryer-1', epoch = 0;
let source = new RealSource(null), configured = false, polling = false, nextPoll = 0;
let realMessage = '실제 데이터 API가 아직 연결되지 않았습니다.', received = false;
let scenario = 'mixed', demoStart = Date.now(), viewer = null;
const cards = new Map();
for (const machine of machines) {
  const button = document.createElement('button'); button.type = 'button'; button.className = 'machine-card';
  button.dataset.machine = machine.id;
  button.innerHTML = `<span class="number">DRY / ${machine.id.slice(-1).padStart(2,'0')}</span><h3></h3><span class="state-pill"></span><span class="card-source"></span>`;
  button.querySelector('h3').textContent = machine.name;
  button.addEventListener('click', () => { selected = machine.id; render(); });
  cards.set(machine.id, button); $('machines').append(button);
}
function render() {
  const demo = mode === 'simulation';
  $('realMode').setAttribute('aria-pressed', String(!demo)); $('demoMode').setAttribute('aria-pressed', String(demo));
  $('demoControls').hidden = !demo;
  $('sourceBanner').className = 'source-banner ' + (demo ? 'demo' : 'real');
  $('sourceTitle').textContent = demo ? '시뮬레이션 · 실제 장비 데이터 아님' : `실제 데이터 · ${received ? 'API 관측 결과' : configured ? '수신 대기' : '미연결'}`;
  $('sourceDetail').textContent = demo ? '가상 상태를 체험 중입니다. 실제 건조기 상태·예약·원격 제어와 무관합니다.' : realMessage;
  $('availableCount').textContent = String(availableCount(machines));
  for (const machine of machines) {
    const card = cards.get(machine.id);
    card.classList.toggle('selected', selected === machine.id);
    card.setAttribute('aria-pressed', String(selected === machine.id));
    const pill = card.querySelector('.state-pill'); pill.className = 'state-pill ' + machine.state; pill.textContent = STATE_LABELS[machine.state];
    card.querySelector('.card-source').textContent = demo ? '시뮬레이션' : machine.observedAt ? '실제 API 관측' : '실제 수신 없음';
  }
  const machine = machines.find(m => m.id === selected);
  $('twinTitle').textContent = machine.name + ' 살펴보기';
  $('twinState').className = 'state-pill ' + machine.state; $('twinState').textContent = STATE_LABELS[machine.state];
  $('detailState').textContent = STATE_LABELS[machine.state];
  $('detailTime').textContent = demo ? '가상 시나리오 (관측값 아님)' : machine.observedAt ? new Date(machine.observedAt).toLocaleTimeString('ko-KR') : '수신 기록 없음';
  $('detailMethod').textContent = demo ? '체험용 가상 상태' : machine.state === 'unknown' ? '판별 결과 없음' : '서버 상태 API';
  $('selectedSource').textContent = demo ? '시뮬레이션 모델 · 실제 장비 아님' : `실제 데이터 · ${machine.observedAt ? 'API 관측' : '상태 미확인'}`;
  $('dataExplanation').textContent = demo ? '시뮬레이션은 이 브라우저 안에서만 생성됩니다. API 조회와 MQTT 연결·발행을 하지 않으며, 실제 모드로 전환하면 가상 상태를 모두 비웁니다.' : '실제 모드는 서버의 읽기 전용 상태 API만 조회합니다. API가 연결되지 않으면 장비 상태는 ‘확인 필요’로 남습니다.';
  $('viewer').dataset.running = String(machine.state === 'running');
  viewer?.setState(machine.state, demo);
}
function switchMode(next) {
  epoch++; source.stop(); mode = next; nextPoll = 0; received = false;
  if (mode === 'simulation') { demoStart = Date.now(); machines = simulationSnapshot(scenario); }
  else { machines = emptyMachines(); realMessage = configured ? '실제 서버의 새 관측 결과를 기다리는 중입니다.' : '실제 데이터 API가 아직 연결되지 않았습니다.'; }
  render(); if (mode === 'real') void poll();
}
$('realMode').addEventListener('click', () => { if (mode !== 'real') switchMode('real'); });
$('demoMode').addEventListener('click', () => { if (mode !== 'simulation') switchMode('simulation'); });
$('scenario').addEventListener('change', e => { scenario = e.target.value; demoStart = Date.now(); machines = simulationSnapshot(scenario); render(); });
async function poll() {
  if (!configured || mode !== 'real' || polling) return;
  const requestEpoch = epoch; polling = true; nextPoll = Date.now() + 5000;
  try {
    const result = await source.read();
    if (requestEpoch !== epoch || mode !== 'real') return;
    machines = result; received = true;
    realMessage = '서버가 제공한 실제 관측 상태입니다. 30초 이상 지난 관측은 연결 끊김으로 표시합니다.';
  } catch {
    if (requestEpoch !== epoch || mode !== 'real') return;
    realMessage = '실제 API 응답을 확인할 수 없습니다. 서버·HTTPS·CORS 설정을 확인하세요. 가상 데이터로 대체하지 않습니다.';
    machines = expireMachines(machines);
  } finally { polling = false; if (requestEpoch === epoch) render(); }
}
render();
const configController = new AbortController(); const configTimer = setTimeout(() => configController.abort(), 4000);
try {
  const response = await fetch('./app-config.json', {credentials:'omit', cache:'no-store', signal:configController.signal});
  if (!response.ok) throw new Error('config');
  const config = await response.json();
  if (config.schema !== 1) throw new Error('config');
  source = new RealSource(safeSnapshotURL(config.snapshotUrl)); configured = Boolean(source.endpoint);
  if (configured) realMessage = '실제 서버의 새 관측 결과를 기다리는 중입니다.';
} catch { realMessage = '실제 API 설정을 확인할 수 없습니다. 시뮬레이션은 별도로 체험할 수 있습니다.'; }
finally { clearTimeout(configTimer); render(); }
setInterval(() => {
  if (mode === 'simulation') machines = simulationSnapshot(scenario, (Date.now() - demoStart) / 1000);
  else { machines = expireMachines(machines); if (Date.now() >= nextPoll) void poll(); }
  render();
}, 1000);
void poll();
// The shared dryer.glb is visual only; a CDN/WebGL failure does not stop state UI.
import('./viewer.mjs').then(async module => {
  viewer = await module.mountViewer($('viewer'));
  $('modelFallback').hidden = true; render();
}).catch(() => { $('modelNote').textContent = '3D를 불러올 수 없어 기본 건조기 그림을 표시합니다.'; });
addEventListener('pagehide', () => source.stop());
