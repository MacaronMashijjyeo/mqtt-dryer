import {STALE_MS} from './state.mjs?v=20261213-status1';

// Presentation layer only. The data contract in state.mjs keeps its five states
// (available/running/complete/offline/unknown); the user-facing app shows three.
// "Not running" never means "empty" or "free to use": laundry may still be inside.
export const FRESH_MS = 10000;

export const DISPLAY_STATES = Object.freeze({
  running: Object.freeze({key: 'running', label: '작동 중', english: 'RUNNING'}),
  'not-running': Object.freeze({key: 'not-running', label: '작동 중 아님', english: 'NOT RUNNING'}),
  unknown: Object.freeze({key: 'unknown', label: '확인 불가', english: 'UNKNOWN'}),
});

export function displayKey(state) {
  if (state === 'running') return 'running';
  if (state === 'available' || state === 'complete') return 'not-running';
  return 'unknown';
}

export function relativeTime(ms) {
  if (!Number.isFinite(ms)) return null;
  const seconds = Math.max(0, Math.floor(ms / 1000));
  if (seconds < 5) return '방금';
  if (seconds < 60) return `${seconds}초 전`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}분 전`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}시간 전`;
  return `${Math.floor(hours / 24)}일 전`;
}

export function duration(ms) {
  if (!Number.isFinite(ms)) return null;
  const seconds = Math.max(0, Math.floor(ms / 1000));
  if (seconds < 60) return `${seconds}초`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}분`;
  return `${Math.floor(minutes / 60)}시간 ${minutes % 60}분`;
}

export function clockTime(ms) {
  return new Date(ms).toLocaleTimeString('ko-KR', {hour: 'numeric', minute: '2-digit'});
}

const SENSOR_TEXT = {
  unconfigured: 'API 미연결',
  connecting: '확인 중',
  'api-error': '서버 응답 없음',
  'no-data': 'API 연결됨 · 센서 대기',
  'signal-lost': '끊김',
  undetermined: '연결됨',
};

const UNKNOWN_MESSAGE = {
  unconfigured: '실제 센서 API가 아직 연결되지 않았어요. 상태를 추측해서 보여주지 않아요.',
  connecting: '서버에서 최신 상태를 확인하고 있어요.',
  'api-error': '상태 서버에 연결할 수 없어요. 오래된 정보를 확정해서 보여주지 않아요.',
  'no-data': '상태 서버에 연결됐어요. 센서가 데이터를 보내면 작동 상태를 표시해요.',
  'signal-lost': '센서 신호가 30초 넘게 들어오지 않았어요. 오래된 정보를 확정해서 보여주지 않아요.',
  undetermined: '센서 신호는 들어오지만 작동 여부를 아직 판단하지 못했어요.',
};

const MESSAGE = {
  running: '지금은 작동 중이에요. 방에서 기다려도 돼요.',
  'not-running': '작동이 멈췄다는 뜻이에요. 안에 빨래가 남아 있을 수 있으니 도착해서 확인해 주세요.',
};

function unknownReason(machine, ctx, age, simulation) {
  if (simulation) return machine?.state === 'offline' ? 'signal-lost' : 'undetermined';
  if (!ctx.configured) return 'unconfigured';
  if (machine?.state === 'offline' || (age !== null && age > STALE_MS)) return 'signal-lost';
  if (age !== null && machine?.state === 'unknown') return 'undetermined';
  if (ctx.apiError) return 'api-error';
  if (!ctx.received) return 'connecting';
  return 'no-data';
}

function badgeFor(key, reason, trust, simulation) {
  if (simulation) return {tone: 'sim', text: 'SIMULATION', label: '시뮬레이션 데이터'};
  if (key !== 'unknown') {
    return trust.key === 'realtime'
      ? {tone: 'live', text: 'LIVE', label: '실시간 수신 중'}
      : {tone: 'warn', text: 'DELAYED', label: '수신 지연'};
  }
  switch (reason) {
    case 'unconfigured': return {tone: 'muted', text: 'NOT CONNECTED', label: '실제 API 미연결'};
    case 'connecting': return {tone: 'muted', text: 'CONNECTING', label: '연결 확인 중'};
    case 'undetermined': return {tone: 'live', text: 'LIVE', label: '센서 신호 수신 중'};
    case 'api-error': return {tone: 'lost', text: 'SERVER ERROR', label: '상태 서버 응답 없음'};
    case 'no-data': return {tone: 'muted', text: 'SENSOR WAIT', label: 'API 연결됨 · 센서 수신 대기'};
    default: return {tone: 'lost', text: 'SIGNAL LOST', label: '센서 신호 끊김'};
  }
}

function trustFor(key, ctx, age, simulation) {
  if (simulation) return {key: 'virtual', label: '가상 데이터'};
  if (key === 'unknown') return {key: 'unavailable', label: '확인 불가'};
  if (ctx.apiError) return {key: 'delayed', label: '지연 · 서버 응답 오류'};
  if (age > FRESH_MS) return {key: 'delayed', label: `지연 · ${Math.floor(age / 1000)}초째 새 신호 없음`};
  return {key: 'realtime', label: '실시간'};
}

const ISO_WITH_ZONE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/;

// changedAt = when the server's classified state became its current value
// (docs/API_PROPOSAL.md). It is one instant: not a cycle start/end pair.
// Absent → "서버 미제공"; present but invalid → "확인 불가"; never estimated.
export function changeTime(machine, ctx, observed) {
  if (ctx.mode === 'simulation') {
    return Number.isFinite(ctx.virtualChangedAt) ? {status: 'ok', time: ctx.virtualChangedAt} : {status: 'absent'};
  }
  const value = machine?.changedAt;
  if (value === undefined || value === null) return {status: 'absent'};
  const time = typeof value === 'string' && ISO_WITH_ZONE.test(value) ? Date.parse(value) : NaN;
  if (!Number.isFinite(time) || time > ctx.now + 5000 || (Number.isFinite(observed) && time > observed)) return {status: 'invalid'};
  return {status: 'ok', time};
}

// absent: no validation info / unvalidated: validated === false /
// validated: validated === true (server's claim; not "always correct") /
// invalid: present but malformed.
export function classifierStatus(value) {
  if (value === undefined || value === null) return 'absent';
  if (typeof value !== 'object' || Array.isArray(value)) return 'invalid';
  if ('id' in value && (typeof value.id !== 'string' || value.id.length > 64)) return 'invalid';
  if ('validationRef' in value && (typeof value.validationRef !== 'string' || value.validationRef.length > 128)) return 'invalid';
  if (!('validated' in value) || value.validated === undefined) return 'absent';
  if (value.validated === true) return 'validated';
  if (value.validated === false) return 'unvalidated';
  return 'invalid';
}

/**
 * @param machine one normalized machine from state.mjs (or undefined)
 * @param ctx {mode, configured, received, apiError, now, virtualChangedAt}
 */
export function describeTarget(machine, ctx) {
  const simulation = ctx.mode === 'simulation';
  const observed = !simulation && machine?.observedAt ? Date.parse(machine.observedAt) : NaN;
  const age = Number.isFinite(observed) ? Math.max(0, ctx.now - observed) : null;
  let key = displayKey(machine?.state);
  // Defence in depth: a real RUNNING / NOT RUNNING needs a fresh observation.
  if (!simulation && key !== 'unknown' && (age === null || age > STALE_MS)) key = 'unknown';
  const reason = key === 'unknown' ? unknownReason(machine, ctx, age, simulation) : null;
  const trust = trustFor(key, ctx, age, simulation);
  const virtual = simulation ? ' (가상)' : '';
  // Note: the browser's 30 s expiry is a display rule only. It never rewrites
  // or reinterprets the server's changedAt (an expired reading is not an "end").

  const facts = [['마지막 수신', simulation ? '가상 데이터' : relativeTime(age) ?? '수신 기록 없음']];
  if (key === 'unknown') {
    facts.push(['센서 연결', SENSOR_TEXT[reason] + virtual], ['표시 상태', '판단 보류']);
  } else {
    const changed = changeTime(machine, ctx, observed);
    const unavailable = {absent: '서버 미제공', invalid: '확인 불가'}[changed.status];
    facts.push(
      ['상태 변경 시각', unavailable ?? clockTime(changed.time) + virtual],
      // Elapsed time is approximate (clock offset, network delay): always "약".
      ['현재 상태 경과', unavailable ?? (simulation ? duration(ctx.now - changed.time) + virtual : `약 ${duration(ctx.now - changed.time)}`)],
    );
  }
  facts.push(['데이터 신뢰도', trust.label]);

  return {
    ...DISPLAY_STATES[key],
    reason,
    trust,
    facts,
    badge: badgeFor(key, reason, trust, simulation),
    message: key === 'unknown' ? UNKNOWN_MESSAGE[reason] : MESSAGE[key],
    source: simulation ? '시뮬레이션' : '실제 데이터',
    classifier: simulation ? 'simulation' : classifierStatus(machine?.classifier),
    ageMs: age,
  };
}
