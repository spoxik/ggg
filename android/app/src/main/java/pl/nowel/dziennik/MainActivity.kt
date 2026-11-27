package pl.nowel.dziennik

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.core.content.FileProvider
import java.io.File
import java.time.LocalDate

class MainActivity : ComponentActivity(), ExchangeActions {
    private lateinit var repo: Repository
    private var pendingExportJob: String? = null

    private val createDoc = registerForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
        if (uri != null) writeExport(uri, pendingExportJob)
    }
    private val openDoc = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) importFrom(uri)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        repo = Repository(applicationContext)
        // plik otwarty z innej aplikacji (np. załącznik e-mail) – import
        intent?.data?.let { importFrom(it) }
        setContent {
            MaterialTheme(colorScheme = nowelColors()) {
                var screen by rememberSaveable { mutableStateOf("jobs") }
                var jobUid by rememberSaveable { mutableStateOf("") }
                BackHandler(enabled = screen != "jobs") { screen = "jobs" }
                when (screen) {
                    "job" -> JobScreen(repo, jobUid, this, back = { screen = "jobs" })
                    "clients" -> ClientsScreen(repo, back = { screen = "jobs" })
                    else -> JobsScreen(repo, this, openJob = { jobUid = it; screen = "job" }, openClients = { screen = "clients" })
                }
            }
        }
    }

    private fun fileName(jobUid: String?): String {
        val part = jobUid?.let { repo.job(it)?.name }?.let { "_" + it.replace(Regex("[^\\p{L}\\p{N}]+"), "_").take(30) } ?: ""
        return "nowel_dziennik${part}_${LocalDate.now()}.json"
    }

    override fun saveExport(jobUid: String?) {
        pendingExportJob = jobUid
        createDoc.launch(fileName(jobUid))
    }

    override fun shareExport(jobUid: String?) {
        try {
            val dir = File(cacheDir, "export").apply { mkdirs() }
            dir.listFiles()?.forEach { it.delete() }
            val f = File(dir, fileName(jobUid))
            f.writeText(repo.exportJson(jobUid))
            val uri = FileProvider.getUriForFile(this, "$packageName.files", f)
            val send = Intent(Intent.ACTION_SEND).apply {
                type = "application/json"
                putExtra(Intent.EXTRA_STREAM, uri)
                putExtra(Intent.EXTRA_SUBJECT, "NOWEL Dziennik – eksport ${LocalDate.now()}")
                putExtra(Intent.EXTRA_TEXT, "Plik do importu w programie NOWEL Ewidencja (Zlecenia → Import z telefonu).")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(Intent.createChooser(send, "Wyślij plik na komputer"))
        } catch (e: Exception) {
            toast("Błąd eksportu: ${e.message}")
        }
    }

    override fun importFromPc() {
        openDoc.launch(arrayOf("application/json", "application/octet-stream", "text/plain", "*/*"))
    }

    private fun writeExport(uri: Uri, jobUid: String?) {
        try {
            contentResolver.openOutputStream(uri, "wt")?.use { it.write(repo.exportJson(jobUid).toByteArray()) }
            toast("Zapisano plik eksportu")
        } catch (e: Exception) {
            toast("Błąd zapisu: ${e.message}")
        }
    }

    private fun importFrom(uri: Uri) {
        try {
            val text = contentResolver.openInputStream(uri)?.bufferedReader()?.use { it.readText() } ?: return
            val s = repo.importJson(text)
            toast("Zaimportowano: klienci ${s.clients}, zlecenia ${s.jobs} (nowe)")
        } catch (e: Exception) {
            toast("Nie udało się zaimportować: ${e.message}")
        }
    }

    private fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
}
