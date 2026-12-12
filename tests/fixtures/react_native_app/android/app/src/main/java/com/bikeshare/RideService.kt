package com.bikeshare

import android.app.Notification
import android.app.Service
import android.content.Intent
import android.os.IBinder

class RideService : Service() {
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForeground(7, Notification.Builder(this, "ride").build())
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
