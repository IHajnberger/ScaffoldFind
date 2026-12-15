package com.example.scaffoldfind

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Jeden brak z raportu inspekcji. */
data class Brak(val typ: String, val barierka: String?, val poziom: Int, val przeslo: Int) {
    fun opis(): String {
        val co = if (typ == "BRAK BARIERKI") "brak barierki (${barierka ?: ""})" else "brak deski krawężnikowej"
        return "Poziom $poziom, przęsło $przeslo: $co"
    }
}

/** Stan ekranu. */
sealed interface Ekran {
    data object Start : Ekran
    data object Analiza : Ekran
    data class Wynik(
        val obraz: Bitmap,          // podglad (pomniejszony)
        val plik: File,             // obraz wynikowy w pelnej rozdzielczosci
        val json: String,           // pelny raport z Pythona
        val struktura: Boolean,
        val braki: List<Brak>
    ) : Ekran
    data class Blad(val opis: String) : Ekran
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!Python.isStarted()) Python.start(AndroidPlatform(this))
        enableEdgeToEdge()
        setContent { MaterialTheme { Aplikacja() } }
    }
}

@Composable
fun Aplikacja() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var ekran by remember { mutableStateOf<Ekran>(Ekran.Start) }

    // uruchamia analize w tle i pokazuje wynik
    fun uruchom(zadanie: () -> Ekran) {
        ekran = Ekran.Analiza
        scope.launch {
            ekran = try {
                withContext(Dispatchers.Default) { zadanie() }
            } catch (e: Exception) {
                Ekran.Blad(e.message ?: "Nieznany błąd")
            }
        }
    }

    // Galeria (Photo Picker - bez uprawnien)
    val galeria = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) uruchom { analizujUri(context, uri) }
    }

    // Aparat: zdjecie zapisywane do pliku w pamieci aplikacji (przez FileProvider)
    val plikAparatu = remember { File(context.cacheDir, "aparat.jpg") }
    val uriAparatu = remember {
        FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", plikAparatu)
    }
    val aparat = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { zrobione ->
        if (zrobione) uruchom { analizujPlik(context, plikAparatu) }
    }

    Scaffold(snackbarHost = { SnackbarHost(snackbar) }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Text("ScaffoldFind", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            Text("Inspekcja rusztowań", style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(16.dp))

            when (val e = ekran) {
                Ekran.Start -> {
                    Spacer(Modifier.weight(1f))
                    Text("Zrób lub dodaj zdjęcie rusztowania wykonane na wprost fasady.")
                    Spacer(Modifier.height(16.dp))
                    Button(onClick = { aparat.launch(uriAparatu) }, Modifier.fillMaxWidth()) {
                        Text("Zrób zdjęcie")
                    }
                    Spacer(Modifier.height(8.dp))
                    OutlinedButton(
                        onClick = { galeria.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                        Modifier.fillMaxWidth()
                    ) { Text("Dodaj zdjęcie z galerii") }
                    Spacer(Modifier.weight(1f))
                }
                Ekran.Analiza -> {
                    Spacer(Modifier.weight(1f))
                    CircularProgressIndicator()
                    Spacer(Modifier.height(12.dp))
                    Text("Analiza zdjęcia…")
                    Spacer(Modifier.weight(1f))
                }
                is Ekran.Wynik -> {
                    WidokWyniku(e, Modifier.weight(1f))
                    Spacer(Modifier.height(12.dp))
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = {
                            scope.launch {
                                val info = try {
                                    withContext(Dispatchers.IO) { zapiszWynik(context, e) }
                                } catch (ex: Exception) {
                                    "Nie udało się zapisać: ${ex.message}"
                                }
                                snackbar.showSnackbar(info)
                            }
                        }, Modifier.weight(1f)) { Text("Zapisz wynik") }
                        OutlinedButton(onClick = { ekran = Ekran.Start }, Modifier.weight(1f)) {
                            Text("Nowa analiza")
                        }
                    }
                }
                is Ekran.Blad -> {
                    Spacer(Modifier.weight(1f))
                    Text("Błąd: ${e.opis}", color = MaterialTheme.colorScheme.error)
                    Spacer(Modifier.weight(1f))
                    Button(onClick = { ekran = Ekran.Start }, Modifier.fillMaxWidth()) { Text("Wróć") }
                }
            }
        }
    }
}

@Composable
fun WidokWyniku(w: Ekran.Wynik, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth()) {
        Image(
            bitmap = w.obraz.asImageBitmap(),
            contentDescription = "Wynik inspekcji",
            contentScale = ContentScale.Fit,
            modifier = Modifier.fillMaxWidth().weight(1f)
        )
        Spacer(Modifier.height(8.dp))
        val (naglowek, kolor) = when {
            !w.struktura -> "Nie rozpoznano rusztowania. Zrób zdjęcie bardziej na wprost fasady." to
                    MaterialTheme.colorScheme.error
            w.braki.isEmpty() -> "Nie wykryto braków." to MaterialTheme.colorScheme.primary
            else -> "Wykryte braki: ${w.braki.size}" to MaterialTheme.colorScheme.error
        }
        Text(naglowek, color = kolor, fontWeight = FontWeight.Bold)
        LazyColumn(Modifier.fillMaxWidth().heightIn(max = 180.dp)) {
            items(w.braki) { b -> Text(b.opis(), Modifier.padding(vertical = 2.dp)) }
        }
    }
}

/** Zdjecie z galerii: kopia do pamieci aplikacji (Python potrzebuje sciezki pliku), potem analiza. */
fun analizujUri(context: Context, uri: Uri): Ekran {
    val wej = File(context.cacheDir, "zdjecie.jpg")
    context.contentResolver.openInputStream(uri)!!.use { i -> wej.outputStream().use { o -> i.copyTo(o) } }
    return analizujPlik(context, wej)
}

/** Detekcja + inspekcja (Python, modul silnik.py) i wczytanie wyniku. */
fun analizujPlik(context: Context, wej: File): Ekran {
    val wyj = File(context.cacheDir, "wynik.jpg")
    val json = Python.getInstance().getModule("silnik")
        .callAttr("analizuj", wej.absolutePath, wyj.absolutePath).toString()
    val raport = JSONObject(json)
    if (raport.optString("status").startsWith("blad")) return Ekran.Blad(raport.getString("status"))

    val lista = raport.optJSONArray("defects")
    val braki = (0 until (lista?.length() ?: 0)).map { k ->
        val d = lista!!.getJSONObject(k)
        Brak(d.getString("type"), d.optString("rail").ifEmpty { null }, d.getInt("level"), d.getInt("bay"))
    }.sortedWith(compareByDescending<Brak> { it.poziom }.thenBy { it.przeslo })

    return Ekran.Wynik(wczytajPomniejszony(wyj, 2048), wyj, json, raport.optBoolean("structure"), braki)
}

/** Wczytuje JPG pomniejszony tak, by dluzszy bok nie przekraczal maxBok (oszczednosc pamieci). */
fun wczytajPomniejszony(plik: File, maxBok: Int): Bitmap {
    val opcje = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(plik.absolutePath, opcje)
    var skala = 1
    while (maxOf(opcje.outWidth, opcje.outHeight) / skala > maxBok) skala *= 2
    return BitmapFactory.decodeFile(plik.absolutePath, BitmapFactory.Options().apply { inSampleSize = skala })
}

// ---------------------------------------------------------------- zapis wyniku

/** Zapisuje obraz (Obrazy/ScaffoldFind) oraz raport TXT i JSON (Pobrane/ScaffoldFind). Zwraca komunikat. */
fun zapiszWynik(context: Context, w: Ekran.Wynik): String {
    val teraz = Date()
    val nazwa = "inspekcja_" + SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(teraz)
    zapiszPlik(context, "$nazwa.jpg", "image/jpeg", Environment.DIRECTORY_PICTURES, w.plik.readBytes())
    zapiszPlik(context, "$nazwa.txt", "text/plain", Environment.DIRECTORY_DOWNLOADS,
        raportTekst(w, teraz).toByteArray())
    zapiszPlik(context, "$nazwa.json", "application/json", Environment.DIRECTORY_DOWNLOADS,
        w.json.toByteArray())
    return if (Build.VERSION.SDK_INT >= 29) "Zapisano w Obrazy/ScaffoldFind i Pobrane/ScaffoldFind"
    else "Zapisano w pamięci aplikacji (Android/data/${context.packageName})"
}

/** Android 10+: MediaStore (bez uprawnien). Starsze: katalog aplikacji na pamieci zewnetrznej (bez uprawnien). */
fun zapiszPlik(context: Context, nazwa: String, mime: String, katalog: String, dane: ByteArray) {
    if (Build.VERSION.SDK_INT >= 29) {
        val wartosci = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, nazwa)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, "$katalog/ScaffoldFind")
        }
        val kolekcja = if (katalog == Environment.DIRECTORY_PICTURES) MediaStore.Images.Media.EXTERNAL_CONTENT_URI
        else MediaStore.Downloads.EXTERNAL_CONTENT_URI
        val uri = context.contentResolver.insert(kolekcja, wartosci) ?: error("nie można utworzyć pliku $nazwa")
        context.contentResolver.openOutputStream(uri)!!.use { it.write(dane) }
    } else {
        val dir = File(context.getExternalFilesDir(katalog), "ScaffoldFind").apply { mkdirs() }
        File(dir, nazwa).writeBytes(dane)
    }
}

/** Raport czytelny dla czlowieka. */
fun raportTekst(w: Ekran.Wynik, data: Date): String = buildString {
    appendLine("RAPORT INSPEKCJI RUSZTOWANIA - ScaffoldFind")
    appendLine("Data: " + SimpleDateFormat("dd.MM.yyyy HH:mm", Locale("pl")).format(data))
    appendLine("Rozpoznano rusztowanie: " + if (w.struktura) "tak" else "nie")
    appendLine()
    if (!w.struktura) {
        appendLine("Inspekcja niemożliwa - zdjęcie należy wykonać na wprost fasady.")
    } else if (w.braki.isEmpty()) {
        appendLine("Nie wykryto braków barierek ani desek ochronnych.")
    } else {
        appendLine("Wykryte braki (${w.braki.size}):")
        w.braki.forEach { appendLine(" - " + it.opis()) }
        appendLine()
        appendLine("Poziomy liczone od dołu, przęsła od lewej strony zdjęcia.")
    }
    appendLine()
    appendLine("Wynik automatycznej analizy zdjęcia. Wskazane miejsca wymagają sprawdzenia")
    appendLine("przez osobę uprawnioną; raport nie zastępuje odbioru rusztowania.")
}
