package app.tempus

import android.app.Application
import app.tempus.sync.SyncWorker

class TempusApp : Application() {
    override fun onCreate() {
        super.onCreate()
        SyncWorker.schedule(this)
    }
}
