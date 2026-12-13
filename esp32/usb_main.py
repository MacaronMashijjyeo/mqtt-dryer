"""Persistent USB prototype mode; upload as main.py.
Wi-Fi mode remains available as esp32_main.py and its board backup.
"""
from usb_telemetry import run

if __name__ == '__main__':
    import network
    network.WLAN(network.STA_IF).active(False)
    run(globals().get('TEST_SECONDS'))
