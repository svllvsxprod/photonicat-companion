import 'package:flutter/material.dart';
import 'app_style.dart';
import 'profile_picker.dart';
import 'router_controller.dart';

/// Only change the profile of the active engine. Other shared clients follow it.
class SharedWifiProfile extends StatelessWidget {
  const SharedWifiProfile({
    super.key,
    required this.router,
    required this.enabled,
    required this.route,
  });
  final RouterController router;
  final bool enabled;
  final Map route;

  @override
  Widget build(BuildContext context) {
    final mode = route['mode'] ?? (route['enabled'] == true ? 'vpn' : 'direct');
    if (mode != 'vpn') {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 14),
        child: Text(
          '${mode == 'gearup' ? 'GearUP' : 'Direct'} · Режим меняется во вкладке «VPN»',
          style: const TextStyle(color: muted, fontSize: 13),
        ),
      );
    }
    final vpn = router.vpn;
    final engine = vpn?['active'] ?? route['engine'];
    if (engine != 'amneziawg' && engine != 'mihomo') {
      return const SizedBox.shrink();
    }
    final awg = engine == 'amneziawg';
    final data = vpn?[engine];
    final selected = data?['selected'] ?? route['profile'];
    final auto = !awg && data?['auto']?['name'] is String
        ? Map<String, dynamic>.from(data['auto'])
        : null;
    final entries = <MapEntry<String, String>>[
      if (awg)
        for (final profile in data?['profiles'] ?? [])
          MapEntry(profile['id'], profile['label'])
      else
        for (final name in data?['nodes'] ?? [])
          if (name != auto?['name']) MapEntry(name, name),
    ];
    final canChoose =
        enabled &&
        vpn?['revision'] != null &&
        (entries.isNotEmpty || auto != null);

    String label(String? value) {
      if (value == null || value.isEmpty) return 'Профиль не выбран';
      if (value == auto?['name']) return 'Автовыбор';
      if (!awg) return value;
      return entries.where((e) => e.key == value).firstOrNull?.value ??
          'Профиль недоступен';
    }

    Future<void> choose() async {
      final picked = await showModalBottomSheet<String>(
        context: context,
        isScrollControlled: true,
        backgroundColor: const Color(0xff0a0b08),
        showDragHandle: true,
        builder: (_) => ProfilePicker(
          entries: entries,
          selected: selected,
          title: awg ? 'Профиль Amnezia' : 'Сервер Mihomo',
          auto: auto,
        ),
      );
      if (!context.mounted || picked == null || picked == selected) return;
      final accepted = await showDialog<bool>(
        context: context,
        builder: (dialog) => AlertDialog(
          scrollable: true,
          title: const Text('Сменить общий профиль?'),
          content: Text(
            '«${label(picked)}» будет использоваться и для LAN, и для других сетей, где включён общий VPN. Соединения могут прерваться.'
            '${picked == auto?['name'] ? ' Сервер и внешний IP будут выбраны автоматически.' : ''}',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialog),
              child: const Text('Отмена'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialog, true),
              child: const Text('Сменить'),
            ),
          ],
        ),
      );
      if (!context.mounted || accepted != true) return;
      String message;
      try {
        final result = await router.command('vpn_set', {
          'action': awg ? 'awg' : 'node',
          'revision': vpn!['revision'],
          'value': picked,
        });
        message = result['message'] ?? 'Профиль изменён';
      } catch (e) {
        message = e.toString().replaceFirst('Bad state: ', '');
      }
      if (context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(message)));
      }
    }

    return ListTile(
      contentPadding: EdgeInsets.zero,
      title: Text(
        'Общий профиль · ${awg ? 'AmneziaWG' : 'Mihomo'}',
        style: const TextStyle(color: muted, fontSize: 12),
      ),
      subtitle: Text(
        label(selected),
        style: const TextStyle(fontSize: 15, color: Colors.white),
      ),
      trailing: canChoose
          ? const Icon(Icons.unfold_more, color: yellow, size: 20)
          : null,
      onTap: canChoose ? choose : null,
    );
  }
}
