package com.bhojango.alarmstream

import android.app.NotificationManager
import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

// R71: plays the kitchen's new-order ring and offline alarm on the ALARM stream, so they are loud
// when the media volume is down. USAGE_ALARM is muted by Android itself when Do Not Disturb blocks
// alarms (the restaurant's own choice); under "total silence" we don't play at all.
class AlarmStreamModule : Module() {
  private var player: MediaPlayer? = null

  override fun definition() = ModuleDefinition {
    Name("AlarmStream")

    // sound: "ring" (new order) or "offline"; loop: keep going until stop().
    Function("start") { sound: String, loop: Boolean ->
      val context = appContext.reactContext ?: return@Function "error"
      val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
      if (nm?.currentInterruptionFilter == NotificationManager.INTERRUPTION_FILTER_NONE) {
        return@Function "silenced"
      }
      val res = if (sound == "offline") R.raw.alarm_offline else R.raw.alarm_ring
      stopPlayer()
      try {
        val attrs = AudioAttributes.Builder()
          .setUsage(AudioAttributes.USAGE_ALARM)
          .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
          .build()
        val mp = MediaPlayer()
        mp.setAudioAttributes(attrs)
        context.resources.openRawResourceFd(res).use { fd ->
          mp.setDataSource(fd.fileDescriptor, fd.startOffset, fd.length)
        }
        mp.isLooping = loop
        mp.setVolume(1f, 1f)
        mp.setOnCompletionListener { if (!loop) stopPlayer() }
        mp.prepare()
        mp.start()
        player = mp
        "playing"
      } catch (e: Exception) {
        stopPlayer()
        "error"
      }
    }

    Function("stop") { stopPlayer() }

    OnDestroy { stopPlayer() }
  }

  private fun stopPlayer() {
    try {
      player?.stop()
    } catch (_: Exception) {
    }
    player?.release()
    player = null
  }
}
