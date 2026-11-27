package pl.nowel.dziennik

import app.cash.paparazzi.DeviceConfig
import app.cash.paparazzi.Paparazzi
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import java.io.File

/** Sprawdza eksport w formacie wymiany i ponowny import (round-trip). */
class ExchangeTest {
    @get:Rule
    val paparazzi = Paparazzi(deviceConfig = DeviceConfig.PIXEL_5)

    @Test
    fun exportImportRoundTrip() {
        val r = Repository(paparazzi.context, persist = false)
        r.clients.add(Client(uid = "c1", name = "Czerniejewo"))
        r.jobs.add(Job(uid = "j1", clientUid = "c1", name = "Hala – instalacja", startDate = "2026-11-03"))
        r.materials.add(Material(uid = "m1", jobUid = "j1", date = "2026-11-04", name = "Przewód YDYp 3x2,5", unit = "m", quantity = 12.5))
        r.work.add(Work(uid = "w1", jobUid = "j1", date = "2026-11-04", workers = "Jan Kowalski, Adam Nowak", people = 2, hours = 7.5, description = "Trasy"))
        val json = r.exportJson()
        File(System.getProperty("user.dir"), "build/exchange_test.json").writeText(json)
        val r2 = Repository(paparazzi.context, persist = false)
        val s = r2.importJson(json)
        assertEquals(1, s.jobs)
        assertEquals(12.5, r2.materials[0].quantity, 0.0001)
        assertEquals(2, r2.work[0].people)
    }
}
