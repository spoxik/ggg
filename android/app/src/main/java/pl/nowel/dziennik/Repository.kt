package pl.nowel.dziennik

import android.content.Context
import androidx.compose.runtime.mutableStateListOf
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

const val EXCHANGE_FORMAT = "nowel-dziennik"

/** Dane aplikacji przechowywane w pliku JSON w pamięci telefonu. */
class Repository(private val context: Context, private val persist: Boolean = true) {
    val clients = mutableStateListOf<Client>()
    val jobs = mutableStateListOf<Job>()
    val materials = mutableStateListOf<Material>()
    val work = mutableStateListOf<Work>()
    val employees = mutableStateListOf<String>()
    val knownMaterials = mutableStateListOf<Pair<String, String>>() // nazwa, j.m. (z komputera)

    private val file get() = File(context.filesDir, "dziennik.json")

    init {
        load()
    }

    // ---------------------------------------------------------------- zapis / odczyt
    fun load() {
        if (!persist || !file.exists()) return
        try {
            val o = JSONObject(file.readText())
            merge(o, replace = true)
            o.optJSONArray("employees")?.let { a -> employees.clear(); for (i in 0 until a.length()) employees.add(a.getString(i)) }
            o.optJSONArray("material_names")?.let { a ->
                knownMaterials.clear()
                for (i in 0 until a.length()) {
                    val m = a.getJSONObject(i)
                    knownMaterials.add(m.optString("name") to m.optString("unit", "szt"))
                }
            }
        } catch (e: Exception) {
            // uszkodzony plik – zachowaj kopię
            file.copyTo(File(context.filesDir, "dziennik_uszkodzony_${System.currentTimeMillis()}.json"), true)
        }
    }

    fun save() {
        if (!persist) return
        val o = toJson(clients, jobs, materials, work, device = "telefon")
        o.put("employees", JSONArray(employees.toList()))
        o.put("material_names", JSONArray(knownMaterials.map { JSONObject().put("name", it.first).put("unit", it.second) }))
        val tmp = File(context.filesDir, "dziennik.json.tmp")
        tmp.writeText(o.toString(1))
        tmp.renameTo(file)
    }

    // ---------------------------------------------------------------- operacje
    fun upsertClient(c: Client) { replaceOrAdd(clients, c) { it.uid == c.uid }; save() }
    fun upsertJob(j: Job) { replaceOrAdd(jobs, j) { it.uid == j.uid }; save() }
    fun upsertMaterial(m: Material) { replaceOrAdd(materials, m) { it.uid == m.uid }; save() }
    fun upsertWork(w: Work) { replaceOrAdd(work, w) { it.uid == w.uid }; save() }

    fun deleteClient(c: Client) { clients.removeAll { it.uid == c.uid }; save() }
    fun deleteMaterial(m: Material) { materials.removeAll { it.uid == m.uid }; save() }
    fun deleteWork(w: Work) { work.removeAll { it.uid == w.uid }; save() }
    fun deleteJob(j: Job) {
        jobs.removeAll { it.uid == j.uid }
        materials.removeAll { it.jobUid == j.uid }
        work.removeAll { it.jobUid == j.uid }
        save()
    }

    fun client(uid: String?) = clients.firstOrNull { it.uid == uid }
    fun job(uid: String) = jobs.firstOrNull { it.uid == uid }
    fun materialsOf(jobUid: String) = materials.filter { it.jobUid == jobUid }
    fun workOf(jobUid: String) = work.filter { it.jobUid == jobUid }
    fun manHours(jobUid: String) = workOf(jobUid).sumOf { it.people * it.hours }

    /** Podpowiedzi nazw materiałów: historia z telefonu + lista z komputera. */
    fun materialSuggestions(): List<Pair<String, String>> {
        val map = LinkedHashMap<String, String>()
        knownMaterials.forEach { map[it.first] = it.second }
        materials.forEach { map[it.name] = it.unit }
        return map.entries.map { it.key to it.value }.sortedBy { it.first.lowercase() }
    }

    fun workerSuggestions(): List<String> {
        val set = LinkedHashSet<String>(employees)
        work.forEach { w -> w.workers.split(",").map { it.trim() }.filter { it.isNotEmpty() }.forEach { set.add(it) } }
        return set.sortedBy { it.lowercase() }
    }

    // ---------------------------------------------------------------- eksport / import
    /** Eksport wszystkiego lub jednego zlecenia do formatu wymiany z programem na Windows. */
    fun exportJson(jobUid: String? = null): String {
        val js = if (jobUid == null) jobs.toList() else jobs.filter { it.uid == jobUid }
        val jobUids = js.map { it.uid }.toSet()
        val cs = clients.filter { c -> jobUid == null || js.any { it.clientUid == c.uid } }
        val ms = materials.filter { it.jobUid in jobUids }
        val ws = work.filter { it.jobUid in jobUids }
        return toJson(cs, js, ms, ws, device = android.os.Build.MANUFACTURER + " " + android.os.Build.MODEL).toString(1)
    }

    data class ImportStats(val clients: Int, val jobs: Int, val materials: Int, val work: Int)

    /** Import pliku z komputera (klienci, zlecenia, pracownicy, nazwy materiałów). */
    fun importJson(text: String): ImportStats {
        val o = JSONObject(text)
        require(o.optString("format") == EXCHANGE_FORMAT) { "To nie jest plik programu NOWEL Ewidencja." }
        val stats = merge(o, replace = false)
        o.optJSONArray("employees")?.let { a ->
            for (i in 0 until a.length()) a.getString(i).takeIf { it.isNotBlank() && it !in employees }?.let { employees.add(it) }
        }
        o.optJSONArray("material_names")?.let { a ->
            for (i in 0 until a.length()) {
                val m = a.getJSONObject(i)
                val name = m.optString("name")
                if (name.isNotBlank() && knownMaterials.none { it.first == name }) knownMaterials.add(name to m.optString("unit", "szt"))
            }
        }
        save()
        return stats
    }

    private fun merge(o: JSONObject, replace: Boolean): ImportStats {
        if (replace) { clients.clear(); jobs.clear(); materials.clear(); work.clear() }
        var nc = 0; var nj = 0; var nm = 0; var nw = 0
        o.optJSONArray("clients")?.forEachObj { c ->
            val cl = Client(c.str("uid").ifBlank { newUid() }, c.str("name"), c.str("address"), c.str("phone"), c.str("nip"), c.str("notes"))
            if (cl.name.isBlank()) return@forEachObj
            // ten sam klient wpisany ręcznie na telefonie (inna uid, ta sama nazwa) – ujednolić
            val sameName = clients.firstOrNull { it.name.equals(cl.name, true) && it.uid != cl.uid }
            if (!replace && sameName != null) {
                jobs.replaceAll { if (it.clientUid == sameName.uid) it.copy(clientUid = cl.uid) else it }
                clients.remove(sameName)
            }
            if (replaceOrAdd(clients, cl) { it.uid == cl.uid }) nc++
        }
        o.optJSONArray("jobs")?.forEachObj { j ->
            val job = Job(j.str("uid").ifBlank { newUid() }, j.str("client_uid").ifBlank { null }, j.str("name"), j.str("number"),
                j.str("start_date").ifBlank { today() }, j.str("end_date").ifBlank { null }, j.str("status").ifBlank { "open" }, j.str("notes"))
            if (job.name.isBlank()) return@forEachObj
            if (replaceOrAdd(jobs, job) { it.uid == job.uid }) nj++
        }
        o.optJSONArray("materials")?.forEachObj { m ->
            val mat = Material(m.str("uid").ifBlank { newUid() }, m.str("job_uid"), m.str("date").ifBlank { today() }, m.str("name"),
                m.str("unit").ifBlank { "szt" }, m.optDouble("quantity", 0.0), m.str("notes"))
            if (replaceOrAdd(materials, mat) { it.uid == mat.uid }) nm++
        }
        o.optJSONArray("work")?.forEachObj { w ->
            val wk = Work(w.str("uid").ifBlank { newUid() }, w.str("job_uid"), w.str("date").ifBlank { today() }, w.str("workers"),
                w.optInt("people", 1), w.optDouble("hours", 0.0), w.str("description"))
            if (replaceOrAdd(work, wk) { it.uid == wk.uid }) nw++
        }
        return ImportStats(nc, nj, nm, nw)
    }

    companion object {
        fun toJson(cs: List<Client>, js: List<Job>, ms: List<Material>, ws: List<Work>, device: String): JSONObject {
            val o = JSONObject()
            o.put("format", EXCHANGE_FORMAT)
            o.put("version", 1)
            o.put("exported", LocalDateTime.now().format(DateTimeFormatter.ISO_LOCAL_DATE_TIME).substring(0, 19))
            o.put("device", device)
            o.put("clients", JSONArray(cs.map {
                JSONObject().put("uid", it.uid).put("name", it.name).put("address", it.address).put("phone", it.phone)
                    .put("nip", it.nip).put("notes", it.notes)
            }))
            o.put("jobs", JSONArray(js.map {
                JSONObject().put("uid", it.uid).put("client_uid", it.clientUid ?: "").put("name", it.name).put("number", it.number)
                    .put("start_date", it.startDate).put("end_date", it.endDate ?: "").put("status", it.status).put("notes", it.notes)
            }))
            o.put("materials", JSONArray(ms.map {
                JSONObject().put("uid", it.uid).put("job_uid", it.jobUid).put("date", it.date).put("name", it.name)
                    .put("unit", it.unit).put("quantity", it.quantity).put("notes", it.notes)
            }))
            o.put("work", JSONArray(ws.map {
                JSONObject().put("uid", it.uid).put("job_uid", it.jobUid).put("date", it.date).put("workers", it.workers)
                    .put("people", it.people).put("hours", it.hours).put("description", it.description)
            }))
            return o
        }
    }
}


fun <T> replaceOrAdd(list: MutableList<T>, item: T, match: (T) -> Boolean): Boolean {
    val idx = list.indexOfFirst(match)
    return if (idx >= 0) { list[idx] = item; false } else { list.add(item); true }
}

private fun JSONObject.str(key: String): String = if (isNull(key)) "" else optString(key, "")

private inline fun JSONArray.forEachObj(block: (JSONObject) -> Unit) {
    for (i in 0 until length()) block(getJSONObject(i))
}
