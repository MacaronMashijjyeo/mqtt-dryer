"""Host-only: prepare a finite support-file installer for esp32_run/mpremote.
Run --configure interactively to enter the MQTT password without echo.
The generated installer contains credentials if device_config.json exists.
"""
import argparse
import getpass
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def private_write(path, data):
    # Restrict permissions at creation, not after writing secrets.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'wb') as output:
            fd = None
            output.write(data)
    finally:
        if fd is not None:
            os.close(fd)


def prepare(configure=False):
    config_path = ROOT / 'device_config.json'
    if configure:
        password = getpass.getpass('EMQX MQTT 비밀번호 (tkfk_mqtt): ')
        if not 1 <= len(password.encode()) <= 256:
            raise ValueError('비밀번호는 UTF-8 기준 1~256바이트여야 합니다.')
        private_write(config_path, json.dumps({'mqtt_password': password}).encode())
        password = None
    files = {name: (ROOT / name).read_bytes()
             for name in ('mqtt_telemetry.py', 'led_control.py', 'wifi_reconnect.py', 'usb_telemetry.py', 'emqx-ca.der')}
    if config_path.exists():
        config = json.loads(config_path.read_text())
        if (not isinstance(config, dict)
                or not isinstance(config.get('mqtt_password'), str)
                or not 1 <= len(config['mqtt_password'].encode()) <= 256):
            raise ValueError('device_config.json 형식이 올바르지 않습니다.')
        files['device_config.json'] = json.dumps(config).encode()
    source = '''# Generated finite MicroPython support-file installer. May contain secrets.
import os
import hashlib
from binascii import hexlify
print('INSTALL_START: support files only; main.py unchanged')
if 'main.py' in os.listdir():
    with open('main.py', 'rb') as current:
        original = current.read()
    print('Existing main.py SHA256:', hexlify(hashlib.sha256(original).digest()).decode())
    if 'main.pre_mqtt.py' not in os.listdir():
        with open('main.pre_mqtt.py', 'wb') as backup:
            backup.write(original)
        print('Board backup: main.pre_mqtt.py')
'''
    for name, data in files.items():
        source += (f"with open({name + '.new'!r}, 'wb') as output:\n"
                   f"    output.write({data!r})\n"
                   f"os.rename({name + '.new'!r}, {name!r})\n"
                   f"print('Installed:', {name!r})\n")
    source += "print('INSTALL_COMPLETE: main.py unchanged')\n"
    destination = ROOT / '.deploy' / 'install_support.py'
    destination.parent.mkdir(mode=0o700, exist_ok=True)
    private_write(destination, source.encode())
    print('Installer:', destination)
    print('MQTT password included:', 'device_config.json' in files)
    print('Run this installer on MicroPython, then copy esp32/main.py to board :main.py and reset.')
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='보드 지원 파일 설치 코드 준비 (호스트 전용)')
    parser.add_argument('--configure', action='store_true', help='MQTT 비밀번호를 숨김 입력')
    prepare(parser.parse_args().configure)
