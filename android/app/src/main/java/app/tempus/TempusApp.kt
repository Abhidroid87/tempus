package app.tempus

import android.app.Application
import app.tempus.sync.SyncWorker

class TempusApp : Application() {
    override fun onCreate() {
        super.onCreate()
        app.tempus.ui.Brand.loadAccent(this)  // the accent chosen on the PC, before the first frame
        SyncWorker.schedule(this)
    }
}
