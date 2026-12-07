"""Host/server-only, orientation-independent vibration features; no device I/O.

Band-pass each axis BEFORE taking the norm. Taking |a| first can hide motion
perpendicular to gravity. Outputs are signal features, not operating-state proof.
"""
from collections import deque
from dataclasses import asdict, dataclass
import math


@dataclass(frozen=True)
class FilterConfig:
    sample_hz: float = 50.0
    highpass_hz: float = 0.5
    lowpass_hz: float = 15.0
    window_seconds: float = 2.0
    warmup_seconds: float = 2.0
    gap_seconds: float = 0.2
    accel_limit_g: float = 1.98
    handling_dps: float = 20.0

    def __post_init__(self):
        values = asdict(self)
        if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in values.values()):
            raise ValueError('Filter parameters must be positive finite numbers')
        if not self.highpass_hz < self.lowpass_hz < self.sample_hz / 2:
            raise ValueError('Require highpass < lowpass < Nyquist')
        if self.gap_seconds < 2 / self.sample_hz:
            raise ValueError('Gap limit too short for this sample rate')
        if not .2 <= self.window_seconds <= 30 or not .1 <= self.warmup_seconds <= 60:
            raise ValueError('Window/warmup outside supported bounds')
        if not 5 <= self.sample_hz <= 1000:
            raise ValueError('Unsupported sample rate')


def percentile(values, fraction):
    if not values:
        raise ValueError('No samples')
    ordered = sorted(values)
    pos = (len(ordered) - 1) * fraction
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


@dataclass(frozen=True)
class NoiseProfile:
    device_id: str
    origin: str
    label: str
    config: dict
    floor_g: float
    rms_g: float
    samples: int
    duration_seconds: float
    schema: int = 1

    def __post_init__(self):
        if type(self.schema) is not int or self.schema != 1 or not isinstance(self.device_id, str) or not self.device_id:
            raise ValueError('Invalid noise profile identity')
        if self.origin not in ('real', 'simulation') or self.label not in ('sensor_rest', 'dryer_stopped'):
            raise ValueError('Noise profile must describe explicitly labelled rest data')
        if not isinstance(self.config, dict):
            raise ValueError('Invalid filter config')
        FilterConfig(**self.config)
        for value in (self.floor_g, self.rms_g, self.duration_seconds):
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError('Invalid noise profile numeric value')
        if self.floor_g > .05 or self.rms_g > .05:
            raise ValueError('Noise profile is too large to be a valid rest baseline')
        if type(self.samples) is not int or self.samples < 1:
            raise ValueError('Invalid noise sample count')
        if self.duration_seconds < 5:
            raise ValueError('At least five seconds of steady data required')

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise ValueError('Profile must be an object')
        try:
            return cls(**value)
        except TypeError as exc:
            raise ValueError('Invalid noise profile fields') from exc

    @classmethod
    def calibrate(cls, points, device_id, origin, label, config):
        # Do not pool fragments across a dropout/handling event. Use the longest
        # continuous good interval, after settling and with a complete window.
        points = list(points)
        best_start = best_end = 0
        current_start = None
        previous = None
        for index, point in enumerate(points):
            good = point['quality'] == 'ok' and point['window_ready']
            if previous is not None and point['uptime_ms'] - previous > config.gap_seconds * 1000:
                good = False
            if good:
                if current_start is None:
                    current_start = index
                if index + 1 - current_start > best_end - best_start:
                    best_start, best_end = current_start, index + 1
            else:
                current_start = None
            previous = point['uptime_ms']
        best = points[best_start:best_end]
        if len(best) < math.ceil(5 * config.sample_hz * .75):
            raise ValueError('Insufficient continuous steady rest data; do not use handling/running data')
        duration = (best[-1]['uptime_ms'] - best[0]['uptime_ms']) / 1000
        if duration < 5:
            raise ValueError('Need at least five seconds of steady data after warmup')
        values = [p['vibration_g'] for p in best]
        floor = percentile(values, .99)
        # This guard is a calibration sanity limit, NOT a dryer on/off threshold.
        if floor > .05:
            raise ValueError('Rest calibration is too noisy (>0.05g p99); inspect mounting/label instead of hiding it')
        return cls(device_id=device_id, origin=origin, label=label, config=asdict(config),
                   floor_g=floor, rms_g=math.sqrt(sum(v*v for v in values)/len(values)),
                   samples=len(values), duration_seconds=duration)


class VibrationPipeline:
    def __init__(self, config=None, profile=None):
        self.config = config or FilterConfig()
        if profile and profile.config != asdict(self.config):
            raise ValueError('Noise profile uses different filter settings; recalibrate')
        self.profile = profile
        self.reset()

    def reset(self):
        self.previous = None
        self.high = [0.0] * 3
        self.low = [0.0] * 3
        self.last_ms = None
        self.started_ms = None
        self.window = deque(maxlen=math.ceil(self.config.sample_hz * self.config.window_seconds * 2) + 4)
        self.lost_slots = 0

    def push(self, row):
        if not isinstance(row, (list, tuple)) or len(row) != 8:
            raise ValueError('Expected telemetry row with eight fields')
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in row):
            raise ValueError('Non-finite or non-numeric sensor value')
        ms, ax, ay, az, gx, gy, gz, temp = row
        if type(ms) is not int or not 0 <= ms <= 2**53:
            raise ValueError('Invalid sensor timestamp')
        if any(abs(v) > 32 for v in row[1:4]) or any(abs(v) > 5000 for v in row[4:7]):
            raise ValueError('Sensor values outside supported range')
        if self.last_ms is not None and ms <= self.last_ms:
            raise ValueError('Duplicate/backward timestamp; reset on a new boot')
        delta = None if self.last_ms is None else (ms - self.last_ms) / 1000
        gap = delta is not None and delta > self.config.gap_seconds
        if gap:
            self.reset()
            delta = None
        a = [ax, ay, az]
        if self.previous is None:
            self.previous = list(a)
            self.started_ms = ms
        else:
            dt = delta
            hp_tau = 1 / (2 * math.pi * self.config.highpass_hz)
            lp_tau = 1 / (2 * math.pi * self.config.lowpass_hz)
            alpha = hp_tau / (hp_tau + dt)
            beta = dt / (lp_tau + dt)
            for i in range(3):
                self.high[i] = alpha * (self.high[i] + a[i] - self.previous[i])
                self.low[i] += beta * (self.high[i] - self.low[i])
            self.lost_slots += max(0, round(dt * self.config.sample_hz) - 1)
            self.previous = list(a)
        self.last_ms = ms
        magnitude = math.sqrt(sum(v*v for v in a))
        vibration = math.sqrt(sum(v*v for v in self.low))
        quality = 'ok'
        if any(abs(v) >= self.config.accel_limit_g for v in a):
            quality = 'clipped'
        elif math.sqrt(gx*gx + gy*gy + gz*gz) > self.config.handling_dps:
            quality = 'handling'
        elif gap:
            quality = 'gap'
        elif ms - self.started_ms < self.config.warmup_seconds * 1000:
            quality = 'warming_up'
        self.window.append((ms, vibration, quality))
        cutoff = ms - self.config.window_seconds * 1000
        while self.window and self.window[0][0] < cutoff:
            self.window.popleft()
        span = (ms - self.window[0][0]) / 1000
        ready = (span >= self.config.window_seconds - 1.5 / self.config.sample_hz
                 and len(self.window) >= self.config.sample_hz * self.config.window_seconds * .75
                 and all(p[2] == 'ok' for p in self.window))
        rms = math.sqrt(sum(p[1]*p[1] for p in self.window)/len(self.window))
        floor = self.profile.floor_g if self.profile else None
        return {'uptime_ms':ms, 'ax_g':ax, 'ay_g':ay, 'az_g':az,
                'magnitude_g':magnitude, 'dynamic_x_g':self.low[0],
                'dynamic_y_g':self.low[1], 'dynamic_z_g':self.low[2],
                'vibration_g':vibration,
                # Visualization gate, not proof that all remaining energy is a dryer.
                'noise_excess_g':max(0.0,vibration-floor) if floor is not None else None,
                'window_rms_g':rms, 'window_peak_g':max(p[1] for p in self.window),
                'rms_above_noise_g':math.sqrt(max(0.0,rms*rms-self.profile.rms_g**2)) if self.profile else None,
                'noise_floor_g':floor, 'quality':quality, 'window_ready':ready,
                'lost_slots':self.lost_slots}
