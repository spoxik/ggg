package pl.nowel.dziennik

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.input.KeyboardType
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset

val NowelOrange = Color(0xFFF08A1C)
val NowelDark = Color(0xFF2F2F2F)

/** Pole daty otwierające kalendarz. Wartość w formacie ISO (rrrr-mm-dd). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DateField(label: String, value: String?, onChange: (String) -> Unit, modifier: Modifier = Modifier.fillMaxWidth()) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        OutlinedTextField(
            value = fmtDate(value), onValueChange = {}, readOnly = true, label = { Text(label) },
            trailingIcon = { Icon(Icons.Filled.DateRange, null) }, modifier = Modifier.fillMaxWidth(),
        )
        Box(Modifier.matchParentSize().clickable { open = true })
    }
    if (open) {
        val initial = try {
            LocalDate.parse(value ?: today()).atStartOfDay().toInstant(ZoneOffset.UTC).toEpochMilli()
        } catch (e: Exception) {
            null
        }
        val state = rememberDatePickerState(initialSelectedDateMillis = initial)
        DatePickerDialog(
            onDismissRequest = { open = false },
            confirmButton = {
                TextButton(onClick = {
                    state.selectedDateMillis?.let {
                        onChange(Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate().toString())
                    }
                    open = false
                }) { Text("OK") }
            },
            dismissButton = { TextButton(onClick = { open = false }) { Text("Anuluj") } },
        ) { DatePicker(state = state) }
    }
}

/** Pole wyboru z listy (tylko wybór). */
@Composable
fun <T> SelectField(
    label: String, options: List<Pair<T, String>>, selected: T?, onSelect: (T) -> Unit,
    modifier: Modifier = Modifier.fillMaxWidth(),
) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        OutlinedTextField(
            value = options.firstOrNull { it.first == selected }?.second ?: "", onValueChange = {}, readOnly = true,
            label = { Text(label) }, trailingIcon = { Icon(Icons.Filled.ArrowDropDown, null) },
            modifier = Modifier.fillMaxWidth(),
        )
        Box(Modifier.matchParentSize().clickable { open = true })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            options.forEach { (value, text) ->
                DropdownMenuItem(text = { Text(text) }, onClick = { onSelect(value); open = false })
            }
        }
    }
}

/** Pole tekstowe z podpowiedziami (np. nazwy materiałów). */
@Composable
fun SuggestField(
    label: String, value: String, onChange: (String) -> Unit, suggestions: List<String>,
    modifier: Modifier = Modifier.fillMaxWidth(), onPick: (String) -> Unit = onChange,
) {
    var focused by remember { mutableStateOf(false) }
    val matches = if (value.length >= 1) suggestions.filter { it.contains(value, true) && !it.equals(value, true) }.take(8)
    else emptyList()
    Box(modifier) {
        OutlinedTextField(
            value = value, onValueChange = { onChange(it); focused = true }, label = { Text(label) },
            singleLine = true, modifier = Modifier.fillMaxWidth(),
        )
        DropdownMenu(
            expanded = focused && matches.isNotEmpty(), onDismissRequest = { focused = false },
            properties = androidx.compose.ui.window.PopupProperties(focusable = false),
        ) {
            matches.forEach { s ->
                DropdownMenuItem(text = { Text(s) }, onClick = { onPick(s); focused = false })
            }
        }
    }
}

@Composable
fun NumberField(label: String, value: String, onChange: (String) -> Unit, modifier: Modifier = Modifier) {
    OutlinedTextField(
        value = value, onValueChange = { s -> onChange(s.filter { it.isDigit() || it == ',' || it == '.' }) },
        label = { Text(label) }, singleLine = true, modifier = modifier,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
    )
}

/** Kolorystyka NOWEL (grafit + pomarańcz). */
fun nowelColors() = androidx.compose.material3.lightColorScheme(
    primary = NowelDark, onPrimary = Color.White,
    secondary = NowelOrange, onSecondary = Color.White,
    primaryContainer = Color(0xFFFFE3C4), onPrimaryContainer = NowelDark,
    secondaryContainer = Color(0xFFFFE3C4), onSecondaryContainer = NowelDark,
    surface = Color.White, background = Color(0xFFFAFAFA),
    surfaceVariant = Color(0xFFF1F1F1),
    surfaceContainerLowest = Color.White, surfaceContainerLow = Color(0xFFF8F8F8),
    surfaceContainer = Color(0xFFF5F5F5), surfaceContainerHigh = Color(0xFFF3F3F3),
    surfaceContainerHighest = Color(0xFFF0F0F0),
)
