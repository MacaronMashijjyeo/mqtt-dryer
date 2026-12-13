"""MicroPython USB sensor stream. Uses the existing MPU6050 sampler/units.
Production runs until reset; duration_s makes on-board tests finite.
"""
import json
import sys
import time
from mqtt_telemetry import hardware_service


class NoRadio:
    def isconnected(self):
        return False


def run(duration_s=None, emit=True):
    print('USB_START: real MPU6050, 50Hz target; no Wi-Fi required')
    telemetry, bus = hardware_service(NoRadio())
    telemetry.last_error = None
    start = time.ticks_ms()
    last_status = start
    outgoing = ''
    offset = 0
    try:
        while duration_s is None or time.ticks_diff(time.ticks_ms(), start) < duration_s * 1000:
            telemetry.step()
            telemetry.state = 'usb_streaming' if telemetry.sensor_ready else 'usb_sensor_wait'
            # A whole 3KB print blocks UART for ~0.3s at 115200 baud.
            # Send small pieces between sampler steps instead of losing samples.
            if not outgoing and telemetry.queue:
                batch = telemetry.queue.pop(0)
                if emit:
                    outgoing = telemetry.encode_batch(batch).decode() + '\n'
                    offset = 0
                telemetry.published += 1
            now = time.ticks_ms()
            if not outgoing and time.ticks_diff(now, last_status) >= 5000:
                if emit:
                    status = telemetry.status()
                    status.update(type='usb_status', transport='usb')
                    outgoing = json.dumps(status) + '\n'
                    offset = 0
                else:
                    print('USB_PROGRESS: samples=%s max_gap_ms=%s' % (telemetry.sampled,telemetry.max_gap_ms))
                last_status = now
            if outgoing:
                sys.stdout.write(outgoing[offset:offset+48])
                offset += 48
                if offset >= len(outgoing):
                    outgoing = ''
            time.sleep_ms(1)
    finally:
        if telemetry.led is not None:
            telemetry.led.off()
        bus.deinit()
        print('USB_COMPLETE: samples=%s batches=%s missed_slots=%s max_gap_ms=%s' % (
            telemetry.sampled,telemetry.published,telemetry.missed_slots,telemetry.max_gap_ms))
