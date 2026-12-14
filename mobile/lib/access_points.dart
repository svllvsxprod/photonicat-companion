import 'package:flutter/material.dart';
import 'app_style.dart';

class AccessPoints extends StatelessWidget {
  const AccessPoints({super.key, required this.data, required this.fresh});
  final Map? data;
  final bool fresh;

  @override
  Widget build(BuildContext context) {
    final rows = data?['access_points'] as List?;
    final oldSsid = data?['ssid'] as String? ?? '';
    return Padding(
      padding: const EdgeInsets.only(top: 18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Divider(height: 1, color: rule),
          if (!fresh || rows == null || rows.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 12),
              child: Row(
                children: [
                  Icon(
                    fresh && data?['wifi_up'] == false
                        ? Icons.wifi_off_rounded
                        : Icons.wifi_rounded,
                    size: 19,
                    color: muted,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      !fresh
                          ? 'Обновляю данные Wi-Fi…'
                          : data?['wifi_up'] == false
                          ? 'Нет активных точек Wi-Fi'
                          : oldSsid.isEmpty
                          ? 'Проверяю сети…'
                          : oldSsid,
                      style: const TextStyle(color: muted, fontSize: 13),
                    ),
                  ),
                ],
              ),
            )
          else
            for (final row in rows.whereType<Map>()) ...[
              if (row != rows.first) const Divider(height: 1, color: rule),
              _Network(row),
            ],
          const Divider(height: 1, color: rule),
        ],
      ),
    );
  }
}

class _Network extends StatelessWidget {
  const _Network(this.row);
  final Map row;

  @override
  Widget build(BuildContext context) {
    final band = switch (row['freq']) {
      num n when n >= 5925 && n <= 7125 => '6 ГГц',
      num n when n >= 4900 && n < 5925 => '5 ГГц',
      num n when n >= 2400 && n < 2500 => '2,4 ГГц',
      _ => 'Wi-Fi',
    };
    final ssid = row['ssid'] as String? ?? 'Wi-Fi';
    final engine = row['engine'] as String? ?? '';
    final profile = row['profile'] as String? ?? '';
    final summary = profile.isNotEmpty
        ? profile
        : engine.isEmpty
        ? 'Маршрут неизвестен'
        : engine;
    final ip = row['ip'] as String?;
    final address =
        ip ?? (row['checking'] == true ? 'Проверяю IP…' : 'IP недоступен');
    const small = TextStyle(color: muted, fontSize: 12);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 11),
      child: Row(
        children: [
          const Icon(Icons.wifi_rounded, size: 21, color: yellow),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        ssid,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          color: Colors.white,
                          fontWeight: FontWeight.w600,
                          fontSize: 15,
                        ),
                      ),
                    ),
                    const SizedBox(width: 6),
                    Text(band, style: small),
                  ],
                ),
                const SizedBox(height: 3),
                Row(
                  children: [
                    Expanded(
                      child: Tooltip(
                        message: profile.isEmpty
                            ? summary
                            : '$engine · $profile',
                        child: Text(
                          summary,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: small,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Text(
                      address,
                      style: ip == null
                          ? small
                          : const TextStyle(
                              color: yellow,
                              fontSize: 13,
                              fontWeight: FontWeight.w600,
                              fontFeatures: [FontFeature.tabularFigures()],
                            ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
