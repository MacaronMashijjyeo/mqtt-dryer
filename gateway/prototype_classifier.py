"""Opt-in, installation-bound prototype. Calibration replay is NOT validation."""
from dataclasses import asdict, dataclass, field
import json
import math
from pathlib import Path
import re
from vibration import FilterConfig, VibrationPipeline


@dataclass(frozen=True)
class PrototypeProfile:
    device_id: str
    installation_id: str
    origin: str
    filter_config: dict
    stop_below_g: float
    start_above_g: float
    start_seconds: float = 5.0
    stop_seconds: float = 8.0
    quality_hold_seconds: float = 15.0
    calibration_files: list = field(default_factory=list)
    schema: int = 1
    validated: bool = False

    def __post_init__(self):
        if type(self.schema) is not int or self.schema != 1 or self.validated is not False:
            raise ValueError('Only schema-1 unvalidated prototype profiles are accepted')
        if self.origin not in ('real', 'simulation'):
            raise ValueError('Explicit profile origin required')
        if not isinstance(self.device_id, str) or not (re.fullmatch(r'[a-f0-9]{12}', self.device_id) or self.origin == 'simulation' and self.device_id == 'simulation'):
            raise ValueError('Invalid device identity')
        if not isinstance(self.installation_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', self.installation_id):
            raise ValueError('Explicit installation ID required')
        if not isinstance(self.filter_config, dict) or set(self.filter_config) != set(asdict(FilterConfig())):
            raise ValueError('Complete filter configuration required')
        FilterConfig(**self.filter_config)
        for value in (self.stop_below_g, self.start_above_g, self.start_seconds, self.stop_seconds, self.quality_hold_seconds):
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('Finite numeric prototype settings required')
        if not 0 < self.stop_below_g < self.start_above_g < 2:
            raise ValueError('Require 0 < stop threshold < start threshold < 2g')
        if not .5 <= self.start_seconds <= 60 or not .5 <= self.stop_seconds <= 60:
            raise ValueError('Debounce must be between 0.5 and 60 seconds')
        if not 0 <= self.quality_hold_seconds <= 60:
            raise ValueError('Quality hold must be between 0 and 60 seconds')
        if not isinstance(self.calibration_files, list) or len(self.calibration_files) > 30 or any(not isinstance(f, str) or len(f) > 200 or '/' in f or '\\' in f for f in self.calibration_files):
            raise ValueError('Calibration provenance must contain file names only')

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise ValueError('Profile must be an object')
        try:
            return cls(**value)
        except TypeError:
            raise ValueError('Unexpected or missing prototype profile fields') from None


def read_profile(path):
    try:
        path = Path(path)
        if path.stat().st_size > 65536:
            raise ValueError()
        return PrototypeProfile.from_dict(json.loads(path.read_text()))
    except (OSError, ValueError, UnicodeError):
        raise ValueError('Cannot load experimental profile; check file, schema and provenance') from None


class PrototypeClassifier:
    id = 'rms-hysteresis-prototype-v2'
    experimental = True
    validated = False

    def __init__(self, profile, device_id, installation_id, origin='real'):
        if (profile.device_id != device_id or profile.installation_id != installation_id
                or profile.origin != origin):
            raise ValueError('Prototype device, installation or origin mismatch')
        self.profile = profile
        self.pipeline = VibrationPipeline(FilterConfig(**profile.filter_config))
        self.reset()

    def _clear(self):
        self.state = 'unknown'
        self.candidate = None
        self.candidate_since = None
        self.last_evidence = None
        self.last_usable = None
        self.next_evaluation = None

    def reset(self):
        self.pipeline.reset()
        self._clear()
        self.latest = None

    def _expire_hold(self, ms):
        if self.last_usable is None or ms - self.last_usable > self.profile.quality_hold_seconds * 1000:
            self.state = 'unknown'

    def _invalidate_evidence(self, ms):
        # Never bridge interrupted debounce evidence, but don't flicker a known
        # state for a short bad frame / filter re-warmup. Hold is time-bounded.
        self.candidate = self.candidate_since = None
        self.last_evidence = self.next_evaluation = None
        self._expire_hold(ms)

    def _observe(self, point):
        ms = point['uptime_ms']
        # Do not simply relax the gyro/handling rule to force a result.
        if point['quality'] != 'ok':
            self._invalidate_evidence(ms)
            return
        if self.last_evidence is not None and ms - self.last_evidence > 1500:
            self._invalidate_evidence(ms)
        if not point['window_ready']:
            self._expire_hold(ms)
            return
        rms = point['window_rms_g']
        candidate = ('running' if rms >= self.profile.start_above_g else
                     'available' if rms <= self.profile.stop_below_g else None)
        # Contradictory fragments must not renew the old state's hold forever.
        if self.state != 'unknown' and candidate in (None, self.state):
            self.last_usable = ms
        self._expire_hold(ms)
        if self.next_evaluation is not None and ms < self.next_evaluation:
            return
        self.next_evaluation = ms + 1000
        self.last_evidence = ms
        # 'available' is ONLY the legacy API code for NOT RUNNING, never empty/free.
        if candidate is None or candidate == self.state:
            self.candidate = self.candidate_since = None
            return
        if candidate != self.candidate:
            self.candidate, self.candidate_since = candidate, ms
        seconds = self.profile.start_seconds if candidate == 'running' else self.profile.stop_seconds
        if ms - self.candidate_since >= seconds * 1000:
            self.state = candidate
            self.last_usable = ms
            self.candidate = self.candidate_since = None

    def update(self, samples):
        if not samples:
            self._clear()
            return self.state
        try:
            for row in samples:
                self.latest = self.pipeline.push(row)
                self._observe(self.latest)
        except (ValueError, TypeError, OverflowError):
            self.reset()
            raise
        return self.state

    def diagnostics(self):
        return {'state': self.state, 'validated': False, 'experimental': True,
                'holding_recent_state': self.state != 'unknown' and self.latest is not None and not self.latest['window_ready'],
                'candidate': self.candidate,
                'window_rms_g': self.latest['window_rms_g'] if self.latest else None,
                'window_ready': self.latest['window_ready'] if self.latest else False,
                'quality': self.latest['quality'] if self.latest else None}
