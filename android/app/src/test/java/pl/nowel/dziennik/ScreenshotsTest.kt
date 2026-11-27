package pl.nowel.dziennik

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import app.cash.paparazzi.DeviceConfig
import app.cash.paparazzi.Paparazzi
import org.junit.Rule
import org.junit.Test
import java.time.LocalDate

/** Zrzuty ekranów aplikacji (./gradlew recordPaparazziDebug). */
class ScreenshotsTest {
    @get:Rule
    val paparazzi = Paparazzi(deviceConfig = DeviceConfig.PIXEL_5, theme = "android:Theme.Material.Light.NoActionBar")

    private val noop = object : ExchangeActions {
        override fun saveExport(jobUid: String?) {}
        override fun shareExport(jobUid: String?) {}
        override fun importFromPc() {}
    }

    private fun d(days: Long) = LocalDate.now().minusDays(days).toString()

    private fun repo(): Repository {
        val r = Repository(paparazzi.context, persist = false)
        val c1 = Client(uid = "c1", name = "Czerniejewo", address = "ul. Rynek 1, Czerniejewo", phone = "61 427 00 00")
        val c2 = Client(uid = "c2", name = "Gniezno – Szkoła Podstawowa nr 3", address = "ul. Szkolna 5")
        val c3 = Client(uid = "c3", name = "Września – Piekarnia Kłos")
        r.clients.addAll(listOf(c1, c2, c3))
        r.jobs.add(Job(uid = "j1", clientUid = "c1", name = "Instalacja elektryczna hali", number = "Z/12/2026", startDate = d(24)))
        r.jobs.add(Job(uid = "j2", clientUid = "c3", name = "Przyłącze siły – piec", startDate = d(3)))
        r.jobs.add(Job(uid = "j3", clientUid = "c2", name = "Wymiana oświetlenia sal", startDate = d(60), endDate = d(40), status = "done"))
        listOf(
            Triple("Przewód YDYp 3x2,5", 100.0, "m"), Triple("Przewód YDYp 3x2,5", 150.0, "m"),
            Triple("Puszka podtynkowa fi60", 48.0, "szt"), Triple("Wyłącznik nadprądowy B16", 18.0, "szt"),
            Triple("Koryto kablowe 60x40", 60.0, "mb"),
        ).forEachIndexed { i, (n, q, u) -> r.materials.add(Material(jobUid = "j1", date = d(24L - i * 4), name = n, quantity = q, unit = u)) }
        r.work.add(Work(jobUid = "j1", date = d(24), workers = "Jan Kowalski, Adam Nowak", people = 2, hours = 8.0, description = "Trasy kablowe, koryta"))
        r.work.add(Work(jobUid = "j1", date = d(20), workers = "Jan Kowalski, Adam Nowak", people = 2, hours = 9.0, description = "Układanie przewodów"))
        r.work.add(Work(jobUid = "j1", date = d(9), workers = "Jan Kowalski, Adam Nowak, Piotr Wiśniewski", people = 3, hours = 8.0, description = "Osprzęt, gniazda"))
        r.work.add(Work(jobUid = "j1", date = d(9), workers = "", people = 2, hours = 4.0, description = "Pomocnicy – sprzątanie"))
        r.work.add(Work(jobUid = "j2", date = d(3), workers = "Jan Kowalski", people = 1, hours = 6.0))
        r.employees.addAll(listOf("Jan Kowalski", "Adam Nowak", "Piotr Wiśniewski"))
        return r
    }

    private fun shot(name: String, content: @Composable () -> Unit) {
        paparazzi.snapshot(name) {
            MaterialTheme(colorScheme = nowelColors()) {
                CompositionLocalProvider(LocalInlineDialogs provides true) { content() }
            }
        }
    }

    @Composable
    private fun DialogBackdrop(content: @Composable () -> Unit) {
        Box(Modifier.fillMaxSize().background(Color(0x99000000)), contentAlignment = Alignment.Center) { content() }
    }

    @Test fun a_lista_zlecen() { val r = repo(); shot("01_lista_zlecen") { JobsScreen(r, noop, {}, {}) } }
    @Test fun b_dziennik() { val r = repo(); shot("02_zlecenie_dziennik_prac") { JobScreen(r, "j1", noop, {}) } }
    @Test fun c_materialy() { val r = repo(); shot("03_zlecenie_materialy") { JobScreen(r, "j1", noop, {}, initialTab = 1) } }
    @Test fun d_klienci() { val r = repo(); shot("04_klienci") { ClientsScreen(r) {} } }
    @Test fun e_nowe_zlecenie() { val r = repo(); shot("05_dialog_zlecenie") { DialogBackdrop { JobDialog(r, r.job("j1"), {}, {}) } } }
    @Test fun f_material() { val r = repo(); shot("06_dialog_material") { DialogBackdrop { MaterialDialog(r, "j1", r.materials[0], {}) {} } } }
    @Test fun g_wpis() { val r = repo(); shot("07_dialog_dziennik_wpis") { DialogBackdrop { WorkDialog(r, "j1", r.work[2], {}, null) } } }
    @Test fun h_klient() { val r = repo(); shot("08_dialog_klient") { DialogBackdrop { ClientDialog(r.clients[0], {}, {}) } } }
}
