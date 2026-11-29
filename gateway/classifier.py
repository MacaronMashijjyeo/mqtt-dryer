"""Independent future vibration classifier. Not a trained/calibrated detector."""
import math


def vibration_features(samples):
    """Rows: uptime_ms, ax_g, ay_g, az_g, gx_dps, gy_dps, gz_dps, temp_c.
    Return demeaned acceleration RMS; magnitude includes sensor orientation effects.
    No unvalidated threshold maps it to an operating state.
    """
    if not samples:
        return {'count': 0, 'accel_rms_g': None}
    means = [sum(row[i] for row in samples) / len(samples) for i in (1, 2, 3)]
    power = sum(sum((row[i + 1] - means[i]) ** 2 for i in range(3)) for row in samples) / len(samples)
    return {'count': len(samples), 'accel_rms_g': math.sqrt(power)}


class VibrationClassifier:
    def update(self, samples):
        # Extension point: replace with a calibrated windowed classifier and
        # tests for running/available/complete. For now, never invent a state.
        return 'unknown'

    def reset(self):
        pass
