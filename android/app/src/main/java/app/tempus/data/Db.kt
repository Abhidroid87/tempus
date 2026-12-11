package app.tempus.data

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.Transaction
import kotlinx.coroutines.flow.Flow

/** The PC's mirror, cached verbatim as JSON per (table, id): new columns never need a migration here. */
@Entity(tableName = "cache", primaryKeys = ["tbl", "id"])
data class CacheRow(val tbl: String, val id: String, val json: String)

/**
 * Everything you do on the phone, queued until the PC applies it.
 * state: LOCAL (not uploaded yet) -> UPLOADED (in Supabase) -> APPLIED | REJECTED (by the PC).
 */
@Entity(tableName = "outbox")
data class OutboxOp(
    @androidx.room.PrimaryKey val id: String,
    val op: String,
    val payload: String,
    val createdAt: Long,
    val state: String = "LOCAL",
    val result: String? = null,
)

@Dao
interface TempusDao {
    @Query("SELECT * FROM cache") fun cacheFlow(): Flow<List<CacheRow>>
    @Query("DELETE FROM cache WHERE tbl = :tbl") suspend fun clearTable(tbl: String)
    @Insert(onConflict = OnConflictStrategy.REPLACE) suspend fun putAll(rows: List<CacheRow>)

    @Transaction
    suspend fun replaceTable(tbl: String, rows: List<CacheRow>) { clearTable(tbl); putAll(rows) }

    @Query("SELECT * FROM outbox ORDER BY createdAt") fun outboxFlow(): Flow<List<OutboxOp>>
    @Query("SELECT * FROM outbox WHERE state = 'LOCAL' ORDER BY createdAt") suspend fun toUpload(): List<OutboxOp>
    @Query("SELECT * FROM outbox WHERE state = 'UPLOADED'") suspend fun awaitingPc(): List<OutboxOp>
    @Query("SELECT * FROM outbox ORDER BY createdAt DESC LIMIT 100") suspend fun recent(): List<OutboxOp>
    /** Sync history older than a week goes; anything not yet done on the PC always stays. */
    @Query("DELETE FROM outbox WHERE state IN ('APPLIED','REJECTED') AND createdAt < :before") suspend fun pruneHistory(before: Long): Int
    @Insert suspend fun enqueue(op: OutboxOp)
    @Query("UPDATE outbox SET state = :state, result = :result WHERE id = :id") suspend fun mark(id: String, state: String, result: String?)
    @Query("DELETE FROM outbox WHERE state IN ('APPLIED','REJECTED') AND createdAt < :before") suspend fun prune(before: Long)
}

@Database(entities = [CacheRow::class, OutboxOp::class], version = 1, exportSchema = false)
abstract class TempusDb : RoomDatabase() {
    abstract fun dao(): TempusDao

    companion object {
        @Volatile private var instance: TempusDb? = null
        fun get(ctx: Context): TempusDb = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(ctx.applicationContext, TempusDb::class.java, "tempus.db").build().also { instance = it }
        }
    }
}
