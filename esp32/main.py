"""MicroPython BLE Wi-Fi provisioning + MPU6050 MQTT/TLS telemetry.
Successful Wi-Fi profiles persist privately on the board; MQTT config is separate.
"""
import bluetooth
import network
import time
import json
from binascii import hexlify, unhexlify
from wifi_reconnect import AutoWiFi, ProfileStore

VERSION = 'wifi-mqtt-rgb-auto-2'
STATUS_NAMES = {1000: 'idle', 1001: 'connecting', 1010: 'got_ip',
                200: 'beacon_timeout', 201: 'no_ap_found', 202: 'wrong_password',
                203: 'association_failed', 204: 'handshake_timeout',
                210: 'incompatible_security', 211: 'authmode_threshold',
                212: 'rssi_threshold'}
AUTH_NAMES = {0: 'OPEN', 1: 'WEP', 2: 'WPA-PSK', 3: 'WPA2-PSK',
              4: 'WPA/WPA2-PSK', 5: 'WPA2-Enterprise', 6: 'WPA3-PSK',
              7: 'WPA2/WPA3-PSK', 9: 'OWE', 10: 'WPA3-Enterprise'}

NAME = 'ESP32-WiFi'
SERVICE = '6e400001-b5a3-f393-e0a9-e50e24dcca9e'
TX = '6e400003-b5a3-f393-e0a9-e50e24dcca9e'
RX = '6e400002-b5a3-f393-e0a9-e50e24dcca9e'
WINDOW_MS = 300000
MAX_REQUEST = 768


class WiFiControl:
    def __init__(self, store=None):
        self.telemetry = None
        self.wlan = network.WLAN(network.STA_IF)
        self.wlan.active(True)
        # Allow a bounded number of retries for transient radio/scan failures.
        try:
            self.wlan.config(reconnects=2)
        except (ValueError, OSError):
            pass
        self.ble = bluetooth.BLE()
        self.ble.active(True)
        service = bluetooth.UUID(SERVICE)
        ((self.tx, self.rx),) = self.ble.gatts_register_services(((service, (
            (bluetooth.UUID(TX), bluetooth.FLAG_NOTIFY),
            (bluetooth.UUID(RX), bluetooth.FLAG_WRITE),
        )),))
        self.ble.gatts_set_buffer(self.rx, 1024, True)
        self.conn = None
        self.incoming = b''
        self.requests = []
        self.outgoing = b''
        self.out_offset = 0
        self.network = AutoWiFi(self.wlan, store if store is not None else ProfileStore(), time, self.network_result)
        self.advertise_needed = True
        self.closed = False
        self.started = time.ticks_ms()
        self.last_tx = self.started
        self.ble.irq(self.irq)
        name = NAME.encode()
        self.adv = b'\x02\x01\x06' + bytes((len(name) + 1, 9)) + name
        self.scan_response = b'\x11\x07' + bytes(service)

    def irq(self, event, data):
        if event == 1:
            if self.conn is not None:
                self.ble.gap_disconnect(data[0])
            else:
                self.conn = data[0]
                self.incoming = b''
                self.requests = []
                self.outgoing = b''
                self.out_offset = 0
        elif event == 2 and data[0] == self.conn:
            self.conn = None
            self.incoming = b''
            self.requests = []
            self.outgoing = b''
            self.out_offset = 0
            self.advertise_needed = True
            # Stop an unfinished connection requested by a departed client.
            self.network.departed_client()
        elif event == 3 and data[0] == self.conn and data[1] == self.rx:
            raw = self.ble.gatts_read(self.rx)
            self.incoming += raw
            if len(self.incoming) > MAX_REQUEST:
                self.incoming = b''
                self.ble.gap_disconnect(self.conn)
                return
            while b'\n' in self.incoming:
                line, self.incoming = self.incoming.split(b'\n', 1)
                if len(self.requests) >= 4:
                    self.ble.gap_disconnect(self.conn)
                    return
                self.requests.append(line)

    @property
    def pending(self):
        return self.network.pending

    def network_result(self, request_id, ok, **fields):
        if ok:
            result = self.status()
            result.update(fields)
            self.reply(request_id, **result)
        else:
            if fields.get('error') == 'wifi_connection_failed':
                status = fields.get('status')
                fields['reason'] = 'timeout' if status in (1000, 1001) else STATUS_NAMES.get(status, 'connection_failed')
            self.reply(request_id, False, **fields)

    def reply(self, request_id, ok=True, **fields):
        if self.conn is None:
            return
        result = {'id': request_id, 'ok': ok}
        result.update(fields)
        packet = json.dumps(result).encode() + b'\n'
        if len(self.outgoing) - self.out_offset + len(packet) > 16384:
            self.ble.gap_disconnect(self.conn)
            return
        self.outgoing = self.outgoing[self.out_offset:] + packet
        self.out_offset = 0

    def status(self):
        connected = self.wlan.isconnected()
        status = self.wlan.status()
        result = {'version': VERSION, 'connected': connected, 'status': status,
                'status_name': STATUS_NAMES.get(status, 'unknown'),
                'ip': self.wlan.ifconfig()[0] if connected else None,
                'connecting': self.pending is not None,
                'auto_reconnect': self.network.status(),
                'ble_seconds_left': max(0, (WINDOW_MS - time.ticks_diff(
                    time.ticks_ms(), self.started)) // 1000)}
        if self.telemetry is not None:
            result['telemetry'] = self.telemetry.status()
        return result

    def command(self, raw):
        request_id = None
        try:
            request = json.loads(raw)
            if not isinstance(request, dict):
                raise ValueError()
            request_id = request.get('id')
            if type(request_id) is not int or not 0 <= request_id <= 1000000000:
                raise ValueError()
            cmd = request.get('cmd')
            if cmd == 'status':
                self.reply(request_id, **self.status())
            elif cmd == 'scan':
                if not self.network.prepare_scan():
                    self.reply(request_id, False, error='connection_in_progress')
                    return
                networks = []
                self.wlan.active(True)
                rows = sorted(self.wlan.scan(), key=lambda row: row[3], reverse=True)
                for ssid, bssid, channel, rssi, authmode, hidden in rows[:20]:
                    networks.append({'ssid': ssid.decode('utf-8', 'replace'),
                                     'ssid_hex': hexlify(ssid).decode(),
                                     'rssi': rssi, 'channel': channel,
                                     'authmode': authmode,
                                     'auth': AUTH_NAMES.get(authmode, 'AUTH_%s' % authmode),
                                     'secure': authmode != 0})
                self.reply(request_id, networks=networks, total=len(rows))
            elif cmd == 'connect':
                ssid, password = request.get('ssid'), request.get('password', '')
                ssid_hex = request.get('ssid_hex')
                if ssid_hex is not None:
                    if not isinstance(ssid_hex, str) or len(ssid_hex) % 2:
                        raise ValueError()
                    ssid_bytes = unhexlify(ssid_hex)
                elif isinstance(ssid, str):
                    ssid_bytes = ssid.encode()
                else:
                    raise ValueError()
                if (not isinstance(password, str) or not 1 <= len(ssid_bytes) <= 32
                        or len(password.encode()) > 64):
                    raise ValueError()
                save_role = request.get('save', 'once')
                if save_role not in ('primary', 'fallback', 'once'):
                    raise ValueError()
                if not self.network.connect(request_id, ssid_bytes, password,
                                            None if save_role == 'once' else save_role):
                    self.reply(request_id, False, error='connection_in_progress')
            elif cmd == 'disconnect':
                if self.pending is not None and self.pending['id'] is not None:
                    self.reply(self.pending['id'], False, error='cancelled')
                self.network.pause()
                self.reply(request_id, connected=False, auto_reconnect=self.network.status())
            elif cmd == 'forget':
                if not self.network.store.forget():
                    self.reply(request_id, False, error='profile_save_failed')
                else:
                    self.network.pause()
                    self.reply(request_id, connected=False, profiles_forgotten=True)
            else:
                self.reply(request_id, False, error='unknown_command')
        except (ValueError, TypeError, UnicodeError):
            self.reply(request_id, False, error='invalid_request')
        except OSError:
            # Never echo exception text: it could contain request information.
            self.reply(request_id, False, error='wifi_operation_failed')

    def step(self):
        now = time.ticks_ms()
        if not self.closed and time.ticks_diff(now, self.started) >= WINDOW_MS:
            self.close()
        if self.closed:
            self.network.step()
            return
        if self.advertise_needed and self.conn is None:
            self.ble.gap_advertise(100000, adv_data=self.adv, resp_data=self.scan_response)
            self.advertise_needed = False
            print('BLE advertising:', NAME)
        if self.requests:
            self.command(self.requests.pop(0))
        self.network.step()
        now = time.ticks_ms()
        if (self.conn is not None and self.out_offset < len(self.outgoing)
                and time.ticks_diff(now, self.last_tx) >= 20):
            chunk = self.outgoing[self.out_offset:self.out_offset + 20]
            try:
                self.ble.gatts_notify(self.conn, self.tx, chunk)
            except OSError:
                return
            self.out_offset += len(chunk)
            self.last_tx = now
            if self.out_offset == len(self.outgoing):
                self.outgoing = b''
                self.out_offset = 0

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.network.departed_client()
        self.ble.active(False)
        self.incoming = b''
        self.requests = []
        self.outgoing = b''
        print('BLE stopped; established Wi-Fi connection is retained')


async def run_async(duration_s=None):
    import asyncio
    from mqtt_telemetry import hardware_service
    print('START:', VERSION, '; BLE window=300s; MPU6050 target=50Hz; MQTT TLS=verified')
    controller = WiFiControl()
    bus, worker = None, None
    started = time.ticks_ms()
    try:
        telemetry, bus = hardware_service(controller.wlan)
        controller.telemetry = telemetry
        worker = asyncio.create_task(telemetry.worker())
        last_ble = time.ticks_ms()
        last_log = last_ble
        while duration_s is None or time.ticks_diff(time.ticks_ms(), started) < duration_s * 1000:
            telemetry.step()
            now = time.ticks_ms()
            if time.ticks_diff(now, last_ble) >= 10:
                controller.step()
                last_ble = now
            if time.ticks_diff(now, last_log) >= 10000:
                print('Telemetry:', json.dumps(telemetry.status()))
                last_log = now
            # Notice unexpected task failures instead of silently leaving a dead
            # background worker while the BLE UI appears healthy.
            if worker.done():
                await worker
                raise RuntimeError('MQTT worker stopped unexpectedly')
            await asyncio.sleep_ms(2)
    finally:
        try:
            if worker is not None:
                worker.cancel()
                try:
                    await worker
                except asyncio.CancelledError:
                    pass
        finally:
            try:
                controller.close()
            finally:
                if bus is not None:
                    bus.deinit()
                if controller.telemetry is not None:
                    if controller.telemetry.led is not None:
                        controller.telemetry.led.off()
                    print('FINAL:', json.dumps(controller.telemetry.status()))
                print('COMPLETE: BLE, sensor and MQTT controller stopped')


def run(duration_s=None):
    import asyncio
    asyncio.run(run_async(duration_s))


if __name__ == '__main__':
    run(globals().get('TEST_SECONDS'))
