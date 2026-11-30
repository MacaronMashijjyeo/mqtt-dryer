import {emptyMachines, expireMachines, safeSnapshotURL} from './state.mjs';
import {simulationSnapshot} from './simulation.mjs';
import {RealSource} from './real-source.mjs';
import {describeTarget, displayKey} from './display.mjs';
import {ROOM, COLUMNS} from './room.mjs';

const $ = id => document.getElementById(id);
const setText = (element, value) => { if (element.textContent !== value) element.textContent = value; };
const setData = (element, key, value) => { if (element.dataset[key] !== value) element.dataset[key] = value; };

let mode = 'real', machines = emptyMachines(), epoch = 0;
let source = new RealSource(null), configured = false, configError = false;
let polling = false, nextPoll = 0, received = false, apiError = false;
let scenario = 'busy', demoStart = Date.now(), virtualChangedAt = Date.now(), lastVirtualKey = null;
let viewer = null;

const CLASSIFIER_TEXT = {
  absent: '서버가 판별 검증 정보를 제공하지 않아요.',
  unvalidated: '작동 판별의 정확도는 아직 검증 전이에요.',
  validated: '서버가 판별 로직을 검증 완료로 표기했어요. 항상 정확하다는 뜻은 아니에요.',
  invalid: '판별 검증 정보를 확인할 수 없어요.',
  simulation: '',
};

// Static structure built once; only text and data-* attributes change afterwards.
function buildRoom() {
  const map = $('roomMap');
  for (const column of COLUMNS) {
    const stack = document.createElement('div');
    stack.className = 'stack';
    const dryer = document.createElement('div');
    dryer.className = 'unit dryer' + (column.dryer.monitored ? ' target' : '');
    dryer.innerHTML = '<span class="panel"></span><span class="door"><span class="drum"></span></span>';
    if (column.dryer.monitored) {
      const tag = document.createElement('span');
      tag.className = 'target-tag';
      tag.innerHTML = '<i aria-hidden="true"></i>대상 건조기';
      dryer.append(tag);
    } else {
      const off = document.createElement('span');
      off.className = 'off-label';
      off.textContent = '대상 외';
      dryer.append(off);
    }
    const washer = document.createElement('div');
    washer.className = 'unit washer';
    washer.innerHTML = '<span class="panel"></span><span class="door"></span>';
    stack.append(dryer, washer);
    map.append(stack);
  }
}

function render() {
  const demo = mode === 'simulation';
  const now = Date.now();
  const target = machines.find(m => m.id === ROOM.targetId);
  const view = describeTarget(target, {mode, configured, received, apiError, now, virtualChangedAt});

  document.documentElement.dataset.mode = demo ? 'simulation' : 'real';
  $('simBar').hidden = !demo;
  $('demoControls').hidden = !demo;
  $('realMode').setAttribute('aria-pressed', String(!demo));
  $('demoMode').setAttribute('aria-pressed', String(demo));

  const badge = $('sourceBadge');
  setData(badge, 'tone', view.badge.tone);
  setText($('sourceBadgeText'), view.badge.text);
  setText($('sourceBadgeLabel'), view.badge.label);

  for (const element of [$('statusCard'), $('roomMap'), $('twinState'), $('viewer')]) setData(element, 'state', view.key);
  setText($('stateLabel'), view.label);
  setText($('stateEnglish'), view.english);
  setText($('stateMessage'), view.message);
  setText($('sourceTag'), view.source);
  setText($('twinState'), view.label);

  const facts = $('facts');
  if (facts.children.length !== view.facts.length * 2) {
    facts.replaceChildren(...view.facts.flatMap(() => [document.createElement('dt'), document.createElement('dd')]));
  }
  view.facts.forEach(([label, value], i) => {
    setText(facts.children[i * 2], label);
    setText(facts.children[i * 2 + 1], value);
  });
  setData(facts, 'trust', view.trust.key);

  setText($('dataExplanation'), demo
    ? '시뮬레이션은 이 브라우저 안에서만 만들어져요. 서버 조회나 MQTT 연결·발행을 하지 않고, 실제 데이터로 돌아가면 가상 상태를 모두 지워요.'
    : configError
      ? '실제 API 설정 파일을 불러오지 못했어요. 상태를 추측하지 않고 확인 불가로 표시해요.'
      : '실제 모드는 서버의 읽기 전용 상태 API만 조회해요. 마지막 신호가 30초를 넘으면 확인 불가로 바꿔요. '
        + CLASSIFIER_TEXT[view.classifier]);

  $('viewer').dataset.running = String(view.key === 'running');
  viewer?.setState(view.key, demo);
}

function setSimulation(next) {
  machines = simulationSnapshot(scenario, (Date.now() - demoStart) / 1000);
  const key = displayKey(machines.find(m => m.id === ROOM.targetId)?.state);
  if (key !== lastVirtualKey) { lastVirtualKey = key; virtualChangedAt = next ?? Date.now(); }
}

function switchMode(next) {
  epoch++; source.stop(); mode = next; nextPoll = 0; received = false; apiError = false;
  if (mode === 'simulation') {
    demoStart = Date.now(); lastVirtualKey = null;
    // A fixed virtual start so the elapsed-time row is visibly a demo value.
    setSimulation(Date.now() - 14 * 60000);
  } else {
    machines = emptyMachines();
  }
  render();
  if (mode === 'real') void poll();
}

$('realMode').addEventListener('click', () => { if (mode !== 'real') switchMode('real'); });
$('exitDemo').addEventListener('click', () => { if (mode !== 'real') switchMode('real'); });
$('demoMode').addEventListener('click', () => { if (mode !== 'simulation') switchMode('simulation'); });
$('scenario').addEventListener('change', event => {
  scenario = event.target.value; demoStart = Date.now(); lastVirtualKey = null;
  setSimulation(Date.now() - 14 * 60000); render();
});

async function poll() {
  if (!configured || mode !== 'real' || polling) return;
  const requestEpoch = epoch; polling = true; nextPoll = Date.now() + 5000;
  try {
    const result = await source.read();
    if (requestEpoch !== epoch || mode !== 'real') return;
    machines = result; received = true; apiError = false;
  } catch {
    if (requestEpoch !== epoch || mode !== 'real') return;
    // Never fall back to simulated data; keep real readings only until they expire.
    apiError = true;
    machines = expireMachines(machines);
  } finally {
    polling = false;
    if (requestEpoch === epoch) render();
  }
}

buildRoom();
render();

const configController = new AbortController();
const configTimer = setTimeout(() => configController.abort(), 4000);
try {
  const response = await fetch('./app-config.json', {credentials: 'omit', cache: 'no-store', signal: configController.signal});
  if (!response.ok) throw new Error('config');
  const config = await response.json();
  if (config.schema !== 1) throw new Error('config');
  source = new RealSource(safeSnapshotURL(config.snapshotUrl));
  configured = Boolean(source.endpoint);
} catch {
  configError = true;
} finally {
  clearTimeout(configTimer);
  render();
}

setInterval(() => {
  if (mode === 'simulation') setSimulation();
  else { machines = expireMachines(machines); if (Date.now() >= nextPoll) void poll(); }
  render();
}, 1000);
void poll();

// The 3D laundry room is visual only and loads after the status UI: when the
// panel is about to scroll into view, or on request in data-saver mode.
// A CDN/WebGL failure keeps the fallback drawing; the status card still works.
let viewerRequested = false;
function loadViewer() {
  if (viewerRequested) return;
  viewerRequested = true;
  $('load3d').hidden = true;
  setText($('modelNote'), '3D 세탁실을 불러오는 중…');
  import('./viewer.mjs').then(async module => {
    viewer = await module.mountViewer($('viewer'), {
      onProgress: fraction => setText($('modelNote'), `3D 세탁실을 불러오는 중… ${Math.min(99, Math.round(fraction * 100))}%`),
    });
    $('modelFallback').hidden = true;
    render();
  }).catch(() => {
    setText($('modelNote'), '3D를 불러올 수 없어 기본 그림을 보여드려요. 상태는 위 카드에서 확인할 수 있어요.');
  });
}
$('load3d').addEventListener('click', loadViewer);
if (navigator.connection?.saveData === true) {
  setText($('modelNote'), '데이터 절약 모드라 3D 세탁실(약 13MB)을 자동으로 불러오지 않아요.');
  $('load3d').hidden = false;
} else if ('IntersectionObserver' in window) {
  const observer = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) { observer.disconnect(); loadViewer(); }
  }, {rootMargin: '0px 0px 100px 0px'});
  observer.observe($('viewer'));
} else {
  loadViewer();
}

addEventListener('pagehide', () => source.stop());
