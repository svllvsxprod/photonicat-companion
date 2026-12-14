import 'dart:convert';
import 'package:flutter/material.dart';
import 'app_style.dart';
import 'profile_picker.dart';
import 'router_controller.dart';

const _restartNotice = 'Обе сети Wi-Fi могут ненадолго отключиться.';

Future<String?> chooseExtraWifiServer(
  BuildContext context,
  List<String> nodes,
  String selected,
) => showModalBottomSheet<String>(
  context: context,
  isScrollControlled: true,
  backgroundColor: const Color(0xff0a0b08),
  showDragHandle: true,
  builder: (_) => ProfilePicker(
    entries: [for (final name in nodes) MapEntry(name, name)],
    selected: selected,
    title: 'Сервер второй сети',
  ),
);

List<String> extraWifiNodes(Map vpn) => (vpn['mihomo']?['nodes'] as List? ?? [])
    .whereType<String>()
    .where((name) => name != vpn['mihomo']?['auto']?['name'])
    .toList();

// Use the revision paired with the values the user reviewed, even if a
// background refresh arrives while the editor or picker is open.
Future<String> saveExtraWifi(
  RouterController router,
  Map vpn,
  Map<String, dynamic> changes,
) async {
  final extra = vpn['extra_wifi'] as Map;
  final result = await router.command('vpn_set', {
    'action': 'extra-wifi',
    'revision': vpn['revision'],
    'enabled': extra['enabled'] == true,
    'ssid': extra['ssid'] ?? '',
    'password': '',
    'node': extra['node'] ?? '',
    ...changes,
  });
  return result['message'] as String? ?? 'Настройки сети сохранены';
}

Future<void> editExtraWifi(
  BuildContext context,
  RouterController router,
  Map vpn,
) async {
  final extra = vpn['extra_wifi'] as Map;
  final primary = (router.settings?['wifi'] as List? ?? [])
      .where((radio) => radio['id'] == extra['device'])
      .firstOrNull;
  final message = await showDialog<String>(
    context: context,
    builder: (_) => _NetworkEditor(
      primarySsid: primary?['ssid'] ?? '',
      initialSsid: extra['ssid'] ?? '',
      initialNode: extra['node'] ?? '',
      nodes: extraWifiNodes(vpn),
      creating: extra['configured'] != true,
      save: (changes) => saveExtraWifi(router, vpn, changes),
    ),
  );
  if (context.mounted && message != null) {
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }
}

class ExtraWifiPanel extends StatelessWidget {
  const ExtraWifiPanel({
    super.key,
    required this.router,
    required this.enabled,
  });

  final RouterController router;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final vpn = router.vpn!;
    final extra = vpn['extra_wifi'] as Map;
    final configured = extra['configured'] == true;
    final active = extra['enabled'] == true;
    final ssid = extra['ssid'] as String? ?? '';
    final node = extra['node'] as String? ?? '';
    final nodes = extraWifiNodes(vpn);
    final available = nodes.contains(node);
    final band = switch (extra['band']) {
      '6g' => '6 ГГц',
      '5g' => '5 ГГц',
      _ => 'Wi-Fi',
    };

    Future<void> apply(Map<String, dynamic> changes) async {
      if (!context.mounted) return;
      String message;
      try {
        message = await saveExtraWifi(router, vpn, changes);
      } catch (e) {
        message = e.toString().replaceFirst('Bad state: ', '');
      }
      if (context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(message)));
      }
    }

    Future<void> edit() => editExtraWifi(context, router, vpn);

    Future<void> toggle(bool value) async {
      final action = value ? 'Включить' : 'Выключить';
      final accepted = await showDialog<bool>(
        context: context,
        builder: (dialog) => AlertDialog(
          title: Text('$action «$ssid»?'),
          content: const Text(_restartNotice),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialog),
              child: const Text('Отмена'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialog, true),
              child: Text(action),
            ),
          ],
        ),
      );
      if (accepted == true) await apply({'enabled': value});
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Divider(color: rule, height: 1),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    configured ? ssid : 'Вторая сеть · $band',
                    style: TextStyle(
                      fontSize: configured ? 19 : 17,
                      color: configured ? yellow : Colors.white,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    configured
                        ? 'Вторая сеть · $band'
                        : 'Отдельный сервер Mihomo',
                    style: const TextStyle(color: muted, fontSize: 12),
                  ),
                ],
              ),
            ),
            Semantics(
              label: configured ? 'Вторая сеть $ssid' : 'Создать вторую сеть',
              child: Switch(
                key: const ValueKey('extra-wifi-toggle'),
                value: configured && active,
                onChanged: !enabled
                    ? null
                    : configured
                    ? (active || available ? toggle : null)
                    : (nodes.isNotEmpty ? (_) => edit() : null),
              ),
            ),
          ],
        ),
        if (configured) ...[
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text(
              'Сервер Mihomo',
              style: TextStyle(color: muted, fontSize: 12),
            ),
            subtitle: Text(
              node,
              style: const TextStyle(fontSize: 15, color: Colors.white),
            ),
            trailing: const Icon(Icons.unfold_more, color: yellow, size: 20),
            onTap: enabled && nodes.isNotEmpty
                ? () async {
                    final picked = await chooseExtraWifiServer(
                      context,
                      nodes,
                      node,
                    );
                    if (picked != null && picked != node) {
                      await apply({'node': picked});
                    }
                  }
                : null,
          ),
          if (active && extra['paused'] == true)
            const Text(
              'Mihomo на паузе · интернет заблокирован',
              style: TextStyle(color: yellow, fontSize: 12),
            )
          else if (!available && nodes.isNotEmpty)
            const Text(
              'Сервер исчез из подписки. Выбери другой.',
              style: TextStyle(color: yellow, fontSize: 12),
            )
          else if (active && available)
            Text(
              extra['ready'] == true
                  ? 'Защита VPN включена'
                  : 'VPN недоступен · интернет заблокирован',
              style: TextStyle(
                color: extra['ready'] == true ? muted : yellow,
                fontSize: 12,
              ),
            ),
          TextButton.icon(
            style: TextButton.styleFrom(
              alignment: Alignment.centerLeft,
              padding: EdgeInsets.zero,
            ),
            onPressed: enabled ? edit : null,
            label: const Text('Имя сети и пароль'),
            icon: const Icon(Icons.edit_outlined, size: 17),
          ),
        ],
        if (nodes.isEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 8),
            child: Text(
              'Для второй сети добавь подписку Mihomo с доступными серверами.',
              style: TextStyle(color: muted, fontSize: 12),
            ),
          ),
      ],
    );
  }
}

class _NetworkEditor extends StatefulWidget {
  const _NetworkEditor({
    required this.primarySsid,
    required this.initialSsid,
    required this.initialNode,
    required this.nodes,
    required this.creating,
    required this.save,
  });

  final String primarySsid;
  final String initialSsid;
  final String initialNode;
  final List<String> nodes;
  final bool creating;
  final Future<String> Function(Map<String, dynamic>) save;

  @override
  State<_NetworkEditor> createState() => _NetworkEditorState();
}

class _NetworkEditorState extends State<_NetworkEditor> {
  final form = GlobalKey<FormState>();
  late String ssid = widget.initialSsid;
  String password = '';
  late String node = widget.initialNode;
  String? problem;
  bool saving = false;

  Future<void> submit() async {
    if (saving || !form.currentState!.validate()) return;
    if (widget.creating && !widget.nodes.contains(node)) {
      setState(() => problem = 'Выбери сервер Mihomo');
      return;
    }
    setState(() {
      saving = true;
      problem = null;
    });
    try {
      final message = await widget.save({
        'ssid': ssid,
        'password': password,
        if (widget.creating) ...{'node': node, 'enabled': true},
      });
      if (mounted) Navigator.pop(context, message);
    } catch (e) {
      if (mounted) {
        setState(() {
          saving = false;
          problem = e.toString().replaceFirst('Bad state: ', '');
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !saving,
    child: AlertDialog(
      insetPadding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
      title: Text(widget.creating ? 'Вторая сеть Wi-Fi' : 'Имя сети и пароль'),
      content: SizedBox(
        width: 360,
        child: SingleChildScrollView(
          child: Form(
            key: form,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                TextFormField(
                  initialValue: ssid,
                  onChanged: (text) => ssid = text,
                  enabled: !saving,
                  decoration: const InputDecoration(
                    labelText: 'Имя сети',
                    errorMaxLines: 2,
                  ),
                  validator: (text) {
                    final name = text ?? '';
                    if (name == widget.primarySsid) {
                      return 'Выбери другое имя для второй сети';
                    }
                    if (name.trim().isEmpty ||
                        utf8.encode(name).length > 32 ||
                        name.runes.any((c) => c < 32 || c == 127)) {
                      return 'От 1 до 32 байт UTF-8';
                    }
                    return null;
                  },
                ),
                const SizedBox(height: 14),
                TextFormField(
                  enabled: !saving,
                  onChanged: (text) => password = text,
                  obscureText: true,
                  autocorrect: false,
                  enableSuggestions: false,
                  decoration: InputDecoration(
                    labelText: widget.creating ? 'Пароль' : 'Новый пароль',
                    helperText: widget.creating
                        ? null
                        : 'Оставь пустым, чтобы сохранить пароль',
                    helperMaxLines: 2,
                    errorMaxLines: 2,
                  ),
                  validator: (value) {
                    final key = value ?? '';
                    if (!widget.creating && key.isEmpty) return null;
                    if (key.length < 8 ||
                        key.length > 63 ||
                        key.runes.any((c) => c < 32 || c > 126)) {
                      return '8–63 символа латиницей, цифрами или знаками';
                    }
                    return null;
                  },
                ),
                if (widget.creating)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(node.isEmpty ? 'Выбрать сервер Mihomo' : node),
                    trailing: const Icon(Icons.unfold_more, color: yellow),
                    onTap: saving
                        ? null
                        : () async {
                            final picked = await chooseExtraWifiServer(
                              context,
                              widget.nodes,
                              node,
                            );
                            if (!mounted || picked == null) return;
                            setState(() {
                              node = picked;
                              problem = null;
                            });
                          },
                  ),
                const SizedBox(height: 12),
                const Text(
                  _restartNotice,
                  style: TextStyle(color: muted, fontSize: 12),
                ),
                if (problem != null) ...[
                  const SizedBox(height: 12),
                  Text(problem!, style: const TextStyle(color: yellow)),
                ],
              ],
            ),
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: saving ? null : () => Navigator.pop(context),
          child: const Text('Отмена'),
        ),
        FilledButton(
          onPressed: saving ? null : submit,
          child: Text(
            saving
                ? 'Сохраняю…'
                : widget.creating
                ? 'Создать'
                : 'Сохранить',
          ),
        ),
      ],
    ),
  );
}
