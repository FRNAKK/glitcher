# Esecuzione — 2026-09-01 — implementazione del canvas a livelli (fasi 0-6)

Log forense append-only. Non necessario per riprendere il lavoro (vedi `HANDOFF.md` per lo
stato sintetico e il punto di ripresa), utile per audit/rollback. Contiene il dettaglio
fase-per-fase dell'implementazione del piano confermato in
`execution/2026-09-01-layered-canvas-plan.md` (CLAUDE.md D26), eseguita nella stessa sessione
senza reset di contesto (CLAUDE.md D27).

## Fase 0 — Loader "sto lavorando" (D25/A5)

"Rendering…" in status bar + `QApplication.setOverrideCursor(Qt.BusyCursor)` in
`MainWindow._start_preview_render`/`_on_preview_rendered`/`_on_preview_failed`, bilanciato col
coalescing esistente (push una sola volta all'inizio di una catena di render, pop una sola
volta alla fine). Stesso pattern in `CustomEffectEditorDialog` (`ui/custom_effect_editor.py`),
che non ha una status bar propria: feedback via titolo finestra
(`"New Custom Effect — Rendering…"`). Aggiunto anche un `closeEvent` di sicurezza in entrambi
(dialog e main window) che fa `restoreOverrideCursor()` se il widget viene chiuso mentre un
render è ancora in corso — altrimenti il cursore resterebbe bloccato su busy. Verificato con
uno script usa-e-getta sotto `QApplication` reale (pattern del vincolo 4 di `CLAUDE.md`):
cursore busy durante il render, ripristinato a fine render, titolo del dialog ripristinato.
`pytest` invariato (204 passed, nessun nuovo test Qt-free necessario — è puro comportamento UI).

## Fase 1 — `glitcher/canvas.py` (Qt-free)

`Layer`/`Document` (dataclass frozen, `eq=False` per evitare confronti `==` su array numpy),
`BLEND_MODES` (8 modi: normal/multiply/screen/add/subtract/difference/darken/lighten, su RGB
float32 [0,1]), compositing W3C source-over alpha-corretto (`_composite_over`, gestisce
alpha/opacità per livello), `render_document(doc, scale)` (loop ad accumulatore bottom-to-top,
un livello alla volta — non una list comprehension che tiene tutto in memoria),
`layer_at(doc, x, y)` (hit-test bounding-box, non pixel-perfect — sufficiente per v1), più gli
helper puri `add_layer`/`remove_layer`/`move_layer`/`with_layer`/`find_layer` (tutti ritornano
un nuovo `Document`, mai mutano l'originale — servono già dalla Fase 2 per la property
`_pipeline`). `document_to_dict`/`document_from_dict`/`layer_to_dict`/`layer_from_dict`
aggiunti a `glitcher/serialize.py` (stesso stile di `pipeline_to_dict`/`pipeline_from_dict`):
il dict di un documento **non contiene pixel** (solo id/nome/posizione/scala/rotazione/
opacità/blend/pipeline per livello) — i pixel di ogni livello vengono passati a parte come
`sources: dict[id, ndarray]`, esattamente come richiesto dal piano per tenere leggero uno
snapshot di `UndoStack` (che fa `deepcopy` ad ogni push). `tests/test_canvas.py` nuovo, 26
test, tutti Qt-free e indipendenti dall'UI: frozen/immutabilità, gli helper puri non mutano il
documento originale, compositing (layer singolo, layer opaco che copre, opacità 0.5, tutti e 8
i blend mode su casi noti, scala che ridimensiona il canvas, offset con clipping ai bordi,
layer invisibile saltato, pipeline per-livello applicata prima del compositing), `layer_at`
(hit topmost, miss, layer invisibile ignorato), round-trip `document_to_dict`/
`document_from_dict` (con verifica esplicita che il dict sia JSON-serializzabile senza pixel
dentro), errori su source mancante/blend mode sconosciuto. `pytest -q` dalla root: **230
passed** (204 storici + 26 nuovi).

## Fase 2 — Documento dietro l'UI esistente, un livello, zero cambi visibili

`MainWindow._pipeline`/`_source` non sono più attributi nudi ma `@property` che
leggono/scrivono il livello selezionato di `self._document` (`Document`/`Layer` di
`glitcher/canvas.py`), con `self._pending_pipeline` come fallback prima che un'immagine sia
aperta (nessun livello a cui appoggiarsi ancora). La property `_pipeline` ritorna lo **stesso
oggetto `Pipeline`** tenuto dal livello (non una copia), quindi tutto il codice esistente che
muta `self._pipeline.steps` in place (append/del/riordino/`step.values =`/`step.enabled =`) ha
continuato a funzionare **senza essere toccato** — confermato: sui 55 usi di `self._pipeline`
in `main_window.py` solo 7 sono assegnazioni dirette (`self._pipeline = ...`), e la property
setter le intercetta tutte in modo trasparente, chiamando `with_layer(...)` per rimpiazzare
immutabilmente la pipeline del livello nel documento. `_source` è sola lettura (un solo punto
di scrittura nel vecchio codice, sostituito direttamente in `_load_path` con la costruzione del
`Document`). Toccati solo 5 punti reali oltre alle property: `__init__` (stato iniziale),
`_load_path` (costruisce `Document.from_layer(Layer(source=arr, pipeline=self._pipeline))` —
la pipeline corrente sopravvive all'apertura di una nuova immagine, comportamento identico a
prima), `_start_preview_render` e `_on_save` (costruiscono un `Document` mono-livello e lo
passano al worker invece di pipeline+array separati). `ui/workers.py`: `PreviewWorker` e
`SaveWorker` ora accettano un `Document` e chiamano `render_document(doc, scale=1.0)` invece di
`pipeline.apply(source)` — i thumbnail per-step nel `PreviewWorker` restano legati al pipeline
del **primo** livello del documento (`document.layers[0].pipeline`), corretto perché fino alla
Fase 3 un documento ha sempre un solo livello. `BatchWorker`/`SurpriseWorker`/
`KeepCustomEffectWorker` non toccati — operano su pipeline "nude" per design (batch su file
esterni, surprise/keep sul solo pipeline del livello selezionato), invariato dal piano.
Verificato: `tests/test_canvas.py` (+1 test,
`test_single_layer_render_matches_bare_pipeline_apply`) conferma che `render_document` su un
documento mono-livello produce lo stesso output byte-per-byte di `Pipeline.apply()` ovunque il
pixel non sia completamente trasparente (differisce solo nel canale RGB di pixel ad alpha=0,
invisibili — accettabile, il criterio è "non cambia nulla a schermo" non "zero diff di byte").
Smoke test end-to-end sotto `QApplication` reale (pattern del vincolo 4): apri immagine →
aggiungi step (muta `_pipeline.steps` in place) → preview renderizza → undo/redo funzionano
ancora (storia invariata, non toccata in questa fase) → save produce un file via il nuovo
`SaveWorker(Document, dest)` → riaprire una seconda immagine preserva la pipeline configurata,
tutto confermato funzionante. `pytest -q`: **231 passed** (230 + 1 nuovo test di equivalenza).

## Fase 3 — Livelli veri

Nuovo `ui/layers_panel.py` (quinta `CollapsibleSection`, in cima alla sidebar sopra Steps —
selezionare un livello determina cosa mostrano Steps/Parameters): lista (livello più in alto
del documento mostrato per primo, stile Photoshop, con checkbox di visibilità), pulsanti
▲/▼/Remove, mini-form opacità/blend/scala/rotazione. Widget "muto" — non tocca mai
`Document`/`Layer` (frozen), emette solo segnali (`addRequested`/`selected`/`removeRequested`/
`moveRequested`/`renameRequested`/`visibilityToggled`/`propertyChanged`); tutta la mutazione
immutabile (`with_layer`/`add_layer`/`remove_layer`/`move_layer` di `glitcher/canvas.py`) vive
negli handler `_on_layer_*` di `MainWindow`. Import multiplo: nuovo
`MainWindow._import_layer(path)` (livello con pipeline **vuota**, a differenza di
`_load_path`/File→Open che continua a portare avanti la pipeline corrente — "nuovo documento,
sostituisce tutto", invariato da D26) usato sia da `dropEvent` (ora itera su *tutti* i path
droppati, non più solo `paths[0]`) sia dal nuovo bottone "+ Add Layer(s)…"/azione menu
File→"Add Layer(s)…" con selezione multipla. Un `self._layer_sources: dict[id, ndarray]`
accumula i pixel di ogni livello per tutta la sessione (mai potato alla rimozione — commento
`ponytail:` in `main_window.py`: un redo deve poter far ricomparire un livello cancellato,
quindi serve tenerne i pixel; per un documento con dozzine di import/remove in una sessione
lunghissima è un leak di memoria noto e accettato, non uno scheduler di pruning). Undo ora
snapshotta l'intero documento (`document_to_dict`/`document_from_dict`, già pronti dalla
Fase 1) invece del solo pipeline dict — baseline della history seedata con `Document()` vuoto
in `__init__` (prima c'era un pipeline vuoto: nessun documento esiste ancora a quel punto).
Preview: `self._preview_source`/`_thumb_source` ora tracciano il livello **selezionato** (non
più "l'unica immagine"), usati da Custom Effect Editor/Surprise me/Keep-as-Custom-Effect (tutti
scoped al livello attivo, invariati da Fase 2); il canvas composito vero renderizza sempre da
`self._document` via `render_document(doc, scale)` con
`scale = min(1.0, PREVIEW_MAX_SIDE / lato_più_lungo_canvas)` calcolato in `_preview_scale()` —
ogni livello tiene la sua sorgente a piena risoluzione, lo scale-down per la preview avviene
dentro `render_document` stesso (spostato da "una volta al load" a "dentro il render",
necessario ora che più livelli possono avere risoluzioni diverse). **Nota "\\" per confronto
con l'originale**: ora confronta il livello selezionato con la sua immagine non editata, non
l'intero composito (che non ha un "originale" unico con più livelli sovrapposti) —
comportamento dichiarato, non un bug. **Cache di render per-livello esplicitamente NON
implementata** (era nel piano Opus per Fase 3): `PreviewWorker` ri-applica la pipeline di
*ogni* livello ad ogni tick di debounce, anche per livelli non toccati dall'ultima modifica —
commento `ponytail:` in `ui/workers.py` con la chiave di cache che servirebbe (id livello +
pipeline dict + scala) come upgrade path se un documento con più livelli pesanti dovesse
risultare lento in pratica; nessun profiling ancora lo richiede, quindi non costruita in
anticipo. Verificato: due smoke test end-to-end sotto `QApplication` reale (vincolo 4) —
`LayersPanel` isolato (ordine display invertito rispetto a `Document.layers`, direzione dei
pulsanti ▲/▼ corretta, i widget di proprietà riflettono il livello selezionato,
`propertyChanged` emette il dict giusto) e il flusso completo in `MainWindow` (apri → importa
un secondo livello con pipeline vuota → editare un livello non tocca l'altro → cambiare
selezione scambia Steps/Parameters → riordino → opacità/blend/scala/rotazione → visibilità →
rename → **undo/redo attraversano un add-layer** → remove → save del documento intero → import
multiplo stile drop). `pytest -q`: **231 passed** (invariato — tutti i nuovi test di questa
fase sono script di verifica UI usa-e-getta, non nella suite pytest, stesso pattern già
stabilito per `main_window.py`/`custom_effect_editor.py` visto che `ui/` non ha una suite
automatica, vedi vincolo 4 di `CLAUDE.md`).

## Fase 4 — Trascinamento libero

`ui/preview.py` (`PreviewLabel`): `set_move_mode(bool)` alterna `setDragMode` tra
`ScrollHandDrag` (pan, default) e `NoDrag` (così i click arrivano ai nostri
`mousePressEvent`/`mouseMoveEvent`/`mouseReleaseEvent` invece di essere intercettati — vedi la
scoperta del planner: un `ItemIsMovable` nativo non avrebbe funzionato). Tre nuovi segnali
(`layerDragStarted`/`layerDragMoved`/`layerDragEnded`, in coordinate di *scena* = pixel del
pixmap composito mostrato, cioè coordinate documento già scalate a `_preview_scale()`) attivi
solo in Move mode e solo se **Spazio non è premuto** (`keyPressEvent`/`keyReleaseEvent` su
`Qt.Key_Space` fanno da pan temporaneo, richiede `setFocusPolicy(Qt.StrongFocus)` sul widget).
Nuovo bottone "Move" (checkable, ghost) nella zoom bar, `toggled` collegato a `set_move_mode`.
In `MainWindow`: `_on_layer_drag_started` converte il punto in coordinate documento (divide per
`_preview_scale()`) e chiama `layer_at` (già pronto dalla Fase 1) per trovare il livello sotto
il cursore — se diverso da quello selezionato lo seleziona (comportamento "move tool" alla
Photoshop: segue quello che c'è sotto il cursore, non necessariamente la selezione corrente nel
pannello); `_on_layer_drag_moved` aggiorna `layer.x`/`layer.y` via `with_layer` (immutabile) e
chiama il normale `_schedule_preview()` — **riusa il debounce+coalescing esistente**, nessun
rendering sincrono/ghost-item costruito apposta (deliberatamente più semplice del "ghost item"
di fallback ipotizzato nel piano: i pixel finali sono sempre quelli veri, il costo è la stessa
latenza di debounce (~80-160ms) già accettata altrove in app, coerente con l'indicatore
"Rendering…"/cursore busy della Fase 0). **Una sola entry di history per l'intero drag**: nuovo
flag `self._dragging_layer` che `_capture_history` controlla (assieme a `_restoring`) per
sopprimere i push intermedi; a `_on_layer_drag_ended` il flag torna `False` e un
`_render_preview()` esplicito (bypassando il debounce, stesso pattern di `_restore`) cattura la
posizione finale in un solo colpo. **Fix collaterale nella stessa fase**: `layer_at` (Fase 1)
faceva girare l'intera pipeline dell'effetto solo per calcolare un bounding box — sprecato e
potenzialmente lento con effetti pesanti chiamato ad ogni inizio-drag; estratto
`_layer_placement(layer, scale)` in `glitcher/canvas.py`, calcolo puramente geometrico
(dimensione sorgente × scala, più bounding box trigonometrico se ruotato) senza toccare i pixel
— `render_document`/`_transform_layer` continuano a fare il lavoro pixel vero, invariati.
Verificato: 2 test aggiunti a `tests/test_canvas.py` (bounding box di un livello ruotato),
smoke test dedicato di `PreviewLabel` con veri `QMouseEvent`/`QKeyEvent` sintetici (non solo
chiamate dirette ai metodi — press/move/release guidano davvero i segnali, Spazio ripristina il
pan, Move mode off niente segnali) e smoke test end-to-end in `MainWindow` (drag aggiorna la
posizione live senza push di history, il rilascio ne pusha esattamente una, drag su area vuota
è no-op, drag su un punto diverso cambia la selezione, l'undo riporta la posizione pre-drag).
`pytest -q`: **233 passed**.

## Fase 5 — Export

`render_document` guadagna un parametro opzionale `progress: Callable[[int, int], None]`
(1-based, su *tutti* i livelli inclusi quelli nascosti), chiamato una volta per livello nel
loop ad accumulatore esistente — nessun refactor della funzione, un
`if progress is not None: progress(i, total)` in cima al loop. `SaveWorker` (`ui/workers.py`)
guadagna un `Signal(int, int)` `progress` che inoltra
`render_document(..., progress=self.progress.emit)` — stesso pattern già usato da `BatchWorker`
per l'export multi-file, sicuro cross-thread (Qt marshalla automaticamente l'emissione dal
worker thread). `MainWindow._on_save` ora crea il `QProgressDialog` con un massimo reale
(`len(document.layers)`, non più `0` indeterminato) e un nuovo `_on_save_progress` aggiorna
`setLabelText(f"Rendering layer {index}/{total}…")` + `setValue(index)`. **"Export layers
separately" (N PNG) esplicitamente NON implementato**: il piano lo marcava opzionale, nessuna
richiesta esplicita da Paolo — resta fuori scope v1, upgrade path ovvio se richiesto (un ciclo
su `document.layers` che chiama `render_document` su un `Document.from_layer` di un solo
livello per volta). Verificato: nuovo test in `tests/test_canvas.py`
(`test_render_document_reports_per_layer_progress`, controlla la sequenza esatta di callback
inclusi i livelli nascosti) e lo smoke test di save della Fase 3 (già passa attraverso il nuovo
`SaveWorker.progress`, nessuna regressione). `pytest -q`: **233 passed** (232 della Fase 4 + 1
nuovo).

## Fase 6 — Progetto persistente

Nuovo `ui/project_io.py` (Qt-free nonostante viva in `ui/`, stesso trattamento organizzativo di
`ui/image_io.py`): `save_project(document, layer_paths, dest)`/`load_project(path)` per un file
`.glitchproj` (JSON, `document_to_dict`/`document_from_dict` di `glitcher/serialize.py` fanno
tutto il lavoro di schema — questo modulo aggiunge solo il campo `"path"` per livello, **niente
pixel incorporati**, per come deciso in D26/decisione 3). `save_project` fallisce
esplicitamente (`ValueError`, non un default silenzioso) se un livello non ha un path noto —
non può succedere in v1 dato che ogni livello nasce sempre da `_load_path`/`_import_layer`,
entrambi con un path reale, ma tenerlo come guardia esplicita costa una riga ed evita un
progetto silenziosamente rotto se in futuro nascesse un modo di creare un livello senza file
(incolla da clipboard, generazione). `MainWindow`: nuovo `self._layer_paths: dict[id, Path]`,
popolato negli stessi due punti di `self._layer_sources` (Fase 3); "File ▸ Save
Project…"/"Open Project…" (nuove `QAction`, tra Save Image e i Preset nel menu File) chiamano
`_on_save_project`/`_on_open_project` — aprire un progetto rimpiazza tutto il documento (stessa
semantica di File→Open per una singola immagine, coerente con D26) e ripopola sia
`_layer_sources` che `_layer_paths` così un progetto appena aperto può essere risalvato subito.
Verificato: `tests/test_project_io.py` nuovo (5 test, **nessun `QApplication` necessario** —
stesso trattamento di `ui/batch.py`, è puro PIL/numpy/json: round-trip completo di
posizione/opacità/blend/pipeline-per-livello, errore esplicito su livello senza path noto in
save, errore su path/JSON non validi in load) e smoke test end-to-end in `MainWindow` (crea un
documento a 2 livelli con un effetto e proprietà non default su un livello → salva progetto →
apri in una **seconda** `MainWindow` pulita → tutto torna identico, incluso poter risalvare il
progetto appena caricato). `pytest -q`: **238 passed**.

## Riepilogo

Tutte le 6 fasi del piano D26 sono complete e verificate. Vedi `CLAUDE.md` D27 per il riepilogo
consolidato e la chiusura di A5. Non ancora fatto (deliberatamente, note sopra):

- Cache di render per-livello in `PreviewWorker` (nota `ponytail:` in `ui/workers.py`) — ogni
  livello ri-applica la sua pipeline ad ogni debounce anche se solo un altro livello è stato
  toccato. Nessun profiling indica che serva davvero; upgrade path documentato sul posto.
- "Export layers separately" (N PNG) — esplicitamente opzionale nel piano, mai richiesto.
- **Validazione visiva di Paolo non ancora fatta** in questa sessione (l'app è stata lanciata in
  background per un controllo automatico dei log, zero errori, ma nessun feedback umano ancora
  sulle nuove UI — pannello Layers, bottone Move, ecc.).
