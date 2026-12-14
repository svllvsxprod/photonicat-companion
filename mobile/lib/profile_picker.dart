import 'app_haptics.dart';
import 'package:flutter/material.dart';
import 'app_style.dart';

class ProfilePicker extends StatefulWidget {
  const ProfilePicker({
    super.key,
    required this.entries,
    required this.selected,
    required this.title,
    this.auto,
  });
  final List<MapEntry<String, String>> entries;
  final String? selected;
  final String title;
  final Map<String, dynamic>? auto;
  @override
  State<ProfilePicker> createState() => _ProfilePickerState();
}

class _ProfilePickerState extends State<ProfilePicker> {
  String query = '';
  @override
  Widget build(BuildContext context) => SafeArea(
    child: SizedBox(
      height: MediaQuery.sizeOf(context).height * .72,
      child: Padding(
        padding: EdgeInsets.fromLTRB(
          20,
          0,
          20,
          MediaQuery.viewInsetsOf(context).bottom,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              widget.title,
              style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 16),
            TextField(
              decoration: const InputDecoration(
                hintText: 'Поиск',
                prefixIcon: Icon(Icons.search),
              ),
              onChanged: (v) => setState(() => query = v.toLowerCase()),
            ),
            const SizedBox(height: 8),
            Expanded(
              child: ListView(
                children: [
                  if (widget.auto != null) ...[
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(
                        Icons.auto_awesome_outlined,
                        color: yellow,
                      ),
                      title: const Text('Автовыбор'),
                      subtitle: const Text(
                        'Все подписки · лучший отклик\nПроверка каждые 5 минут. При смене сервера меняется IP; доступ к отдельным сайтам не гарантируется.',
                      ),
                      trailing: widget.selected == widget.auto!['name']
                          ? const Icon(Icons.check, color: yellow)
                          : null,
                      onTap: () => Navigator.pop(
                        context,
                        widget.auto!['name'] as String,
                      ),
                    ),
                    const Divider(),
                  ],
                  for (final entry in widget.entries.where(
                    (e) => e.value.toLowerCase().contains(query),
                  ))
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text(entry.value),
                      trailing: entry.key == widget.selected
                          ? const Icon(Icons.check, color: yellow)
                          : null,
                      onTap: () {
                        AppHaptics.select();
                        Navigator.pop(context, entry.key);
                      },
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    ),
  );
}
