"""MicroPython MPU6050 -> MQTT 3.1.1 over verified TLS (no pip dependencies).
Hardware imports are deferred so framing, buffering and failures can be host-tested.
"""
import json
import struct
import time
from binascii import hexlify

BROKER = 'k2f27fd8.ala.asia-southeast1.emqxsl.com'
PORT = 8883
USERNAME = 'tkfk_mqtt'
CONFIG_FILE = 'device_config.json'
CA_FILE = 'emqx-ca.der'
PERIOD_MS = 20
BATCH_MS = 1000
MAX_BATCHES = 3
IO_TIMEOUT = 10


def load_config(path=CONFIG_FILE):
    try:
        with open(path) as source:
            config = json.load(source)
    except OSError:
        return None, 'missing_config'
    except ValueError:
        return None, 'invalid_config'
    if (not isinstance(config, dict)
            or not isinstance(config.get('mqtt_password'), str)
            or not 1 <= len(config['mqtt_password'].encode()) <= 256):
        return None, 'invalid_config'
    # Fixed broker: credentials cannot be redirected through a config typo.
    return config, None


def mqtt_string(value):
    if isinstance(value, str):
        value = value.encode()
    if len(value) > 65535:
        raise ValueError('mqtt_string_too_long')
    return struct.pack('>H', len(value)) + value


def frame(header, body):
    size = len(body)
    if size > 32768:
        raise ValueError('mqtt_packet_too_large')
    prefix = bytearray((header,))
    while True:
        digit = size % 128
        size //= 128
        prefix.append(digit | (128 if size else 0))
        if not size:
            break
    return bytes(prefix) + body


def connect_packet(client_id, password, will_topic, will_payload):
    # Clean session, username/password, retained QoS1 last will; keepalive 30s.
    body = b'\x00\x04MQTT\x04\xee\x00\x1e'
    for value in (client_id, will_topic, will_payload, USERNAME, password):
        body += mqtt_string(value)
    return frame(0x10, body)


class MQTTError(Exception):
    pass


class MQTTSession:
    """One outstanding QoS1 publish; exact PUBACK required before dequeueing.

    Own the socket before the first await so failed/cancelled TLS handshakes
    cannot leak sockets. MicroPython Stream handles nonblocking TLS I/O.
    """
    def __init__(self):
        self.sock = None
        self.stream = None
        self.packet_id = 0
        self.reader_task = None
        self.ack = None
        self.ack_event = None
        self.command_topic = None
        self.command_callback = None

    async def send(self, packet):
        self.stream.write(packet)
        await self.stream.drain()

    async def receive(self):
        header = (await self.stream.readexactly(1))[0]
        size, multiplier = 0, 1
        for _ in range(4):
            digit = (await self.stream.readexactly(1))[0]
            size += (digit & 127) * multiplier
            if size > 1024:
                raise MQTTError('oversized_broker_packet')
            if not digit & 128:
                return header, await self.stream.readexactly(size)
            multiplier *= 128
        raise MQTTError('invalid_remaining_length')

    async def connect(self, client_id, password, will_topic, will_payload):
        import asyncio
        import socket
        import ssl
        from errno import EINPROGRESS
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_verify_locations(cafile=CA_FILE)
        # getaddrinfo is blocking in MicroPython. Any resulting sampling gap is
        # measured, not hidden by inventing catch-up sensor samples.
        address = socket.getaddrinfo(BROKER, PORT, 0, socket.SOCK_STREAM)[0]
        self.sock = socket.socket(address[0], address[1], address[2])
        self.sock.setblocking(False)
        try:
            self.sock.connect(address[-1])
        except OSError as exc:
            if exc.args[0] != EINPROGRESS:
                raise
        self.sock = context.wrap_socket(self.sock, server_hostname=BROKER,
                                        do_handshake_on_connect=False)
        self.sock.setblocking(False)
        self.stream = asyncio.StreamReader(self.sock)
        await self.send(connect_packet(client_id, password, will_topic, will_payload))
        header, body = await self.receive()
        if header != 0x20 or len(body) != 2 or body[0] != 0:
            raise MQTTError('invalid_connack')
        if body[1]:
            names = {1: 'protocol_rejected', 2: 'client_id_rejected',
                     3: 'broker_unavailable', 4: 'bad_credentials', 5: 'not_authorized'}
            raise MQTTError(names.get(body[1], 'connect_rejected'))

    async def wait_ack(self):
        if self.reader_task is None:
            return await self.receive()
        await self.ack_event.wait()
        result = self.ack
        self.ack = None
        self.ack_event.clear()
        return result

    async def subscribe_commands(self, topic, callback):
        import asyncio
        self.command_topic, self.command_callback = topic.encode(), callback
        self.packet_id = self.packet_id % 65535 + 1
        await self.send(frame(0x82, struct.pack('>H', self.packet_id) + mqtt_string(topic) + b'\x00'))
        # Single receive owner; commands can arrive before SUBACK.
        while True:
            header, body = await self.receive()
            if header >> 4 == 3:
                self.dispatch_command(header, body)
                continue
            if header != 0x90 or body != struct.pack('>H', self.packet_id) + b'\x00':
                raise MQTTError('command_subscription_rejected')
            break
        self.ack_event = asyncio.Event()
        self.reader_task = asyncio.create_task(self.read_loop())

    def dispatch_command(self, header, body):
        # Subscription requests QoS0, so the broker must never deliver QoS1/2.
        if (header >> 1) & 3 or len(body) < 2:
            raise MQTTError('invalid_command_packet')
        length = struct.unpack('>H', body[:2])[0]
        if length > len(body) - 2:
            raise MQTTError('invalid_command_topic')
        if body[2:2 + length] == self.command_topic:
            self.command_callback(body[2 + length:], bool(header & 1))

    async def read_loop(self):
        while True:
            header, body = await self.receive()
            if header >> 4 == 3:
                self.dispatch_command(header, body)
            elif header == 0x40 and self.ack is None:
                self.ack = (header, body)
                self.ack_event.set()
            else:
                raise MQTTError('unexpected_broker_packet')

    async def stop_reader(self):
        import asyncio
        if self.reader_task is not None:
            task, self.reader_task = self.reader_task, None
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except (OSError, EOFError, MQTTError):
                pass

    async def publish(self, topic, payload, retain=False):
        self.packet_id = self.packet_id % 65535 + 1
        body = mqtt_string(topic) + struct.pack('>H', self.packet_id) + payload
        await self.send(frame(0x33 if retain else 0x32, body))
        header, body = await self.wait_ack()
        if header != 0x40 or body != struct.pack('>H', self.packet_id):
            raise MQTTError('invalid_puback')

    def close(self):
        # No DISCONNECT: the broker publishes the retained offline last will,
        # including on controlled stop. No network awaits during cancellation.
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        self.stream = None


async def sync_clock():
    """Bounded, nonce-matched NTP query. NTP itself is NOT authenticated."""
    import asyncio
    import socket
    import os
    import machine
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        address = socket.getaddrinfo('pool.ntp.org', 123, socket.AF_INET,
                                     socket.SOCK_DGRAM)[0][-1]
        sock.setblocking(False)
        sock.connect(address)
        request = bytearray(48)
        request[0] = 0x23
        request[40:48] = os.urandom(8)
        stream = asyncio.StreamReader(sock)
        stream.write(request)
        await asyncio.wait_for(stream.drain(), 3)
        reply = await asyncio.wait_for(stream.read(48), 3)
        if (len(reply) != 48 or reply[0] & 7 != 4 or reply[0] >> 6 == 3
                or not 1 <= reply[1] <= 15 or reply[24:32] != request[40:48]):
            raise MQTTError('invalid_ntp_reply')
        seconds = struct.unpack('>I', reply[40:44])[0]
        delta = 2208988800 if time.gmtime(0)[0] == 1970 else 3155673600
        utc = time.gmtime(seconds - delta)
        if not 2025 <= utc[0] <= 2035:
            raise MQTTError('invalid_ntp_time')
        machine.RTC().datetime((utc[0], utc[1], utc[2], utc[6],
                                utc[3], utc[4], utc[5], 0))
    finally:
        sock.close()


class MPU6050:
    def __init__(self, bus):
        self.bus = bus
        self.address = None

    def initialize(self):
        for address in self.bus.scan():
            if address in (0x68, 0x69) and self.bus.readfrom_mem(address, 0x75, 1)[0] == 0x68:
                self.address = address
                break
        else:
            raise OSError('sensor_not_found')
        self.bus.writeto_mem(self.address, 0x6B, b'\x01')
        time.sleep_ms(100)
        # +/-2g, +/-250 deg/s, ~21Hz low-pass, 1kHz/(19+1)=50Hz.
        for register, value in ((0x6C, 0), (0x1A, 4), (0x19, 19), (0x1B, 0), (0x1C, 0)):
            self.bus.writeto_mem(self.address, register, bytes((value,)))

    def sample(self):
        if not self.bus.readfrom_mem(self.address, 0x3A, 1)[0] & 1:
            return None
        raw = struct.unpack('>7h', self.bus.readfrom_mem(self.address, 0x3B, 14))
        return ([round(v / 16384, 4) for v in raw[:3]]
                + [round(v / 131, 3) for v in raw[4:]]
                + [round(raw[3] / 340 + 36.53, 2)])


class Telemetry:
    def __init__(self, wlan, sensor, device_id, boot_id, config=None, config_error=None):
        self.wlan, self.sensor = wlan, sensor
        self.device_id, self.boot_id = device_id, boot_id
        self.config, self.config_error = config, config_error
        self.prefix = 'esp32/' + device_id
        self.queue = []
        self.rows = []
        self.sequence = 0
        self.sampled = 0
        self.missed_slots = 0
        self.dropped_samples = 0
        self.published = 0
        self.max_gap_ms = 0
        self.previous_sample = None
        self.uptime_ms = 0
        self.last_tick = time.ticks_ms()
        self.next_sample = self.last_tick
        self.batch_started = self.last_tick
        self.retry_sensor_at = self.last_tick
        self.sensor_ready = False
        self.session = None
        self.state = 'waiting_config' if config is None else 'waiting_wifi'
        self.last_error = config_error
        self.led = None

    def status(self):
        result = {'device_id': self.device_id, 'boot_id': self.boot_id,
                'state': self.state, 'error': self.last_error,
                'sensor_ready': self.sensor_ready, 'target_hz': 50,
                'sampled': self.sampled, 'missed_slots': self.missed_slots,
                'dropped_samples': self.dropped_samples,
                'published_batches': self.published, 'queued_batches': len(self.queue),
                'max_gap_ms': self.max_gap_ms, 'uptime_ms': self.uptime_ms}
        if self.led is not None:
            result['led'] = self.led.status()
        return result

    def step(self):
        if self.led is not None:
            self.led.step()
        now = time.ticks_ms()
        self.uptime_ms += time.ticks_diff(now, self.last_tick)
        self.last_tick = now
        if not self.sensor_ready and time.ticks_diff(now, self.retry_sensor_at) >= 0:
            self.retry_sensor_at = time.ticks_add(now, 5000)
            try:
                self.sensor.initialize()
                self.sensor_ready = True
                self.next_sample = time.ticks_ms()
                print('MPU6050 ready: 50Hz target, SDA=8 SCL=9')
            except OSError:
                pass
        late = time.ticks_diff(now, self.next_sample)
        if self.sensor_ready and late >= 0:
            self.missed_slots += late // PERIOD_MS
            self.next_sample = time.ticks_add(now, PERIOD_MS - late % PERIOD_MS)
            try:
                axes = self.sensor.sample()
                if axes is not None:
                    if self.previous_sample is not None:
                        self.max_gap_ms = max(self.max_gap_ms, self.uptime_ms - self.previous_sample)
                    self.previous_sample = self.uptime_ms
                    self.rows.append([self.uptime_ms] + axes)
                    self.sampled += 1
            except OSError:
                self.sensor_ready = False
        if time.ticks_diff(now, self.batch_started) >= BATCH_MS:
            self.batch_started = now
            if self.rows:
                batch = {'seq': self.sequence, 'samples': self.rows}
                self.rows = []
                self.sequence += 1
                # Drop the oldest unsent batch, not the in-flight one (it lives
                # outside this queue). Bound RAM even through long outages.
                if len(self.queue) >= MAX_BATCHES:
                    self.dropped_samples += len(self.queue.pop(0)['samples'])
                self.queue.append(batch)

    def encode_batch(self, batch):
        result = {'schema': 1, 'device_id': self.device_id, 'boot_id': self.boot_id,
                  'seq': batch['seq'], 'target_hz': 50,
                  'fields': ['uptime_ms', 'ax_g', 'ay_g', 'az_g',
                             'gx_dps', 'gy_dps', 'gz_dps', 'temp_c'],
                  'missed_slots': self.missed_slots,
                  'dropped_samples': self.dropped_samples, 'samples': batch['samples']}
        return json.dumps(result).encode()

    async def worker(self):
        import asyncio
        retry_s = 1
        clock_valid = False
        inflight = None
        while True:  # Production worker; finite runner always cancels/awaits it.
            if self.config is None or not self.wlan.isconnected():
                self.state = 'waiting_config' if self.config is None else 'waiting_wifi'
                await asyncio.sleep(1)
                continue
            try:
                if not clock_valid:
                    self.state = 'syncing_clock'
                    await sync_clock()
                    clock_valid = True
                self.state = 'connecting'
                self.session = MQTTSession()
                will = json.dumps({'online': False, 'device_id': self.device_id,
                                   'boot_id': self.boot_id}).encode()
                await asyncio.wait_for(self.session.connect(
                    'esp32-' + self.device_id, self.config['mqtt_password'],
                    self.prefix + '/status', will), IO_TIMEOUT)
                if self.led is not None:
                    await asyncio.wait_for(self.session.subscribe_commands(
                        self.prefix + '/led/set', self.led.command), IO_TIMEOUT)
                self.state, self.last_error = 'online', None
                retry_s = 1
                last_status = None
                print('MQTT connected (verified TLS):', self.prefix)
                while self.wlan.isconnected():
                    if self.led is not None and self.session.reader_task.done():
                        await self.session.reader_task
                    now = time.ticks_ms()
                    if last_status is None or time.ticks_diff(now, last_status) >= 15000:
                        status = self.status()
                        status['online'] = True
                        await asyncio.wait_for(self.session.publish(
                            self.prefix + '/status', json.dumps(status).encode(), True), IO_TIMEOUT)
                        last_status = now
                    if inflight is None and self.queue:
                        inflight = self.queue.pop(0)
                    if inflight is not None:
                        await asyncio.wait_for(self.session.publish(
                            self.prefix + '/telemetry', self.encode_batch(inflight)), IO_TIMEOUT)
                        self.published += 1
                        inflight = None
                    await asyncio.sleep_ms(20)
                self.state = 'waiting_wifi'
            except (OSError, EOFError, ValueError, MQTTError, asyncio.TimeoutError) as exc:
                self.state = 'retry_wait'
                # Only our own MQTTError strings are safe to expose. SSL/socket
                # exception messages and config contents are never logged.
                self.last_error = str(exc) if isinstance(exc, MQTTError) else type(exc).__name__
                print('MQTT retry:', self.last_error, '; delay_s=', retry_s)
            finally:
                if self.led is not None:
                    self.led.off()
                if self.session is not None:
                    try:
                        if self.led is not None:
                            await self.session.stop_reader()
                    finally:
                        self.session.close()
                        self.session = None
                # Do not replay an arbitrarily old batch after a long outage.
                # Delivery may have succeeded before the ACK was lost: consumers
                # deduplicate by (device_id, boot_id, seq).
                if inflight is not None:
                    self.dropped_samples += len(inflight['samples'])
                    inflight = None
            await asyncio.sleep(retry_s)
            retry_s = min(30, retry_s * 2)


def hardware_service(wlan):
    import machine
    import os
    device_id = hexlify(machine.unique_id()).decode()
    boot_id = hexlify(os.urandom(6)).decode()
    config, error = load_config()
    bus = machine.I2C(0, sda=machine.Pin(8), scl=machine.Pin(9),
                      freq=400000, timeout=50000)
    import neopixel
    from led_control import LEDControl
    service = Telemetry(wlan, MPU6050(bus), device_id, boot_id, config, error)
    service.led = LEDControl(neopixel.NeoPixel(machine.Pin(48), 1), boot_id)
    return service, bus
