"""MicroPython-safe Wi-Fi profiles and cooperative reconnect controller.
No scans, sleeps, secrets in logs, MQTT operations, or desktop dependencies.
"""
import json
import os
from binascii import hexlify, unhexlify

ROLES = ('primary', 'fallback')
RESET_MS = 300
CONNECT_MS = 20000


def valid_credentials(ssid, password):
    return (isinstance(ssid, bytes) and 1 <= len(ssid) <= 32
            and isinstance(password, str) and len(password.encode()) <= 64)


class ProfileStore:
    def __init__(self, path='wifi_profiles.json'):
        self.path = path
        self.profiles = {}
        self.error = None
        try:
            with open(path) as file:
                raw = file.read(4097)
            if len(raw) > 4096:
                raise ValueError()
            data = json.loads(raw)
            if (not isinstance(data, dict) or type(data.get('schema')) is not int
                    or data['schema'] != 1 or set(data) - set(('schema',) + ROLES)):
                raise ValueError()
            for role in ROLES:
                item = data.get(role)
                if item is not None:
                    if not isinstance(item, dict) or set(item) != set(('ssid_hex', 'password')):
                        raise ValueError()
                    ssid = unhexlify(item['ssid_hex'])
                    if not valid_credentials(ssid, item['password']):
                        raise ValueError()
                    self.profiles[role] = (ssid, item['password'])
        except OSError as exc:
            # ENOENT is normal on first boot. Do not echo file/exception content.
            self.error = None if exc.args and exc.args[0] == 2 else 'profile_read_failed'
        except (ValueError, TypeError, UnicodeError):
            self.profiles = {}
            self.error = 'profile_invalid'

    def _write(self, profiles):
        temp = self.path + '.tmp'
        data = {'schema': 1}
        for role, credentials in profiles.items():
            data[role] = {'ssid_hex': hexlify(credentials[0]).decode(), 'password': credentials[1]}
        try:
            with open(temp, 'w') as file:
                file.write(json.dumps(data))
                file.flush()
            # On ESP32 VFS this replaces atomically; never remove the good file
            # first. A failed rename preserves the last working profile.
            os.rename(temp, self.path)
        except OSError:
            try:
                os.remove(temp)
            except OSError:
                pass
            self.error = 'profile_save_failed'
            return False
        self.profiles = profiles
        self.error = None
        return True

    def save(self, role, ssid, password):
        if role not in ROLES or not valid_credentials(ssid, password):
            raise ValueError('Invalid Wi-Fi profile')
        profiles = dict(self.profiles)
        profiles[role] = (ssid, password)
        return self._write(profiles)

    def forget(self):
        return self._write({})


class AutoWiFi:
    def __init__(self, wlan, store, clock, result):
        self.wlan, self.store, self.clock, self.result = wlan, store, clock, result
        self.pending = None
        self.candidate = None
        self.paused = False
        self.role_index = 0
        self.failures = 0
        self.last_end = clock.ticks_ms()
        self.delay_ms = 0
        self.had_connection = wlan.isconnected()
        self.lost_since = None
        self.active_role = None
        self.last_error = None

    def cancel(self):
        self.pending = self.candidate = None
        self.wlan.disconnect()

    def pause(self):
        self.paused = True
        self.cancel()

    def departed_client(self):
        # Losing BLE never cancels the independent automatic reconnection task.
        if self.pending is not None and self.pending['id'] is not None:
            self.cancel()
            self.last_end = self.clock.ticks_ms()
            self.delay_ms = 1000

    def prepare_scan(self):
        if self.pending is not None and self.pending['id'] is not None:
            return False
        if self.pending is not None:
            self.cancel()
        self.role_index = self.failures = 0
        self.last_end = self.clock.ticks_ms()
        self.delay_ms = 30000
        return True

    def connect(self, request_id, ssid, password, role=None):
        if not valid_credentials(ssid, password) or role not in (None,) + ROLES:
            raise ValueError('Invalid Wi-Fi connection')
        if self.pending is not None and self.pending['id'] is not None:
            return False
        if self.pending is not None:
            self.cancel()
        self.paused = False
        self.role_index = self.failures = 0
        self._begin(request_id, ssid, password, role, False)
        return True

    def _begin(self, request_id, ssid, password, role, automatic):
        self.wlan.disconnect()
        self.wlan.active(False)
        self.candidate = (ssid, password, role)
        self.pending = {'id': request_id, 'phase': 'reset', 'started': self.clock.ticks_ms(),
                        'ssid': ssid, 'password': password, 'automatic': automatic, 'role': role}

    def _failed(self, error, status=None, elapsed=None):
        attempt = self.pending
        self.pending = self.candidate = None
        try:
            self.wlan.disconnect()
        except OSError:
            pass
        self.last_error = error
        self.last_end = self.clock.ticks_ms()
        self.delay_ms = 1000
        if attempt['id'] is not None:
            fields = {'error': error}
            if status is not None:
                fields.update(status=status, elapsed_ms=elapsed)
            self.result(attempt['id'], False, **fields)
        # Automatic failures rotate to the other saved profile before backoff.
        print('Wi-Fi attempt failed:', error, 'status:', status, '; retry remains available')

    def step(self):
        try:
            self._step()
        except OSError:
            if self.pending is not None:
                self._failed('wifi_operation_failed')
            else:
                self.last_error = 'wifi_operation_failed'
            self.last_end = self.clock.ticks_ms()
            self.delay_ms = 5000

    def _step(self):
        now = self.clock.ticks_ms()
        if self.pending is not None:
            attempt = self.pending
            if attempt['phase'] == 'reset':
                if self.clock.ticks_diff(now, attempt['started']) < RESET_MS:
                    return
                try:
                    self.wlan.active(True)
                    self.wlan.config(reconnects=2)
                    self.wlan.connect(attempt.pop('ssid'), attempt.pop('password'))
                except (OSError, ValueError):
                    self._failed('wifi_start_failed')
                    return
                if self.pending is not attempt:
                    self.wlan.disconnect()
                    return
                attempt['phase'], attempt['started'] = 'connecting', now
                return
            connected = self.wlan.isconnected()
            if self.pending is not attempt:
                return
            if connected:
                credentials = self.candidate
                self.pending = self.candidate = None
                self.had_connection = True
                self.lost_since = None
                self.failures = self.role_index = 0
                self.last_error = None
                self.active_role = attempt['role']
                fields = {'saved': False, 'save_role': attempt['role']}
                if not attempt['automatic'] and attempt['role'] is not None:
                    fields['saved'] = self.store.save(attempt['role'], credentials[0], credentials[1])
                    if not fields['saved']:
                        fields['save_error'] = self.store.error
                if attempt['id'] is not None:
                    self.result(attempt['id'], True, **fields)
                print('Wi-Fi connected; automatic reconnect ready')
            elif self.clock.ticks_diff(now, attempt['started']) >= CONNECT_MS:
                self._failed('wifi_connection_failed', self.wlan.status(), self.clock.ticks_diff(now, attempt['started']))
            return
        if self.paused:
            return
        if self.wlan.isconnected():
            self.had_connection = True
            self.lost_since = None
            return
        if self.had_connection:
            if self.lost_since is None:
                self.lost_since = now
            # Give the Wi-Fi driver's own bounded retries a short head start.
            if self.clock.ticks_diff(now, self.lost_since) < 3000:
                return
            self.had_connection = False
            self.role_index = self.failures = 0
            self.last_end, self.delay_ms = now, 0
        roles = [r for r in ROLES if r in self.store.profiles]
        if not roles or self.clock.ticks_diff(now, self.last_end) < self.delay_ms:
            return
        if self.role_index >= len(roles):
            self.role_index = 0
            self.failures = min(self.failures + 1, 5)
            self.last_end = now
            self.delay_ms = min(60000, 5000 * (2 ** (self.failures - 1)))
            return
        role = roles[self.role_index]
        self.role_index += 1
        ssid, password = self.store.profiles[role]
        self._begin(None, ssid, password, role, True)

    def status(self):
        return {'enabled': not self.paused, 'saved_roles': [r for r in ROLES if r in self.store.profiles],
                'active_role': self.active_role, 'attempting': self.pending is not None,
                'storage_error': self.store.error, 'last_error': self.last_error}
