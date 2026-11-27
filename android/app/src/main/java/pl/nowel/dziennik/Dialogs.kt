package pl.nowel.dziennik

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** Rysowanie dialogów w treści ekranu (podgląd / zrzuty ekranu). */
val LocalInlineDialogs = androidx.compose.runtime.staticCompositionLocalOf { false }

@Composable
private fun FormDialog(
    title: String, onDismiss: () -> Unit, onSave: () -> Unit, onDelete: (() -> Unit)? = null,
    content: @Composable () -> Unit,
) {
    if (LocalInlineDialogs.current) {
        androidx.compose.material3.Card(Modifier.padding(16.dp).fillMaxWidth()) {
            Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(title, style = MaterialTheme.typography.headlineSmall)
                content()
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    if (onDelete != null) TextButton(onClick = onDelete) { Text("Usuń", color = MaterialTheme.colorScheme.error) }
                    TextButton(onClick = onDismiss) { Text("Anuluj") }
                    TextButton(onClick = onSave) { Text("Zapisz") }
                }
            }
        }
        return
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                content()
            }
        },
        confirmButton = { TextButton(onClick = onSave) { Text("Zapisz") } },
        dismissButton = {
            Row {
                if (onDelete != null) TextButton(onClick = onDelete) { Text("Usuń", color = MaterialTheme.colorScheme.error) }
                TextButton(onClick = onDismiss) { Text("Anuluj") }
            }
        },
    )
}

@Composable
fun ConfirmDialog(text: String, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss, text = { Text(text) },
        confirmButton = { TextButton(onClick = { onConfirm(); onDismiss() }) { Text("Tak") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Nie") } },
    )
}

@Composable
fun ClientDialog(initial: Client?, onDismiss: () -> Unit, onSave: (Client) -> Unit, onDelete: (() -> Unit)? = null) {
    var name by remember { mutableStateOf(initial?.name ?: "") }
    var address by remember { mutableStateOf(initial?.address ?: "") }
    var phone by remember { mutableStateOf(initial?.phone ?: "") }
    var notes by remember { mutableStateOf(initial?.notes ?: "") }
    var error by remember { mutableStateOf(false) }
    FormDialog(if (initial == null) "Nowy klient" else "Klient", onDismiss, onSave = {
        if (name.isBlank()) error = true
        else onSave((initial ?: Client(name = name)).copy(name = name.trim(), address = address.trim(), phone = phone.trim(), notes = notes.trim()))
    }, onDelete = onDelete) {
        OutlinedTextField(name, { name = it; error = false }, label = { Text("Nazwa klienta *") }, isError = error,
            singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(address, { address = it }, label = { Text("Adres / miejscowość") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(phone, { phone = it }, label = { Text("Telefon") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(notes, { notes = it }, label = { Text("Uwagi") }, modifier = Modifier.fillMaxWidth())
    }
}

@Composable
fun JobDialog(repo: Repository, initial: Job?, onDismiss: () -> Unit, onSave: (Job) -> Unit, onDelete: (() -> Unit)? = null) {
    var clientUid by remember { mutableStateOf(initial?.clientUid ?: repo.clients.firstOrNull()?.uid) }
    var name by remember { mutableStateOf(initial?.name ?: "") }
    var number by remember { mutableStateOf(initial?.number ?: "") }
    var start by remember { mutableStateOf(initial?.startDate ?: today()) }
    var end by remember { mutableStateOf(initial?.endDate) }
    var status by remember { mutableStateOf(initial?.status ?: "open") }
    var notes by remember { mutableStateOf(initial?.notes ?: "") }
    var newClient by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }

    FormDialog(if (initial == null) "Nowe zlecenie" else "Zlecenie", onDismiss, onSave = {
        when {
            clientUid == null -> error = "Wybierz lub dodaj klienta"
            name.isBlank() -> error = "Podaj nazwę zlecenia"
            else -> onSave((initial ?: Job(clientUid = clientUid, name = name)).copy(
                clientUid = clientUid, name = name.trim(), number = number.trim(), startDate = start,
                endDate = if (status == "done") (end ?: today()) else end, status = status, notes = notes.trim()))
        }
    }, onDelete = onDelete) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            SelectField("Klient *", repo.clients.map { it.uid to it.name }, clientUid, { clientUid = it },
                Modifier.weight(1f))
            OutlinedButton(onClick = { newClient = true }, Modifier.padding(start = 6.dp)) { Text("+ Nowy") }
        }
        OutlinedTextField(name, { name = it; error = "" }, label = { Text("Nazwa zlecenia / miejsce *") },
            modifier = Modifier.fillMaxWidth())
        OutlinedTextField(number, { number = it }, label = { Text("Numer zlecenia") }, singleLine = true,
            modifier = Modifier.fillMaxWidth())
        DateField("Data rozpoczęcia", start, { start = it })
        SelectField("Status", JOB_STATUSES.map { it.key to it.value }, status, { status = it })
        if (status == "done") DateField("Data zakończenia", end ?: today(), { end = it })
        OutlinedTextField(notes, { notes = it }, label = { Text("Uwagi") }, modifier = Modifier.fillMaxWidth())
        if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error)
    }
    if (newClient) {
        ClientDialog(null, { newClient = false }, { c -> repo.upsertClient(c); clientUid = c.uid; newClient = false })
    }
}

@Composable
fun MaterialDialog(repo: Repository, jobUid: String, initial: Material?, onDismiss: () -> Unit, onDelete: (() -> Unit)?) {
    var date by remember { mutableStateOf(initial?.date ?: today()) }
    var name by remember { mutableStateOf(initial?.name ?: "") }
    var qty by remember { mutableStateOf(initial?.let { fmtNum(it.quantity) } ?: "1") }
    var unit by remember { mutableStateOf(initial?.unit ?: "szt") }
    var notes by remember { mutableStateOf(initial?.notes ?: "") }
    var error by remember { mutableStateOf("") }
    val sugg = remember { repo.materialSuggestions() }

    FormDialog(if (initial == null) "Dodaj materiał" else "Materiał", onDismiss, onSave = {
        val q = parseNum(qty)
        when {
            name.isBlank() -> error = "Podaj nazwę materiału"
            q == null -> error = "Podaj ilość"
            else -> {
                repo.upsertMaterial((initial ?: Material(jobUid = jobUid, name = name)).copy(
                    date = date, name = name.trim(), quantity = q, unit = unit, notes = notes.trim()))
                onDismiss()
            }
        }
    }, onDelete = onDelete) {
        DateField("Data", date, { date = it })
        SuggestField("Nazwa materiału *", name, { name = it; error = "" }, sugg.map { it.first }, onPick = { picked ->
            name = picked
            sugg.firstOrNull { it.first == picked }?.let { unit = it.second }
        })
        Row(verticalAlignment = Alignment.CenterVertically) {
            NumberField("Ilość *", qty, { qty = it; error = "" }, Modifier.weight(1f))
            SelectField("J.m.", (UNITS + listOf(unit)).distinct().map { it to it }, unit, { unit = it },
                Modifier.width(110.dp).padding(start = 8.dp))
        }
        OutlinedTextField(notes, { notes = it }, label = { Text("Uwagi") }, modifier = Modifier.fillMaxWidth())
        if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error)
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun WorkDialog(repo: Repository, jobUid: String, initial: Work?, onDismiss: () -> Unit, onDelete: (() -> Unit)?) {
    var date by remember { mutableStateOf(initial?.date ?: today()) }
    var workers by remember { mutableStateOf(initial?.workers ?: "") }
    var people by remember { mutableStateOf((initial?.people ?: 1).toString()) }
    var hours by remember { mutableStateOf(initial?.let { fmtNum(it.hours) } ?: "8") }
    var desc by remember { mutableStateOf(initial?.description ?: "") }
    var error by remember { mutableStateOf("") }
    val known = remember { repo.workerSuggestions() }

    fun names() = workers.split(",").map { it.trim() }.filter { it.isNotEmpty() }

    FormDialog(if (initial == null) "Wpis do dziennika" else "Dziennik prac", onDismiss, onSave = {
        val p = people.toIntOrNull()
        val h = parseNum(hours)
        when {
            p == null || p < 1 -> error = "Podaj liczbę osób"
            h == null -> error = "Podaj liczbę godzin"
            else -> {
                repo.upsertWork((initial ?: Work(jobUid = jobUid)).copy(date = date, workers = names().joinToString(", "),
                    people = p, hours = h, description = desc.trim()))
                onDismiss()
            }
        }
    }, onDelete = onDelete) {
        DateField("Data", date, { date = it })
        OutlinedTextField(workers, { workers = it }, label = { Text("Pracownicy (oddziel przecinkiem)") },
            modifier = Modifier.fillMaxWidth())
        if (known.isNotEmpty()) {
            androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                known.forEach { n ->
                    val sel = n in names()
                    FilterChip(selected = sel, onClick = {
                        val list = names().toMutableList()
                        if (sel) list.remove(n) else list.add(n)
                        workers = list.joinToString(", ")
                        if (list.isNotEmpty()) people = list.size.toString()
                    }, label = { Text(n) })
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            NumberField("Liczba osób", people, { people = it.filter { c -> c.isDigit() }; error = "" }, Modifier.weight(1f))
            Text(" × ", Modifier.padding(horizontal = 4.dp))
            NumberField("Godz. na osobę", hours, { hours = it; error = "" }, Modifier.weight(1f))
        }
        val total = (people.toIntOrNull() ?: 0) * (parseNum(hours) ?: 0.0)
        Text("Razem: ${fmtNum(total)} roboczogodzin", style = MaterialTheme.typography.bodyMedium)
        OutlinedTextField(desc, { desc = it }, label = { Text("Opis wykonanych prac") },
            modifier = Modifier.fillMaxWidth().height(110.dp))
        if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error)
    }
}
