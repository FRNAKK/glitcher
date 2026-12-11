# Fatti misurati — image_glitcher

Spostati da `CLAUDE.md` il 2026-10-02 per alleggerire il contesto. Stesse regole: append-only, si corregge una voce solo se smentita da una nuova misura.


1. `.venv/bin/python -m pytest -q` → 98 passed in ~0.1s — misurato 2026-08-21, root del
   repo (87 storici + 11 dal test di completezza doc `test_effect_and_params_are_documented`).
2. **Superato**: 21 effetti registrati (`glitcher/effects/`) dal 2026-08-22 (vedi D17, D18) —
   gli 11 storici (`bit_xor`, `block_echo`, `channel_swap`, `color_quantize`, `jpeg_decay`,
   `pixel_drift`, `pixel_sort`, `rgb_shift`, `scanlines`, `slice_shift`, `wave_distort`)
   più 10 nuovi in due tornate: `film_grain`, `chromatic_echo`, `datamosh_smear`,
   `corrupted_tiles`, `crt_vignette`, `solarize` (D17), poi `mosaic`, `glow`, `kaleidoscope`,
   `dither` (D18). Conteggio storico originale (11), solo per contesto: misurato
   2026-08-21 via grep sui `name: str =`.
3. **Superato**: `main` e `feature/modern-ui-mood-glitch` sono stati pushati su `origin` il
   2026-08-21 su richiesta esplicita di Paolo (risolve A1). Il lavoro prosegue ora su
   `feature/glitch-generator`, creato dalla punta di `feature/modern-ui-mood-glitch` — non
   mergiato in `main` (A2 resta aperta). Stato originale di questa nota, solo per contesto
   storico: `main` locale era 2 commit avanti a `origin/main` (mai pushato); `feature/modern-ui-mood-glitch`
   era 1 commit avanti a `main` (anche questo mai pushato) — misurato 2026-08-21 con
   `git rev-list --left-right --count origin/main...main` e `git log --graph --all`.
4. Lanciare la GUI con un semplice `&` di shell nel Bash tool muore dopo ~8s con exit code 0
   (uscita pulita, non un crash) in questa sessione sandboxata; usare `run_in_background: true`
   sul Bash tool la mantiene viva e visibile sullo schermo reale dell'utente — misurato
   2026-08-21 su tre tentativi di lancio.
5. Profiling effetti su immagine sintetica 8K (7680×4320), caso "rumoroso" (worst-case) vs
   "foto" (gradiente+rumore lieve) — misurato 2026-08-21:
   - `pixel_drift`/`wave_distort`: ~20ms in entrambi i casi — nessun intervento necessario,
     il loop Python riga-per-riga è già abbastanza leggero a queste dimensioni.
   - `block_echo`/`slice_shift`: <5ms — loop bounded (max 500/200 iterazioni) indipendente
     dalla risoluzione, nessun problema a nessuna dimensione immagine.
   - `jpeg_decay` (5 iterazioni default): 0.6–1.0s — accettabile, gira comunque in
     background (SaveWorker/BatchWorker).
   - `pixel_sort`: **10.3s nel caso rumoroso** prima della vettorizzazione (doppio loop
     Python: righe × segmenti-per-riga) — vero collo di bottiglia, sceso a **1.4s** (~7×)
     dopo la riscrittura vettorizzata (`_sort_runs` in `glitcher/effects/pixel_sort.py`,
     un solo `argsort` per riga invece di uno per segmento, via chiave `(group_id, colore)`).
     `direction="both"` (worst-case realistico) ≈ 2.8s.
6. Su questa macchina (arm64/macOS): numpy usa già Accelerate (BLAS/LAPACK nativo Apple) +
   SIMD NEON baseline; Pillow 12.2.0 usa già libjpeg-turbo + zlib-ng, e supporta già AVIF e
   JPEG2000 in lettura/scrittura senza dipendenze aggiuntive — nessun intervento a livello
   di build/architettura necessario, solo esporre questi formati nei filtri della UI.
   HEIC/HEIF invece non è supportato nativamente da Pillow: richiede `pillow-heif` (aggiunta
   come dipendenza runtime), che registra un opener via `pillow_heif.register_heif_opener()`
   chiamato a import-time in `ui/image_io.py` — copre sia la GUI che la CLI (`glitcher
   apply`/`batch`), che importano entrambe `load_image` da lì.
7. **Correzione di un'ipotesi sbagliata**: il primo fix del glitch da collassato in
   `CollapsibleSection` (header a `sizeHint()` inaffidabile per bordo asimmetrico → altezza
   fissa `_HEADER_HEIGHT`) non era la causa vera e Paolo ha rivisto lo stesso glitch dopo
   quel fix. Causa reale: `QLayout.setContentsMargins()` sul wrapper di padding del
   contenuto (12px) resta riservato dal layout **anche quando il widget contenuto al suo
   interno è nascosto** — nascondere solo `content` (il widget originale) non azzera
   l'ingombro dei 24px di margini del wrapper, che continuano a competere con il tetto di
   `_HEADER_HEIGHT` sull'altezza totale della card. Fix corretto: nascondere il wrapper
   stesso (`self._content_wrap.setVisible(expanded)`), non il suo contenuto — un widget
   nascosto contribuisce 0 al layout padre, margini inclusi. Regola generale utile altrove:
   in Qt, `setVisible(False)` su un widget con margini di layout propri elimina quei
   margini dal calcolo del genitore; farlo su un suo figlio interno no | 2026-08-21
8. `old/` contiene 5 sketch Processing dell'amico di Paolo (tracciati in git dal commit
   `1d00890`): `ASDFPixelSort.pde` (origine di `pixel_sort`, già portato), `fm_1.pde` e
   `decompose_paint_w_notes.pde` (non ancora portati fino a questa sessione — vedi D21),
   `colorspaces.pde` (libreria di conversione colorspace usata da `fm_1.pde`, mai portata
   a sé stante, fuori scope), `drawing_generative_1.pde` (particelle che seguono
   hue/saturazione lasciando una scia — **non** è pix2line, era solo il candidato più
   vicino trovato prima di avere la fonte reale). `pix2line` **non è mai stato in `old/`**:
   esiste per davvero in `github.com/tsulej/generateme` (`pix2line/pix2line.pde`), il
   repo dell'amico di Paolo — verificato clonandolo con `gh repo clone tsulej/generateme`
   il 2026-09-01. Se in futuro servono altri effetti "mancanti", controllare prima
   `old/` con un semplice `find`/`grep`, poi chiedere se esiste un repo esterno dell'amico
   prima di assumere che non sia mai stato girato | 2026-09-01
9. Profiling dei 4 nuovi effetti (D21) su 8K sintetico (7680×4320, stesso caso "rumoroso"
   di Fatti misurati #5) — misurato 2026-09-01: `fm` 2.5s, `pix2line` 1.5s,
   `decompose_paint` 4.5s, `rotate` 1.1s, `pixel_sort` con `direction="angle"` 7.7s
   (il più pesante: rotate a piena risoluzione con `expand=True`, poi sort, poi rotate
   indietro). Tutti nella fascia già accettata per effetti pesanti (`jpeg_decay` 0.6-1s,
   `pixel_sort` "both" 2.8s) perché passano dai worker per save/batch; a risoluzione di
   preview (max lato 1024px, D20/`PREVIEW_MAX_SIDE`) l'area è ~0.018× quella di 8K, quindi
   anche `decompose_paint` scende a ~80ms — nessuno di questi era la causa del glitch UI
   (vedi fatto #10), lo era `_render_preview` girare sincrona a prescindere dal costo del
   singolo effetto | 2026-09-01
10. **Prima causa (parziale — vedi fatto #11) del "glitch quando passo dai menu a tendina"
    segnalato da Paolo**: `_render_preview()` in `ui/main_window.py` applicava l'intera
    pipeline **e** riapplicava ogni singolo step (per le thumbnail della step list) in modo
    sincrono sul thread UI, ad ogni tick del debounce (80ms) — violazione diretta del vincolo 6
    di questo stesso file, mai applicato a `_render_preview` stesso (era stato corretto solo
    per Keep/Surprise me). Con più effetti impilati il blocco durava abbastanza da far accodare
    click e apertura menu sulla sidebar. Fix: `PreviewWorker` dedicato (stesso pattern di
    `SaveWorker`), con coalescing lato `main_window` (se arriva una nuova richiesta di render
    mentre un worker è già attivo, non se ne accumula un secondo — parte un nuovo render con lo
    stato più recente appena il primo finisce) invece del progress dialog modale usato da
    Save/Batch/Keep, che per un render ad ogni tastiera premuta sarebbe stato peggio del
    problema che risolve. **Questo fix da solo non ha risolto il problema segnalato da
    Paolo** — vedi fatto #11 | 2026-09-01
11. **Seconda causa, trovata dopo che Paolo ha confermato che il fatto #10 non bastava**:
    `ui/custom_effect_editor.py` (`CustomEffectEditorDialog`, il dialog "New Custom Effect")
    ha il suo **proprio** `_render_preview()`, indipendente da quello di `main_window.py`, con
    lo stesso identico bug — mai toccato dal primo fix perché è un file diverso. Il dialog ha
    anche un suo proprio menu "+ Add effect" (stesso nome del metodo in `main_window.py`,
    `_open_add_menu`) che espone tutti gli effetti registrati, inclusi i più pesanti aggiunti
    in questa sessione (fatto #8) — era una scelta esplicita di D14 ("preview già ridotta,
    nessun worker necessario") pensata quando gli effetti disponibili erano tutti leggeri a
    risoluzione preview, diventata stale. Trovato con lo stesso metodo usato per il primo fix:
    `grep -n "\.apply(" ui/*.py` su tutto il layer UI, non solo su `main_window.py` — utile
    ripeterlo se il freeze dovesse ripresentarsi ancora, potrebbe esserci un terzo punto.
    Un test di stress dedicato (main-thread `processEvents()` ogni 20ms mentre `PreviewWorker`
    renderizza `decompose_paint` a `min_size=2, threshold=1.0` in background, il caso più
    pesante trovato) mostra gap massimi di ~40ms sul thread principale, non secondi — conferma
    che il *pattern* worker-thread di per sé tiene, il problema erano proprio i punti rimasti
    sincroni, non un limite del GIL/threading di Python per questo genere di carico | 2026-09-01
12. Profiling di `datamosh_smear`/`pixel_sort` fatto per investigare il report di Paolo di
    "decine di secondi" su un'immagine 4K/34MB (D28) — misurato 2026-09-02:
    `datamosh_smear` su rumore puro 24MP (4000×6000): 10ms a piena risoluzione. `pixel_sort`
    (default `direction="horizontal"`, nessuna rotazione coinvolta) sull'immagine **reale** di
    Paolo `img_test/panorama.png` (5184×3456, JPEG di una foto vera, non sintetica): 0.76s a
    piena risoluzione, 30ms alla scala di preview (~0.2×). `render_document` completo con
    `datamosh_smear` su 24MP a scala 1.0: 1.64s. Nessuno di questi si avvicina a "decine di
    secondi" — la causa reale del report era il loop infinito di D28 (bug 2), non un limite di
    calcolo. Utile per non ripartire da zero se un futuro report di lentezza si ripresenta:
    controllare PRIMA se c'è un ciclo di re-render infinito (debounce sempre attivo senza input
    utente) prima di sospettare l'effetto o la risoluzione | 2026-09-02
13. Profiling dedicato del composito multi-livello (agente Opus 5, planning D31) su 1600×1200
    per livello a scala preview 1024px: **~19ms transform (resize) + ~29ms composite ≈ 48ms per
    livello, indipendente dagli effetti applicati** — con 6 livelli senza effetti: 0.25s a
    render; con 3 livelli con effetti pesanti (pixel_sort/decompose_paint/datamosh): stesso
    0.25s. Conclusione operativa: il costo della preview con più livelli è oggi dominato dal
    **numero di livelli**, non dagli effetti — una cache di render per-livello (nota `ponytail:`
    in `ui/workers.py`) rimuoverebbe solo la metà "transform", non la metà "composite"; utile
    solo se un documento reale con molti livelli risultasse lento in pratica, non prima | 2026-09-02
14. **Superato — vedi D35 (38 effetti)**: 34 effetti registrati dal 2026-09-02 — i 25 storici (D17/D18/D21)
    più 9 nuovi in un'unica tornata: `png_glitch`, `wavelet_smear`, `byte_shuffle`, `fractalize`,
    `screen_decay`, `liquid_melt`, `octave_warp`, `image_lens`, `acid_shift` (tutti da
    `tsulej/generateme`). `liquid_melt` su 2000×1500 sintetico: 2.18s con `iterations=30`/float64
    (default originale) → 0.88s dopo tuning a float32 + default `iterations=15` — unico dei 9
    che ha richiesto un aggiustamento post-hoc, tutti gli altri erano già sotto ~400ms allo
    stesso profiling | 2026-09-02
15. Investigazione del report di Paolo "esporto e un layer viene fuori senza gli effetti
    applicati": diff medio assoluto RGB tra sorgente e output di ciascuno dei 9 nuovi effetti
    (default values) su foto reali (`img_test/sample.png` 2200×1467, `img_test/panorama.png`
    5184×3456), sia in memoria sia dopo save-su-disco-e-reload — **tutti i 9 producevano un
    diff reale e identico in-mem/su-disco**, nessuna perdita nel round-trip. Nessun bug trovato
    nella pipeline di export (verificato anche: documento singolo livello, documento multi
    livello con switch di selezione, `render_document` diretto vs via `snapshot_document` vs
    via `SaveWorker.run()` — tutti identici byte-per-byte). **Causa reale**: due dei 9 effetti
    avevano un default troppo debole per essere visibile su una foto reale complessa —
    `wavelet_smear` (threshold default 4.0 → diff 0.73 su sample.png, 3.82 su panorama.png,
    praticamente impercettibile) e `screen_decay` (il vecchio shift verticale fisso 1-3px
    ripiazzava quasi esattamente sopra sé stesso, invisibile salvo bordi netti → diff 0.57 su
    sample.png). Confrontare la magnitudine del diff con effetti "forti" allo stesso default
    (`png_glitch` 117, `fractalize` 114) ha reso ovvio quali due fossero fuori scala | 2026-09-02
16. **Superato**: 38 effetti registrati dal 2026-09-03 (vedi D35) — i 34 precedenti più
    `vhs_tape`, `grain_resynth`, `lz_corrupt`, `seam_slice`. `lz_corrupt` colto e corretto
    PRIMA della spedizione (non dopo un report) grazie all'abitudine, ormai consolidata dopo
    D34, di profilare ogni nuovo effetto sulle foto reali in `img_test/` prima di considerarlo
    finito — vedi D35 per il dettaglio | 2026-09-03

17. 41 effetti registrati dal 2026-09-13 (vedi D41) — i 38 precedenti più `levels`,
    `hue_saturation`, `sharpen_blur` (aggiustamenti foto, categoria Color & Tone). Profilati
    sulle foto reali di `img_test/` come da regola #7: su `panorama.png` (5184×3456) `levels`
    159ms/diff 25.8, `hue_saturation` 376ms/diff 26.7, `sharpen_blur` 194ms/diff 13.6 — tutti
    ampiamente sotto la fascia già accettata. **Trovato investigando ma NON risolto** (pre-esistente,
    riguarda tutti gli effetti con parametri in pixel, non solo i nuovi): `_render_layer_pixels`
    ridimensiona il livello **prima** di applicare la pipeline, quindi un parametro espresso in
    pixel (raggio di blur, `dx` di rgb_shift, `block_size` di mosaic…) ha un effetto relativo
    più forte nella preview (max 1024px) che nell'export a piena risoluzione. È il motivo per cui
    i parametri delle maschere (D39) sono tutti in frazioni dell'immagine. Risolverlo cambierebbe
    l'aspetto di ogni effetto esistente: da decidere con Paolo, non fatto d'iniziativa | 2026-09-13

18. **Screenshot automatici possibili** (smentisce la nota del vincolo 4, corretta in `CLAUDE.md`):
    `QT_QPA_PLATFORM=offscreen` + `widget.grab().save("x.png")` sotto una vera `QApplication`
    produce PNG fedeli della finestra (temi, dock, QSS, canvas renderizzato) senza permesso di
    screen-recording — misurato 2026-10-04 su macOS. Il Read tool li mostra all'agente: la UI si
    può *guardare* senza Paolo. Limite: font offscreen ≠ font nativo macOS, e niente drag&drop
    reale/hover — il riscontro a mano di Paolo resta necessario per la sensazione d'uso.
19. Difetti visibili trovati guardando gli screenshot (2026-10-04, layout di default 1600×1000),
    nessuno dei quali era emerso da 490 test verdi né dalle verifiche via script degli stage
    D43-D50: canvas a ~320px (il dock Parameters riceveva 940px da `resizeDocks`), "Mix _Mask"
    (mnemonic `&`), "(Stage 4)" visibile all'utente, "Save Project"/"Export Animation" come testo
    in una toolbar a icone, icone a 1x sfocate su Retina, bottone Remove fuori vista nella riga
    Steps, slider dello zoom a ~30px, label del livello e badge del drag disegnati in coordinate
    scena (crescevano con lo zoom: enormi a 300%).
20. graphify (`graphify update .`, solo AST, 0 token): prima del refactor 1694 nodi / 5150 archi /
    88 community, god node #1 `MainWindow` con 207 archi; dopo lo split in mixin (D55) 1799 nodi /
    5370 archi / 93 community e `MainWindow` fuori dalla top 10 (in cima ora `IntParam` 188,
    `BaseEffect` 185, `FloatParam` 142, `Layer` 133) — 2026-10-04.
21. Due crash d'avvio reali in `glitcher/custom_effects.py`, riprodotti da test prima del fix
    (2026-10-04): (a) un custom effect che ne contiene un altro faceva fallire SEMPRE
    `register_all_custom_effects` ("unknown effect custom_…"), perché tutte le definizioni venivano
    parsate prima di registrarne qualunque; (b) un JSON corrotto nella cartella custom effects
    sollevava `JSONDecodeError` fino a `ui/app.py`. Inoltre `load_project` lasciava sfuggire un
    `TypeError` (es. `"opacity": [1]`) a chiamanti che catturano solo `ValueError` (recupero
    autosave, Open Project).
22. Lo split di `ui/main_window.py` (D55) è verificato meccanicamente: 185 metodi su 185 presenti e
    identici all'originale a livello di `ast.unparse`, pyflakes pulito su `ui/`, 25 passi di smoke
    comportamentale sotto `QApplication` reale con zero eccezioni — 2026-10-04. `pytest -q`:
    499 passed in ~0.5s.

23. Le scorciatoie si verificano davvero da script: `QTest.keyClick(widget, key, modifiers)` sotto
    `QT_QPA_PLATFORM=offscreen` attiva `QAction`/`QShortcut` come una tastiera reale — 30 controlli
    (2026-10-04) su V/E/B/H, 1…0, Shift+[ ], Ctrl+J/L/I/Shift+U/Z/Shift+Z/S, Alt+[, Ctrl+] e
    Ctrl+Shift+[ ], Tab (anche: Tab in un campo continua a spostare il focus), D, cambio schema.
    Insidia trovata così: un harness che usa il vero `AUTOSAVE_PATH` si blocca sul dialog modale
    di recupero se l'app reale di Paolo è aperta nello stesso momento — negli script usa-e-getta
    va sempre ridiretto (`ui.window.file_io.AUTOSAVE_PATH = <tmp>`).
24. Bug "la traccia a mano libera non viene salvata" (Paolo, 2026-10-04): in realtà **due** bug,
    entrambi riprodotti da script prima del fix. (a) Con almeno uno step nella pipeline, il tratto
    si vedeva durante il drag (overlay "wet") e spariva al rilascio: il pennello scrive i pixel in
    place (D47) e la cache di render per livello aveva una chiave che non poteva vederlo. (b) Un
    livello aperto da file e poi dipinto veniva salvato (Save Project e autosave) come riferimento
    al PNG originale: alla riapertura i tratti non c'erano. Fix: revisione per array in
    `glitcher/canvas.py:mark_pixels_changed` dentro la chiave della cache + `_layer_pixels_changed`
    in `ui/window/history.py` (commit/undo/redo di una pennellata) che dimentica il path del file,
    così il salvataggio scrive i pixel correnti come sidecar.
25. La wheel costruita da `pyproject.toml` (lista di pacchetti scritta a mano: `glitcher`,
    `glitcher.effects`, `ui`) **non conteneva `ui/tools` né `ui/window`** — l'app installata da
    wheel crashava all'import. Mai emerso perché la v0.3.0 spedita (D30) è precedente a quelle
    cartelle e lo sviluppo usa l'install editable. Verificato 2026-10-04 costruendo la wheel e
    installandola in un venv pulito; corretto con `[tool.setuptools.packages.find]`.
26. API immagini senza chiave, misurate 2026-10-04 da questa macchina (Python 3.14, OpenSSL 3.6,
    `urllib` con User-Agent esplicito): Art Institute of Chicago 200 in 0.5s, NASA Images 200 in
    0.35s, Wikimedia Commons 200 in 0.8s, Lorem Picsum 200 in 0.2s, Openverse anonimo 200 ma
    **6.3s** (e limite anonimo 5 richieste/ora), **The Met Collection API → HTTP 410 Gone**
    (dismessa: non usarla). `PySide6 6.11.1` include `QtSvg` e `QtNetwork`.

27. `QMainWindow` lascia in giro `QTabBar` interne "orfane" dopo un relayout dei dock (es. Tab
    nascondi/mostra con `restoreState`): `isVisible()` è True ma non sono mai sullo schermo (una
    larga 100 px con i 4 titoli troncati, misurata 2026-10-04). Un controllo automatico sulle tab
    deve filtrare con `bar.visibleRegion().isEmpty()`, altrimenti dà falsi fallimenti.
28. Fabbisogno di altezza dei pannelli (sizeHint del contenuto, 2026-10-04): Layers ~355 px,
    Steps ~307, Mood ~203 (+ ~25 per titolo). Una finestra 1440×900 lascia ~770 px alle colonne:
    tre pannelli impilati non ci stanno, due sì (Layers ≥ 231, Steps ≥ 183 di minimo).

29. Undo di una voce di pennellata falliva con "document must be a JSON object": la voce non
    portava la struttura del documento. Origine riportata dai messaggi dei commit di fix
    `3cb91d0` ("a stroke entry's document is a private copy") e `9b12a20`; il bug era presente
    su `feature/pro-product` prima di WP8 (D68). Corretto da `PixelPatch.document`
    (`ui/history.py`). Non riverificato a runtime in questa sessione.
30. Anti-duplicati di `UndoStack.push`: il confronto tra snapshot dict e `PixelPatch` non
    scattava, quindi una pennellata senza modifiche lasciava una voce "Edit" vuota. Fix `580a5ab`,
    con test di regressione in `tests/test_history.py`.
31. `glitcher/serialize.py:165` (`document_to_dict`) mette `layer.text_spec` nel dict per
    riferimento: lo snapshot di undo condivide il dict con il livello vivo. Letto dal sorgente,
    non misurato a runtime. Chi muta `text_spec` in place rompe lo snapshot.
32. Lo stato busy era un booleano: la prima operazione concorrente terminata lo chiudeva mentre
    un'altra era ancora in corso. Fix `791eb03`: busy è un contatore, e Proof resta disabilitato
    mentre è attivo.
33. `QStackedWidget.minimumSizeHint` è il massimo di tutte le pagine. Con la pagina explorer
    aperta a 1280×800 i dock venivano schiacciati da ~280 a ~172 px (sinistro) e da ~340 a ~230 px
    (destro), misurato in `execution/2026-10-31-qa-report.md` (D3, D6). Fix: `CurrentPageStack`
    (`ui/current_stack.py`, `64e3a58` e `a5dd9dc`), con i dock che tornano 280/340.
34. Il fit di Layers all'avvio sovrascriveva lo splitter salvato (83 → 286 px): il fit si applicava
    anche con un layout già salvato. Fix `a5dd9dc` ("layout fit only after a default layout").
35. Cinque tab nella colonna destra da 340 px troncano i titoli. Con History come quinta tab i
    titoli venivano tagliati (QA D5, D6); History è diventato tab accanto a Layers in `6235e98`.
    Lo scenario `laptop` verifica 1280×800, 1440×900 e 1920×1080.
36. Il test dei Setting salta 2 casi, quelli per i setting di tipo str/secret/path (12 skip prima di
    WP6b, 2 dopo). Misurato con `.venv/bin/python -m pytest -q` il 2026-11-01: 1063 passed, 2 skipped.
37. Un titolo di rete `<img src=…>` in un QLabel in auto-format mostra file locali, perché Qt lo
    interpreta come HTML. Fix `1afd017`: testo da rete sempre PlainText, tooltip escapati. Riportato
    dal messaggio del fix, non riprodotto in questa sessione.
38. `pyflakes ui glitcher scripts` → 3 segnalazioni `'glitcher.effects' imported but unused`
    (`ui/app.py:11`, `glitcher/cli.py:13`, `scripts/ui_harness.py:215`), exit 1. Gli import sono
    voluti: servono a registrare gli effetti. `pyflakes tests` → 10 segnalazioni, tutte di import
    inutilizzati. Misurato il 2026-11-01 con `.venv/bin/python -m pyflakes`.
39. Il flake dello scenario `docks` ("saved Layers height survives a restart", 103 → 115) veniva
    dai `QSettings` dell'harness condivisi tra processi: lo store nativo macOS
    (`~/Library/Preferences/com.image-glitcher-harness.harness.plist`) è uno solo per macchina,
    quindi un harness in parallelo (`QSettings().clear()` all'avvio, `saveState` alla chiusura di
    ogni scenario) scriveva tra il save e il restore di un altro. Riprodotto in modo deterministico
    lanciando `ui_harness.py main --scale 1.5` tra chiusura e riapertura: 103 → 350. Con lo store
    INI per processo in `h.tmp/settings` (`QSettings.setDefaultFormat`/`setPath`) lo stesso
    esperimento dà 103 → 103. Nessun fit o relayout tardivo coinvolto: la traccia dei resize del
    dock dopo il restore mostra un solo valore (103 a ~40 ms) in 31 run. Misurato il 2026-11-01.
40. Salto lungo nella History su un documento da 24 MP (6000×4000, 29 voci tra opacità,
    Duplicate Layer e 4 pennellate): prima 1720 ms per 25 passi = **68,8 ms/passo**, e il 98,7%
    era `_sync_preview_caches` (due `downscale_for_preview` del livello selezionato a ogni
    `_restore`, anche a metà salto; cProfile). Ora il salto aggiorna pannelli e cache una volta
    alla fine e `_sync_preview_caches` salta i downscale se array e `preview_max_side` sono gli
    stessi (la chiave tiene l'array, `_layer_pixels_changed` la azzera): 112 ms per 29 passi
    (3,9 ms/passo) indietro, 113 ms avanti, documento e pixel identici a N undo/redo. Anche un
    singolo undo strutturale non paga più i ~68 ms di downscale. Misurato il 2026-11-01
    (MacBook, Python 3.14), sostituisce la stima "~90 ms/passo" dei Limiti noti di HANDOFF.
41. D16 del QA (flatten finale dello scenario `smoke` quasi nero, layer "disallineato"): non è un
    bug di Merge Down/Flatten. Con gli stessi livelli di `smoke` (people + 2 effetti, `luna.png`
    a (40,40), copia specchiata a (60,60)) `render_document` prima e dopo Merge Down e poi Flatten
    differisce di **0** (max diff per pixel). Il nero è il contenuto: `luna.png` è 5120×2880 e
    viene importata a scala 1 su una tela 424×600, quindi se ne vede solo l'angolo di cielo
    (media RGB 5,4 in alto a sinistra, 0,04 nell'angolo in alto a destra che mostra la copia
    specchiata). La striscia trasparente a sinistra/in alto è l'offset (40,40) dell'import.
    Misurato il 2026-11-01.
42. D14 del QA: la toolbar sotto l'explorer era già `setEnabled(False)` ma **sembrava attiva**: il
    pixmap Disabled generato dallo stile per un'icona bianca resta bianco (alpha max 253,
    luminosità 255, misurato su `brush`), quindi ogni bottone/azione con icona disabilitato
    (undo senza storia, frecce dei Layers/Steps) aveva lo stesso aspetto di uno attivo. Ora
    `make_icon` disegna lui il modo Disabled (opacità 0,35). Nella stessa misura: **nessun
    messaggio temporaneo della status bar era visibile** (`showMessage` di Undo, "Jumped to…",
    "Explorer: arrows to move…"): `QStatusBar` lo disegna nello spazio lasciato libero dai widget
    permanenti, e l'hint degli strumenti (permanente, stretch 1) lo occupa tutto (geometria
    670 px su 1280, screenshot senza il messaggio). Ora l'hint mostra il messaggio corrente
    finché c'è. Misurato il 2026-11-01.
43. Dock a 1280×600 (scenario `docks`): la riga bottoni di Layers stava dentro lo scroll area e
    finiva tagliata (anche a 1280×800 con un documento aperto, perché il fit di Layers gira solo
    dopo un layout di default). Steps aveva lo stesso problema nascosto: il check "Steps keeps its
    button row" confrontava il viewport (184 px) con `minimumSizeHint` (183), ma l'hint
    word-wrapped dà al contenuto un height-for-width e `QScrollArea` lo dimensiona alla sua
    altezza *preferita* (307 px), quindi la riga di Steps era fuori vista. Con le due righe (più
    l'hint di Steps) come footer del dock fuori dallo scroll: contenuto Steps 125 ≤ viewport 125,
    tutti i bottoni dentro il dock a 1280×600. Titolo doppio (D15): una tab bar di dock alta 26 px
    più la title bar del dock con lo stesso nome; ora la title bar sparisce per i dock in un
    gruppo di tab e torna se il dock resta solo o fluttua. Effetto collaterale misurato:
    `restoreState` porta un dock in tab ad almeno *minimo + tab bar* (103 salvati → 125
    ripristinati con minimo 99; 172 → 172), quindi solo un Layers stretto entro ~26 px dal minimo
    si riapre un po' più alto (mai sotto i 125 di prima). Misurato il 2026-11-01.
44. Piano v3 M1, test: `pytest -q` prima di Wave 0 = **1064 passed, 2 skipped in 1.31 s** (misura
    dell'architect, `execution/2026-11-01-plan-v3-improvements.md` §1.2). Ri-misurato su `main`
    dopo Wave A (`6fb45e1`): **1194 passed, 2 skipped in 1.35 s**. Misurato il 2026-11-01.
45. Piano v3 M2, apertura immagini sul thread UI: `load_image` è sincrono su quel thread
    (`ui/window/file_io.py`). Dal piano: `panorama.png` 5184×3456 **273 ms**, `luna.png`
    5120×2880 **117 ms**, più ~68 ms di downscale per livello (#40). Ri-misura di controllo oggi,
    mediana di 5 run di `ui/image_io.load_image`: panorama **212 ms**, luna **93 ms** (il divario
    con il piano è rumore di macchina; l'ordine di grandezza regge). Un HEIC da 48 MP non è misurato.
46. Piano v3 M3, costo della preview: pipeline `pixel_sort+rgb_shift+vhs_tape+jpeg_decay` su
    `panorama.png` ridotta: lato 1024 **62 ms**, lato 2048 **248 ms** (×4), piena risoluzione
    (18 MP) **2,19 s**. Dal piano, non ri-misurato.
47. Piano v3 M4, contrasto WCAG dei token (calcolo su `ui/theme_tokens.py`). Prima di A1: light
    `muted` `#6b7280` su `bg` **4,47** e su `surface_alt` **4,16** (sotto 4,5 AA); `border` su
    `surface` **1,25** in dark e **1,39** in light (sotto 3:1 di WCAG 1.4.11). Dopo A1 (`92cd892`),
    ricalcolato oggi: light `muted` `#666c79` = **4,87** su `bg`, **4,54** su `surface_alt`;
    `border` non è cambiato (1,25 / 1,39). Dark: `text` su `bg` 15,92; `muted` su `bg` 6,20.
48. Piano v3 M5, batch parallelo: 4 × 18 MP con la pipeline di #46. Sequenziale **6,29 s**,
    `ThreadPoolExecutor(4)` **6,57 s**; seconda corsa sequenziale **7,42 s**, `ProcessPoolExecutor(4)`
    **7,50 s** (8 CPU). Nessun guadagno dal parallelismo. Dal piano, non ri-misurato (vedi P7).
49. Piano v3 M6, profilo colore e metadati: `save_image` non scrive ICC né EXIF e `load_image`
    scarta il profilo (`ui/image_io.py`, righe al commit `8f37812`). Una foto in Display P3 viene
    mostrata e salvata come sRGB, quindi desaturata. Dedotto dal codice, **non misurato** su un
    profilo P3 reale (da fare in F3). Q7 ha scelto la conversione sRGB all'apertura (P8); l'alternativa
    "conservare il profilo" è scartata.
50. Piano v3 M7, miniature e DPR (ispezione del codice, non misurato su Retina): `THUMB_MAX_SIDE = 48`
    (`ui/window/constants.py`) contro icone da 32 px (`ui/layers_panel.py`) o 28 px
    (`ui/window/build.py`), create con `QPixmap.fromImage` senza `setDevicePixelRatio`. La preview
    usa `editing/preview_max_side` = 1024 a qualsiasi DPR: su Retina in Fit il canvas viene ingrandito.
51. Blend mode non separabili, costo (misura di Wave A2, `glitcher/blend.py`, `9e492ba`): hue e
    saturation ~**115 ms** per livello a 1024×768 (~145 ms/MP); luminosity e color ~**57–65 ms**.
    Composito di 6 livelli a 1024×768: normal **149 ms**, overlay **179**, soft_light **214**,
    luminosity **390**, hue **687**. Ri-misura di controllo oggi (array float32 casuali della stessa
    forma, mediana): hue e saturation **87–90 ms**, color e luminosity **42–44 ms**, overlay 3–4 ms,
    soft_light 6–7 ms; composito 6 livelli: normal **89–91 ms**, overlay **107–111**, soft_light
    **128–131**, luminosity **356–363**, hue **632–637**. Oggi la macchina è più veloce della misura
    di A2 di 1,1–1,7× a seconda del modo, quindi i valori assoluti non sono confrontabili; il
    rapporto tra modi non si riproduce (il composito normal di A2 è relativamente più lento: non indagato).
52. Focus da tastiera sulla `QToolBar` (`mainToolbar`, `MainWindow` a 1280×800, script offscreen):
    26 bottoni visibili e abilitati. 25 hanno `focusPolicy` = `NoFocus`; 1 (lo swatch del colore in
    primo piano, `QPushButton`) ha `StrongFocus`. Un giro di Tab reale (`focusNextPrevChild` × 300
    dalla finestra) ne raggiunge **1 su 26**, cioè solo lo swatch. Nel codice non c'è
    `setFocusPolicy` per questi bottoni: la causa del `NoFocus` non è stata isolata. Misurato il 2026-11-01.
53. History dei livelli (fix `0584c38`): `ui/layers_panel.py:_emit_property_change` invia sempre
    tutti i campi (opacity, blend_mode, scale, scale_y, rotation) a ogni modifica, quindi la History
    etichettava ogni modifica "Layer Opacity". Ora `ui/window/layers.py:_on_layer_property_changed`
    etichetta per i campi che cambiano davvero rispetto al livello precedente.
54. Effetti nuovi a 8K (wave B3, `3a59a94` + fix `639717a`): tempo, picco di memoria dopo i fix,
    diff medio dai pixel originali su tre immagini (panorama / sample / luna). Misure riportate
    dalle review degli agenti di B3, non ri-misurate in questa sessione.
    - `gradient_map`: 0,47 s, 0,18 GB, diff 46,2 / 55,0 / 32,6.
    - `neon_edges`: 1,44 s, 0,56 GB, diff 127,0 / 134,4 / 23,6.
    - `neon_edges` rainbow: 2,01 s, 0,69 GB, diff 105,9 / 132,0 / 12,1.
    - `chroma_subsample`: 0,47 s, 1,76 GB, diff 12,5 / 13,0 / 0,2.
    - `byte_echo` blend: 0,48 s, 1,13 GB, diff 21,9 / 18,5 / 5,7.
    - `byte_echo` wrap: 0,53 s, 1,53 GB, diff 75,0 / 128,9 / 22,0.
    - `halftone`: 2,37 s, 0,48 GB, diff 80,8 / 20,2 / 23,8.
    - `interlace`: 0,37 s, 0,27 GB, diff 24,1 / 12,0 / 6,0.
    - Riferimento `vhs_tape`: 2,09 s, 3,15 GB, diff 14,3 / 5,4 / 3,8.
    `byte_echo` ora ritarda in righe intere, quindi non dipende più dalla risoluzione esatta: prima
    preview e export divergevano.
55. Apertura immagine e conversione colore (fix di `5b788fb`, review C): conversione ICC → sRGB su un
    P3 8000×6000 scende da **1,35 s a 0,48 s** (strisce in parallelo, transform in cache con
    `lru_cache`); `load_image` da **1,5 s a 0,63 s**. Misure delle review di C, non ri-misurate qui.
56. Export TIFF con EXIF copiato da una sorgente TIFF: i tag strutturali (larghezza, altezza, strip,
    compressione…) sovrascrivevano quelli reali e il file risultava corrotto. Corretto con una
    whitelist (`ui/image_io.py:read_exif`, `_IFD0_KEEP`): IFD Exif e GPS più pochi tag IFD0
    descrittivi, mai quelli strutturali né Orientation (già applicata ai pixel da `load_image`).
57. Tasto C / `\` (tieni premuto per vedere l'immagine pulita, `2cb7025` + `e4bf2b9`): il filtro
    eventi deve stare a livello di applicazione (event filter), non sul canvas. La ricerca da
    tastiera delle liste e dei combo consuma il tasto, quindi senza il filtro il rilascio non arriva.
58. Blend dello step e alpha dell'originale: formula W3C "Compositing and Blending Level 1"
    (`glitcher/blend.py`, `glitcher/canvas.py:282` per il source-over, `glitcher/mask.py:399` per
    l'alpha dell'originale: Cs' = (1 − ab)·Cs + ab·B(Cb, Cs)). Costi dei blend: Fatti #51.
59. Test di unità al 2026-11-02, `.venv/bin/python -m pytest -q`: **1429 passed, 2 skipped** in 2,06 s.
60. Pyflakes al 2026-11-02, `.venv/bin/python -m pyflakes glitcher ui scripts`: **3 warning**, tutti `imported but unused` (`glitcher/cli.py:15`, `ui/app.py:11`, `scripts/ui_harness.py:231`). Con `tests/` incluso i warning sono **13** (10 in `tests/`). Il "3" vale solo senza `tests/`.
61. File più lungo nel perimetro `glitcher`, `ui`, `scripts`, `tests` (al 2026-11-02): `ui/window/file_io.py` **717 righe**. `ui/window/build.py` è a 604 righe (il vincolo 9 di `CLAUDE.md` lo dà ancora "~700").
62. Harness `scripts/ui_harness.py` al 2026-11-02, 5 modalità (default; `--theme light`; `--scale 1.5`; `--scale 2`; `--size 1280x600`), `QT_QPA_PLATFORM=offscreen`, eseguite in sequenza: **0 su 5 completate con exit 0**. Ogni run si blocca fino al timeout di faulthandler (10 min) con il thread principale fermo in `ui_harness.py:73` (dentro `processEvents`, in `pump`). Il punto del blocco cambia: scenario `toolbar` in 2 run, `zoom` in 1, `new_window` in 1, `shot` in 1. Lo scenario `toolbar` da solo passa **33/33**, exit 0. Durante le run erano attivi altri processi harness di altre sessioni (parent 58154 e 71060): causa non isolata. I conteggi di controlli riportati per le 5 modalità (639–645) non sono stati riprodotti.
63. Git al 2026-11-02: `main` è **64 commit** davanti a `origin/main` (`aaa16f1`), nessun push. Il tag `v0.6.0` è annotato e punta a `8f37812` (`chore: bump version to 0.6.0`), contenuto in `main`. Le directory in `.claude/worktrees/` sono 30 (gitignorate).
64. Explorer su Windows, 2026-12-10 ("accesso negato" aprendo un'immagine suggerita). Due cause, misurate col vero `ExplorerService`: (a) `_atomic_write` usava un nome temporaneo solo per pid, così download, miniature e `credits.json` scritti da thread diversi del pool condividevano il file temporaneo e `os.replace` falliva con WinError 5/32 (NASA 0/2 download riusciti); ora nome unico, retry breve su `PermissionError` e lock sul registro crediti. (b) Il server IIIF di AIC accetta solo larghezze fisse: **843, 1686, 3000 (e 400) → 200; 1000, 2000, 2500, 6000, `full`, `max` → 403**; il download chiedeva fino a 6000 px. Dopo la correzione: **24/24** download riusciti (6 a testa da AIC, NASA, Wikimedia, Picsum, in parallelo).
65. Harness su Windows, 2026-12-10: con `QT_QPA_PLATFORM=offscreen` Qt non trova nessun font (ogni glifo è un quadratino) finché `QT_QPA_FONTDIR` non punta a `C:\Windows\Fonts`; anche allora, senza una famiglia esplicita, Fusion prende la prima trovata (una condensata da display). Ora l'harness imposta `QT_QPA_FONTDIR` da sé su Windows e `ui/theme.py:_apply_ui_font` sceglie Segoe UI. Su questo PC: `pytest -q` 1426 passed, 4 failed (i 4 noti dei permessi Unix), 5 skipped.
