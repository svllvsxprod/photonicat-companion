package dev.svllvsx.photonicat

import android.media.AudioAttributes
import android.os.Build
import android.os.VibrationAttributes
import android.os.VibrationEffect
import android.os.VibratorManager
import android.provider.Settings
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger,
            "dev.svllvsx.photonicat/haptics").setMethodCallHandler { call, result ->
            val effect = when (call.method) {
                "tick" -> VibrationEffect.createPredefined(VibrationEffect.EFFECT_TICK)
                "select" -> VibrationEffect.createPredefined(VibrationEffect.EFFECT_CLICK)
                "apply" -> VibrationEffect.createPredefined(VibrationEffect.EFFECT_HEAVY_CLICK)
                "success" -> VibrationEffect.createWaveform(
                    longArrayOf(0, 17, 48, 25), intArrayOf(0, 150, 0, 230), -1)
                "failure" -> VibrationEffect.createWaveform(
                    longArrayOf(0, 38, 62, 38), intArrayOf(0, 240, 0, 240), -1)
                else -> { result.notImplemented(); return@setMethodCallHandler }
            }
            try {
                if (hasWindowFocus() && Settings.System.getInt(contentResolver,
                        Settings.System.HAPTIC_FEEDBACK_ENABLED, 1) != 0) {
                    val motor = getSystemService(VibratorManager::class.java)?.defaultVibrator
                    if (motor != null && motor.hasVibrator()) {
                        if (Build.VERSION.SDK_INT >= 33) {
                            motor.vibrate(effect, VibrationAttributes.createForUsage(VibrationAttributes.USAGE_TOUCH))
                        } else {
                            @Suppress("DEPRECATION")
                            motor.vibrate(effect, AudioAttributes.Builder()
                                .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION).build())
                        }
                    }
                }
                result.success(null)
            } catch (_: SecurityException) {
                result.success(null)
            }
        }
    }
}
