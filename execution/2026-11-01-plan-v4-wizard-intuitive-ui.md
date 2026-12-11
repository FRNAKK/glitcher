# Piano v4 — modalità Guidata (wizard), onboarding e interfaccia più intuitiva

Data: 2026-11-01. Autore: Opus 5.5 (ruolo architect, solo pianificazione: nessun codice modificato).
Esecutori: agenti di `.claude/agents/`, come nel v3 (Sonnet 5.5 sviluppo, Haiku 5.5 gate e documenti,
Opus 5.5 orchestrazione e review), **massimo 3 in parallelo**.
Base: `main` @ `5f3c392` (v3 Wave 0, A, B, C mergiate) **più** le Wave D/E del v3 mergiate prima di
partire (§3).

Richiesta di Paolo: «Serve assolutamente un wizard e un'interfaccia più intuitiva». Resta fuori la
vendita (A15/A16): Paolo l'ha rimandata.

---

## 0. Obiettivi e non-obiettivi

### Obiettivi

1. **Dall'immagine al risultato in meno di 3 minuti, senza sapere cos'è una pipeline.** Il flusso
   guidato è: immagine (propria, esempio o gratuita) → stile con anteprime vere sull'immagine
   dell'utente → 1–3 manopole con nomi comuni → prima/dopo → export con formato e dimensione detti
   a parole.
2. **Due modalità della stessa finestra, Guidata e Avanzata.** Si passa dall'una all'altra in ogni
   momento e senza perdere nulla. La scelta viene ricordata.
3. **Primo avvio che porta da qualche parte.** Un'intro breve e saltabile, qualche suggerimento
   contestuale mostrato una volta sola, e l'immagine d'esempio (E3 del v3).
4. **Interfaccia Avanzata più leggibile senza toglierle potenza.** Nomi e descrizioni comprensibili,
   una galleria di effetti con anteprime vere al posto di un menu a tendina di 47 voci, ricerca,
   effetti con stella, «Sorprendimi» in vista, menu e barra coerenti, aiuto dentro l'app.
5. **Tutto verificabile.** Ogni WP ha criteri che l'harness o pytest possono far fallire (vincolo 16).

### Non-obiettivi (consapevoli)

- Vendita, installer, licenze (A15/A16), rimandate da Paolo.
- A12 (parametri in pixel tra preview ed export) resta aperta. Il wizard la rende più visibile
  (§7, R8), ma non la risolve.
- **Nessuna funzione esclusiva della modalità Guidata**, a parte il flusso stesso. Il wizard compone
  cose che esistono già: mood, intensità, seed, Compare, hold-clean, SaveWorker. Non introduce un
  secondo motore.
- Nessuna nuova dipendenza runtime. Nessun cambio all'aspetto degli effetti, agli id degli effetti
  (`name`), ai `Param.name` o agli id delle categorie: preset, progetti e ricette restano validi.
- Nessun batch, animazione o livello multiplo nel wizard (si fanno in Avanzata).
- Coach-mark a overlay sopra widget arbitrari: no, salvo che Paolo li voglia (Q4). Il piano usa
  schede d'intro e fumetti ancorati.
- Localizzazione IT: non in questo piano salvo Q6. Il piano prepara solo le stringhe nuove.

---

## 1. Analisi dello stato attuale

### 1.1 Fonti lette

`CLAUDE.md` (vincoli 1–18), `HANDOFF.md`, `DECISIONI.md` (fino a D70), `FATTI.md`,
`execution/2026-11-01-plan-v3-improvements.md` (Wave D/E/F e risposte Q1–Q11), le skill di
`.claude/skills/` (`qt-theming-qss`, `qt-threading-workers`, `visual-qa-harness`,
`glitch-effect-authoring`, `pyqt6-ui-designer`). Codice: `ui/welcome_panel.py`, `ui/window/build.py`,
`ui/window/menus.py`, `ui/window/steps.py`, `ui/window/docks.py`, `ui/window/explorer.py`,
`ui/window/shortcuts.py`, `ui/window/file_io.py`, `ui/main_window.py`, `ui/command_palette.py`,
`ui/effects_menu.py`, `ui/settings.py`, `ui/param_widgets.py`, `ui/export_options*.py`,
`ui/keymap.py`, `ui/theme_toolbars.py`, `glitcher/mood.py`, `glitcher/base.py`, `glitcher/mask.py`.

Le Wave D del v3 **non sono su `main`**: stanno in tre worktree, un commit ciascuno sopra `main`.
D1 (apertura asincrona) è `worktree-agent-a9c554a02be8878ca`, D2 (clipboard e palette con i
comandi) è `worktree-agent-a7de9e9e214988ffe`, D3 (`ui/mood_editor.py`, 356 righe) è
`worktree-agent-a44f4e340bd06434f`. Li ho letti da lì.

Screenshot dell'harness rifatti oggi (`main smoke empty`, dark 1600×1000; `main empty`, light
1280×800) in
`/private/tmp/claude-501/-Users-paolocante-Desktop-edu-image-glitcher/9c1e4b11-02c3-45fc-b761-ae31cb303d0a/scratchpad/v4/{a,b}/`
(52/52 e 24/24 controlli passati).

### 1.2 Misure fatte oggi (da riportare in FATTI.md)

| # | Misura (2026-11-01, MacBook arm64) |
|---|---|
| V1 | `.venv/bin/python -m pytest -q` → **1383 passed, 2 skipped in 1.60 s** (`main` @ `5f3c392`). |
| V2 | Al primo avvio, sulla schermata di benvenuto, 1600×1000: **78 controlli interattivi visibili**, di cui 52 abilitati, più **10 tab** di dock e **7 menu**. Ci sono 6 bottoni abilitati senza testo né `accessibleName` (script usa-e-getta, settings isolati). |
| V3 | **Add Effect, Generate, Surprise Me, Save as Custom Effect, Compare e Proof non stanno in nessun menu** (`grep addAction(self.<x>)` su `ui/window/*.py`: 0 risultati). Si raggiungono solo dalla toolbar, che mostra solo icone. Ctrl+K è un `QShortcut` (`ui/main_window.py:262`) che non compare in nessun menu. |
| V4 | Con lo stesso `(mood, seed)`, cambiare l'intensità da `intensity_window(0.2)` a `(0.9)` lascia **identici gli effetti scelti in 250 casi su 250** (5 mood × 50 seed). Cambiano solo i valori. Una manopola «Forza» non stravolge quindi lo stile. |
| V5 | Render su `panorama.png` ridotta: 15 pipeline di mood (5 mood × 3 seed) in **83 ms** a lato 240 e **92 ms** a lato 320. Le 47 miniature degli effetti ai default in **52 ms** a lato 240 e **88 ms** a lato 320; la più lenta è `liquid_melt`, 20 ms. Si aggiunge il downscale di una 18 MP (~68 ms, Fatti #40). Vanno comunque su un worker (vincolo 6). |
| V6 | Linguaggio: 47 effetti built-in, 157 parametri. **52 etichette** di parametro contengono gergo tecnico (`px`, `bytes`, `XOR`, `Seed`, `Threshold`, `Bits per channel`, `Quantize`…). Le categorie hanno nomi da addetti ("Corruption & Compression", "Pixel Displacement"). I mood non hanno una descrizione: `Mood` ha solo id, label, weights, intensity e step_range (`glitcher/mood.py:28-35`). |
| V7 | i18n: **0** chiamate `tr()`/`translate` in `ui/` e `glitcher/`, ~221 punti in `ui/` con una stringa letterale visibile, 209 `help=` in `glitcher/`. Nel venv ci sono già `pyside6-lupdate`, `pyside6-lrelease` e `pyside6-linguist`. |
| V8 | La welcome mostra **"Version 0.5.0"** mentre `pyproject.toml` dice 0.6.0: `glitcher.__version__` legge i metadati installati e il venv non è stato reinstallato dopo il bump. Si risolve con `.venv/bin/python -m pip install -e .`, non con codice. |
| V9 | Righe dopo le Wave D: `ui/window/build.py` 597 (D3), `ui/window/file_io.py` **683** (D1), `ui/window/steps.py` 455 (D3), `ui/window/menus.py` 423 (D2), `ui/command_palette.py` 208 (D2), `ui/theme.py` 556. |

### 1.3 Cosa vede oggi un utente nuovo

Dagli screenshot `main_empty.png`, `main_loaded.png` e `empty_*.png`:

| Momento | Evidenza (file:riga) | Problema per chi non conosce Photoshop |
|---|---|---|
| Avvio | `ui/app.py:41` `showFullScreen()`; welcome `ui/welcome_panel.py:53-71`: Open Image (primary), Open Project, Explore Images | Non c'è un'immagine d'esempio (arriva con E3) e non c'è un «cosa succede dopo». Attorno ci sono 78 controlli (V2), quasi tutti inutili prima di aprire un'immagine. |
| Barre | `ui/window/menus.py:283-317`: toolbar in alto con 15 icone senza testo; barra strumenti verticale con 11 strumenti e lo swatch | «Sorprendimi» è una scintilla senza etichetta, e così «Generate» (un dado) e «Keep» (un segnalibro). Gli strumenti di pittura e selezione si vedono subito, ma servono a chi già sa. |
| Dock | `ui/window/build.py:250-311`: 7 dock (Layers, History, Steps, Parameters, Tool Options, Mood, Custom Effects) in 10 tab | Il pannello **Mood**, dove stanno Generate e «Surprise me» (`build.py:519-534`), è la terza tab a destra: non si vede all'avvio. |
| Prima immagine | Steps vuoto: `build.py:44` «No effects yet · + Add effect, or Mood ▸ Generate» | L'invito porta a un menu di 6 sottomenu (`ui/effects_menu.py:99-144`) con nomi tecnici. L'anteprima grande compare solo al passaggio del mouse. |
| Aggiungere un effetto | `ui/effects_menu.py:26-48`: icone da 48 px calcolate **sincrone** (eccezione documentata nella skill TW); hover sincrono `:66-96` | Per decidere bisogna aprire sottomenu uno per uno. Con la tastiera non si vede l'anteprima. Mancano ricerca (c'è Ctrl+K, ma è nascosto) e preferiti. |
| Parametri | `ui/param_widgets.py:65-110`: tutti i parametri di uno step, con l'help come tooltip | "Period (px)", "XOR value", "Seed" non dicono che cosa cambia nell'immagine. |
| Confronto | Compare/Proof solo in toolbar (V3), tenere premuto C/`\` è scritto solo nel tooltip del canvas (`build.py:318-322`) | Il gesto più utile (prima/dopo) non si scopre. |
| Export | `ui/window/file_io.py:127-158`: dialog di sistema e poi `ExportOptionsDialog` (`ui/export_options_dialog.py:67-98`: Format, Filename suffix, Quality, Resize to…) | Le domande sono tecniche («Quality 90?», «Resize to 0?») e non dicono «per il web» o «massima qualità». |
| Aiuto | `menus.py:42-69` «Getting Started» è un dialog di 6 paragrafi su livelli, pipeline e maschere | Spiega il modello mentale di un esperto e non accompagna in nessun compito. |

### 1.4 Punti di innesto già pronti nel codice

- **Nascondere e ripristinare i dock** si fa già in due modi, più un terzo: Tab
  (`ui/window/shortcuts.py:176`, `_hidden_panels_state`), l'explorer (`ui/window/explorer.py:141-153`,
  `_explorer_dock_state`) e `_save_layout`, che li conosce entrambi (`ui/window/docks.py:231-240`).
  Una modalità Guidata sarebbe il terzo stato, ed è il momento giusto per unificarli (W3).
- **Anteprime vere su thumbnail**: `SurpriseWorker(candidates: list[Pipeline], thumb)` emette `QImage`
  (`ui/workers.py:256`). Il mood editor (D3) lo usa già per 4 anteprime con debounce. Va bene per le
  card degli stili e, con pipeline di un solo step, per le miniature della galleria.
- **Manopole**: `generate_pipeline(mood_id, seed, step_count_range=, intensity=, moods=)`
  (`glitcher/mood.py:249`) e `intensity_window` coprono già Forza, Dettaglio e Mescola senza campi
  nuovi (V4).
- **Prima/dopo**: Compare (D50), hold-clean C/`\` (C3), Proof per la piena risoluzione.
- **Export**: `SaveWorker` più `ExportOptions` (`ui/export_options.py:12`, Qt-free). Toast «Show in
  Folder» (C2).
- **Palette comandi** (D2): legge le `QAction` dei menu e delle toolbar. Ogni azione che entra in un
  menu compare quindi gratis nella palette.
- **Frammenti QSS**: `ui/theme_toolbars.py` è il modello per aggiungere regole senza gonfiare
  `ui/theme.py`.
- **Pagine centrali**: `CurrentPageStack` (vincolo 12).

---

## 2. Architettura e decisioni proposte (numerate al merge, dopo le D del v3)

Vanno in `DECISIONI.md` **quando il WP viene mergiato**, con i dettagli reali. Quelle legate a
una domanda sono segnate (→ Qn).

- **W1 Una finestra, un documento, due modalità.** La modalità Guidata è la stessa `MainWindow` con
  dock e barre nascosti e un **pannello Guida** (`GuidePanel`, ~360 px) a destra del canvas, dentro il
  widget centrale: `HBox[CurrentPageStack | GuidePanel]`. Non è un `QWizard` modale né una finestra
  a parte. Così:
  - il canvas resta il vero `PreviewLabel`, con zoom, Compare, hold-clean, indicatore di lavoro e
    `PreviewWorker`;
  - non c'è un documento da passare di mano: uscire verso Avanzata è istantaneo e senza perdite;
  - ogni scelta del wizard passa dagli stessi handler, quindi History, undo e worker restano quelli.
  Il `GuidePanel` non è un dock: non va spostato né chiuso, e non deve finire in `saveState`.
- **W2 Modalità ricordata.** Nuovo setting `ui/mode` (`"guided"`/`"advanced"`, sezione Interface).
  Al primo avvio il default è Guidata **solo se non esiste un layout salvato**
  (`ui/window_state_v7` assente); un'installazione esistente (Paolo) parte in Avanzata (→ Q1). Il
  passaggio si fa da View ▸ Guided Mode (checkable), da un link nel `GuidePanel` («Open in full
  editor») e dalla palette.
- **W3 Un solo meccanismo per nascondere i dock.** `_hide_docks(reason)`/`_show_docks(reason)` in
  `ui/window/docks.py`, con un insieme di ragioni (`"tab"`, `"explorer"`, `"guided"`). Lo snapshot
  `saveState()` si prende quando l'insieme passa da vuoto a pieno e si ripristina quando torna
  vuoto. `_save_layout` salva sempre lo snapshot se c'è una ragione attiva. Sostituisce
  `_hidden_panels_state` ed `_explorer_dock_state`. Questa è la correzione alla radice: tre stati
  paralleli si sovrascriverebbero (Tab dentro l'explorer dentro la Guidata).
- **W4 Le manopole sono parametri del core che esistono già.** Nuovo modulo Qt-free
  `glitcher/guided.py`:
  `guided_pipeline(mood_id, seed, strength: float, detail: str, moods) -> Pipeline`.
  - **Forza** (0–100, «Delicato ↔ Selvaggio») = `intensity_window(strength)`. Cambia i valori ma non
    gli effetti (V4).
  - **Dettaglio** («Semplice / A strati / Caotico») = `step_count_range` (1–2 / 2–3 / 3–5), intersecato
    con `mood.step_range`. Cambia quanti effetti ci sono e quali.
  - **Un'altra versione** = un seed nuovo (un bottone, non uno slider: il seed non ha direzione,
    vincolo 3). «Torna alla precedente» tiene gli ultimi 10 seed.
  Ogni cambio è **una voce di History** con un'etichetta leggibile («Style: Cyberpunk / Neon»,
  «Strength 70%»). Nessun campo nuovo in `Pipeline`/`PipelineStep`. Una terza manopola «Mescola con
  l'originale» è un'alternativa (→ Q3).
- **W5 Vocabolario in un solo file Qt-free.** `glitcher/vocabulary.py` contiene:
  - `CATEGORY_INFO`: id della categoria → (nome semplice, una riga);
  - `MOOD_INFO`: id del mood → descrizione di una riga (i mood utente ricadono su «Your style»);
  - `EFFECT_TAGLINE`: nome dell'effetto → cosa si vede, ≤ 70 caratteri e senza gergo;
  - `PRIMARY_PARAMS`: nome dell'effetto → 1–2 parametri principali, solo se Q5 = sì.
  Gli **id non cambiano mai**: `EFFECT_CATEGORIES`, `name` e `label` degli effetti restano quelli,
  e i nomi semplici servono solo a mostrare. Un test garantisce la copertura (ogni built-in ha una
  voce, nessuna voce orfana). `MOOD_INFO` sta qui e non in `Mood`, così `mood_fingerprint` (che
  ignora la label) non viene toccato.
- **W6 Galleria degli effetti** (`ui/effect_browser.py`) al posto del menu a tendina in
  `MainWindow._open_add_menu`, con la **firma invariata** (`anchor`): `EmptyPanel` (`param_widgets.py:232`)
  la chiama. È un popup ancorato al bottone (→ Q2) che contiene:
  - campo di ricerca (label, tagline, nome semplice della categoria);
  - chip delle categorie con i nomi semplici e la sezione «Recenti» (`ui/recent_effects.py`);
  - una griglia `QListView` in IconMode, con frecce, Invio per aggiungere ed Esc per chiudere;
  - miniature **renderizzate su worker** (`SurpriseWorker` con pipeline di un solo step), in cache
    per sorgente;
  - un pannello di descrizione;
  - una stella per segnare l'effetto.
  Le stelle si chiamano **«Starred»** e non «Favorites», per non confonderle con i Favorites ritirati
  in D19, e stanno in `QSettings("effects/starred")` (`ui/starred_effects.py`, stesso schema di
  `recent_effects.py`). Il menu a tendina resta solo dove c'è già, nel `CustomEffectEditorDialog`.
- **W7 Coerenza tra menu e barre.** Ogni comando della toolbar sta anche in un menu.
  - Menu nuovo **Effects**: Add Effect…, Surprise Me, Generate from Mood, Reroll Unlocked, Save as
    Custom Effect…, New Custom Effect…, New/Edit Mood… (D3).
  - **View**: Compare, Proof, Guided Mode.
  - **Help**: Search Commands… (Ctrl+K diventa una `QAction`), Getting Started (riscritto), Effect
    Guide (generata dal vocabolario), Show Intro.
  Nella toolbar in alto **Add Effect, Surprise Me ed Export** mostrano anche il testo
  (`ToolButtonTextBesideIcon` sui singoli bottoni). Gli altri restano solo icona.
- **W8 Onboarding.**
  - **Intro**: 3 schede (Scegli un'immagine · Scegli uno stile · Salva), una sola volta, saltabile con
    Skip/Esc, di nuovo da Help ▸ Show Intro.
  - **Suggerimenti**: al massimo 5 fumetti ancorati, una volta sola ciascuno, alla prima entrata in
    Avanzata (Steps, galleria, Mood, Compare, History). Testo PlainText, colori dalla QSS, chiudibili
    con Esc, senza rubare il focus.
  - **Settings**: `onboarding/intro_seen`, `onboarding/tips_seen` (lista) e `onboarding/show_tips`,
    più l'azione «Reset tips».
  - Niente coach-mark a overlay sopra l'intera finestra (→ Q4).
- **W9 Export detto a parole.** Nuovo `ui/export_presets.py` (Qt-free, testato).
  - **Formati**: «Massima qualità (PNG)», «File leggero (JPEG 85)», «Per il web (WebP 80)».
  - **Dimensioni**: «Originale», «Grande (lato 3000)», «Media (lato 1600)», «Social (lato 1080)».
  Producono un `ExportOptions` più l'estensione. L'export della Guidata passa da `_start_export(path,
  options)`, estratto da `_on_save` senza cambiarne il comportamento, poi da `SaveWorker` e dal toast.
- **W10 i18n.** Nessun `tr()` retroattivo in questo piano (→ Q6). Le stringhe **nuove** del wizard
  stanno in `ui/guided/strings.py`, quelle del vocabolario in `glitcher/vocabulary.py`: tradurre il
  solo flusso guidato più avanti costa S–M.
- **W11 L'harness resta in Avanzata.** `install_isolation` imposta `ui/mode=advanced` e, dalla G2,
  `onboarding/intro_seen=true` e `onboarding/show_tips=false`. Così i ~20 scenari esistenti non
  cambiano. Gli scenari nuovi scelgono la Guidata in modo esplicito con
  `h.new_window(mode="guided")`. L'harness guadagna `h.watch_render_threads()`: avvolge
  `Pipeline.apply` e `render_document`, registra il thread di ogni chiamata, e ogni scenario della
  Guidata la usa per dimostrare che nessun render gira sul thread GUI (vincolo 6, check che può
  fallire).
- **W12 Rientro nella Guidata.** Se c'è già un documento, si entra al passo 2 con una prima card
  **«Il tuo look attuale»** selezionata. Il documento non cambia finché l'utente non sceglie un'altra
  card (verificato con `document_to_dict` prima e dopo). Si entra al passo 1 solo senza documento.

### 2.1 Il flusso guidato (5 passi)

Nota: le etichette sono scritte in italiano per leggibilità del piano. Nell'app restano in inglese
(«Try an Example», «Strength: Gentle … Wild»), salvo Q6.

Il `GuidePanel` ha:
- **intestazione**: «Passo 2 di 5 · Scegli uno stile», punti di avanzamento cliccabili per i passi già
  visti e un «?» con l'aiuto del passo;
- **corpo**: il widget del passo;
- **piede**: Indietro | Avanti (primary), più il link «Apri nell'editor completo».

Da tastiera: Tab segue l'ordine visivo, Invio sul pannello vale Avanti, Alt+← vale Indietro (in
`ui/keymap.py`).

| # | Passo | Contenuto | Riusa |
|---|---|---|---|
| 1 | Immagine | Senza documento il canvas mostra la welcome (riordinata in G2c: «Prova con un esempio» primary, «Apri la tua immagine…», «Trova un'immagine gratuita…», Recenti). Il pannello spiega e sposta il focus sul bottone primary. Con un documento: miniatura, nome e «Cambia immagine…». Si passa da solo al passo 2 quando l'immagine è caricata. | welcome, D1 (callback di apertura), E3 (`_open_sample`), explorer |
| 2 | Stile | Griglia di card: «Il tuo look attuale» (W12), i 5 mood built-in, i mood utente e «Sorprendimi» (6 varianti nel `VariantsDialog` esistente). Ogni card è **renderizzata sull'immagine dell'utente** a lato 240, con nome semplice e una riga presa da `MOOD_INFO`. | `SurpriseWorker`, `all_moods()`, `_on_surprise_me` |
| 3 | Regola | Forza (`ValueSlider` 0–100, «Delicato … Selvaggio»), Dettaglio (3 bottoni esclusivi), «Un'altra versione» e «Torna alla precedente». | W4, `ValueSlider`, `IconButton` |
| 4 | Confronta | «Tieni premuto per vedere l'originale» (lo stesso hold-clean di C3), «Affianca» (attiva `compare_action`), «Vedi a piena qualità» (Proof). | C3, D50 |
| 5 | Salva | Formato e dimensione a parole (W9), «Salva…» (dialog di sistema con il nome già proposto), poi «Fatto ✓ · Mostra nella cartella · Ricomincia con un'altra immagine · Continua nell'editor completo». | W9, `SaveWorker`, toast C2 |

---

## 3. Come si innesta con le Wave D/E/F del v3

| Wave v3 | Stato oggi | Rapporto con v4 | Cosa cambia |
|---|---|---|---|
| **D1** apertura asincrona | worktree, non mergiata | **Prerequisito**: il passo 1 avanza al termine dell'apertura grazie al callback (P10). | Nulla. Va mergiata prima. |
| **D2** clipboard + palette | worktree | **Prerequisito**: la palette legge i menu, quindi i menu nuovi di W7 vi compaiono da soli. | Nessuna. G2b trasforma Ctrl+K da `QShortcut` in `QAction` (`search_commands_action`), con lo stesso slot. |
| **D3** editor mood | worktree | **Prerequisito**: i mood utente compaiono come card nel passo 2. | Nulla. In Guidata l'editor non si vede (solo in Avanzata). |
| **E1** tracce animazione | da fare | Indipendente: file disgiunti. | Nulla. Può restare in E. |
| **E2** coerenza + a11y | da fare | **Prerequisito**: `accessibleName` su `IconButton`/`ValueSlider` serve ai criteri da tastiera del wizard, e la rimozione di `_icon_buttons` libera `menus.py`/`main_window.py`. | Nulla. |
| **E3** immagine d'esempio | da fare | **Prerequisito del passo 1.** | Due ritocchi alla specifica di E3: (a) etichetta «Try an Example» invece di «Try a Sample»; (b) `_open_sample` deve chiamare lo **stesso** callback di fine apertura di D1, così il wizard avanza anche dall'esempio. La gerarchia della welcome (esempio come primary) la rifà G2c dopo, non E3. |
| **F** QA + review + Paolo | da fare | Si divide in due (→ Q7). | **F-auto** (ui-qa, deep-reviewer, gate) del v3 **subito dopo E**, prima di G0: G0b rifà il meccanismo dei dock, ed è meglio partire da una base già revisionata. **F-Paolo** (A17-v3): o subito, o unita alla prova della v4 in una sessione sola (Q7). |
| Non-obiettivi del v3 | — | Il v3 escludeva «coach-mark/tour a overlay e localizzazione IT». | La v4 **supera in parte** quell'esclusione su richiesta di Paolo: intro a schede e fumetti, non overlay (Q4). La localizzazione resta fuori salvo Q6. |

Ordine complessivo:

```
v3 D (merge D3 → D2 → D1) ─ gate ─► v3 E (E1 → E3 → E2) ─ gate ─► v3 F-auto
   ─► v4 G0 ─ gate ─► v4 G1 (+G1d) ─ gate ─► v4 G2 ─ gate ─► [G3-i18n se Q6] ─► F-v4 (QA + review + Paolo)
```

---

## 4. Work package

Legenda: costo S (≤ ½ giornata agente), M (~1 giornata), L (> 1 giornata). Skill: **TQ**
`qt-theming-qss`, **TW** `qt-threading-workers`, **VQ** `visual-qa-harness`, **GE**
`glitch-effect-authoring`, **UD** `pyqt6-ui-designer`.

| WP | Cosa | Valore | Costo | Agente + skill | Wave |
|---|---|---|---|---|---|
| G0a | Vocabolario + manopole (core) | H | M | effect-dev Sonnet · GE (testi rivisti da architect Opus, approvati da Paolo) | G0 |
| G0b | Un solo meccanismo dock + `ui/mode` + harness | abilitante | M | ui-dev Sonnet · TW, VQ (review obbligatoria del deep-reviewer Opus) | G0 |
| G1a | Shell della Guidata: `GuidePanel`, mixin, modalità, menu, passo 1 | H | L | ui-dev Sonnet · TQ, TW, VQ, UD | G1 |
| G1b | Passi 2 e 3: stili con anteprime vere, manopole | H | M | ui-dev Sonnet · TW, TQ, VQ | G1 |
| G1c | Passi 4 e 5: confronto ed export a parole | H | M | ui-dev Sonnet · TW, TQ, VQ | G1 |
| G1d | Integrazione e scenario end-to-end `guided` | H | S–M | ui-dev Sonnet · TW, VQ | G1 (dopo il merge) |
| G2a | Galleria degli effetti + Starred | H | M–L | ui-dev Sonnet · TW, TQ, VQ | G2 |
| G2b | Linguaggio, menu Effects, coerenza, aiuto, «Sorprendimi» in vista | H | M | ui-dev Sonnet · TQ, VQ | G2 |
| G2c | Intro, suggerimenti, welcome riordinata | M–H | M | ui-dev Sonnet · TQ, VQ, UD | G2 |
| G3 | (solo se Q6 = sì) i18n IT/EN | M | L–XL | ui-dev Sonnet + docs-keeper Haiku | G3 |
| F-v4 | QA visivo, review, prova a mano | verifica | M | ui-qa Sonnet · VQ; deep-reviewer Opus; Paolo | F |

Dopo ogni merge un gate-runner Haiku esegue il gate del §6.

---

### G0a — Vocabolario + manopole (core, Wave G0)

**Possiede**: `glitcher/vocabulary.py` (nuovo), `glitcher/guided.py` (nuovo),
`tests/test_vocabulary.py`, `tests/test_guided.py` (nuovi).
**Non toccare**: `glitcher/mood.py`, `glitcher/base.py`, ogni file in `glitcher/effects/` (W5: id e
label invariati), tutto `ui/`.

1. `CATEGORY_INFO` per le 6 categorie built-in più "Custom". Esempi di tono, da far approvare a
   Paolo: Pixel Displacement → «Sposta e trascina i pixel», Corruption & Compression → «File rotti e
   compressione», Color & Tone → «Colori e toni», Analog & Broadcast → «TV, VHS e pellicola»,
   Geometric & Optical → «Forme e specchi», Generative & Painterly → «Disegno e pittura».
   **In inglese** come il resto dell'interfaccia (W10), a meno di Q6.
2. `MOOD_INFO` per i 5 mood built-in.
3. `EFFECT_TAGLINE` per i 47 effetti: cosa si vede, non come funziona («Ordina i pixel in strisce
   luminose», non «Sorts runs of pixels that pass a brightness threshold»).
4. `guided_pipeline(...)` e `DETAIL_LEVELS` (W4). La funzione è pura e non chiama Qt.
5. `PRIMARY_PARAMS` solo se Q5 = sì.

**Accettazione** (pytest, senza Qt):
- ogni effetto built-in ha una tagline di lunghezza tra 1 e 70, senza i token
  `px|byte|xor|lsb|fft|haar|bit|seed|threshold` (regex case-insensitive);
- nessuna chiave orfana (`set(EFFECT_TAGLINE) == built-in`), ogni categoria ed ogni mood built-in
  coperti;
- `guided_pipeline` con lo stesso seed e forza 0.2 o 0.9 dà gli stessi effetti su 5 mood × 50 seed
  (riproduce V4), e la media dei parametri `normal` scende con la forza;
- `detail="simple"` dà sempre 1–2 step, `"chaotic"` 3–5 limitati a `mood.step_range`;
- determinismo: stessi input, stessa pipeline (confronto con `pipeline_to_dict`).

`pytest` verde, ancora in ~2 s. **Gate umano**: Paolo legge `glitcher/vocabulary.py` (un file
solo) e approva il tono prima del merge.

---

### G0b — Un solo meccanismo per i dock, `ui/mode`, harness (Wave G0)

**Possiede**: `ui/window/docks.py`, `ui/window/explorer.py` (solo `_explorer_hides_docks` e chi lo
chiama), `ui/window/shortcuts.py` (solo `_toggle_panels`), `ui/main_window.py` (solo l'init dello
stato: `_dock_hide_reasons`, `_dock_hide_state`), `ui/settings.py` (solo la riga `ui/mode`),
`scripts/ui_harness.py` (isolamento W11, `new_window(mode=)`, `watch_render_threads`),
`scripts/ui_scenarios/dock_hiding.py` (nuovo), più i check, se servono, di
`scripts/ui_scenarios/{panels,explorer,docks}.py`.
**Non toccare**: `ui/window/build.py`, `ui/window/menus.py`, `glitcher/**`.

1. W3: `_hide_docks(reason)`/`_show_docks(reason)`, insieme delle ragioni e snapshot unico.
   `_toggle_panels` e `_explorer_hides_docks` lo usano; `_save_layout` salva lo snapshot se c'è una
   ragione attiva. Le toolbar seguono la stessa ragione: Tab ed explorer hanno già le loro regole
   (vincolo 15), che vanno conservate.
2. Riga del setting `ui/mode` (choice guided/advanced, default `"advanced"`). Il default «guidato al
   primo avvio» lo calcola G1a da W2, non il registry.
3. Harness: W11.

**Accettazione**: scenario `dock_hiding`:
- Tab → explorer → Esc → Tab, e anche explorer → Tab → Tab → Esc, terminano con `saveState()`
  **identico** a quello di partenza (confronto dei byte);
- `_save_layout` chiamato in ogni stato intermedio scrive in `QSettings` lo stato di partenza
  (riletto e confrontato);
- il check fallisce se si ripristina il codice vecchio: provato una volta con `git stash`, scritto
  nel report.

Gli scenari `panels`, `explorer`, `docks` e `laptop` sono verdi con lo stesso numero di controlli
di prima. `watch_render_threads` ha il suo autotest: un `Pipeline.apply` chiamato apposta sul
thread GUI viene segnalato. `pytest` invariato.

---

### G1a — Shell della modalità Guidata (Wave G1)

**Possiede**:
- nuovi: `ui/window/guided.py` (mixin `GuidedMixin`), `ui/guided/__init__.py`,
  `ui/guided/panel.py` (`GuidePanel`: intestazione, punti, corpo, Indietro/Avanti, link
  all'editor completo), `ui/guided/image_step.py` (passo 1), `ui/guided/strings.py`,
  `ui/theme_guided.py` (frammento QSS per `#guidePanel`, `[class="style-card"]` e i punti di
  avanzamento), `scripts/ui_scenarios/guided_shell.py`;
- modifiche: `ui/main_window.py` (mixin e init), `ui/theme.py` (una riga per includere il
  frammento), `ui/window/menus.py` (View ▸ Guided Mode, Help ▸ Show Intro, che per ora riapre la
  Guidata al passo 1: un comportamento reale, che G2c arricchisce), `ui/keymap.py` e
  `tests/test_keymap.py` (Alt+← Indietro; scorciatoia della modalità da proporre senza conflitti),
  `ui/window/steps.py` (solo `_on_surprise_me(mood_id=None)`: in Guidata «Sorprendimi» genera da
  `full_random` anche con una pipeline non vuota).
**Non toccare**: `ui/window/build.py` (il pannello lo inserisce il mixin nel layout centrale),
`ui/window/file_io.py` (G1c), `ui/guided/{style,tweak,compare,export}_step.py` (G1b/G1c), `glitcher/**`.

1. W1, W2, W12. Entrare in Guidata vuol dire:
   - `_hide_docks("guided")` e le due barre nascoste;
   - `GuidePanel` visibile;
   - si conservano menubar, status bar e zoom bar.
   Uscire fa l'opposto. Il cambio viene salvato in `ui/mode`.
2. **Contratto dei passi** (vale per G1b/G1c, che lo implementano in parallelo; non va cambiato
   senza l'orchestratore). Ogni passo è un `QWidget` con gli attributi `title: str`, `subtitle: str`
   e il segnale `completeChanged(bool)`, più i segnali seguenti:
   - `ImageStep`: `changeRequested()`;
   - `StyleStep`: `set_source(np.ndarray | None)`,
     `set_styles(list[tuple[str, str, str]])` (id, nome, descrizione), `set_current_look(bool)`;
     emette `styleChosen(str mood_id, int seed)` e `surpriseRequested()`;
   - `TweakStep`: `set_values(int strength, str detail, int seed)`; emette
     `changed(int strength, str detail, int seed)`;
   - `CompareStep`: emette `holdOriginal(bool)`, `sideBySide(bool)` e `fullQualityRequested()`;
   - `ExportStep`: emette `exportRequested(str format_id, str size_id)` e `restartRequested()`;
     espone `set_result(Path | None)`.
   Il mixin è l'unico che tocca documento, pipeline, worker e History.
3. In G1a gli altri passi sono `QWidget` vuoti con il titolo (nessuna logica finta). G1d li
   sostituisce con quelli veri.

**Accettazione**: scenario `guided_shell` (`h.new_window(mode="guided")`):
- tutti i dock e le due barre sono `isVisible() == False` e il `GuidePanel` è visibile con larghezza
  ≥ 320;
- «Apri nell'editor completo» ripristina un `saveState()` identico a quello prima dell'entrata, e
  `ui/mode` diventa `"advanced"`; `h.new_window()` riparte in Avanzata;
- un settings vuoto senza `ui/window_state_v7` parte in Guidata, uno con quella chiave in Avanzata
  (W2);
- da tastiera (`h.key`): Tab raggiunge Avanti e Invio avanza, Alt+← torna indietro;
- ogni widget interattivo del pannello ha un `accessibleName` non vuoto;
- screenshot a 1600×1000 e 1280×800, dark e light, scala 1.5, senza bottoni tagliati (geometria
  dentro il pannello).

`test_keymap` verde. `ui/window/guided.py` ≤ 400 righe.

---

### G1b — Passi 2 e 3: stili e manopole (Wave G1)

**Possiede**: `ui/guided/style_step.py`, `ui/guided/tweak_step.py` (nuovi),
`scripts/ui_scenarios/guided_style.py` (nuovo: i widget da soli in una finestra di prova).
**Non toccare**: tutto il resto (in particolare `ui/workers.py`: si usa `SurpriseWorker` così
com'è).

1. `StyleStep`: la griglia è una `QListView` in IconMode, così frecce e Invio funzionano senza codice
   in più. Ogni card ha un'anteprima 200×140 renderizzata dal **proprio** `SurpriseWorker` (lo
   schema di D3: un worker alla volta e una nuova corsa con i valori più recenti), con debounce di
   200 ms su `set_source`, più nome e descrizione in `PlainText` (un mood utente ha un nome scelto
   dall'utente). La card «Sorprendimi» ha un'icona e non un'anteprima. Classe QSS `style-card` (dal
   frammento di G1a).
2. `TweakStep`: Forza come `ValueSlider` 0–100 con le parole agli estremi (label muted), Dettaglio
   come 3 `QPushButton` checkable esclusivi, «Un'altra versione» come `IconButton` dado più testo,
   «Torna alla precedente» abilitato solo se c'è una versione precedente. Debounce di 150 ms su
   `changed` mentre si trascina la Forza.

**Accettazione**: scenario `guided_style`:
- con `set_source(img)` ogni card riceve entro 3 s una pixmap la cui differenza media dalla
  miniatura pulita è > 1 (anteprime vere, non segnaposto) e diversa da quella delle altre card;
- `watch_render_threads` non registra chiamate sul thread GUI;
- frecce e Invio emettono `styleChosen` con l'id della card evidenziata;
- trascinare la Forza emette `changed` al massimo una volta ogni 150 ms;
- «Torna alla precedente» ripristina il seed precedente;
- screenshot nei due temi e a scala 1.5.

---

### G1c — Passi 4 e 5: confronto ed export a parole (Wave G1)

**Possiede**: `ui/guided/compare_step.py`, `ui/guided/export_step.py`, `ui/export_presets.py`
(nuovi), `tests/test_export_presets.py` (nuovo), `ui/window/file_io.py` (**solo** l'estrazione di
`_start_export(path, options)` da `_on_save`, senza cambiarne il comportamento),
`scripts/ui_scenarios/guided_export.py` (nuovo).
**Non toccare**: `ui/export_options*.py`, `ui/workers.py`, `ui/window/preview.py`.

1. W9: preset puri (`FORMATS`, `SIZES`, `options_for(format_id, size_id) -> (ExportOptions, ext)`).
2. `CompareStep`: un bottone che vale finché resta premuto (`pressed`/`released`) e funziona anche
   da tastiera tenendo premuto Spazio; un toggle «Affianca»; «Vedi a piena qualità».
3. `ExportStep`: due gruppi di scelte con una riga di spiegazione ciascuno («PNG: nessuna perdita, file
   grande»), «Salva…», poi lo stato «Fatto» con le azioni.

**Accettazione**:
- pytest: ogni combinazione formato × dimensione produce l'estensione giusta, la qualità giusta e un
  `resize_max_side` coerente («Originale» → `None`);
- `_on_save` dà lo stesso `ExportOptions` di prima (test con il dialog simulato o, se non si può
  fare in pytest, check nello scenario);
- scenario `guided_export`: «Social» + «File leggero» su `people.png` scrive un `.jpg` col lato
  lungo 1080 (o l'originale, se è più piccolo), il toast compare e `watch_render_threads` è pulito;
- `file_io.py` ≤ 760 righe; se le supera, lo split va in `ui/window/export.py`, scritto nel report.

---

### G1d — Integrazione ed end-to-end (Wave G1, dopo il merge di G1a/b/c)

**Possiede**: `ui/window/guided.py` (wiring dei passi veri al posto di quelli vuoti),
`scripts/ui_scenarios/guided.py` (nuovo).
**Non toccare**: i widget dei passi (un difetto lì si segnala e torna a G1b/G1c).

**Accettazione**: scenario `guided` (Guidata, settings vuoti), con `watch_render_threads` attivo per
tutto lo scenario e **0 render** sul thread GUI:
1. «Prova con un esempio» porta a 1 livello e al passo 2 in automatico;
2. in tutto il flusso **non si vede nessun dock**;
3. ci sono `len(all_moods()) + 1` card, più una se c'è un look attuale;
4. scegliere «Cyberpunk / Neon» dà gli effetti di `guided_pipeline(...)` e cambia il canvas (diff
   > 1);
5. Forza 20 → 90: stessi nomi di effetto, valori diversi;
6. Dettaglio «Caotico» porta a ≥ 3 step;
7. «Un'altra versione» e poi «Torna alla precedente» ridanno una pipeline identica
   (`pipeline_to_dict`);
8. Ctrl+Z annulla l'ultima scelta e la History ha le etichette di W4;
9. tenere premuto «Originale» fa coincidere i pixel del canvas con quelli puliti (metodo C3);
10. l'export «Massima qualità/Originale» scrive un PNG delle dimensioni del documento;
11. «Continua nell'editor completo» porta in Steps tanti item quanti gli step della pipeline, con i
    dock nel layout di partenza;
12. rientrando nella Guidata il documento non cambia (W12) finché non si sceglie un'altra card;
13. explorer aperto dal passo 1 e richiuso: la Guidata resta attiva e i dock restano nascosti (W3).

Screenshot di ogni passo nei due temi, a 1280×800 e a scala 1.5.

---

### G2a — Galleria degli effetti + Starred (Wave G2)

**Possiede**: `ui/effect_browser.py`, `ui/starred_effects.py` (nuovi), `tests/test_starred_effects.py`
(nuovo; QSettings in un INI temporaneo, come gli altri test che usano QSettings),
`ui/window/steps.py` (`_open_add_menu` apre la galleria con la firma invariata, cache delle
miniature per sorgente), `scripts/ui_scenarios/effect_browser.py` (nuovo).
**Non toccare**: `ui/effects_menu.py` (G2b; resta usato dal custom effect editor), `ui/workers.py`,
`ui/theme*.py` (la galleria usa la classe `style-card` di G1; una regola nuova va nel report).

W6. Ogni tile mostra miniatura, nome, tagline (in tooltip se non ci sta) e stella. Sopra stanno
ricerca e chip: Tutti, Starred, Recenti e le 6 categorie con i nomi semplici. Il pannello di
descrizione usa `description` e i nomi dei parametri principali. Si chiude dopo la scelta; con
Shift+Invio resta aperta per aggiungerne un altro.

**Accettazione**: scenario `effect_browser`:
- «+ Add effect» apre la galleria con 47 tile più quelli custom;
- le miniature arrivano dal worker (`watch_render_threads` pulito) e differiscono dalla sorgente in
  almeno 40 tile su 47 (alcuni effetti ai default sono quasi neutri: il numero esatto va misurato e
  messo nel report);
- «tape» trova VHS Tape tramite la tagline; «tv» trova le voci di Analog & Broadcast tramite il
  nome semplice;
- frecce, Invio (lo step viene aggiunto) ed Esc funzionano;
- la stella sopravvive a `h.new_window()` e il chip Starred la mostra;
- con la galleria aperta e un'immagine di 18 MP il gap massimo di `processEvents` è < 50 ms (metodo
  di Fatti #11);
- a 1280×800 la galleria sta nello schermo;
- `EmptyPanel` («+ Add effect» in Parameters) apre la galleria.

---

### G2b — Linguaggio, coerenza menu/barre, aiuto, «Sorprendimi» in vista (Wave G2)

**Possiede**: `ui/window/menus.py` (menu Effects, View, Help; testo sui 3 bottoni della toolbar),
`ui/help_content.py` (nuovo: Getting Started riscritto, Effect Guide generata, HTML delle scorciatoie
spostato da `menus.py`), `ui/window/build.py` (`_build_steps_section`: riga [+ Add effect][Surprise
me]; `_build_actions`: `search_commands_action` e i tooltip), `ui/main_window.py` (tolto il
`QShortcut` Ctrl+K), `ui/keymap.py` e `tests/test_keymap.py` (Ctrl+K su `search_commands_action`),
`ui/effects_menu.py` (nomi semplici delle categorie e tagline nel popup), `ui/mood_combo.py`
(descrizione come tooltip), `ui/param_widgets.py` (solo se Q5 = sì: parametri principali sopra e
«More settings» richiudibile), `scripts/ui_scenarios/coherence.py` (nuovo).
**Non toccare**: `ui/window/steps.py` (G2a), `ui/window/guided.py` (G2c), `ui/theme*.py` (G2c).

W7 più il linguaggio:
- **Getting Started** diventa 5 compiti brevi, ognuno con «come si fa» e il comando di menu: aprire,
  aggiungere un effetto, sorprendermi, confrontare, esportare;
- **Effect Guide** è HTML generato da vocabolario e descrizioni, con un'ancora per categoria;
- **Testo da rete**: ancora nessuno (vincolo 11 non toccato), ma tutto l'HTML generato passa da
  `html.escape` sui nomi custom.

**Accettazione**: scenario `coherence`:
- ogni azione non separatore delle due toolbar è anche una foglia di un menu (unica eccezione
  ammessa: `theme_action`, che sta in View);
- ogni foglia di menu ha uno `statusTip` non vuoto;
- Ctrl+K apre la palette, e «surprise» vi trova «Surprise Me» sotto «Effects»;
- `widgetForAction(surprise_action).toolButtonStyle() == Qt.ToolButtonTextBesideIcon`;
- la toolbar in alto a 1280×800 e a scala 1.5 non va in overflow (nessun bottone nascosto nel
  chevron di estensione);
- Help ▸ Effect Guide contiene 47 voci;
- un custom effect di nome `<b>x</b>` compare come testo e non come HTML.

`test_keymap` verde. `menus.py` ≤ 450 righe.

---

### G2c — Intro, suggerimenti, welcome riordinata (Wave G2)

**Possiede**: `ui/onboarding.py` (dialog con le 3 schede), `ui/tips.py` (`TipBubble`,
`show_tip_once(key, anchor, text)`) (nuovi), `ui/welcome_panel.py` (gerarchia: esempio primary,
apri, trova; link «Preferisci l'editor completo?» in Guidata), `ui/window/guided.py` (intro al primo
avvio, suggerimenti alla prima entrata in Avanzata, Help ▸ Show Intro che apre le schede),
`ui/theme.py` e `ui/theme_guided.py` (regole per `#tipBubble` e `#introCard`), `ui/settings.py`
(righe `onboarding/*` e «Reset tips»), `ui/window/settings.py` (handler di «Reset tips»),
`scripts/ui_harness.py` (aggiunge l'isolamento dell'onboarding, W11),
`scripts/ui_scenarios/onboarding.py` (nuovo).
**Non toccare**: `ui/window/menus.py` (l'azione Show Intro esiste già da G1a), `ui/window/steps.py`.

W8. Le 3 schede hanno un'illustrazione disegnata a runtime: l'icona dell'app e le miniature
dell'esempio procedurale di E3, nessun asset binario (coerente con D4/D54).

**Accettazione**: scenario `onboarding`:
- con settings vuoti l'intro compare una volta; Esc la chiude e `onboarding/intro_seen` diventa vero;
  `h.new_window()` non la mostra più; Help ▸ Show Intro la mostra di nuovo;
- alla prima entrata in Avanzata compare 1 fumetto ancorato dentro la geometria del dock Steps; «Got
  it» e poi una nuova finestra non lo mostrano più;
- con `onboarding/show_tips=false` non compare nessun fumetto, e «Reset tips» li riporta;
- un fumetto non prende il focus (`QApplication.focusWidget()` invariato) e si chiude con Esc;
- welcome: «Try an Example» è il solo bottone `primary`;
- screenshot nei due temi, a 1280×800 e a scala 1.5.

---

### G3 — i18n IT/EN (Wave G3, solo se Q6 = sì)

Va definita con Paolo dopo Q6. Stima indicativa:
- `self.tr()`/`QCoreApplication.translate` sulle ~221 stringhe di `ui/`;
- `pyside6-lupdate` produce `i18n/it.ts`, la traduzione, poi `.qm` in `package-data` (gate 6: wheel);
- setting `ui/language` con riavvio;
- per `glitcher/` (Qt-free) le stringhe `help=`/`description` restano in inglese nel core e la UI le
  traduce con un catalogo indicizzato dal nome (`ui/i18n/effects_it.py`), testato per la copertura.
Costo L–XL. Con «solo il flusso guidato» (opzione b di Q6) scende a S–M grazie a W10.

---

### F-v4 — Verifica finale

- **ui-qa (Sonnet, VQ, solo report)**: tutti gli scenari × {dark, light} × {100%, 150%} ×
  {1600×1000, 1280×800}, più `guided` a 200%. Report `execution/2026-11-xx-qa-report-v4.md`.
- **deep-reviewer (Opus)**: review di `feature/v4` contro `main`, con attenzione a W3 (dock),
  vincolo 6 e accessibilità.
- **Paolo**:
  - **prova di un utente nuovo**: l'amico di Paolo, o chiunque non abbia mai visto l'app, va dal
    lancio a un'immagine esportata senza aiuto. Criterio: < 3 minuti e nessuna domanda. Si annota
    dove esita;
  - prova del flusso con la sola tastiera;
  - Retina reale;
  - passaggio Guidata ↔ Avanzata con un progetto vero;
  - tono dei testi.

---

## 5. Dipendenze e possesso dei file

### 5.1 Dipendenze

```
v3 D1 ──► G1a (callback di apertura per l'avanzamento del passo 1)
v3 E3 ──► G1a/G2c (esempio)        v3 E2 ──► G1a (accessibleName su IconButton/ValueSlider)
G0a ──► G1b (guided_pipeline, MOOD_INFO), G2a/G2b (tagline, categorie)
G0b ──► G1a (_hide_docks, ui/mode, harness)
G1a ──► G1b/G1c (contratto dei passi, classe style-card) ──► G1d
G1 ──► G2c (guided.py, theme_guided.py)     Q5 ──► G0a (PRIMARY_PARAMS) e G2b (param_widgets)
```

### 5.2 Possesso: disgiunto dentro ogni wave

| File | G0 | G1 | G2 |
|---|---|---|---|
| `ui/main_window.py` | G0b | G1a | G2b |
| `ui/window/guided.py` | — | G1a → G1d (in sequenza) | G2c |
| `ui/window/menus.py` | — | G1a | G2b |
| `ui/window/steps.py` | — | G1a | G2a |
| `ui/window/build.py` | — | — | G2b |
| `ui/window/file_io.py` | — | G1c | — |
| `ui/window/docks.py`, `explorer.py`, `shortcuts.py` | G0b | — | — |
| `ui/theme.py`, `ui/theme_guided.py` | — | G1a | G2c |
| `ui/settings.py` | G0b | — | G2c |
| `ui/keymap.py` + `tests/test_keymap.py` | — | G1a | G2b |
| `ui/welcome_panel.py` | — | — | G2c |
| `ui/param_widgets.py` | — | — | G2b (solo se Q5) |
| `ui/effects_menu.py` | — | — | G2b |
| `scripts/ui_harness.py` | G0b | — | G2c |
| `glitcher/vocabulary.py`, `glitcher/guided.py` | G0a | — | — |

Ogni altro file nuovo appartiene a un solo WP. Un agente che ha bisogno di un file non suo lo
scrive nel report, e la modifica la fa l'orchestratore dopo il merge (come nel v3).

---

## 6. Orchestrazione e gate

```
(v3 D, E, F-auto mergiate)
Wave G0 ─ G0a vocabolario ─┐
          G0b dock+mode    ┘─ merge: G0a → G0b ─ gate (+ Paolo approva vocabulary.py)
Wave G1 ─ G1a shell ─┐
          G1b stili   ├─ merge: G1b → G1c → G1a ─► G1d integrazione ─ gate
          G1c export  ┘
Wave G2 ─ G2a galleria ─┐
          G2b linguaggio ├─ merge: G2a → G2c → G2b ─ gate
          G2c onboarding ┘
[Wave G3 i18n se Q6] ─► F-v4 (ui-qa + deep-reviewer) ─► Paolo (utente nuovo + A17) ─► merge/tag
```

- Branch di integrazione `feature/v4`, creato da `main` dopo la v3 D/E. Branch dei WP
  `v4-<id>-<slug>`, in worktree isolato, creati da `feature/v4` dopo il merge della wave
  precedente. Commit piccoli `feat:|fix:|refactor:|test:|docs:` con il trailer Co-Authored-By.
  **Nessun agente mergia, pusha o tocca `main`.**
- Prima della G0: `.venv/bin/python -m pip install -e .` nel venv (V8), così la welcome mostra la
  versione vera.
- **Gate** (gate-runner Haiku, poi l'orchestratore guarda gli screenshot):
  1. `pytest -q` verde (base 1383/2 più quelli di D/E, solo in crescita);
  2. `pyflakes ui glitcher scripts`: solo le segnalazioni volute (Fatti #38);
  3. harness con tutti gli scenari, exit 0, in dark e light, a `--size 1280x800` e al default, a
     `--scale 1.5`;
  4. screenshot letti con Read: almeno `main`, `laptop`, `guided` e lo scenario del WP, nei due temi;
  5. nessun file oltre 800 righe;
  6. `grep -n '\.apply(\|render_document(' ui/**/*.py`: nessun nuovo uso sul thread GUI fuori dai
     worker (le eccezioni note di `effects_menu.py` non crescono);
  7. wheel costruita e importata in un venv pulito solo se un WP aggiunge file non `.py` (G3).

### Preambolo comune per ogni agente

> Lavori su `image_glitcher` (PySide6, Python 3.10+). Prima di scrivere codice leggi per intero
> `CLAUDE.md` (vincoli 1–18), `DECISIONI.md` dalla D51 in poi, `FATTI.md` dalla #18 in poi, di questo
> piano (`execution/2026-11-01-plan-v4-wizard-intuitive-ui.md`) i §1–3 e il tuo WP, poi le skill
> della tabella del §4 (`.claude/skills/<nome>/SKILL.md`). Regole:
> - `.venv/bin/python` sempre; `glitcher/` senza Qt;
> - nessuna mutazione in place (dataclass frozen/`replace`, dict nuovi);
> - render di pipeline solo su un worker di `ui/workers.py`, verificato con `h.watch_render_threads()`;
> - colori solo via QSS/frammenti di tema o iscrizione a `ThemeManager.changed`;
> - valori numerici con `ValueSlider`, bottoni-icona con `IconButton`;
> - testo dell'utente o della rete in `PlainText`;
> - ogni widget interattivo nuovo ha un `accessibleName` ed è raggiungibile con Tab;
> - scorciatoie solo in `ui/keymap.py`; stringhe nuove del wizard in `ui/guided/strings.py`;
> - nessun file oltre 800 righe; nessuna dipendenza nuova;
> - id di effetti, parametri e categorie mai rinominati.
> Prima di toccare una funzione fai il `grep` di tutti i chiamanti. Tocca solo i file del tuo WP (se
> ti serve altro, scrivilo nel report). Guarda quello che fai: leggi con Read gli screenshot
> dell'harness prima di dichiarare finito. Report finale ≤ 40 righe: cosa hai fatto, file toccati,
> test prima/dopo, screenshot, scostamenti, cosa non hai potuto verificare, voci proposte per
> FATTI/DECISIONI. Non inventare verifiche.

---

## 7. Rischi

| # | Rischio | Dove | Mitigazione |
|---|---|---|---|
| R1 | La modalità Guidata salva un layout «tutto nascosto», e al riavvio in Avanzata non c'è più nulla | G0b, G1a | W3: un solo snapshot, `_save_layout` salva sempre quello di partenza. Check byte-a-byte in `dock_hiding` e `guided_shell`. Review Opus obbligatoria su G0b. |
| R2 | Gli scenari esistenti partono in Guidata e falliscono in massa | G0b | W11: l'harness forza Avanzata, e l'onboarding da G2c. Il numero di controlli degli scenari vecchi resta identico al gate. |
| R3 | Un agente fa un render sincrono «perché è solo una card» (vincolo 6, Fatti #10/#11) | G1b, G2a | `watch_render_threads` nei criteri di ogni scenario e gate 6 con `grep`. |
| R4 | Testi «semplici» sbagliati o col tono sbagliato: è un prodotto da vendere | G0a | Un file solo, `vocabulary.py`, letto e approvato da Paolo prima del merge di G0. |
| R5 | Cambiare il Dettaglio cambia gli effetti e sembra «un altro stile» | G0a, G1b | Lo dice la UI («Dettaglio cambia la ricetta»); la Forza invece li conserva (V4, test). Alternativa in Q3. |
| R6 | La toolbar con 3 bottoni testuali va in overflow a 1280×800 o a scala 1.5 | G2b | Criterio esplicito; in caso di overflow il testo resta solo su Surprise Me. |
| R7 | `file_io.py` (683 dopo D1, più E3) supera 800 | G1c | Criterio ≤ 760, altrimenti `ui/window/export.py`. |
| R8 | A12: in Guidata la «dopo» della preview è più forte dell'export (parametri in pixel, Fatti #17), e un utente nuovo se ne accorge dopo | G1c | Passo 4 con «Vedi a piena qualità» (Proof). La soluzione vera resta A12, di Paolo (Q8). |
| R9 | I fumetti dei suggerimenti escono dallo schermo o coprono controlli a 1280×800 | G2c | Ancorati e limitati alla geometria del dock, al massimo uno alla volta, check di geometria. |
| R10 | Due modalità raddoppiano la superficie da verificare a mano (A17 aperta da tempo) | tutto | F-auto del v3 prima della v4. Prova unica di Paolo in F-v4 se Q7 lo vuole. |
| R11 | La galleria non regge 47 + N custom con miniature a 18 MP | G2a | Miniatura dalla `_thumb_source` già ridotta (V5: 52–88 ms), cache per sorgente, worker, gap < 50 ms nei criteri. |
| R12 | Le Wave D in worktree sono state create prima di `5f3c392`: il loro diff tocca `CLAUDE.md`/`FATTI.md`/`HANDOFF.md` all'indietro | v3 D | Al merge di D va presa la versione di `main` di quei tre documenti (`git checkout main -- …` sul merge), non quella del worktree. |

---

## 8. Domande per Paolo

1. **Q1 Modalità al primo avvio.** Un utente nuovo parte in **Guidata** e tu (che hai già un layout
   salvato) in **Avanzata**. Va bene, o vuoi che tutti partano in Guidata e che la scelta poi venga
   ricordata? Raccomandazione: come proposto.
2. **Q2 Galleria degli effetti.** Popup sotto «+ Add effect», che si chiude dopo la scelta
   (raccomandato: non toglie spazio al canvas), o **pannello fisso** (una tab nuova accanto a Steps)?
3. **Q3 Le manopole del wizard.** Forza + Dettaglio + «Un'altra versione» (raccomandato: tutto esiste
   già nel core), oppure al posto di Dettaglio un **«Mescola con l'originale»** (0–100%, più intuitivo
   ma non lineare: agisce sul mix di ogni step)?
4. **Q4 Onboarding.** Bastano 3 schede d'intro + al massimo 5 fumetti una tantum (raccomandato), o
   vuoi un **tour a overlay** che evidenzia i pannelli uno per uno? Il v3 aveva escluso i coach-mark:
   con la tua richiesta di oggi li riapro solo se li vuoi davvero.
5. **Q5 Semplificare anche l'Avanzata.** Nel pannello Parameters mostro solo 1–2 parametri principali
   per effetto, con gli altri sotto «More settings» (richiudibile e ricordato)? Raccomandazione: **no**
   per ora, l'Avanzata è il tuo strumento e la Guidata copre chi è alle prime armi. Se è sì, G0a
   aggiunge `PRIMARY_PARAMS` e G2b il pannello.
6. **Q6 Lingua.** L'interfaccia è in inglese. Vuoi (a) restare in inglese (raccomandato per ora: il
   piano prepara solo le stringhe nuove), (b) tradurre in italiano solo il flusso guidato (S–M), o
   (c) avere l'app intera IT/EN (L–XL, Wave G3)? Va deciso **prima di G0a**, perché cambia la lingua
   in cui sono scritte le tagline.
7. **Q7 Prova a mano.** La prova del v3 (A17, lista in `HANDOFF.md`) la fai **prima** di partire con la
   v4, o **una volta sola** alla fine, insieme a quella del wizard? Raccomandazione: alla fine, ma con
   la QA automatica e la review del v3 fatte prima della G0.
8. **Q8 (A12) Fedeltà preview/export.** Con la Guidata un utente nuovo esporta senza passare dal
   Proof. Accetti per ora il bottone «Vedi a piena qualità» al passo 4, o A12 va decisa prima della
   v4?
9. **Q9 Chi prova da «utente nuovo».** Possiamo contare sul tuo amico (o su un'altra persona che non
   ha mai visto l'app) per la prova di F-v4? È la sola verifica che dice davvero se l'interfaccia è
   intuitiva.

---

## 9. Dopo l'esecuzione

L'orchestratore aggiorna:
- `DECISIONI.md`: W1–W12 diventano D numerate dopo quelle del v3, con i dettagli reali;
- `FATTI.md`: V1–V9 nella G0, poi le voci verificate dei report, come la misura delle miniature
  neutre di G2a e i tempi della prova dell'utente nuovo;
- `HANDOFF.md`;
- `CLAUDE.md`, con i vincoli nuovi proposti:
  - **19**: la modalità Guidata nasconde e non sostituisce. Ogni sua azione passa dagli stessi
    handler, worker e History dell'Avanzata, e non esistono funzioni esclusive della Guidata oltre al
    flusso. Il passaggio di modalità passa da `ui/window/guided.py`;
  - **20**: dock e barre si nascondono solo con `_hide_docks(reason)`/`_show_docks(reason)`
    (`ui/window/docks.py`); `_save_layout` non salva mai uno stato nascosto;
  - **21**: i nomi mostrati all'utente per categorie, mood e tagline vengono da
    `glitcher/vocabulary.py` (coperto da test); id di effetti, parametri e categorie non si
    rinominano mai;
  - **22**: ogni comando di toolbar sta anche in un menu (scenario `coherence`), e così compare nella
    palette Ctrl+K;
  - va aggiornata anche la frase sull'harness del vincolo 4 con gli scenari nuovi: `dock_hiding`,
    `guided_shell`, `guided_style`, `guided_export`, `guided`, `effect_browser`, `coherence`,
    `onboarding`, oltre a `h.new_window(mode=)` e `h.watch_render_threads()`.

Poi lancia l'app per Paolo (`python -m glitcher` con `run_in_background: true`) partendo da
settings vuoti (organizzazione di prova), così vede il primo avvio vero.
