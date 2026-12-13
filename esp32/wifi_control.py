"""Laptop BLE Wi-Fi setup client. Run with the project's virtual environment."""
import argparse
import asyncio
import getpass
import json

from bleak import BleakClient, BleakScanner

SERVICE = '6e400001-b5a3-f393-e0a9-e50e24dcca9e'
TX = '6e400003-b5a3-f393-e0a9-e50e24dcca9e'
RX = '6e400002-b5a3-f393-e0a9-e50e24dcca9e'


class WiFiClient:
    def __init__(self, client):
        self.client = client
        self.buffer = bytearray()
        self.pending = {}
        self.sequence = 0
        self.lock = asyncio.Lock()

    def notify(self, _sender, data):
        self.buffer.extend(data)
        if len(self.buffer) > 16384:
            self.buffer.clear()
            self.disconnected()
            return
        while b'\n' in self.buffer:
            raw, _, rest = self.buffer.partition(b'\n')
            self.buffer = bytearray(rest)
            try:
                result = json.loads(raw)
                future = self.pending.get(result['id'])
                if future is not None and not future.done():
                    future.set_result(result)
            except (ValueError, TypeError, KeyError):
                continue

    def disconnected(self):
        for future in self.pending.values():
            if not future.done():
                future.set_exception(ConnectionError('BLE 연결이 종료되었습니다. ESP32를 리셋해 다시 시도하세요.'))

    async def request(self, cmd, **fields):
        async with self.lock:
            if not self.client.is_connected:
                raise ConnectionError('BLE 연결이 끊겼습니다.')
            self.sequence += 1
            request_id = self.sequence
            packet = json.dumps({'id': request_id, 'cmd': cmd, **fields},
                                ensure_ascii=False).encode() + b'\n'
            if len(packet) > 768:
                raise ValueError('요청이 너무 큽니다.')
            future = asyncio.get_running_loop().create_future()
            self.pending[request_id] = future
            try:
                # 20 bytes works even with the minimum BLE ATT MTU (23).
                for offset in range(0, len(packet), 20):
                    await self.client.write_gatt_char(RX, packet[offset:offset + 20], response=True)
                    await asyncio.sleep(0.03)
                return await asyncio.wait_for(future, timeout=40)
            finally:
                self.pending.pop(request_id, None)
                if not future.done():
                    future.cancel()
                elif not future.cancelled():
                    future.exception()  # Consume an error if a concurrent write also failed.


async def choose_device(address=None):
    print('ESP32-WiFi 검색 중 (8초)…')
    found = await BleakScanner.discover(timeout=8, return_adv=True)
    devices = [device for device, adv in found.values()
               if adv.local_name == 'ESP32-WiFi' or device.name == 'ESP32-WiFi']
    if address:
        devices = [device for device in devices if device.address == address]
    if not devices:
        raise RuntimeError('ESP32-WiFi를 찾지 못했습니다. 보드 리셋 후 5분 이내에 시도하세요.')
    if len(devices) > 1:
        for index, device in enumerate(devices, 1):
            print(f'{index}. {device.name} [{device.address}]')
        text = await asyncio.to_thread(input, '장치 번호: ')
        try:
            index = int(text)
            if not 1 <= index <= len(devices):
                raise ValueError()
            return devices[index - 1]
        except ValueError:
            raise RuntimeError('올바른 장치 번호를 입력하세요.') from None
    return devices[0]


def network_selection(text, networks):
    """Preserve exact SSID bytes for a numbered scan result."""
    if text.startswith('s:'):
        if not text[2:]:
            raise ValueError('SSID를 입력하세요.')
        return {'ssid': text[2:]}
    if text.strip().isdigit():
        index = int(text.strip())
        if not 1 <= index <= len(networks):
            raise ValueError('목록의 번호를 입력하세요. 숫자로 된 SSID는 s:123처럼 입력하세요.')
        selected = networks[index - 1]
        if not selected.get('ssid_hex'):
            raise ValueError('숨김 SSID는 s:이름 형식으로 직접 입력하세요.')
        if selected.get('authmode') in (5, 10):
            raise ValueError('Enterprise 인증은 아직 지원하지 않습니다.')
        return {'ssid_hex': selected['ssid_hex']}
    if not text:
        raise ValueError('SSID를 입력하세요.')
    return {'ssid': text}


ERROR_HELP = {
    'no_ap_found': '입력한 SSID의 AP를 찾지 못했습니다. 목록 번호로 선택하고 2.4GHz/신호를 확인하세요.',
    'wrong_password': '비밀번호 또는 인증 설정을 확인하세요.',
    'association_failed': 'AP 연결 승인에 실패했습니다. 공유기 보안/접속 제한을 확인하세요.',
    'handshake_timeout': '인증 시간 초과입니다. 비밀번호/보안 방식/신호를 확인하세요.',
    'incompatible_security': 'AP와 호환되는 보안 방식을 찾지 못했습니다.',
    'authmode_threshold': 'AP 보안 방식이 ESP32 허용 조건과 맞지 않습니다.',
    'rssi_threshold': 'AP 신호가 허용 기준보다 약합니다.',
    'timeout': '제한 시간 내 IP를 받지 못했습니다.',
}


def print_result(result):
    if not result.get('ok'):
        print('실패:', result.get('error'), '상태:', result.get('status', '-'),
              '원인:', result.get('reason', '-'))
        if result.get('reason') in ERROR_HELP:
            print(ERROR_HELP[result['reason']])
    elif 'networks' in result:
        for index, item in enumerate(result['networks'], 1):
            security = item.get('auth', '보안' if item['secure'] else '개방')
            print(f"{index:2}. {item['ssid']!r} | {item['rssi']} dBm | 채널 {item['channel']} | {security}")
        print(f"총 {result['total']}개 발견 (신호가 강한 최대 20개 표시)")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


async def main(args):
    device = await choose_device(args.address)
    print('BLE 연결:', device.address)
    holder = {}

    def on_disconnect(_client):
        if 'protocol' in holder:
            holder['protocol'].disconnected()

    async with BleakClient(device, disconnected_callback=on_disconnect, timeout=20) as client:
        protocol = WiFiClient(client)
        holder['protocol'] = protocol
        await client.start_notify(TX, protocol.notify)
        initial_status = await protocol.request('status')
        print_result(initial_status)
        supports_profiles = isinstance(initial_status.get('auto_reconnect'), dict)
        if args.smoke:
            result = await protocol.request('scan')
            print_result(result)
            if not result.get('ok'):
                raise RuntimeError('Wi-Fi 스캔 실패')
            print('PASS: 실제 BLE 상태 조회 및 Wi-Fi 스캔 완료')
            return
        print('주의: BLE 인증/암호화 미적용. 신뢰할 수 있는 장소에서만 설정하세요.')
        print('BLE는 부팅 5분 후 종료됩니다. 저장된 Wi-Fi 자동 재접속은 BLE 종료 후에도 계속됩니다.' if supports_profiles else
              '현재 보드는 Wi-Fi 자동 저장 미지원입니다. 새 펌웨어 적용 전에는 재부팅 시 다시 설정하세요.')
        while client.is_connected:
            print('\n1. Wi-Fi 스캔  2. Wi-Fi 연결  3. 상태  4. 자동연결 일시정지/해제  5. 저장 Wi-Fi 삭제  0. 종료')
            choice = (await asyncio.to_thread(input, '> ')).strip()
            if choice == '0':
                break
            if not client.is_connected:
                print('BLE 연결이 종료되었습니다. 보드를 리셋해 다시 실행하세요.')
                break
            if choice == '1':
                result = await protocol.request('scan')
            elif choice == '2':
                scan = await protocol.request('scan')
                print_result(scan)
                if not scan.get('ok'):
                    continue
                selection = await asyncio.to_thread(input, '연결할 번호 또는 SSID (직접 지정: s:이름): ')
                try:
                    fields = network_selection(selection, scan['networks'])
                except ValueError as exc:
                    print(exc)
                    continue
                save_fields = {}
                if supports_profiles:
                    save = (await asyncio.to_thread(input, '저장: 1 기본 Wi-Fi 교체 / 2 예비 핫스팟 / 3 이번만 (기본 1): ')).strip() or '1'
                    if save not in ('1', '2', '3'):
                        print('1, 2, 3 중 선택하세요.')
                        continue
                    save_fields['save'] = {'1':'primary','2':'fallback','3':'once'}[save]
                password = await asyncio.to_thread(getpass.getpass, 'Wi-Fi 비밀번호 (개방형이면 Enter): ')
                print('연결 중… (최대 약 20초)')
                try:
                    result = await protocol.request('connect', password=password, **fields, **save_fields)
                finally:
                    password = None
            elif choice == '3':
                result = await protocol.request('status')
            elif choice == '4':
                result = await protocol.request('disconnect')
            elif choice == '5':
                if not supports_profiles:
                    print('저장 설정은 새 보드 펌웨어가 필요합니다.')
                    continue
                confirm = (await asyncio.to_thread(input, '기본/예비 Wi-Fi를 모두 삭제할까요? yes 입력: ')).strip()
                if confirm != 'yes':
                    continue
                result = await protocol.request('forget')
            else:
                print('메뉴 번호를 입력하세요.')
                continue
            print_result(result)
    print('종료. BLE만 해제되며, 연결된 Wi-Fi는 유지됩니다.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='ESP32 BLE Wi-Fi 제어')
    parser.add_argument('--address', help='여러 장치 중 선택할 BLE 주소 (macOS에서는 UUID)')
    parser.add_argument('--smoke', action='store_true', help='유한 테스트: 상태 조회 + Wi-Fi 스캔 후 종료')
    try:
        asyncio.run(main(parser.parse_args()))
    except KeyboardInterrupt:
        print('\n종료했습니다.')
    except Exception as exc:
        print(f'오류: {type(exc).__name__}: {exc}')
        print('macOS: 시스템 설정 → 개인정보 보호 및 보안 → Bluetooth에서 터미널/실행 앱 권한을 확인하세요.')
        raise SystemExit(1)
