"""Opt-in handoff adapter for server.Store; no on/off decision until calibrated.
Existing server.py is intentionally not modified or auto-enabled.
"""
from vibration import VibrationPipeline


class FeatureOnlyVibrationClassifier:
    id = 'vector-bandpass-features-v1'
    validated = False

    def __init__(self, config=None, profile=None):
        self.pipeline = VibrationPipeline(config, profile)
        self.latest = None

    def reset(self):
        self.pipeline.reset()
        self.latest = None

    def update(self, samples):
        for row in samples:
            self.latest = self.pipeline.push(row)
        # Features are not yet a calibrated dryer state classifier.
        return 'unknown'

    def features(self):
        return dict(self.latest) if self.latest is not None else None
