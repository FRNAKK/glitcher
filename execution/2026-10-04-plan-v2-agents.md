# Piano v2 — strumenti pro, icone, impostazioni, scala UI, esplorazione immagini

Data: 2026-10-04. Autore: Opus 5.5 (orchestratore). Esecutori: agenti **Sonnet 5.5**, **max 3 in
parallelo**. Branch base: `feature/pro-product`.

Richiesta di Paolo (2026-10-04): "1, 2, 4 [Free Transform, selezioni come maschere, pannello
History + Zoom]. Quando disegno sui layer a mano libera non viene salvata la traccia. Le icone non mi
piacciono: trova un kit professionale vettoriale gratuito. Rendi l'interfaccia scalabile e
zoomabile. Aggiungi un menu impostazioni. Aggiungi una sezione di esplorazione e selezione di
immagini di partenza, fetchate a ogni apertura (o a richiesta con una CTA), dai principali siti di
immagini free ad alta risoluzione, navigabile per sorgenti e categorie."

---

## 0. Già fatto dall'orchestratore prima del piano (non delegare)

| Commit | Cosa |
|---|---|
| `0ad7256` | **Bug "la traccia non viene salvata" = due bug** (Fatti #24): (a) con uno step in pipeline il tratto spariva al rilascio (cache di render cieca alle scritture in-place) → `glitcher/canvas.py:mark_pixels_changed`; (b) un livello aperto da file e poi dipinto veniva salvato come riferimento al file originale → `_layer_pixels_changed` dimentica il path, il salvataggio scrive un sidecar. Riprodotti prima, verificati dopo (render, salva/riapri, secondo Ctrl+S, undo/redo). |
| `83ae225` | **La wheel non conteneva `ui/tools` e `ui/window`** (Fatti #25) → `packages.find`. Ogni WP che aggiunge file non-`.py` (SVG, fixture) deve dichiararli in `package-data` e verificarli nella wheel. |

Fatti misurati che il piano usa (Fatti #26 e ricerca 2026-10-04):
- PySide6 6.11.1 ha `QtSvg` e `QtNetwork`. HTTPS da Python 3.14/OpenSSL 3.6 funziona.
- Senza chiave e funzionanti: Art Institute of Chicago (search 200; **immagini IIIF solo con header
  `AIC-User-Agent`**, senza → 403; verificati 843/1686/3000 px), NASA Images (search + asset `~orig`
  200), Wikimedia Commons (200; User-Agent obbligatorio per policy), Lorem Picsum (200).
- Openverse anonimo: 200 ma 6.3 s e **5 richieste/ora** → mai al lancio senza credenziali.
- **The Met Collection API: HTTP 410 Gone** → esclusa.
- Con chiave gratuita: Unsplash (50 req/h demo, 1000 dopo approvazione; obbligo hotlink degli URL
  restituiti, ping a `download_location` quando l'utente usa la foto, attribuzione con
  `utm_source`), Pexels (200 req/h, 20k/mese; link a Pexels + credito fotografo), Pixabay (~100
  req/60 s; cache risposte 24 h; niente hotlink: scaricare in locale; `largeImageURL` 1280 px,
  piena risoluzione solo con accesso approvato).
- Kit icone scelto: **Phosphor** (MIT, ~1500 icone, 6 pesi incl. `fill` — usato per lo stato
  attivo degli strumenti). SVG `viewBox 0 0 256 256`, `fill="currentColor"`, scaricabili da
  `https://raw.githubusercontent.com/phosphor-icons/core/main/assets/{regular,fill}/<nome>[-fill].svg`
  (verificati 200, LICENSE 200). Alternative scartate: Lucide (ISC, solo outline, niente variante
  piena), Tabler (MIT, 5000+ ma un solo stile coerente).

---

## 1. Decisioni prese in questo piano (da riportare in DECISIONI.md quando eseguite)

- **D58** Icone: Phosphor sostituisce le icone disegnate a mano (supera D4 per le icone UI; l'icona
  dell'app `ui/app_icon.py` resta disegnata). API `make_icon(name, color, size)` invariata.
  Strumenti/azioni checkable: peso `regular` a riposo, `fill` in colore accent quando attivi.
- **D59** Impostazioni: un registro unico e tipizzato `ui/settings.py`; il dialog si genera dal
  registro (stesso principio di `ParamPanel`). Ogni nuova opzione = una riga nel registro.
- **D60** Scala interfaccia: `QT_SCALE_FACTOR` impostato in `ui/app.py` *prima* della
  `QApplication`, da impostazione persistita (80–200%); cambiare scala richiede riavvio (offerto con
  un bottone). Scelta perché scala *tutto* in modo coerente (QSS in px, dimensioni fisse, icone),
  cosa che una scala "live" otterrebbe solo riscrivendo ogni misura.
- **D61** Strumenti data-driven: `TOOL_SPECS` in `ui/tools/__init__.py` è l'unico posto dove si
  registra uno strumento (azione, toolbar, dispatch). Necessario perché tre WP aggiungono strumenti
  in parallelo.
- **D62** Free Transform: `Layer.scale_y: float | None = None` (None = uniforme, segue `scale`) —
  retrocompatibile con progetti/preset/test esistenti. Proporzionale di default (Photoshop CC 2019+),
  Shift = libero.
- **D63** Selezione = raster `(H, W) uint8` in coordinate documento, stato della finestra, **non**
  nella history in v1 (differenza nota da Photoshop). Diventa maschera di uno step convertendola nel
  raster dipinto layer-local già esistente (Stage 5) — nessun nuovo tipo di maschera.
- **D64** Esplorazione immagini: provider puri (URL + parsing, testabili con fixture) + un servizio
  Qt (`QNetworkAccessManager`, mai bloccante). Sorgenti senza chiave attive di default; quelle con
  chiave si attivano quando l'utente inserisce la *propria* chiave nelle Impostazioni (**BYOK**:
  nessuna chiave nel codice o nella build — regola di sicurezza dell'utente, e una chiave dentro
  un'app distribuita è pubblica).
- **D65** History panel: `UndoStack` con etichette; salto a uno stato = sequenza di undo/redo con
  render soppresso fino all'ultimo passo (le `PixelPatch` sono incrementali, non snapshot).

### Domanda aperta per Paolo (non blocca la Wave 1)

**A18 — Chiavi API per Unsplash/Pexels/Pixabay.** Raccomandazione: BYOK (D64), l'app funziona già
con AIC/NASA/Wikimedia/Picsum. Alternativa per un prodotto venduto: un piccolo proxy server con le
tue chiavi (costo/manutenzione, e Unsplash richiede approvazione "production" per >50 req/h). Va
deciso prima della Wave 3 solo se si vuole il proxy.

---

## 2. Orchestrazione

```
Wave 1 (3 agenti) ── WP1 Icone Phosphor ─┐
                    WP2 Impostazioni+Scala ├─ merge: WP3 → WP1 → WP2 ─ gate
                    WP3 Infra strumenti+Harness+Zoom ┘
Wave 2 (3 agenti) ── WP4 Free Transform ─┐
                    WP5 Selezioni         ├─ merge: WP4 → WP5 → WP6 ─ gate
                    WP6 Explorer core     ┘
Wave 3 (3 agenti) ── WP7 Explorer UI ─┐
                    WP8 History panel  ├─ merge: WP8 → WP7 ─ gate, poi WP9 (solo report)
                    WP9 QA visivo (parte dopo i merge di WP7/WP8) ┘
```

- Ogni agente lavora in **git worktree isolato** (`isolation: "worktree"`) su un branch
  `wp<N>-<slug>` creato da `feature/pro-product` *dopo* il merge della wave precedente.
- Ogni agente fa **commit piccoli** sul proprio branch (formato `feat:|fix:|refactor:|test:|docs:`
  + trailer Co-Authored-By) e **non** mergia, non pusha, non tocca `main`.
- L'orchestratore (Opus) mergia nell'ordine indicato, risolve i conflitti, esegue il **gate**:
  1. `.venv/bin/python -m pytest -q` verde;
  2. `.venv/bin/python -m pyflakes ui glitcher scripts` pulito (eccetto l'import intenzionale di
     `glitcher.effects` in `ui/app.py`);
  3. `scripts/ui_harness.py` (da WP3) con tutti gli scenari: zero traceback;
  4. screenshot rivisti a occhio dall'orchestratore (tema scuro + chiaro);
  5. wheel costruita e importata da un venv pulito, con gli asset presenti;
  6. nessun file oltre 800 righe.
- Se un gate fallisce, l'orchestratore corregge o rimanda all'agente via SendMessage con il
  difetto preciso (output/screenshot), non un "riprova".

---

## 3. Preambolo comune — da includere all'inizio del prompt di OGNI agente

> Lavori su `image_glitcher` (app desktop PySide6 di glitch art, Python 3.10+). Prima di scrivere
> codice leggi **per intero** `CLAUDE.md` (vincoli 1–10 obbligatori), poi `DECISIONI.md` D47–D57 e
> `FATTI.md` #18–#26, poi questo piano (`execution/2026-10-04-plan-v2-agents.md`) — sezione 1 e il
> tuo work package. Regole non negoziabili:
> - Esegui sempre con `.venv/bin/python` (mai python di sistema). Test: `.venv/bin/python -m pytest -q`.
> - `glitcher/` resta Qt-free. Mai mutare in place `Param`/`PipelineStep.values`/`Layer`/`Document`
>   (eccezione documentata: i pixel dipinti, D47 — e dopo ogni scrittura in place chiama
>   `glitcher.canvas.mark_pixels_changed`).
> - Ogni render di pipeline fuori da un worker è vietato (vincolo 6). Colori disegnati a mano si
>   iscrivono a `get_theme_manager().changed` (vincolo 7). Nuovo campo su `Layer` → specchiato in
>   `layer_to_dict`/`layer_from_dict` (vincolo 8). Metodi nuovi di `MainWindow` nel mixin del loro
>   dominio in `ui/window/` (vincolo 9). Valori numerici → `ValueSlider`, bottoni-icona →
>   `IconButton` (vincolo 10). Scorciatoie solo in `ui/keymap.py` (e `tests/test_keymap.py` deve
>   restare verde: nessun conflitto).
> - Nessun file oltre 800 righe. Niente nuove dipendenze runtime (solo stdlib, numpy, Pillow,
>   PySide6, pillow-heif già presenti).
> - Prima di toccare una funzione, `grep` di tutti i chiamanti; un fix va nel punto condiviso.
> - **Guarda quello che fai**: per ogni cambiamento visibile produci screenshot con
>   `scripts/ui_harness.py` (o, finché WP3 non è mergiato, con `QT_QPA_PLATFORM=offscreen` +
>   `widget.grab().save(...)` sotto una `QApplication` con `setOrganizationName` di prova e
>   `ui.window.file_io.AUTOSAVE_PATH` rediretto in una cartella temporanea) e **aprili con il Read
>   tool** prima di dichiarare finito. Scorciatoie e mouse si verificano con `QTest.keyClick`/
>   `QTest.mouseClick` (Fatti #23).
> - Non toccare i file posseduti da altri WP della stessa wave (lista nel tuo WP). Se ti serve una
>   modifica lì, descrivila nel report invece di farla.
> - Commit piccoli sul tuo branch con messaggi `tipo: descrizione` in inglese + riga
>   `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Non mergiare, non pushare.
> - Report finale (≤ 40 righe): cosa hai fatto, file toccati, test aggiunti (numeri prima/dopo),
>   screenshot prodotti (percorsi), scostamenti dal piano e perché, cosa NON hai potuto verificare,
>   voci proposte per FATTI.md/DECISIONI.md (testo pronto). Non inventare verifiche non fatte.

---

## 4. Work package

### WP1 — Icone Phosphor (Wave 1)

**Possiede**: `ui/icons.py`, `ui/assets/icons/**` (nuovo), `pyproject.toml` (solo `package-data`),
`tests/test_icons.py` (nuovo), la stringa crediti in `ui/window/menus.py:_on_about` (una riga).
**Non toccare**: `ui/tools/**`, `ui/window/build.py`, `ui/settings*.py`, `ui/keymap.py`.

1. Scarica con `curl` (User-Agent qualunque) gli SVG `regular` e `fill` delle icone della tabella +
   il `LICENSE` MIT in `ui/assets/icons/phosphor/{regular,fill}/` e `ui/assets/icons/phosphor/LICENSE`.
   Verifica ogni HTTP 200; se un nome non esiste, scegli il più vicino sul sito phosphoricons.com e
   documentalo nel report.

   | nome interno | Phosphor | nome interno | Phosphor |
   |---|---|---|---|
   | open | folder-open | save (Export Image) | export |
   | save_project | floppy-disk | undo / redo | arrow-u-up-left / arrow-u-up-right |
   | batch | stack | reset | arrow-counter-clockwise |
   | save_recipe | bookmark-simple | sun / moon | sun / moon |
   | dice | dice-five | lock | lock-simple |
   | move | arrows-out-cardinal | pan | hand |
   | brush | paint-brush | eraser | eraser |
   | fill | paint-bucket | picker | eyedropper |
   | text | text-t | mask | circle-half |
   | guides | frame-corners | animate | film-strip |
   | layers | stack-simple | duplicate | copy |
   | merge | arrows-merge | flatten | stack-minus |
   | flip_h / flip_v | flip-horizontal / flip-vertical | proof | magnifying-glass |
   | compare | square-split-horizontal | help | question |
   | add | plus | surprise | sparkle |
   | arrow_up / arrow_down | caret-up / caret-down | trash | trash |
   | **nuove** zoom | magnifying-glass-plus | marquee | selection |
   | ellipse_marquee | circle-dashed | lasso | lasso |
   | transform | bounding-box | history | clock-counter-clockwise |
   | settings | gear-six | explore | compass |
   | refresh | arrows-clockwise | download | download-simple |
   | image | image | link | link-simple |
   | info | info | search | magnifying-glass |
   | check / close | check / x | warning | warning |
   | key | key | globe | globe-simple |

2. `ui/icons.py`: sostituisci i `_draw_*`/`_DRAWERS` con un loader SVG: legge il file (risolto con
   `Path(__file__).parent / "assets/icons/phosphor"`, funziona anche da wheel), sostituisce
   `currentColor` con il colore richiesto, renderizza con `QSvgRenderer` in pixmap a 1x/2x/3x
   (come oggi). Cache con `functools.lru_cache` su `(name, color, size, weight)`. Nuovo parametro
   opzionale `make_icon(name, color, size=20, active_color=None)`: se dato, aggiunge le pixmap del
   peso `fill` nello stato `QIcon.On`. `IconButton` invariato nell'interfaccia. Elimina il codice
   di disegno morto.
3. Le azioni checkable (strumenti, Show Guides, Compare, Proof) passano `active_color=palette.accent`
   — il punto unico è `MenusMixin._on_theme_changed`/`_icon_actions`: aggiorna lì la costruzione
   (unico tocco ammesso in `ui/window/menus.py` oltre ai crediti) e in `ui/window/build.py`
   **solo** le righe `make_icon(...)` delle azioni checkable, senza altre modifiche.
4. `pyproject.toml`: `[tool.setuptools.package-data] ui = ["assets/icons/phosphor/*/*.svg",
   "assets/icons/phosphor/LICENSE"]`. Verifica: wheel costruita contiene gli SVG.
5. About: aggiungi "Icons by Phosphor Icons (MIT)".
6. Test `tests/test_icons.py`: ogni nome della tabella ha il file `regular` e `fill`; ogni SVG si
   carica con `QSvgRenderer(...).isValid()`; `make_icon` restituisce un'icona non nulla anche con
   `active_color` (usa una fixture `QGuiApplication` offscreen se serve, in `tests/conftest.py`).
**Accettazione**: screenshot toolbar + Steps + Layers in tema scuro e chiaro, a scala 1 e 2
(`QT_SCALE_FACTOR=2`): icone nitide, coerenti, strumento attivo pieno in accent. pytest verde.

### WP2 — Impostazioni + scala interfaccia (Wave 1)

**Possiede**: `ui/settings.py` (nuovo), `ui/settings_dialog.py` (nuovo), `ui/app.py`,
`tests/test_settings.py` (nuovo); in `ui/window/menus.py` solo: voce "Settings…" e sottomenu
View ▸ Interface Size; in `ui/keymap.py` solo le chiavi nuove elencate sotto.
**Non toccare**: `ui/icons.py`, `ui/tools/**`, `ui/preview.py`.

1. `ui/settings.py`:
   - `@dataclass(frozen=True) class Setting`: `key`, `default`, `kind` (`bool|int|float|choice|
     str|secret|path|action`), `label`, `section`, `help`, `minimum`, `maximum`, `choices`,
     `restart: bool = False`.
   - `SETTINGS: tuple[Setting, ...]` raggruppate per sezione: **General, Interface, Editing, Files &
     Autosave, Export, Keyboard, Image Sources (vuota: la riempie WP6), Advanced**.
   - Funzione pura `coerce(setting, raw) -> value` (tipo sbagliato, fuori range, scelta sconosciuta
     → default; mai eccezioni) separata dall'IO; `get(key)`/`set(key, value)` via `QSettings`;
     `SettingsManager(QObject)` singleton con segnale `changed(str)`.
   - **Migra** le chiavi esistenti mantenendo le stesse stringhe (nessuna perdita per Paolo):
     `ui/dark_theme`, `ui/keymap`, `window/show_guides`. Inventario completo delle chiavi oggi in
     uso: `ui/dark_theme`, `ui/keymap`, `ui/window_state_v3`, `window/geometry`,
     `window/show_guides`, `effects/recent`, `files/recent`, `autosave/last_explicit_save_ts`
     (le ultime cinque restano interne, non esposte).
   - Nuove impostazioni (e sostituzione delle costanti corrispondenti, `grep` di ogni uso):
     Interface: `ui/scale` (choice 80/90/100/110/125/150/175/200, default 100, restart),
     tema, schema tastiera, Show Guides all'avvio. Editing: `editing/preview_max_side`
     (512/1024/1536/2048, default 1024 → sostituisce `PREVIEW_MAX_SIDE`), `editing/history_limit`
     (20–500, default 50, restart), `editing/new_effects_use_selection` (bool, default True — letto da
     WP5). Files & Autosave: `files/autosave_enabled` (True), `files/autosave_minutes` (1–30,
     default 3 → `AUTOSAVE_INTERVAL_MS`), `files/recent_max` (5–30, default 10 →
     `MAX_RECENT_FILES`), azione "Clear recent files". Export: `export/default_format`
     (png/jpg/webp/tiff), `export/jpeg_quality` (50–100, default = quello attuale di
     `ExportOptions`). Advanced: azioni "Open log folder", "Reset layout", "Reset all settings…"
     (con conferma).
2. `ui/settings_dialog.py`: lista sezioni a sinistra + form a destra generati dal registro
   (`ValueSlider` per numeri, `QComboBox`, `QCheckBox`, `QLineEdit` in modalità password con
   occhio per `secret`, selettore cartella per `path`, `QPushButton` per `action`). Help come testo
   muted sotto ogni campo. "Restore Defaults" per sezione. OK/Cancel/Apply; le opzioni `restart`
   mostrano un badge e, se cambiate, a fine dialog "Restart now / Later". Applicazione live per le
   altre (tema, keymap, autosave timer, guide…).
3. Menu: `settings_action` "Settings…" con `QAction.PreferencesRole` (su macOS va nel menu app come
   "Settings…/Preferences…") in Edit; keymap `"settings_action": ["Ctrl+,"]`.
4. Scala: in `ui/app.py`, **prima** di creare la `QApplication`, leggi `ui/scale` con
   `QSettings("image_glitcher", "Image Glitcher")` (org/app espliciti, l'app non esiste ancora) e,
   se l'utente non ha già `QT_SCALE_FACTOR` nell'ambiente, imposta `os.environ["QT_SCALE_FACTOR"]`.
   View ▸ Interface Size: Larger / Smaller / Actual Size (keymap `Ctrl+Alt+=`, `Ctrl+Alt+-`,
   `Ctrl+Alt+0` — verifica che non confliggano), che cambiano lo step e offrono il riavvio.
   Riavvio: `QProcess.startDetached(sys.executable, sys.argv)` dopo che `close()` è stato accettato
   (rispetta la guardia lavoro-non-salvato).
5. Test `tests/test_settings.py`: chiavi uniche, default validi (in range, in `choices`), `coerce`
   su valori spazzatura → default, nessuna sezione sconosciuta.
**Accettazione**: screenshot del dialog (ogni sezione) in entrambi i temi; finestra principale a
80%, 100%, 150%, 200% (`QT_SCALE_FACTOR`) a 1600×1000 e 1280×800 senza testo tagliato né controlli
sovrapposti (se un dock ha larghezze minime che rompono a 200%, sistemale e documenta); cambio
tema/keymap dal dialog applicato live (verificato da script).

### WP3 — Infrastruttura strumenti + harness + strumento Zoom (Wave 1)

**Possiede**: `scripts/ui_harness.py` + `scripts/ui_scenarios/*.py` (nuovi), `ui/tools/__init__.py`,
`ui/tools/base.py`, `ui/tools/zoom.py` (nuovo), `ui/preview.py`, `ui/window/tools.py`,
`ui/window/shortcuts.py` (solo la parte strumenti), in `ui/window/build.py` solo il blocco "tools",
in `ui/window/menus.py` solo `_build_toolbar`, `ui/main_window.py` solo il dict `self._tools`.
**Non toccare**: `ui/icons.py`, `ui/settings*.py`, `ui/app.py`.

1. **Harness**: `scripts/ui_harness.py OUTDIR scenario... [--scale 1.5] [--theme light]`.
   Organizzazione `QSettings` di prova (mai quella reale), `ui.window.file_io.AUTOSAVE_PATH`
   rediretto in una tmp, `faulthandler.dump_traceback_later` come watchdog (default 120 s),
   `sys.excepthook` che raccoglie i traceback e fa uscire con codice ≠ 0 se ce ne sono. Helper
   `pump`, `shot`, `load(path)`. Scenari iniziali: `main` (vuoto + immagine + 3 step), `smoke`
   (porta lo smoke di 25 passi della sessione 2026-10-04 — testo in Fatti #22), `keys` (le 30
   verifiche di Fatti #23), `paint` (il test di regressione dei due bug di `0ad7256`: tratto visibile
   dopo il rilascio con uno step in pipeline, salva/riapri, undo/redo). Documenta l'uso in
   `CLAUDE.md` vincolo 4 (una frase + comando).
2. **Strumenti data-driven (D61)**: `ToolSpec(name, label, icon, cls | None, hint)` e
   `TOOL_SPECS` in ordine di toolbar (Pan e Move con `cls=None`). Da lì si generano: le `QAction`
   nel gruppo esclusivo (attributo `<name>_tool_action`, così la keymap continua a funzionare),
   la toolbar, `self._tools`, `_tool_name_for_action`. Rimuovi la costruzione a mano esistente
   (build/shortcuts/menus/main_window). Comportamento identico: lo scenario `keys` deve passare.
3. **Estensioni di `CanvasTool`** (servono a WP4/WP5, progettale per loro):
   - `ToolContext.modifiers()` → modificatori dell'evento corrente (propaga gli eventi di
     `PreviewLabel` con i modificatori, non usare `QApplication.keyboardModifiers()` che è lo stato
     *attuale* della tastiera).
   - `paint_overlay(painter, view)` — disegno in coordinate scena sopra il canvas; `view` espone
     `doc_to_scene(x, y)`, `scene_scale`, palette. `PreviewLabel.set_tool_overlay(callable | None)`
     chiamato in `drawForeground` dopo gli altri overlay; `request_overlay_update()`.
   - `hover(ctx, x, y) -> Qt.CursorShape | None` chiamato su `cursorMoved` (cursori delle
     maniglie).
   - `key_press(ctx, key, modifiers) -> bool` — `MainWindow.keyPressEvent` lo chiama prima del resto
     (Enter/Esc/frecce per Free Transform).
   - `activate(ctx)` / `deactivate(ctx)` (Free Transform deve committare quando si cambia
     strumento).
4. **Zoom (Z)**: clic = zoom ×2 centrato sul punto; Alt+clic = zoom out; trascinamento = zoom al
   rettangolo (disegnato con `paint_overlay`). API in `PreviewLabel`: `zoom_at(scene_pos, factor)`,
   `zoom_to_rect(scene_rect)`, coerenti con min/max e con il fit mode esistenti. Cursore: pixmap
   dell'icona zoom. Keymap `"zoom_tool_action": ["Z"]`.
5. Test unitari per la matematica di `zoom_to_rect` (fattore e centro) come funzione pura.
**Accettazione**: tutti gli scenari harness passano; screenshot del rettangolo di zoom e del
risultato; scenario `keys` invariato + Z.

### WP4 — Free Transform, Ctrl+T (Wave 2)

**Possiede**: `glitcher/canvas.py` (trasformazioni), `glitcher/serialize.py` (`scale_y`),
`glitcher/animate.py` (solo se tocca `scale`), `ui/tools/transform.py` (nuovo), `ui/layers_panel.py`
(riga Transform), `tests/test_transform*.py`. In `ui/keymap.py` solo `free_transform_action`.
**Non toccare**: `glitcher/selection.py`, `ui/tools/marquee.py`, `ui/tools/lasso.py`, `ui/explorer/**`.

1. **Modello (D62)**: `Layer.scale_y: float | None = None`. Aggiorna *tutti* i punti di
   matematica: `_render_layer_pixels`, `_layer_placement`, `_transform_layer`,
   `document_to_layer_point`, `_forward_layer_to_document`, `_layer_cache_key`, `layer_to_dict`/
   `layer_from_dict` (progetti vecchi senza `scale_y` → uniformi). `grep -n "\.scale\b"` su tutto
   il repo e decidi caso per caso.
2. **Cache a due livelli** (prerequisito di fluidità): oggi la chiave include `rotation`, quindi
   ruotare ricalcola la pipeline a ogni tick. Separa: (a) output della pipeline (chiave: step, scala,
   pixel), (b) rotazione applicata dopo. Misura prima/dopo il tempo di un tick di rotazione con
   `pixel_sort` su `img_test/people.png` alla preview 1024 e mettilo nel report (voce Fatti).
3. **Strumento** `ui/tools/transform.py` (CanvasTool, voce in `TOOL_SPECS` ma senza bottone in
   toolbar: si entra con Edit ▸ Free Transform / Ctrl+T sul livello selezionato):
   - overlay: rettangolo *ruotato* del livello, 8 maniglie, punto centrale;
   - angoli: scala proporzionale; Shift = libera; Alt = dal centro; lati: un asse;
   - fuori dagli angoli (≤ 24 px schermo): rotazione attorno al centro, Shift = scatti di 15°;
   - dentro: sposta; frecce = 1 px, Shift+frecce = 10 px;
   - Enter / doppio clic = conferma; Esc = annulla (ripristina il `Layer` originale); cambiare
     strumento = conferma (via `deactivate`);
   - durante la sessione niente push di history (stessa tecnica di `_dragging_layer`); al commit
     **un** solo passo di history;
   - Tool Options: X, Y, W %, H % (lucchetto proporzioni), Angolo (tutti `ValueSlider`), bottoni
     Commit/Cancel; i valori seguono le maniglie e viceversa.
4. `LayersPanel`: la riga Transform mostra W % e H % (collegati per default) e angolo.
5. Test: round-trip `document_to_layer_point` ↔ `_forward_layer_to_document` con scala non uniforme
   + rotazione (proprietà su griglia di punti); serializzazione con e senza `scale_y`;
   `_layer_placement` coerente con la dimensione reale renderizzata; cache a due livelli
   (rotazione non ricalcola la pipeline: conta le chiamate a `Pipeline.apply` con un effetto finto).
**Accettazione**: scenario harness `transform` (Ctrl+T, drag di un angolo con e senza Shift,
rotazione, Esc ripristina, Enter conferma, un solo undo annulla tutto) con screenshot dell'overlay
in entrambi i temi.

### WP5 — Selezioni come maschere, M / L (Wave 2)

**Possiede**: `glitcher/selection.py` (nuovo), `ui/tools/marquee.py`, `ui/tools/lasso.py` (nuovi),
`ui/window/selection.py` (nuovo mixin), il menu **Select** (nuovo, in `ui/window/menus.py` solo il
blocco Select), in `ui/preview.py` solo `set_selection_overlay`, clipping in `ui/tools/brush.py`/
`fill.py`/`eraser.py`, `tests/test_selection.py`. In `ui/keymap.py` solo le chiavi Select.
**Non toccare**: le funzioni di trasformazione di `glitcher/canvas.py` (le usi, non le cambi —
WP4 aggiunge `scale_y` lì, e usando le sue funzioni lo erediti al merge).

1. `glitcher/selection.py` (Qt-free, raster `(H, W) uint8` in coordinate documento, 255 =
   selezionato): `rect`, `ellipse`, `polygon` (PIL `ImageDraw`, antialias con supersampling 4×),
   `combine(a, b, mode)` con `replace|add|subtract|intersect`, `invert`, `feather(radius)` (PIL
   `GaussianBlur`), `bounds`, `is_empty`, `to_layer_mask(selection, layer)` → raster layer-local
   alla risoluzione di `layer.source`, ottenuto mappando la griglia di pixel del livello in
   coordinate documento con le funzioni di `glitcher/canvas.py` (vettorizzato numpy, niente loop
   Python per pixel).
2. Strumenti: Marquee `M` (rettangolo; `Shift+M` alterna ellisse — o due ToolSpec), Lasso `L`
   (mano libera, chiusura automatica). Al press: Shift = aggiungi, Alt = sottrai, Shift+Alt =
   interseca (Photoshop); durante il drag Shift vincola quadrato/cerchio, Alt dal centro. Status bar:
   W × H durante il drag.
3. Stato e comandi (mixin `ui/window/selection.py`): `self._selection` (array | None),
   Select ▸ All (`Ctrl+A`), Deselect (`Ctrl+D`), Reselect (`Ctrl+Shift+D`), Inverse
   (`Ctrl+Shift+I`), Feather… (`Shift+F6`), **Mask Selected Step from Selection**.
   Integrazioni:
   - con selezione attiva, un effetto aggiunto (menu, Ctrl+K, Adjustments) nasce con maschera
     `painted` = `to_layer_mask(...)` registrata con `register_painted_mask` (nuovo `mask_id`),
     se l'impostazione `editing/new_effects_use_selection` è attiva (default True; se WP2 non è
     ancora mergiato usa True e lascia un TODO esplicito nel report);
   - Brush/Eraser/Fill: copertura moltiplicata per la selezione layer-local (fuori = nessun
     effetto);
   - `Canc`/`Backspace` con il canvas a fuoco e una selezione: svuota (alpha 0) i pixel selezionati
     del livello selezionato, come `PixelPatch` (undo) + `_layer_pixels_changed`.
   - la selezione **non** entra nella history (D63) — documentalo nell'Help.
4. Overlay "formiche": contorno della selezione a scala preview (calcolato una volta per modifica,
   non a ogni frame), tratteggio animato con `QTimer` attivo **solo** se esiste una selezione;
   visibile con qualunque strumento; segue il tema.
5. Test: tutte le funzioni di `selection.py` (aree attese, combine, invert, feather monotono,
   `to_layer_mask` con livello spostato/scalato/ruotato confrontato con un riferimento lento su
   immagine piccola).
**Accettazione**: scenario harness `selection`: marquee → aggiungi Hue/Sat → pixel fuori
invariati, pixel dentro cambiati; lasso con Alt sottrae; brush fuori dalla selezione non dipinge;
Canc svuota; screenshot delle formiche in entrambi i temi.

### WP6 — Esplorazione immagini: core senza UI (Wave 2)

**Possiede**: `ui/explorer/__init__.py`, `models.py`, `providers/*.py`, `cache.py`, `ratelimit.py`,
`service.py` (nuovi), `tests/test_explorer_*.py`, `tests/fixtures/explorer/*.json`, la sezione
**Image Sources** di `ui/settings.py` (righe nel registro, nient'altro).
**Non toccare**: qualunque altro file.

1. `models.py`: `ImageItem` (frozen): `source_id, item_id, title, author, author_url, page_url,
   license_name, license_url, thumb_url, preview_url, full_url, width, height, credit_text,
   download_ping_url | None, persist_thumbs: bool`. `CATEGORIES`: nature, architecture, people,
   animals, space, textures & abstract, urban, technology, art, vintage (id + label).
2. Provider (moduli puri, nessun Qt, nessuna rete): `ID`, `LABEL`, `NEEDS_KEY`, `HOME_URL`,
   `CATEGORY_QUERIES: dict[cat_id, str]` (solo le categorie che la sorgente sa servire),
   `build_search(category | None, query | None, page, per_page, credentials) -> Request(url,
   headers)`, `parse_search(body: bytes) -> list[ImageItem]` (validazione stretta: un item malformato
   si salta, mai un'eccezione per un item; risposta non-JSON → lista vuota + errore tipizzato),
   `full_request(item, max_side) -> Request`. Header comune `User-Agent: ImageGlitcher/<versione>
   (https://github.com/b4t1st4/image_glitcher)` — **mai** email o dati personali.
   | Sorgente | Chiave | Endpoint di ricerca | Piena risoluzione | Note obbligatorie |
   |---|---|---|---|---|
   | `aic` Art Institute of Chicago | no | `api.artic.edu/api/v1/artworks/search` con `query[term][is_public_domain]=true`, `fields=id,title,artist_display,image_id` | IIIF `www.artic.edu/iiif/2/{image_id}/full/{w},/0/default.jpg` | header **`AIC-User-Agent`** (senza → 403, misurato); solo categoria art (+ query tematiche); CC0 |
   | `nasa` NASA Images | no | `images-api.nasa.gov/search?media_type=image` | `images-api.nasa.gov/asset/{nasa_id}` → file `~orig` | credito "NASA", nessuna implicazione di endorsement |
   | `wikimedia` Commons | no | `commons.wikimedia.org/w/api.php?action=query&generator=search&gsrnamespace=6&prop=imageinfo&iiprop=url|size|mime|extmetadata&iiurlwidth=400` (+ `filetype:bitmap`) | `imageinfo.url` | **User-Agent obbligatorio**; licenza per file da `extmetadata` (`LicenseShortName`, `Artist`, `AttributionRequired`): ammesse solo CC0/PD/CC BY/CC BY-SA, scarta il resto |
   | `picsum` Lorem Picsum | no | `picsum.photos/v2/list?page=&limit=` | `download_url` | nessuna categoria (solo "Random"); credito autore (foto Unsplash) |
   | `openverse` | opz. (client credentials) | `api.openverse.org/v1/images/?license_type=commercial&mature=false` | `url` | anonimo 5 req/h e ~6 s: **mai al lancio** senza credenziali; licenza/attribuzione per item |
   | `unsplash` | sì | `api.unsplash.com/search/photos`, featured `/photos?order_by=popular`; header `Authorization: Client-ID <key>` | `urls.full` / `urls.raw` + `w` | usare gli URL restituiti (hotlink), **ping a `links.download_location`** quando l'utente apre/aggiunge, credito "Photo by X on Unsplash" con `utm_source=image_glitcher&utm_medium=referral`, `persist_thumbs=False` |
   | `pexels` | sì | `api.pexels.com/v1/search`, featured `/v1/curated`; header `Authorization: <key>` | `src.original` | credito "Photo by X on Pexels" + link Pexels visibile |
   | `pixabay` | sì | `pixabay.com/api/?image_type=photo&safesearch=true&category=` | `largeImageURL` (1280 px; la piena risoluzione richiede accesso approvato — dichiaralo nella UI) | **cache risposte 24 h**, niente hotlink: thumbnail e immagini scaricate in locale |
3. `cache.py`: cache su disco sotto `~/.image_glitcher/explorer/` (percorso da impostazione):
   risposte JSON per (sorgente, categoria/query, pagina) con TTL (impostazione, default 6 h;
   Pixabay minimo 24 h), thumbnail con tetto LRU in MB (default 300), download in
   `downloads/<sorgente>/<id>.<ext>` + `credits.json` (path → credito). Scritture atomiche
   (tmp + rename); voce corrotta = ignorata. Nomi file solo da id sanitizzati (mai dal titolo).
4. `ratelimit.py` (puro): budget per sorgente (tabella sopra), aggiornato dagli header quando
   presenti (`X-Ratelimit-Remaining` Unsplash/Pexels, header Openverse), backoff esponenziale su
   429/5xx, "non prima di" persistito.
5. `service.py` (Qt): `ExplorerService(QObject)` con `QNetworkAccessManager`; segnali
   `itemsReady(source, key, items)`, `thumbReady(item_key, QImage)`, `downloadProgress(item_key,
   received, total)`, `downloadFinished(item_key, path)`, `failed(source, message)`; max 4 richieste
   simultanee, timeout 15 s, solo HTTPS, download max 80 MB, content-type `image/*`, decodifica di
   verifica con Pillow in un worker (`Image.MAX_IMAGE_PIXELS` impostato), le chiavi mai nei log
   (redazione). `fetch_featured()` per il lancio: una richiesta per sorgente attiva e idonea al
   lancio, rispettando TTL e rate limit; offline → silenzioso (solo stato).
6. Registro impostazioni (sezione Image Sources): abilitazione per sorgente, chiavi (`secret`) per
   Unsplash/Pexels/Pixabay, client id/secret Openverse, `explorer/fetch_on_start` (True),
   `explorer/refresh_hours` (1–48, default 6), `explorer/min_width` (1000/2000/3000, default 2000),
   `explorer/safe_search` (True), `explorer/cache_mb` (100–2000, default 300),
   `explorer/cache_dir`, azione "Clear image cache".
7. Fixture: per le sorgenti senza chiave registra **una volta** una risposta reale ridotta a 2–3
   item (togli campi inutili); per quelle con chiave costruiscile dallo schema documentato. Test:
   parsing di ogni fixture, item malformato saltato, filtro licenze Wikimedia, header AIC presente,
   credito Unsplash con utm, rate limiter (budget, backoff, header), cache (TTL, LRU, file corrotto).
   **Nessuna rete nei test.**
**Accettazione**: test verdi; uno script dimostrativo (non nei test) che usa `ExplorerService` sotto
`QApplication` offscreen e scarica davvero 1 immagine da AIC, NASA, Wikimedia, Picsum, salvando i
risultati e il credito — output e tempi nel report.

### WP7 — Esplorazione immagini: UI (Wave 3)

**Possiede**: `ui/explorer/page.py`, `ui/explorer/grid.py`, `ui/explorer/detail.py` (nuovi),
`ui/window/explorer.py` (nuovo mixin), `ui/welcome_panel.py`, in `ui/window/menus.py` le voci
File ▸ Explore Images… e File ▸ Image Credits…, il bottone in toolbar, in `ui/keymap.py`
`explore_action` (proposta `Ctrl+Shift+X`, verifica conflitti).
**Non toccare**: `ui/history*.py`, `ui/window/history.py`.

1. Pagina nel `QStackedWidget` centrale (accanto a welcome e canvas): colonna sinistra Sorgenti
   (checkbox + pallino di stato: ok / serve chiave → link alle Impostazioni / rate limit con orario
   / offline) e Categorie; barra in alto: ricerca, **Refresh** (CTA primaria), "aggiornato alle
   HH:MM"; griglia `QListView` IconMode con modello, thumbnail caricate solo per le righe visibili,
   pagina successiva a fine scroll, segnaposto durante il caricamento; pannello dettaglio
   sull'item selezionato: anteprima grande, titolo, autore (link), sorgente, licenza (link),
   risoluzione, **Open as New Document** (primaria), **Add as Layer**, Open Source Page, Copy
   Credit. Download con progresso nella status bar e annulla.
2. Ingressi: CTA "Explore Images" nella welcome + striscia di 6 thumbnail "in evidenza" dal fetch di
   avvio; File ▸ Explore Images…; icona `explore` in toolbar; Esc/Back torna dov'eri.
3. Avvio: se `explorer/fetch_on_start`, dopo che la finestra è visibile (`QTimer.singleShot`)
   `fetch_featured()`; mai bloccante; nessun dialog di errore all'avvio.
4. Unsplash: ping `download_location` su Open/Add. Pixabay: mostra solo da cache locale.
5. File ▸ Image Credits…: crediti dei livelli del documento il cui path è in `credits.json`
   (copiabili). Il credito appare anche nella status bar all'apertura.
6. Tutto il rendering di thumbnail fuori dal thread GUI (vincolo 6: `QImage` nel worker,
   `QPixmap.fromImage` nello slot).
**Accettazione**: scenario harness `explorer` con un servizio finto iniettato (dati da fixture,
nessuna rete) + uno reale manuale; screenshot pagina, dettaglio, welcome con striscia, in entrambi i
temi e a scala 150%; navigazione da tastiera (frecce nella griglia, Enter = Open).

### WP8 — Pannello History (Wave 3)

**Possiede**: `ui/history.py`, `ui/history_panel.py` (nuovo), `ui/window/history.py`, le chiamate
`_set_history_label(...)` nei mixin (righe singole), il dock in `ui/window/build.py` (+ bump
`WINDOW_STATE_KEY` a `v4` con commento), `tests/test_history.py`.
**Non toccare**: `ui/explorer/**`, `ui/window/explorer.py`, `ui/welcome_panel.py`.

1. `UndoStack`: ogni voce ha un'etichetta (`push(state, label="Edit")`), `labels()`, `cursor`,
   limite e troncamento invariati (test esistenti verdi). Le `PixelPatch` hanno l'etichetta dello
   strumento (Brush/Eraser/Fill/Delete).
2. Etichette: `_set_history_label(text)` imposta un'etichetta consumata dal prossimo
   `_capture_history`; chiamata in: aggiungi/rimuovi/sposta/duplica/randomizza/blocca step ("Add
   Levels", "Remove Pixel Sort"…), modifica parametri ("Edit RGB Shift"), Generate ("Generate
   Cyberpunk"), operazioni livello (New/Duplicate/Merge Down/Flatten/Move/Arrange/Opacity/Blend/
   Rename/Visibility), Canvas Size, Free Transform, Mask from Selection, Adjustments. Default "Edit".
3. Dock "History" nella colonna destra, in tab con Parameters/Tool Options (aggiorna il layout di
   default, D51). Lista: icona + etichetta, voce corrente evidenziata, voci "future" (redo) in muted;
   clic = salto. Salto (D65): ripeti `_undo`/`_redo` con render soppresso fino all'ultimo passo,
   poi un render.
4. Test: etichette, salto avanti/indietro di N passi equivalente a N undo/redo, troncamento del
   futuro dopo un nuovo push.
**Accettazione**: scenario harness `history`: 6 azioni etichettate, salto indietro di 3 dal pannello
→ documento uguale a 3 undo; nuovo edit tronca il futuro; screenshot.

### WP9 — QA visivo (Wave 3, parte dopo i merge di WP7 e WP8; **nessuna modifica al codice**)

Esegui `scripts/ui_harness.py` su **tutti** gli scenari, in tema scuro e chiaro, a scala 100% e
150% (e 200% su `main`), a 1600×1000 e 1280×800. Guarda ogni screenshot. Produci
`execution/2026-10-xx-qa-report.md`: per ogni difetto (testo tagliato, sovrapposizioni, icone
incoerenti, contrasto, stati mancanti, gergo interno visibile, comportamento errato negli scenari)
→ screenshot, scenario, passi, gravità (blocker / major / minor). Nessun fix: li fa l'orchestratore.

---

## 5. Fuori scope (consapevolmente)

Trasformazione della sola selezione (Ctrl+T su selezione), selezione nella history, bacchetta
magica, proxy server per le chiavi API (A18), app installabile firmata (A15), verifica licenze
ASDFPixelSort (A16), fedeltà preview↔export (A12).

## 6. Dopo l'esecuzione

L'orchestratore: aggiorna `DECISIONI.md` (D58–D65 con i dettagli reali), `FATTI.md` (le voci
proposte dagli agenti, verificate), `CLAUDE.md` (harness nel vincolo 4; `TOOL_SPECS`/settings
registry come nuovi vincoli), `HANDOFF.md`; lancia l'app per Paolo con la lista di cose da provare a
mano.
