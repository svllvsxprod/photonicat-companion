"""Keep early IPv6 rejection in step with the selected exit. DNS uses the exit itself."""
import fcntl
import functools
import hashlib
import ipaddress
import json
import subprocess
import time
import tempfile
from pathlib import Path

POLICY = Path('/etc/photonicat-vpn/ipv4-exits.json')
LOCK = Path('/var/run/photonicat-exit-family.lock')
TABLE = Path(__file__).with_suffix('.nft')
SET = 'inet pcat_exit_family ipv4_only'
PUBLIC = ('2000::/3', '64:ff9b::/96', '64:ff9b:1::/48')


def proxy_fingerprint(proxy):
    # A shared ingress can lead to different exits. Include the listener and
    # Reality identity; a subscription label or ingress address alone is ambiguous.
    identity = [proxy.get('type'), str(proxy.get('server', '')).lower(),
                str(proxy.get('port', '')), proxy.get('network', 'tcp'),
                (proxy.get('reality-opts') or {}).get('public-key')]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def with_replacement_address(policy, proxies, old, new):
    """Extend an enrolled exit to its replacement IP, keeping existing identities."""
    old, new = str(ipaddress.IPv4Address(old)), str(ipaddress.IPv4Address(new))
    enrolled = set(policy.get('mihomo_fingerprints', ()))
    extended = set(enrolled)
    for proxy in proxies:
        if proxy.get('server') in (old, new):
            previous = proxy_fingerprint({**proxy, 'server': old})
            if previous in enrolled:
                extended.add(proxy_fingerprint({**proxy, 'server': new}))
    peers = list(policy['awg_peers'])
    for endpoint, key_hash in policy['awg_peers']:
        host, _, port = endpoint.rpartition(':')
        other = [new + ':' + port, key_hash]
        if host == old and other not in peers:
            peers.append(other)
    return {**policy, 'mihomo_fingerprints': sorted(extended), 'awg_peers': peers}


@functools.lru_cache(maxsize=12)
def provider_nodes(path, version, prefix, suffix):
    import yaml
    try:
        with path.open() as stream:
            data = yaml.safe_load(stream)
    except yaml.YAMLError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {prefix + p['name'] + suffix: proxy_fingerprint(p)
            for p in data.get('proxies', []) if isinstance(p, dict) and isinstance(p.get('name'), str)}


def find_nodes(root):
    config = json.loads((root / 'config.json').read_text())
    result = {}
    for provider in config.get('proxy-providers', {}).values():
        if not provider.get('path'):
            continue
        path = (root / provider['path']).resolve()
        if root.resolve() not in path.parents or not path.is_file():
            continue
        opt = provider.get('override', {})
        stat = path.stat()
        entries = provider_nodes(path, (stat.st_ino, stat.st_mtime_ns, stat.st_size),
                                 opt.get('additional-prefix', ''), opt.get('additional-suffix', ''))
        result.update(entries)
    return result


def restricted():
    import manager as m
    state = m.state()
    policy = json.loads(POLICY.read_text())
    if state['active'] == 'amneziawg':
        identifier = state['amneziawg']
        if json.loads(m.RUNTIME.read_text())['profile'] != identifier:
            return True
        _, peer = m.parse_config((m.ROOT / 'profiles' / (identifier + '.conf')).read_text())
        digest = hashlib.sha256(peer['PublicKey'].encode()).hexdigest()
        return [peer['Endpoint'], digest] in policy['awg_peers']
    selection = m.api('/proxies/PC-Mihomo', timeout=1)['now']
    if selection != state['mihomo']:
        return True
    if selection == m.AUTO_GROUP:
        selection = m.api('/proxies/PC-Auto', timeout=1)['now']
    known = policy.get('mihomo_fingerprints')
    if known:
        fingerprint = find_nodes(m.ROOT / 'mihomo').get(selection)
        if fingerprint is not None:
            return fingerprint in known
    return not selection or selection in policy['mihomo_nodes']


def nft(script):
    subprocess.run(['nft', '-f', '-'], input=script, text=True, check=True,
                   capture_output=True, timeout=4)


def set_family(closed):
    changed = subprocess.check_output(['nft', 'list', 'set', *SET.split()],
                                      text=True, timeout=4)
    if ('2000::/3' in changed) != closed:
        nft('flush set ' + SET + '\n' +
            ('add element ' + SET + ' { ' + ', '.join(PUBLIC) + ' }\n' if closed else ''))


def sync():
    try:
        closed = restricted()
    except (OSError, ValueError, KeyError, TypeError):
        closed = True
    set_family(closed)


def on_selection(fn):
    @functools.wraps(fn)
    def change(target):
        import manager as m
        if not POLICY.exists():
            return fn(target)
        with LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = m.state()
            active_change = (fn.__name__ == 'select_engine' or
                             (fn.__name__ == 'select_node' and state['active'] == 'mihomo') or
                             (fn.__name__ == 'select_awg' and state['active'] == 'amneziawg'))
            if active_change:
                set_family(True)
            try:
                return fn(target)
            finally:
                if active_change:
                    sync()
    return change


def advertise_link_dns():
    links = json.loads(POLICY.read_text()).get('link_dns', {})
    if not links or subprocess.check_output(['uci','changes','dhcp']).strip():
        return
    # Only manage these two VPN-capable bridges. Respect a manual DNS override.
    addresses = {}
    for row in Path('/proc/net/if_inet6').read_text().splitlines():
        address, _, _, scope, flags, dev = row.split()
        if scope == '20' and not int(flags,16) & 0x48:
            addresses[dev] = str(ipaddress.IPv6Address(int(address,16)))
    with tempfile.TemporaryDirectory() as delta:
        uci = ['uci','-t',delta]
        changed = False
        for section,dev in links.items():
            if (section,dev) not in (('lan','br-lan'),('pcwifi','br-pcwifi')) or dev not in addresses:
                continue
            key = 'dhcp.' + section
            def read(option):
                return subprocess.run([*uci,'-q','get',key+'.'+option],capture_output=True,text=True).stdout.strip()
            current,managed = read('dns'),read('pcat_link_dns')
            if current != managed or current == addresses[dev]:
                continue
            if current:
                subprocess.run([*uci,'delete',key+'.dns'],check=True)
            subprocess.run([*uci,'add_list',key+'.dns='+addresses[dev]],check=True)
            subprocess.run([*uci,'set',key+'.pcat_link_dns='+addresses[dev]],check=True)
            changed = True
        if changed:
            subprocess.run([*uci,'commit','dhcp'],check=True)
            subprocess.run(['/etc/init.d/odhcpd','reload'],check=True)


def watch():
    next_advert = 0
    while True:
        with LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            sync()
        if time.monotonic() >= next_advert:
            next_advert = time.monotonic() + 60
            try:
                advertise_link_dns()
            except (OSError, ValueError, subprocess.SubprocessError):
                pass  # Preserve the last advertisement and retry after interface startup.
        time.sleep(1)


def local_ipv6_routes():
    # Lookup must precede socket creation on an IPv4-only mobile uplink.
    # The terminal rule prevents an empty tunnel table falling through to WAN.
    rules = json.loads(subprocess.check_output(['ip', '-6', '-j', 'rule'], text=True))
    for priority, action in [(23506, ['unreachable']), (23505, ['table', '23500'])]:
        owned = [r for r in rules if r.get('priority') == priority]
        def prefix_of(r):
            dest = r.get('dst', '')
            return dest if '/' in dest else f"{dest}/{r.get('dstlen', 128)}"
        for r in owned:
            if (r.get('iif') != 'lo' or prefix_of(r) not in PUBLIC
                    or str(r.get('fwmark', '0')) not in ('0', '0x0')
                    or (str(r.get('table')) != '23500' if priority == 23505
                        else r.get('action', r.get('type')) != 'unreachable')):
                raise RuntimeError('Local IPv6 rule priority already in use')
        for prefix in PUBLIC:
            if not any(prefix_of(r) == prefix for r in owned):
                subprocess.run(['ip','-6','rule','add','pref',str(priority),
                                'iif','lo','fwmark','0/0xffffffff','to',prefix,*action], check=True)


def install_table():
    exists = subprocess.run(['nft', 'list', 'table', 'inet', 'pcat_exit_family'],
                            capture_output=True, check=False).returncode == 0
    nft(('delete table inet pcat_exit_family\n' if exists else '') + TABLE.read_text())
    local_ipv6_routes()


if __name__ == '__main__':
    import sys
    {'setup': install_table, 'watch': watch}[sys.argv[1]]()
