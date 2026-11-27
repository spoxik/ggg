package pl.nowel.dziennik

import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.UUID

data class Client(
    val uid: String = newUid(),
    val name: String,
    val address: String = "",
    val phone: String = "",
    val nip: String = "",
    val notes: String = "",
)

data class Job(
    val uid: String = newUid(),
    val clientUid: String?,
    val name: String,
    val number: String = "",
    val startDate: String = today(),
    val endDate: String? = null,
    val status: String = "open",
    val notes: String = "",
)

data class Material(
    val uid: String = newUid(),
    val jobUid: String,
    val date: String = today(),
    val name: String,
    val unit: String = "szt",
    val quantity: Double = 1.0,
    val notes: String = "",
)

data class Work(
    val uid: String = newUid(),
    val jobUid: String,
    val date: String = today(),
    val workers: String = "",
    val people: Int = 1,
    val hours: Double = 8.0,
    val description: String = "",
)

val JOB_STATUSES = linkedMapOf("open" to "W toku", "paused" to "Wstrzymane", "done" to "Zakończone")
val UNITS = listOf("szt", "m", "mb", "m2", "m3", "kg", "t", "l", "kpl", "opak", "rolka")

fun newUid(): String = UUID.randomUUID().toString().replace("-", "")
fun today(): String = LocalDate.now().toString()

private val PL_DATE: DateTimeFormatter = DateTimeFormatter.ofPattern("dd.MM.yyyy")

fun fmtDate(iso: String?): String = try {
    if (iso.isNullOrBlank()) "" else LocalDate.parse(iso).format(PL_DATE)
} catch (e: Exception) {
    iso ?: ""
}

fun fmtNum(v: Double): String {
    val s = String.format(Locale.US, "%.3f", v).trimEnd('0').trimEnd('.')
    return s.replace('.', ',')
}

fun parseNum(s: String): Double? = s.trim().replace(',', '.').toDoubleOrNull()
