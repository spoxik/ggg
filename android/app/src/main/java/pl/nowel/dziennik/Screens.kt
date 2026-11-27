package pl.nowel.dziennik

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

interface ExchangeActions {
    fun saveExport(jobUid: String?)
    fun shareExport(jobUid: String?)
    fun importFromPc()
}

private val statusColors = mapOf("open" to Color(0xFFE7F1FF), "paused" to Color(0xFFFFF3CD), "done" to Color(0xFFEEF7EE))

@Composable
private fun LogoTitle(subtitle: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Image(painterResource(R.drawable.logo), contentDescription = "NOWEL", modifier = Modifier.height(34.dp))
        Spacer(Modifier.width(10.dp))
        Text(subtitle, style = MaterialTheme.typography.titleMedium, color = Color.DarkGray)
    }
}

// ============================================================================================ lista zleceń
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun JobsScreen(repo: Repository, actions: ExchangeActions, openJob: (String) -> Unit, openClients: () -> Unit) {
    var showAll by rememberSaveable { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var newJob by remember { mutableStateOf(false) }
    var about by remember { mutableStateOf(false) }
    val jobs = repo.jobs.filter { showAll || it.status != "done" }
        .sortedWith(compareBy<Job> { it.status == "done" }.thenByDescending { it.startDate })

    Scaffold(
        topBar = {
            TopAppBar(
                title = { LogoTitle("Dziennik prac") },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.White),
                actions = {
                    IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "Menu") }
                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                        DropdownMenuItem(text = { Text("Klienci") }, onClick = { menu = false; openClients() })
                        HorizontalDivider()
                        DropdownMenuItem(text = { Text("Wyślij wszystko na komputer…") },
                            onClick = { menu = false; actions.shareExport(null) })
                        DropdownMenuItem(text = { Text("Zapisz plik eksportu (wszystko)…") },
                            onClick = { menu = false; actions.saveExport(null) })
                        DropdownMenuItem(text = { Text("Importuj z komputera…") },
                            onClick = { menu = false; actions.importFromPc() })
                        HorizontalDivider()
                        DropdownMenuItem(text = { Text("O aplikacji") }, onClick = { menu = false; about = true })
                    }
                },
            )
        },
        floatingActionButton = {
            ExtendedFloatingActionButton(onClick = { newJob = true }, containerColor = NowelOrange, contentColor = Color.White,
                icon = { Icon(Icons.Filled.Add, null) }, text = { Text("Nowe zlecenie") })
        },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            Row(Modifier.padding(horizontal = 12.dp, vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = !showAll, onClick = { showAll = false }, label = { Text("W toku") })
                FilterChip(selected = showAll, onClick = { showAll = true }, label = { Text("Wszystkie") })
            }
            if (jobs.isEmpty()) {
                Box(Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
                    Text("Brak zleceń.\nDodaj zlecenie przyciskiem „Nowe zlecenie”\nlub zaimportuj listę z komputera (menu ⋮).",
                        color = Color.Gray)
                }
            }
            LazyColumn(contentPadding = PaddingValues(12.dp, 4.dp, 12.dp, 96.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(jobs, key = { it.uid }) { job ->
                    val client = repo.client(job.clientUid)
                    Card(
                        Modifier.fillMaxWidth().clickable { openJob(job.uid) },
                        colors = CardDefaults.cardColors(containerColor = statusColors[job.status] ?: Color.White),
                    ) {
                        Column(Modifier.padding(12.dp)) {
                            Text(client?.name ?: "—", style = MaterialTheme.typography.labelLarge, color = NowelOrange)
                            Text(job.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                            Spacer(Modifier.height(4.dp))
                            val mats = repo.materialsOf(job.uid).size
                            val days = repo.workOf(job.uid).map { it.date }.distinct().size
                            Text("Start: ${fmtDate(job.startDate)} · ${JOB_STATUSES[job.status]} · " +
                                "$days dni · ${fmtNum(repo.manHours(job.uid))} rbh · $mats poz. mat.",
                                style = MaterialTheme.typography.bodySmall, color = Color.DarkGray)
                        }
                    }
                }
            }
        }
    }
    if (newJob) {
        JobDialog(repo, null, { newJob = false }, { j -> repo.upsertJob(j); newJob = false; openJob(j.uid) })
    }
    if (about) {
        androidx.compose.material3.AlertDialog(onDismissRequest = { about = false },
            confirmButton = { androidx.compose.material3.TextButton(onClick = { about = false }) { Text("OK") } },
            title = { Text("NOWEL Dziennik") },
            text = {
                Text("Dziennik prac, klienci i zużyte materiały.\n\n" +
                    "Przeniesienie do komputera: Menu → „Wyślij wszystko na komputer” (e-mail, Dysk Google, WhatsApp…) " +
                    "albo „Zapisz plik eksportu”. W programie NOWEL Ewidencja na Windows: Zlecenia → „Import z telefonu”.\n\n" +
                    "Ponowny import tego samego pliku nie tworzy duplikatów.")
            })
    }
}

// ============================================================================================ zlecenie
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun JobScreen(repo: Repository, jobUid: String, actions: ExchangeActions, back: () -> Unit, initialTab: Int = 0) {
    val job = repo.job(jobUid) ?: run { back(); return }
    val client = repo.client(job.clientUid)
    var tab by rememberSaveable { mutableIntStateOf(initialTab) }
    var editJob by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var editMaterial by remember { mutableStateOf<Material?>(null) }
    var newMaterial by remember { mutableStateOf(false) }
    var editWork by remember { mutableStateOf<Work?>(null) }
    var newWork by remember { mutableStateOf(false) }

    val work = repo.workOf(jobUid).sortedWith(compareByDescending<Work> { it.date })
    val mats = repo.materialsOf(jobUid).sortedWith(compareByDescending<Material> { it.date })

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(job.name, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleMedium)
                        Text(client?.name ?: "", style = MaterialTheme.typography.bodySmall, color = NowelOrange)
                    }
                },
                navigationIcon = { IconButton(onClick = back) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wstecz") } },
                actions = {
                    IconButton(onClick = { actions.shareExport(jobUid) }) { Icon(Icons.Filled.Share, "Wyślij") }
                    IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "Menu") }
                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                        DropdownMenuItem(text = { Text("Edytuj zlecenie") }, leadingIcon = { Icon(Icons.Filled.Edit, null) },
                            onClick = { menu = false; editJob = true })
                        DropdownMenuItem(text = { Text("Wyślij to zlecenie na komputer…") }, leadingIcon = { Icon(Icons.Filled.Share, null) },
                            onClick = { menu = false; actions.shareExport(jobUid) })
                        DropdownMenuItem(text = { Text("Zapisz plik eksportu…") }, onClick = { menu = false; actions.saveExport(jobUid) })
                        DropdownMenuItem(text = { Text("Usuń zlecenie") }, leadingIcon = { Icon(Icons.Filled.Delete, null) },
                            onClick = { menu = false; confirmDelete = true })
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.White),
            )
        },
        floatingActionButton = {
            ExtendedFloatingActionButton(
                onClick = { if (tab == 0) newWork = true else newMaterial = true },
                containerColor = NowelOrange, contentColor = Color.White, icon = { Icon(Icons.Filled.Add, null) },
                text = { Text(if (tab == 0) "Dodaj wpis" else "Dodaj materiał") })
        },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            // podsumowanie
            val days = work.map { it.date }.distinct().size
            Row(Modifier.fillMaxWidth().background(Color(0xFFF4F4F4)).padding(12.dp, 8.dp),
                horizontalArrangement = Arrangement.SpaceBetween) {
                Text("Start: ${fmtDate(job.startDate)}", style = MaterialTheme.typography.bodySmall)
                Text("$days dni · ${fmtNum(work.sumOf { it.people * it.hours })} rbh", style = MaterialTheme.typography.bodySmall,
                    fontWeight = FontWeight.SemiBold)
                Text(JOB_STATUSES[job.status] ?: "", style = MaterialTheme.typography.bodySmall)
            }
            TabRow(selectedTabIndex = tab, containerColor = Color.White, contentColor = NowelDark) {
                Tab(selected = tab == 0, onClick = { tab = 0 }, text = { Text("Dziennik prac (${work.size})") })
                Tab(selected = tab == 1, onClick = { tab = 1 }, text = { Text("Materiały (${mats.size})") })
            }
            if (tab == 0) {
                LazyColumn(contentPadding = PaddingValues(12.dp, 8.dp, 12.dp, 96.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (work.isEmpty()) item { Text("Brak wpisów. Dodaj, kto i ile godzin pracował.", color = Color.Gray) }
                    work.groupBy { it.date }.forEach { (date, entries) ->
                        item(key = "d$date") {
                            Text("${fmtDate(date)} · ${entries.sumOf { it.people }} os. · ${fmtNum(entries.sumOf { it.people * it.hours })} rbh",
                                style = MaterialTheme.typography.labelLarge, color = NowelOrange, modifier = Modifier.padding(top = 6.dp))
                        }
                        items(entries, key = { it.uid }) { w ->
                            Card(Modifier.fillMaxWidth().clickable { editWork = w }) {
                                Column(Modifier.padding(10.dp)) {
                                    Text(w.workers.ifBlank { "${w.people} os." } + " — ${w.people} × ${fmtNum(w.hours)} h",
                                        fontWeight = FontWeight.SemiBold)
                                    if (w.description.isNotBlank()) Text(w.description, style = MaterialTheme.typography.bodySmall)
                                }
                            }
                        }
                    }
                }
            } else {
                LazyColumn(contentPadding = PaddingValues(12.dp, 8.dp, 12.dp, 96.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (mats.isEmpty()) item { Text("Brak materiałów. Dodaj zużyte pozycje.", color = Color.Gray) }
                    // podsumowanie ilości
                    if (mats.isNotEmpty()) item(key = "sum") {
                        val sum = mats.groupBy { it.name.trim().lowercase() to it.unit }
                        Card(colors = CardDefaults.cardColors(containerColor = Color(0xFFFFF4E8))) {
                            Column(Modifier.padding(10.dp)) {
                                Text("Razem zużyto:", style = MaterialTheme.typography.labelLarge)
                                sum.values.sortedBy { it.first().name.lowercase() }.forEach { g ->
                                    Text("• ${g.first().name}: ${fmtNum(g.sumOf { it.quantity })} ${g.first().unit}",
                                        style = MaterialTheme.typography.bodySmall)
                                }
                            }
                        }
                    }
                    items(mats, key = { it.uid }) { m ->
                        Card(Modifier.fillMaxWidth().clickable { editMaterial = m }) {
                            Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text(m.name, fontWeight = FontWeight.SemiBold)
                                    Text(fmtDate(m.date) + if (m.notes.isNotBlank()) " · ${m.notes}" else "",
                                        style = MaterialTheme.typography.bodySmall, color = Color.Gray)
                                }
                                Text("${fmtNum(m.quantity)} ${m.unit}", style = MaterialTheme.typography.titleMedium,
                                    modifier = Modifier.background(Color(0xFFF0F0F0), RoundedCornerShape(6.dp)).padding(8.dp, 4.dp))
                            }
                        }
                    }
                }
            }
        }
    }

    if (editJob) JobDialog(repo, job, { editJob = false }, { repo.upsertJob(it); editJob = false })
    if (confirmDelete) ConfirmDialog("Usunąć zlecenie „${job.name}” wraz z dziennikiem i materiałami z telefonu?",
        { confirmDelete = false }) { repo.deleteJob(job); back() }
    if (newMaterial) MaterialDialog(repo, jobUid, null, { newMaterial = false }, null)
    editMaterial?.let { m -> MaterialDialog(repo, jobUid, m, { editMaterial = null }) { repo.deleteMaterial(m); editMaterial = null } }
    if (newWork) WorkDialog(repo, jobUid, null, { newWork = false }, null)
    editWork?.let { w -> WorkDialog(repo, jobUid, w, { editWork = null }) { repo.deleteWork(w); editWork = null } }
}

// ============================================================================================ klienci
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ClientsScreen(repo: Repository, back: () -> Unit) {
    var edit by remember { mutableStateOf<Client?>(null) }
    var add by remember { mutableStateOf(false) }
    var info by remember { mutableStateOf("") }
    Scaffold(
        topBar = {
            TopAppBar(title = { Text("Klienci") },
                navigationIcon = { IconButton(onClick = back) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wstecz") } },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.White))
        },
        floatingActionButton = {
            ExtendedFloatingActionButton(onClick = { add = true }, containerColor = NowelOrange, contentColor = Color.White,
                icon = { Icon(Icons.Filled.Add, null) }, text = { Text("Nowy klient") })
        },
    ) { pad ->
        LazyColumn(Modifier.padding(pad), contentPadding = PaddingValues(12.dp, 8.dp, 12.dp, 96.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (repo.clients.isEmpty()) item { Text("Brak klientów.", color = Color.Gray) }
            items(repo.clients.sortedBy { it.name.lowercase() }, key = { it.uid }) { c ->
                Card(Modifier.fillMaxWidth().clickable { edit = c }) {
                    Column(Modifier.padding(12.dp)) {
                        Text(c.name, fontWeight = FontWeight.SemiBold)
                        val n = repo.jobs.count { it.clientUid == c.uid }
                        Text(listOf(c.address, c.phone, "zleceń: $n").filter { it.isNotBlank() }.joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall, color = Color.Gray)
                    }
                }
            }
        }
    }
    if (add) ClientDialog(null, { add = false }, { repo.upsertClient(it); add = false })
    edit?.let { c ->
        ClientDialog(c, { edit = null }, { repo.upsertClient(it); edit = null }) {
            if (repo.jobs.any { it.clientUid == c.uid }) info = "Nie można usunąć – klient ma zlecenia."
            else repo.deleteClient(c)
            edit = null
        }
    }
    if (info.isNotEmpty()) androidx.compose.material3.AlertDialog(onDismissRequest = { info = "" }, text = { Text(info) },
        confirmButton = { androidx.compose.material3.TextButton(onClick = { info = "" }) { Text("OK") } })
}
