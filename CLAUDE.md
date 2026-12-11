# Progetto: image_glitcher

> **Ripresa da contesto pulito: leggere prima `HANDOFF.md`.** Questo file contiene la base di
> conoscenza stabile (chiavi, ID, vincoli; fatti misurati in `FATTI.md`, decisioni prese in `DECISIONI.md`); `HANDOFF.md` contiene lo
> stato attuale e il punto di ripresa. Le cose imparate qui si **aggiungono**, non si riscrivono:
> se un'assunzione risulta sbagliata, la sezione va corretta una volta sola, qui.

App desktop PySide6 per effetti glitch/databending su immagini: pipeline di step con
preview live, undo/redo, preset JSON, batch export, più una CLI headless (`glitcher apply`/
`batch`). Distribuita come pacchetto pip puro (wheel/sdist via GitHub Releases), niente
binari PyInstaller. Utente/mantainer unico: Paolo Cante, lavora in autonomia.

## Ambiente

- Repo: `~/Desktop/edu/image_glitcher`, remote `origin` = `git@github.com:b4t1st4/image_glitcher.git`.
- Venv già pronto in `.venv/` (Python 3.10+ richiesto). Eseguire sempre con
  `.venv/bin/python`, non con `python`/`python3` di sistema.
- Test: `.venv/bin/python -m pytest -q` dalla root — nessuna configurazione aggiuntiva serve.
- Nessun CI locale da lanciare a mano: `.github/workflows/build.yml` gira su push/PR/tag.

## Vincoli da rispettare sempre

1. `glitcher/` resta **Qt-free** (pure, unit-testabile senza import di PySide6); tutto il
   codice Qt vive in `ui/`. Ragione: mantiene la CLI headless leggera e i test istantanei
   (la suite gira in ~1 s e `glitcher/` non importa PySide6).
2. Mai mutare in place un `Param` o `PipelineStep.values` — sempre nuova dataclass/dict.
   Ragione: è la regola di immutabilità dell'utente ed è già il pattern di tutto il
   codebase (`UndoStack` fa deepcopy degli snapshot, `_on_params_changed` reassegna
   `step.values` invece di mutarlo).
3. Ogni nuovo `IntParam`/`FloatParam` su un effetto deve avere un `intensity=` esplicito se
   non è un knob "valore più alto = più glitch": `"inverted"` (es. qualità JPEG) o `"none"`
   (un seed RNG interno, una fase pura). Altrimenti il randomizzatore mood+seed
   (`glitcher/mood.py` + `glitcher/randomize.py`) lo polarizza nella direzione sbagliata o
   spreca il range di intensità del mood su un parametro che non ha una direzione.
4. Verifica UI in questo progetto non ha una suite di test automatici per `ui/` — il pattern
   che funziona: istanziare `MainWindow()` sotto una vera `QApplication` in uno script
   usa-e-getta (con `app.setOrganizationName(...)` diverso da quello reale, per non sporcare i
   `QSettings` di Paolo), chiamare i suoi metodi privati direttamente, pompare
   `QCoreApplication.processEvents()` + un breve `time.sleep` per tutto ciò che passa da un
   `QThread`. **Corretto 2026-10-04 (Fatti #18)**: lo screenshot automatico *è* possibile —
   `QT_QPA_PLATFORM=offscreen` + `widget.grab().save("x.png")`, poi leggere il PNG. Guardare la
   UI prima di dichiarare finito un lavoro visivo: 8 difetti evidenti (Fatti #19) erano passati
   indenni da test e script. Per far provare l'app a Paolo: `python -m glitcher` con
   `run_in_background: true` nel Bash tool (un `&` di shell viene terminato dopo pochi secondi).
   Harness pronto: `.venv/bin/python scripts/ui_harness.py OUTDIR [docks|explorer|history|keys|laptop|main|paint|panels|selection|smoke|transform|zoom ...]
   [--scale 1.5] [--theme light] [--size 1280x800]` (da un worktree: `PYTHONPATH=.`) apre una vera `MainWindow`
   offscreen con QSettings/autosave isolati, salva screenshot in OUTDIR da guardare col Read tool
   ed esce ≠ 0 se una verifica fallisce o c'è un'eccezione; un nuovo scenario è un file
   `scripts/ui_scenarios/<nome>.py` con `run(h)`. Il tema è riapplicato a ogni scenario (D70).
5. Ogni effetto deve avere `BaseEffect.description` non vuoto e ogni suo `Param` deve
   avere `help=` non vuoto — `tests/test_effect_and_params_are_documented` in
   `tests/test_effects.py` fallisce altrimenti. Il campo `help` esiste in `glitcher/base.py`
   da prima di questa fase ma non era mai stato popolato su nessun effetto: il pannello
   descrittivo (D6) l'ha reso visibile in UI, quindi ora va tenuto vivo per ogni nuovo
   effetto/param.
6. Qualsiasi handler UI che applica una pipeline (anche su una thumbnail piccola, non solo
   a piena risoluzione) va lanciato su un `QThread` dedicato in `ui/workers.py`
   (`SaveWorker`/`BatchWorker`/`KeepCustomEffectWorker`/`SurpriseWorker` sono il pattern da
   copiare: `succeeded`/`failed` come Signal, `_set_busy`/`_finish_busy`/
   `self._active_worker`/`self._progress_dialog` in `main_window.py` per lo stato busy),
   mai sincrono sul thread UI. Ragione: "Keep favorite" e "Surprise me" sono stati scritti
   la prima volta sincroni (girano solo su thumbnail piccole, sembrava sicuro) ma con
   pipeline pesanti (es. `pixel_sort` prima della vettorizzazione) potevano comunque
   percepirsi come un micro-freeze; corretto nella stessa sessione spostandoli su worker.
   Nota Qt: `QImage` è sicuro da costruire fuori dal thread GUI, `QPixmap` no — fare
   `QPixmap.fromImage(...)` sempre nello slot che gira sul thread principale (vedi
   `SurpriseWorker`/`_on_surprise_rendered`).
7. Un widget/colore nuovo si aggiorna da solo quando l'utente cambia tema (vedi D10)
   **solo se** passa dalla QSS globale (`ui/theme.py:build_stylesheet`) o da una proprietà
   Qt tipo `widget.setProperty("class", "muted")` + regola `[class="muted"]` nella QSS —
   mai da `widget.setStyleSheet(f"color:{HEX}")` inline con un valore già interpolato,
   che congela il colore al momento della creazione. Se invece un colore è per forza
   disegnato a mano fuori dalla QSS (pixmap di un'icona via `ui/icons.make_icon`, un
   `QBrush`/`QPen` su un `QGraphicsView` come `PreviewLabel`, un `QPainter` custom), il
   widget deve iscriversi a `ui.theme.get_theme_manager().changed` e ridisegnarsi — non
   basta che l'app-level stylesheet cambi, quei colori non ne fanno parte.
8. `glitcher/canvas.py`: `Layer`/`Document` sono `@dataclass(frozen=True, eq=False)` —
   mai mutare un'istanza esistente, sempre `dataclasses.replace`/gli helper puri
   (`with_layer`/`add_layer`/`remove_layer`/`move_layer`). `eq=False` è deliberato: un
   confronto `==` di default su un dataclass con un campo `numpy.ndarray` (`Layer.source`)
   solleva "truth value of an array is ambiguous" — non toglierlo senza sostituirlo con un
   `__eq__` esplicito che ignori i pixel. Un nuovo campo su `Layer` va specchiato in
   **entrambi** `layer_to_dict`/`layer_from_dict` (`glitcher/serialize.py`) — altrimenti
   sopravvive nella sessione ma sparisce silenziosamente da undo/redo (che passa da
   `document_to_dict`/`document_from_dict`) e da un progetto salvato (`ui/project_io.py`,
   che riusa lo stesso schema). Se il campo è editabile dall'utente, va aggiunto anche al
   mini-form di `ui/layers_panel.py`.

9. `MainWindow` è composta da mixin in `ui/window/` (D55): un metodo nuovo va nel mixin del suo
   dominio (`build`/`menus`/`steps`/`file_io`/`layers`/`tools`/`history`/`preview`), lo stato
   nuovo si inizializza in `ui/main_window.py:__init__`. Nessun file oltre 800 righe — se un mixin
   ci si avvicina (oggi `build.py` ~700), si divide lui.
10. Ogni valore numerico editabile usa `ui/value_slider.py:ValueSlider` (D52), ogni bottone solo
    icona usa `ui/icons.py:IconButton` (si ricolora da solo al cambio tema) — non reintrodurre
    coppie slider+spinbox o `QPushButton` con icona registrata a mano in `_icon_buttons`.
11. Testo che arriva dalla rete (titoli, autori, URL) non va mai in un `QLabel` senza
    `Qt.PlainText` o escape: in auto-format Qt lo legge come HTML e mostra file locali
    (Fatti #37).
12. Una pagina nuova nello stack centrale va in `CurrentPageStack` (`ui/current_stack.py`), non in
    un `QStackedWidget` semplice: il suo minimo è il massimo di tutte le pagine e schiaccia i dock
    (Fatti #33).
13. Uno stato di documento in corso (Free Transform, drag di Move) va chiuso da `_end_live_edit`
    (`ui/window/history.py`) prima di undo, redo, salto nella History e apertura di
    immagine/progetto/autosave (D68).
14. Il credito/attribuzione di una fonte esterna è il campo `Layer.credit`: persistito, specchiato in
    `serialize.py`, conservato da Merge Down e Flatten. Non va tenuto altrove (D69).
15. Gli strumenti stanno nella barra verticale a sinistra (`toolsToolbar`, B1/P16), i comandi nella
    barra in alto: le azioni degli strumenti sono anche azioni della finestra, così le scorciatoie
    funzionano con la barra nascosta e in modalità Tab. Tab e l'explorer disabilitano entrambe le
    barre; `WINDOW_STATE_KEY` è v8 e `_save_layout` non salva mai lo stato "tutto nascosto".
16. Un controllo di scenario deve poter fallire: niente `count() == 0` come prova di disegno, niente
    confronti che non dipendono da ciò che si verifica (le review di Wave A/B ne hanno trovati
    diversi). Un bottone che duplica lo stato di un altro lo segue per evento, non per copia.
17. I mood personali stanno in `~/.image_glitcher/moods/`, validati da `glitcher/user_moods.py`: id
    `^[a-z0-9][a-z0-9_-]{0,39}$`, max 64 KB, solo effetti built-in, scrittura atomica (file
    temporaneo + `os.replace`), solo file regolari (no symlink/FIFO). Le ricette dei mood utente
    portano un hash del contenuto (`user_x@hash:seed`); non duplicare la validazione in UI.
18. L'apertura immagine converte in sRGB in un solo punto (`ui/image_io.py:_to_srgb`); l'EXIF/GPS non
    si scrive mai senza opt-in e solo con whitelist di tag (mai tag strutturali TIFF).
19. **Il tutorial guidato va tenuto allineato all'interfaccia.** I passi stanno in un'unica lista,
    `ui/tour.py:TOUR_STEPS`, e puntano ai widget per `objectName` (dock, toolbar, `centralStack`,
    `helpMenu`). Ogni volta che si aggiunge/toglie/rinomina un pannello o una barra, si sposta una
    funzione o cambia cosa fa un'area, aggiornare il passo corrispondente (testo e target) nello
    stesso commit, e far girare lo scenario `scripts/ui_harness.py OUT tour`, che fallisce se un
    target non esiste più. Il tour parte da solo una volta sola (flag `tour/first_run_done` in
    QSettings, impostato all'avvio del tour) dopo lo splash, e si rivede da Help ▸ Show Tutorial.

## Fatti misurati

In `FATTI.md` (non caricato in automatico): leggilo prima di affidarti a numeri, conteggi o comportamenti misurati, e aggiungi lì le nuove voci.

## Decisioni

### Prese

In `DECISIONI.md` (non caricato in automatico): leggilo prima di cambiare architettura o rimettere in discussione una scelta, e aggiungi lì le nuove decisioni.

### Aperte

| # | Questione | Blocca |
|---|---|---|
| A1 | **Risolta 2026-08-21**: pushati entrambi su richiesta esplicita di Paolo | — |
| A2 | **Risolta implicitamente**: tutto il lavoro dei branch feature è confluito in `main` (ultimo: bump versione 0.2.0, commit `8eed430`, poi il lavoro di questa sessione sopra) e `main` è l'unico branch attivo — nessuna PR/merge da decidere più, i branch `feature/glitch-generator` e `feature/modern-ui-mood-glitch` sono superati | — |
| A3 | **Risolta 2026-08-22** su richiesta esplicita di Paolo — vedi D15 | — |
| A4 | **Risolta 2026-09-01**: piano completo confermato — vedi D26 | — |
| A5 | **Risolta 2026-09-01**: implementata come Fase 0 del piano D26 — vedi D27 | — |
| A6 | **Risolta 2026-09-02**: Paolo ha confermato ("fatto. direi che per il momento ci siamo") dopo il fix di D29 — validazione a occhio del canvas a livelli completata | — |
| A7 | **Risolta 2026-09-03**: Paolo ha confermato ("verificati funzionano") FM/Decompose Paint/Pix2Line/Rotate + direzione `angle` di Pixel Sort | — |
| A8 | **Risolta 2026-09-03**: Paolo ha detto esplicitamente "non procedere" sul piano di monetizzazione | — |
| A9 | **Risolta 2026-09-02**: Paolo ha chiesto esplicitamente di importare più effetti possibile da `tsulej/generateme` — vedi D33 (include `png_glitch`, l'effetto di vero databending) | — |
| A13 | **Risolta 2026-09-14**: il piano `execution/2026-09-13-pro-ui-tools-plan.md` è stato eseguito per intero — stage 0-6 dall'agente Sonnet 5 (D43-D49), stage 7 a metà dall'agente e completato da Opus 5 dopo che la sessione dell'agente è morta per limite di rate (D50). `pytest -q` 490/490, un commit per stage | — |
| A14 | **Nessuno degli stage 0-7 (D43-D50) ha avuto un riscontro visivo umano.** Ogni stage è stato verificato con script usa-e-getta sotto `QApplication` reale (vincolo 4), ma le cose che contano davvero qui si giudicano a occhio e con la mano: leggibilità delle icone ridisegnate, il trascinamento dei dock, la sensazione del pennello e del riempimento, l'overlay rosso della maschera dipinta, il divisore di Compare. Questa è la verifica che manca prima di considerare il lavoro finito | Chiudere il piano; eventuale spedizione (bump versione/tag/wheel) |
| A11 | Paolo non ha ancora guardato a occhio le quattro direzioni di D39-D42 (mix/maschera, comandi livelli, aggiustamenti, animazione) — app lanciata a fine sessione, nessun riscontro umano ancora | Nulla in corso, ma è il passo di verifica che manca prima di committare |
| A12 | I parametri in pixel (raggio blur, dx di rgb_shift, block_size…) rendono di più nella preview che nell'export, perché il livello viene scalato **prima** della pipeline (Fatti misurati #17). Risolverlo (scalare i parametri con la risoluzione, o applicare la pipeline a piena risoluzione) cambierebbe l'aspetto di ogni effetto esistente — decisione di Paolo, non presa d'iniziativa | Nulla oggi; da decidere se/quando la fedeltà preview↔export diventa un problema reale |
| A15 | **Come si vende.** Oggi la distribuzione è solo pip (wheel/sdist, D-PyInstaller scartato a inizio progetto): per un prodotto a pagamento serve quasi certamente un'app installabile (`.app` firmata e notarizzata per macOS, installer Windows), un canale di vendita/licenza (Gumroad/Paddle/Lemon Squeezy, chiave di licenza o no) e un nome/brand definitivo. Tutte decisioni di Paolo — A8 ("non procedere" sulla monetizzazione, 2026-09-03) è superata dalla richiesta del 2026-10-04 "da poter mettere in vendita", ma *come* resta da decidere | Spedizione commerciale |
| A16 | **Licenze degli algoritmi portati, da verificare prima di vendere.** `tsulej/generateme` è Unlicense (ok per uso commerciale). `ASDFPixelSort` di Kim Asendorf (base di `pixel_sort`) e gli sketch in `old/*.pde` (`fm`, `decompose_paint`, …): licenza non verificata in questa sessione. Pillow/NumPy/PySide6 (LGPL) sono compatibili con un'app chiusa se PySide6 resta linkato dinamicamente | Spedizione commerciale |
| A17 | Riscontro a occhio di Paolo sulle sessioni D51-D57 e sul lavoro Wave 3 (D67-D70) — verificate da screenshot offscreen e smoke script, mai dalla mano di Paolo (scrub col mouse, Retina reale, drop sulla welcome, explorer con rete vera). Lista di cose da provare in `HANDOFF.md`, sezione "Da fare a mano da Paolo" | Merge su `main` già avvenuto (v0.6.0 taggata in locale su `8f37812`, non pushata). Resta il riscontro a mano di Paolo sul lavoro v3 (Wave 0–C), vedi `HANDOFF.md` |
| A18 | **Risolta 2026-10-31**: nessuna chiave in Impostazioni; le chiavi stanno in `~/.image_glitcher/explorer_keys.json` — vedi D67 | — |
| A10 | **Risolta 2026-09-04**: Paolo ha guardato l'app e confermato ("ottimo") tutto il lavoro di D33/D35/D36/D37 — categorie, opzioni di export, i 13 nuovi effetti, le 4 migliorie (Recent/cache/CLI render/thumbnail), il popup di anteprima grande on-hover | — |

## Come lavorare bene su questo progetto

1. Prima di aggiungere un `IntParam`/`FloatParam` a un effetto, chiedersi se "valore più alto
   = più glitch" — se no, taggarlo `intensity="inverted"` o `"none"` (vedi vincolo 3).
2. Per una modifica UI: prima guardarla da soli (screenshot offscreen, vincolo 4), poi lanciare
   `python -m glitcher` con `run_in_background: true` (mai `&` semplice) e chiedere a Paolo il
   riscontro di mano — lo screenshot non dice nulla su drag, hover, Retina reale, sensazione.
3. Girare `pytest` dopo ogni modifica al core (`glitcher/`): è istantaneo, nessuna scusa per
   non farlo prima di considerare un task finito.
4. Prima di aggiungere un handler UI che applica una pipeline (anche solo su thumbnail),
   chiedersi se deve girare su un worker dedicato (vedi vincolo 6) — non fidarsi del fatto
   che "è solo una thumbnail piccola", un effetto lento può comunque farsi sentire.
5. Se si tocca un effetto con loop Python su righe/colonne, profilare su un'immagine 8K
   sintetica prima di decidere se vale la pena vettorizzare (vedi Fatti misurati #5) — non
   tutti i loop sono un problema reale (`pixel_drift`/`wave_distort` non lo erano).
6. Quando si cerca un render sincrono di pipeline da spostare su worker (vincolo 6), controllare
   **tutto** `ui/*.py`, non solo `main_window.py` — `grep -n '\.apply(' ui/*.py`. C'è più di un
   punto che renderizza una pipeline live (oggi: `main_window.py` e `custom_effect_editor.py`,
   entrambi avevano lo stesso bug indipendentemente, vedi Fatti misurati #10/#11); un fix in un
   solo file può sembrare completo (test verdi, verifica automatica ok) e non esserlo.
7. Prima di considerare finito un nuovo effetto, applicarlo (a default) su almeno una foto reale
   in `img_test/` — non solo su un'immagine sintetica piccola — e misurare il diff medio dai
   pixel originali (vedi D34/D35). Un parametro espresso in unità assolute (byte, pixel) invece
   che in frazione/percentuale può risultare chiaramente visibile a bassa risoluzione/su
   immagini piccole e quasi invisibile su una foto reale ad alta risoluzione — non è un errore
   di logica che i test automatici prendono, va colto a occhio/con un profiling mirato.

20. **Messaggi di commit: brevi, in inglese, dicono cosa fa la modifica** (es. "Add halftone effect",
    "Fix crash when opening PNG with palette"). Mai i dettagli delle richieste dell'utente né
    italiano: il repo è pubblico e GitHub mostra l'ultimo messaggio accanto a ogni file e cartella
    (richiesta dell'utente, 2026-12-11).
