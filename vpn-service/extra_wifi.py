"""A second BSS with its own fail-closed Mihomo path on PhotonicatWrt."""
import ctypes
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

import manager as m
from exit_family import proxy_fingerprint, POLICY

SERVICE = '/etc/init.d/photonicat-extra-wifi'
BRIDGE = 'br-pcextra'
TUN = 'pcmh1'
TABLE = 23503
# Even with auto-route off Mihomo installs an IPv6 oif rule. Do not use
# the primary instance's default table (2022).
TUN_TABLE = 23504
SECTION = 'pcat_extra'
WORK = Path('/var/run/photonicat-extra-wifi')
READY = WORK / 'ready.json'
PAUSE = m.ROOT / 'extra-paused.json'
CORE = m.BIN / 'mihomo'
ROOT = m.ROOT / 'mihomo'


class ExtraError(ValueError):
    pass


def read(path):
    return json.loads(path.read_text())


def primary(config):
    candidates = []
    for device, radio in config.items():
        if radio.get('band') != '5g' or 'pci' not in radio.get('path', '').lower():
            continue
        interfaces = [(name, item) for name, item in config.items()
                      if item.get('device') == device and name != SECTION]
        aps = [item for _, item in interfaces if item.get('mode') == 'ap']
        if len(aps) == 1 and all(item.get('mode') == 'ap' or item.get('disabled') == '1'
                                 for _, item in interfaces):
            candidates.append((device, aps[0]))
    if len(candidates) != 1:
        raise ExtraError('Нужна одна доступная точка 5 ГГц на плате PCIe.')
    device, ap = candidates[0]
    extra = config.get(SECTION)
    if extra is not None and (extra.get('device') != device or extra.get('mode') != 'ap'
                              or extra.get('network') != 'pcextra' or extra.get('pcat_owner') != '1'):
        raise ExtraError('Вторая сеть уже занята другой конфигурацией.')
    return device, ap


def ap_online():
    try:
        return any((port / 'carrier').read_text().strip() == '1'
                   for port in (Path('/sys/class/net') / BRIDGE / 'brif').glob('*'))
    except OSError:
        return False


def snapshot(config):
    device, _ = primary(config)
    ap = config.get(SECTION, {})
    enabled = ap.get('disabled') == '0'
    node = ap.get('pcat_node', '')
    try:
        running = (enabled and not PAUSE.exists() and read(READY).get('node') == node and m.interface_up(TUN))
    except (OSError, ValueError):
        running = False
    ready = running and ap_online()
    return dict(paused=PAUSE.exists(), running=running, device=device, configured=bool(ap), enabled=enabled, ssid=ap.get('ssid', ''),
                node=node, ready=ready, band='5g')


def validate(args, config):
    device, base = primary(config)
    old = config.get(SECTION, {})
    ssid, password = args['ssid'], args['password']
    if type(args['enabled']) is not bool or not all(isinstance(v, str) for v in (ssid, password, args['node'])):
        raise ExtraError('Некорректные параметры сети.')
    if not ssid.strip() or len(ssid.encode()) > 32 or not ssid.isprintable() or ssid == base.get('ssid'):
        raise ExtraError('Укажи другое имя сети длиной до 32 байт.')
    key = password or old.get('key', '')
    if not 8 <= len(key) <= 63 or not key.isascii() or not key.isprintable():
        raise ExtraError('Пароль должен содержать от 8 до 63 печатных символов ASCII.')
    if args['enabled'] and config[device].get('disabled') == '1' and base.get('disabled') != '1':
        raise ExtraError('Сначала включи основную точку 5 ГГц.')
    if not args['enabled'] and not old:
        raise ExtraError('Выбери сервер и включи вторую сеть.')
    return device, key


def selected_proxy(config, node):
    import yaml
    matches = []
    for provider in config['proxy-providers'].values():
        path = (ROOT / provider.get('path', '')).resolve()
        if ROOT.resolve() not in path.parents or not path.is_file():
            continue
        opts = provider.get('override', {})
        prefix = opts.get('additional-prefix', '')
        suffix = opts.get('additional-suffix', '')
        try:
            data = yaml.safe_load(path.read_text())
        except yaml.YAMLError:
            continue
        for item in data.get('proxies', []) if isinstance(data, dict) else []:
            if isinstance(item, dict) and prefix + str(item.get('name', '')) + suffix == node:
                matches.append(item)
    if len(matches) != 1 or str(matches[0].get('type')).lower() in (
            'none', 'direct', 'reject', 'pass', 'compatible', 'dns', 'relay', 'select', 'fallback'):
        raise ExtraError('Сервер недоступен. Выбери другой профиль Mihomo.')
    return matches[0]


def build(node):
    source = read(ROOT / 'config.json')
    proxy = selected_proxy(source, node)
    # Keep the main stack, MTU and GSO. Never inherit a controller, fallback
    # group, provider URL or a socket bound to the primary tunnel.
    listener = next(x for x in source['listeners'] if x.get('type') == 'tun')
    tun = {k: listener[k] for k in ('stack', 'mtu', 'gso') if k in listener}
    tun.update({'type': 'tun', 'name': 'extra-tun', 'device': TUN, 'proxy': 'Extra',
                'iproute2-table-index': TUN_TABLE, 'iproute2-rule-index': 23505,
                'auto-route': False, 'auto-detect-interface': False, 'dns-hijack': [],
                'inet4-address': ['198.19.0.5/30'], 'inet6-address': ['fd70:ca7::5/126']})
    policy = read(POLICY) if POLICY.exists() else {}
    closed = (proxy_fingerprint(proxy) in policy.get('mihomo_fingerprints', [])
              or node in policy.get('mihomo_nodes', []))
    outbound = dict(proxy, name='Extra')
    for key in ('dialer-proxy', 'interface-name', 'routing-mark'):
        outbound.pop(key, None)
    result = {'mode': 'rule', 'ipv6': True, 'log-level': 'error', 'routing-mark': m.SOCKET_MARK,
              'listeners': [tun], 'proxies': [outbound], 'rules': ['MATCH,Extra']}
    if source.get('interface-name'):
        result['interface-name'] = source['interface-name']
    return result, closed


def guard(closed):
    ipv6 = ''
    if closed:
        ipv6 = f'iifname "{BRIDGE}" meta nfproto ipv6 counter reject with icmpv6 type no-route'
    return f'''table inet pcat_extra {{
 chain pcextra_mark {{
  type filter hook prerouting priority -139; policy accept;
  iifname "{BRIDGE}" meta mark set {TABLE}
 }}
 chain dns {{
  type nat hook prerouting priority -109; policy accept;
  iifname "{BRIDGE}" meta l4proto {{ tcp, udp }} th dport 53 dnat ip to 1.0.0.1
  iifname "{BRIDGE}" meta l4proto {{ tcp, udp }} th dport 53 dnat ip6 to 2606:4700:4700::1001
 }}
 chain input {{
  type filter hook input priority -11; policy accept;
  iifname "{BRIDGE}" meta l4proto {{ tcp, udp }} th dport {{ 53, 15453 }} counter drop
 }}
 chain forward {{
  type filter hook forward priority -11; policy accept;
  {ipv6}
  iifname "{BRIDGE}" oifname != "{TUN}" counter drop
  oifname "{BRIDGE}" iifname != "{TUN}" counter drop
 }}
 chain pcextra_nat {{
  type nat hook postrouting priority 94; policy accept;
  iifname "{BRIDGE}" oifname "{TUN}" counter masquerade
 }}
}}
'''


def prepare(closed):
    exists = m.run('nft', 'list', 'table', 'inet', 'pcat_extra', check=False).returncode == 0
    script = ('delete table inet pcat_extra\n' if exists else '') + guard(closed)
    subprocess.run(['nft', '-f', '-'], input=script, text=True, capture_output=True, check=True, timeout=5)
    for family in ('-4', '-6'):
        m.ensure_rule(family, TABLE, ['fwmark', TABLE], TABLE)
        m.run('ip', family, 'route', 'replace', 'unreachable', 'default', 'metric', 32760, 'table', TABLE)


def check_config(config):
    WORK.mkdir(mode=0o700, exist_ok=True)
    path = WORK / 'candidate.json'
    m.atomic(path, config)
    try:
        if m.run(CORE, '-t', '-d', WORK, '-f', path, check=False).returncode:
            raise ExtraError('Mihomo не принял этот профиль.')
    finally:
        path.unlink(missing_ok=True)


def serve(node, config, closed, changed):
    prepare(closed)
    path = WORK / 'config.json'
    m.atomic(path, config)
    # This supervisor is single-threaded. Never leave an orphaned second
    # core if procd needs to kill the supervisor rather than stop it cleanly.
    parent = os.getpid()
    libc = ctypes.CDLL(None)

    def bind_lifetime():
        if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent:
            os._exit(1)

    proc = subprocess.Popen([str(CORE), '-d', str(WORK), '-f', str(path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            preexec_fn=bind_lifetime)
    try:
        for _ in range(80):
            if proc.poll() is not None or changed():
                return
            if m.interface_up(TUN) and m.run('ip', '-6', 'route', 'show', 'table', TUN_TABLE,
                                              check=False).stdout.find(b'dev pcmh1 ') >= 0:
                break
            time.sleep(.1)
        else:
            return
        for family in ('-4', '-6'):
            m.run('ip', family, 'route', 'replace', 'default', 'dev', TUN, 'metric', 10, 'table', TABLE)
        rps = Path('/sys/class/net') / TUN / 'queues/rx-0/rps_cpus'
        primary_rps = Path('/sys/class/net/pcmh0/queues/rx-0/rps_cpus')
        # The second service can come up first during boot. Mirror the
        # live queue mask once the primary has settled, also after hotplug.
        def sync_queue():
            try:
                mask = primary_rps.read_text()
                if rps.read_text() != mask:
                    rps.write_text(mask)
            except OSError:
                pass

        sync_queue()
        m.atomic(READY, {'node': node})
        next_check = time.monotonic() + 10
        while proc.poll() is None and not changed():
            if time.monotonic() >= next_check:
                sync_queue()
                next_check = time.monotonic() + 10
            time.sleep(1)
    finally:
        READY.unlink(missing_ok=True)
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        # Mihomo can leave its detached oif policy rule on shutdown.
        m.run('ip', '-6', 'rule', 'del', 'oif', TUN, 'table', TUN_TABLE, check=False)
        path.unlink(missing_ok=True)


def stamp():
    files = [ROOT / 'config.json', POLICY, Path('/etc/config/wireless'), *sorted((ROOT / 'providers').glob('*'))]
    return [(p, p.stat().st_mtime_ns, p.stat().st_ino) for p in files if p.is_file()]


def watch():
    import uci
    WORK.mkdir(mode=0o700, exist_ok=True)
    READY.unlink(missing_ok=True)
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopped and not PAUSE.exists():
        try:
            before = stamp()
            ap = uci.Uci().get_all('wireless').get(SECTION, {})
            if ap.get('disabled') != '0':
                return
            node = ap['pcat_node']
            config, closed = build(node)
            # A change to an unrelated subscription or the primary profile
            # must not disconnect clients of the second tunnel.
            def changed():
                nonlocal before
                if stopped:
                    return True
                current = stamp()
                if current == before:
                    return False
                before = current
                saved = uci.Uci().get_all('wireless').get(SECTION, {})
                if saved.get('disabled') != '0' or saved.get('pcat_node') != node:
                    return True
                return build(node) != (config, closed)

            serve(node, config, closed, changed)
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
            READY.unlink(missing_ok=True)
        if not stopped:
            time.sleep(2)


def subnet():
    used = []
    for route in json.loads(m.run('ip', '-j', '-4', 'route', 'show', 'table', 'all').stdout):
        dst = route.get('dst', 'default')
        if dst != 'default':
            used.append(ipaddress.ip_network(dst, strict=False))
    for n in range(64, 241, 16):
        block = ipaddress.ip_network(f'172.16.{n}.0/24')
        if not any(block.overlaps(net) for net in used):
            return str(block[1])
    raise ExtraError('Нет свободной подсети для второй точки.')


def sections(address):
    return {
        'network': {
            'pcextra_dev': ('device', dict(name=BRIDGE, type='bridge', bridge_empty='1')),
            'pcextra': ('interface', dict(proto='static', device=BRIDGE, ipaddr=address,
                                         netmask='255.255.255.0', ip6assign='64', ip6class='local')),
        },
        'dhcp': {
            'pcextra': ('dhcp', dict(interface='pcextra', start='100', limit='100', leasetime='12h',
                                    dhcpv4='server', dhcpv6='server', ra='server', ra_default='2',
                                    dns_service='0')),
        },
        'firewall': {
            'pcextra': ('zone', dict(name='pcextra', network='pcextra', input='REJECT',
                                     output='ACCEPT', forward='REJECT')),
            'pcexit': ('zone', dict(name='pcexit', device=TUN, input='REJECT',
                                    output='ACCEPT', forward='REJECT', mtu_fix='1')),
            'pcextra_vpn': ('forwarding', dict(src='pcextra', dest='pcexit')),
            'pcextra_dhcp': ('rule', dict(src='pcextra', proto='udp', dest_port='67 547', target='ACCEPT')),
            'pcextra_nd': ('rule', dict(src='pcextra', proto='icmp', family='ipv6', target='ACCEPT')),
            'pcextra_app': ('rule', dict(src='pcextra', proto='tcp', family='ipv4', dest_port='24862', target='ACCEPT')),
        },
    }


def set_sections(ctx, package, entries):
    for name, (kind, options) in entries.items():
        ctx.set(package, name, kind)
        for key, value in options.items():
            ctx.set(package, name, key, value)
    ctx.commit(package)


def reload_network():
    m.run('ubus', 'call', 'network', 'reload')
    m.run('/etc/init.d/firewall', 'reload')
    m.run('/etc/init.d/dnsmasq', 'reload')
    m.run('/etc/init.d/odhcpd', 'reload')


def switch_worker(enabled, node):
    m.run(SERVICE, 'stop', check=False)
    if not m.interface_up(TUN):
        READY.unlink(missing_ok=True)
    for _ in range(35):
        if not m.interface_up(TUN) and not READY.exists():
            break
        time.sleep(.15)
    else:
        raise ExtraError('Предыдущий туннель ещё работает.')
    if enabled and not PAUSE.exists():
        m.run(SERVICE, 'start')
        for _ in range(45):
            if READY.is_file() and read(READY).get('node') == node and m.interface_up(TUN):
                break
            time.sleep(.2)
        else:
            raise ExtraError('Второй туннель не запустился.')


def pause(paused, revision):
    import uci
    config = uci.Uci().get_all('wireless')
    if type(paused) is not bool or version(config) != revision:
        raise ExtraError('Настройки изменились. Обнови список.')
    status = snapshot(config)
    if not status['enabled']:
        raise ExtraError('Сначала включи вторую сеть Wi-Fi.')
    if paused != PAUSE.exists():
        if paused:
            m.atomic(PAUSE, {'paused': True})
        else:
            candidate, _ = build(status['node'])
            check_config(candidate)
            PAUSE.unlink()
        try:
            switch_worker(True, status['node'])
        except Exception:
            if paused:
                PAUSE.unlink(missing_ok=True)
                m.run(SERVICE, 'start', check=False)
            else:
                m.atomic(PAUSE, {'paused': True})
                m.run(SERVICE, 'stop', check=False)
            raise
    return {'message': 'Интернет второй сети заблокирован.' if paused else 'Mihomo 2 запущен.'}


def apply(args, revision):
    import uci
    with tempfile.TemporaryDirectory(prefix='pcat-extra-') as staging:
        ctx = uci.Uci(savedir=staging)
        config = ctx.get_all('wireless')
        if version(config) != revision:
            raise ExtraError('Настройки Wi-Fi изменились. Обнови список.')
        device, key = validate(args, config)
        old = config.get(SECTION, {})
        creating = not old
        enabled = args['enabled']
        node = args['node']
        if enabled or node != old.get('pcat_node'):
            candidate, _ = build(node)
            check_config(candidate)
        plan = sections(subnet()) if creating else {}
        if creating:
            for package, entries in plan.items():
                if set(entries).intersection(ctx.get_all(package)):
                    raise ExtraError('Имена сетевых интерфейсов заняты.')
            if any(z.get('name') in ('pcextra', 'pcexit') or z.get('device') == TUN
                   for z in ctx.get_all('firewall').values()):
                raise ExtraError('Зона второй сети уже используется.')
            if any(Path('/sys/class/net', dev).exists() for dev in (TUN, BRIDGE, 'pc-extra-ap')):
                raise ExtraError('Интерфейс второй сети уже используется.')
            if m.run('nft', 'list', 'table', 'inet', 'pcat_extra', check=False).returncode == 0:
                raise ExtraError('Правила защиты второй сети уже заняты.')
            for fam in ('-4', '-6'):
                routes = json.loads(m.run('ip', '-j', fam, 'route', 'show', 'table', 'all').stdout)
                rules = json.loads(m.run('ip', '-j', fam, 'rule').stdout)
                if any(str(r.get('table')) in (str(TABLE), str(TUN_TABLE)) or r.get('priority') == TABLE
                       for r in routes + rules):
                    raise ExtraError('Таблица маршрутизации уже занята.')
        names = [*plan, 'wireless']
        if any(m.run('uci', 'changes', name).stdout.strip() for name in names):
            raise ExtraError('Сначала сохрани изменения в панели роутера.')
        for key_name in ('flow_offloading', 'flow_offloading_hw'):
            if enabled and m.run('uci', '-q', 'get', 'firewall.@defaults[0].' + key_name,
                                 check=False).stdout.strip() == b'1':
                raise ExtraError('Для защиты VPN нужно отключить ускорение потоков.')
        saved = {Path('/etc/config', name): Path('/etc/config', name).read_bytes() for name in names}
        radio_change = (creating or args['ssid'] != old.get('ssid') or key != old.get('key')
                        or enabled != (old.get('disabled') == '0'))
        try:
            if creating:
                # Install isolation before advertising the BSS. fw4's default
                # reject still applies if the independent guard cannot start.
                for package in ('firewall', 'dhcp', 'network'):
                    set_sections(ctx, package, plan[package])
                m.run('fw4', 'check')
                reload_network()
                m.run(SERVICE, 'enable')
            settings = dict(device=device, network='pcextra', mode='ap', ifname='pc-extra-ap',
                            encryption='psk2', ssid=args['ssid'], key=key, isolate='1',
                            pcat_node=node, pcat_owner='1', disabled='0' if enabled else '1')
            if enabled:
                ctx.set('wireless', device, 'disabled', '0')
            elif config[device].get('disabled') != '1':
                _, base = primary(config)
                if base.get('disabled') == '1':
                    ctx.set('wireless', device, 'disabled', '1')
            set_sections(ctx, 'wireless', {SECTION: ('wifi-iface', settings)})
            if creating or node != old.get('pcat_node') or enabled != (old.get('disabled') == '0'):
                switch_worker(enabled, node)
            if radio_change:
                m.run('/sbin/wifi', 'reconf', device)
        except Exception:
            for path, data in saved.items():
                tmp = path.with_suffix('.pcat-restore')
                tmp.write_bytes(data)
                os.replace(tmp, path)
            if creating:
                m.run(SERVICE, 'stop', check=False)
                m.run(SERVICE, 'disable', check=False)
                cleanup()
                reload_network()
            else:
                m.run(SERVICE, 'restart', check=False)
            if radio_change:
                m.run('/sbin/wifi', 'reconf', device, check=False)
            raise
        return {'message': 'Настройки второй сети сохранены.'}


def cleanup():
    for family in ('-4', '-6'):
        m.run('ip', family, 'rule', 'del', 'pref', TABLE, 'fwmark', TABLE, 'table', TABLE, check=False)
        m.run('ip', family, 'route', 'del', 'unreachable', 'default', 'metric', 32760, 'table', TABLE, check=False)
    m.run('nft', 'delete', 'table', 'inet', 'pcat_extra', check=False)


def version(config):
    import hashlib
    import hmac
    # A keyed revision detects password changes without exposing a verifier.
    key = (m.ROOT / 'api-secret').read_bytes()
    return hmac.new(key, json.dumps([config, PAUSE.exists()], sort_keys=True).encode(), hashlib.sha256).hexdigest()[:32]


def main():
    import uci
    os.umask(0o077)
    if sys.argv[1] == 'watch':
        WORK.mkdir(mode=0o700, exist_ok=True)
        with (WORK / 'worker.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            watch()
        return
    if sys.argv[1] == 'status':
        config = uci.Uci().get_all('wireless')
        print(json.dumps({**snapshot(config), 'version': version(config)}))
    elif sys.argv[1] in ('apply', 'pause'):
        data = json.load(sys.stdin)
        with (m.ROOT / 'control.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            operation = pause if sys.argv[1] == 'pause' else apply
            print(json.dumps(operation(data['args'], data['version'])))


if __name__ == '__main__':
    try:
        main()
    except ExtraError as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        sys.exit(1)
