import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// Feedback is local to deliberate interactions, never polling or reconnections.
abstract final class AppHaptics {
  static const _channel = MethodChannel('dev.svllvsx.photonicat/haptics');
  static final _clock = Stopwatch()..start();
  static int _last = -1000;

  static void select() => _play('select');
  static void tick() => _play('tick');
  static void apply() => _play('apply');
  static void success() => _play('success');
  static void failure() => _play('failure');

  static void _play(String kind) {
    if (defaultTargetPlatform != TargetPlatform.android &&
        defaultTargetPlatform != TargetPlatform.iOS) {
      return;
    }
    final now = _clock.elapsedMilliseconds;
    if (now - _last < (kind == 'tick' ? 85 : 55)) return;
    _last = now;
    unawaited(_vibrate(kind));
  }

  static Future<void> _vibrate(String kind) async {
    try {
      if (defaultTargetPlatform == TargetPlatform.android) {
        await _channel.invokeMethod<void>(kind);
      } else {
        await switch (kind) {
          'select' || 'tick' => HapticFeedback.selectionClick(),
          'failure' => HapticFeedback.heavyImpact(),
          _ => HapticFeedback.mediumImpact(),
        };
      }
    } on PlatformException {
      // Optional feedback must never affect command delivery.
    } on MissingPluginException {
      // Widget tests and older host binaries.
    }
  }
}
