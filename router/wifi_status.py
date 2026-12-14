"""Small, read-only AP summary. Probe only authenticated viewers' active paths."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import ipaddress
import json
from pathlib import Path
import re
import socket
import ssl
import subprocess
import time

ROOT = Path('/etc/photonicat-vpn')
NET = Path('/sys/class/net')
EXTRA = Path('/var/run/photonicat-extra-wifi/ready.json')


def read(path, fallback=None):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback


def group(name):
    conn = http.client.HTTPConnection('127.0.0.1', 19090, timeout=.35)
    try:
        token = (ROOT / 'api-secret').read_text().strip()
        conn.request('GET', '/proxies/' + name, headers={'Authorization': 'Bearer ' + token})
        response = conn.getresponse()
        if response.status == 200:
            return json.loads(response.read(262144)).get('now')
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        conn.close()


def primary_path():
    state = read(ROOT / 'state.json', {})
    if state.get('active') == 'mihomo':
        selected = group('PC-Mihomo')
        if selected == 'PC-Auto':
            selected = group('PC-Auto')
        if selected and selected not in ('DIRECT', 'REJECT', 'PASS'):
            return 'Mihomo', selected, 'pcmh0', 23500
    if state.get('active') == 'amneziawg':
        current = read(Path('/var/run/photonicat-vpn-awg.json'), {}).get('profile')
        if current and current == state.get('amneziawg'):
            profiles = read(ROOT / 'profiles.json', [])
            name = next((p.get('label') for p in profiles if p.get('id') == current), None)
            return 'AmneziaWG', name or current, 'pcawg0', 23500
    return 'VPN', '', '', 23500


def active_aps(aps, wan):
    ports = read(ROOT / 'ports.json', {})
    by_bridge = {ports.get('wifi_bridge', 'br-pcwifi'): 'vpn',
                 ports.get('direct_bridge', 'br-pcdirect'): 'direct',
                 ports.get('lan_bridge', 'br-lan'): ports.get('lan_mode') if ports.get('lan_enabled') else None,
                 'br-pcextra': 'extra'}
    primary = None
    for name, ssid, freq, channel in aps:
        try:
            bridge = (NET / name / 'master').resolve(strict=True).name
        except (OSError, RuntimeError):
            bridge = ''
        mode = by_bridge.get(bridge)
        if mode == 'extra':
            node = read(EXTRA, {}).get('node')
            path = ('Mihomo', node or '', 'pcmh1' if node else '', 23503)
        elif mode == 'vpn':
            primary = primary or primary_path()
            path = primary
        elif mode == 'direct':
            # The Direct bridge is unmarked. LAN in Direct has its own policy.
            path = ('Direct', '', wan, 23499 if bridge == ports.get('lan_bridge') else 0)
        else:
            path = ('', '', '', 0)
        engine, profile, dev, mark = path
        index = None
        if dev and re.fullmatch(r'[\w.-]{1,15}', dev):
            try:
                index = socket.if_nametoindex(dev)
            except OSError:
                pass
        row = dict(ssid=ssid, freq=freq, channel=channel, engine=engine, profile=profile)
        yield row, (dev, mark, index, profile) if index else None


def probe(key):
    dev, mark, index, _ = key
    try:
        route = json.loads(subprocess.check_output(
            ['ip', '-j', '-4', 'route', 'get', '1.1.1.1', 'mark', str(mark)],
            timeout=2, stderr=subprocess.DEVNULL))[0]
        if route.get('dev') != dev or socket.if_nametoindex(dev) != index:
            return None
        # Bind to the device in addition to the mark. Even if the VPN rule
        # disappears between route lookup and TCP connect, never try WAN.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(4)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, dev.encode() + b'\0')
            sock.setsockopt(socket.SOL_SOCKET, getattr(socket, 'SO_MARK', 36), mark)
            sock.connect(('1.1.1.1', 443))
            with ssl.create_default_context().wrap_socket(sock, server_hostname='one.one.one.one') as conn:
                conn.sendall(b'GET /cdn-cgi/trace HTTP/1.1\r\nHost: one.one.one.one\r\nConnection: close\r\n\r\n')
                response = http.client.HTTPResponse(conn)
                response.begin()
                if response.status == 200:
                    fields = dict(line.split('=', 1) for line in response.read(4096).decode().splitlines() if '=' in line)
                    address = ipaddress.IPv4Address(fields['ip'])
                    if address.is_global and socket.if_nametoindex(dev) == index:
                        return str(address)
    except (OSError, AttributeError, KeyError, ValueError, IndexError, http.client.HTTPException, subprocess.SubprocessError):
        return None


class WifiStatus:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='wifi-ip')
        self.entries = {}

    def update(self, paths, now):
        rows, active = [], set()
        for row, key in paths:
            result = dict(row, ip=None, checking=False)
            rows.append(result)
            if not key:
                continue
            active.add(key)
            timestamp, future = self.entries.get(key, (0, None))
            if future and future.done():
                address = None if future.exception() else future.result()
                if now - timestamp < (90 if address else 20):
                    result['ip'] = address
                    continue
                future = None
            if future is None:
                self.entries[key] = now, self.pool.submit(probe, key)
            result['checking'] = True
        for key in set(self.entries) - active:
            self.entries.pop(key)[1].cancel()
        return rows
