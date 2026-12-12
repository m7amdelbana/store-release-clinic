package com.example.trailmark

import android.app.Notification
import android.app.Service
import android.content.Intent
import android.os.IBinder

// Records the route while a hike is running.
class TrackingService : Service() {
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForeground(1, Notification.Builder(this, "tracking").build())
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
