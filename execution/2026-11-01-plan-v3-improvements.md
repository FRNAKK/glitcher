# Piano v3 — miglioramento della piattaforma: grafica/UX e nuove funzionalità

Data: 2026-11-01. Autore: Opus 5.5 (ruolo architect, solo pianificazione: nessun codice modificato).
Esecutori: agenti di `.claude/agents/` (Sonnet 5.5 per lo sviluppo, Haiku 5.5 per gate e documenti,
Opus 5.5 per orchestrazione e review), **massimo 3 in parallelo**, come nel piano v2.
Base: `main` @ `8f37812` (v0.6.0, tag `v0.6.0` locale).

**Revisione 2026-11-01 (dopo le risposte di Paolo a Q1-Q11, in fondo):** si tolgono la preview "Auto" e quella progressiva (Q3 = no). Entrano la barra strumenti verticale (Q2), i 6 effetti (Q4), l'editor di mood propri (Q9) e le scelte sRGB/EXIF (Q6/Q7). Le wave sono ripartite in modo che i file posseduti siano **disgiunti dentro ogni wave** (§4.2), e ogni agente ha le skill di progetto (`.claude/skills/`) indicate.

Fuori da questo piano per scelta di Paolo: vendita/packaging (A15) e licenze (A16).

---

## 0. Obiettivi e non-obiettivi

### Obiettivi

1. **Coerenza visiva verificabile.** Colori, tipografia e spaziature passano da token unici, il
   contrasto è controllato da un test e non lasciato all'occhio, gli stati (focus, attivo, toggle,
   vuoto, disabilitato) si distinguono tra loro, i residui che violano i vincoli 7 e 10 spariscono.
2. **Feedback e leggibilità.** L'utente vede quando l'app lavora, dove è finito un export e cosa
   fare in un pannello vuoto. Le miniature e la preview sono nitide su Retina, e gli elementi
   principali hanno nomi accessibili.
3. **Più potenza creativa senza nuovi concetti.** Si estende quello che esiste già: blend mode,
   maschere degli step, mood, animazione, palette comandi. Niente sistemi paralleli.
4. **Workflow di file da prodotto.** Clipboard, export che rispetta il profilo colore, batch che
   non sovrascrive in silenzio, CLI completa per l'uso headless, apertura di immagini grandi che
   non congela la finestra.

### Non-obiettivi (consapevoli)

- A15/A16 (vendita, installer firmato, licenze): rimandati da Paolo.
- A12 (parametri in pixel tra preview ed export): resta aperta (Q11). Nessun WP cambia l'aspetto
  degli effetti esistenti né la risoluzione della preview.
- Preview "Auto" legata al DPR e preview progressiva durante lo scrub: escluse (Q3 = no). Su
  Retina restano nitide solo le miniature (B2), che non costano render.
- **Batch parallelo**: misurato senza guadagno (§1.2, M5). Non si costruisce.
- Nuove dipendenze runtime. Export video MP4/WebM (ffmpeg): escluso (Q8 = no), restano
  GIF/WebP/sequenza PNG (D42).
- Maschere per livello e gruppi di livelli: esclusi, e non vanno pianificati come v4 (Q10 = no).
  Anche livelli di regolazione, bacchetta magica, coach-mark/tour a overlay e localizzazione IT
  restano fuori.
- Animazioni decorative: solo movimento funzionale (zoom, indicatore di lavoro), disattivabile.

---

## 1. Analisi dello stato attuale

### 1.1 Fonti lette

`CLAUDE.md` (vincoli 1–14), `DECISIONI.md` D1–D70, `FATTI.md` #1–#43,
`execution/2026-10-04-plan-v2-agents.md`, `execution/2026-10-31-qa-report.md`, `HANDOFF.md`; codice
di `ui/` e `glitcher/`. Screenshot dell'harness rifatti oggi (`main`, `panels`, dark 1600×1000 e
light 1280×800) in
`/private/tmp/claude-501/-Users-paolocante-Desktop-edu-image-glitcher/9c1e4b11-02c3-45fc-b761-ae31cb303d0a/scratchpad/v3/`.
Confronto esterno: Mosh-Pro/Photomosh (moshpro.app): modulatori di parametri (sine/noise/random/
keyframe), blend e maschere da immagine, seed, preset condivisibili, export video.

**Nota di processo:** `HANDOFF.md` è indietro. Dice "niente di questo branch è su `main`", ma
`main` contiene già il merge `aaa16f1`. Va corretto nella Wave 0 (docs-keeper).

### 1.2 Misure fatte oggi (da riportare in FATTI.md come #44–#50)

| # | Misura (2026-11-01, MacBook arm64, Python 3.14) |
|---|---|
| M1 | `.venv/bin/python -m pytest -q` → **1064 passed, 2 skipped in 1.31 s**. |
| M2 | `load_image` sincrono sul thread UI (`ui/window/file_io.py:69-99`): `panorama.png` 5184×3456 **273 ms**, `luna.png` 5120×2880 **117 ms**, più i ~68 ms di downscale per livello (Fatti #40). Un HEIC da 48 MP dura di più (non misurato). |
| M3 | Preview di una pipeline `pixel_sort+rgb_shift+vhs_tape+jpeg_decay` su `panorama.png` ridotta: lato 1024 **62 ms**, lato 2048 **248 ms** (×4). A piena risoluzione (18 MP) **2.19 s**. |
| M4 | Contrasto WCAG dei token: **light** `muted` su `bg` **4.47**, su `surface_alt` **4.16**, quindi sotto il 4.5 AA per il testo normale (e `muted-sm` è a 11 px). `border` su `surface`: **1.25** in dark e **1.39** in light, sotto il 3:1 richiesto per il bordo di un campo (WCAG 1.4.11): i bordi di `ValueSlider` e dei `QLineEdit` si vedono appena. In dark tutto il testo è ≥ 5.28. |
| M5 | Batch di 4 × 18 MP con la pipeline di M3: sequenziale **6.29 s**, `ThreadPoolExecutor(4)` **6.57 s**. In una seconda corsa, sequenziale **7.42 s** e `ProcessPoolExecutor(4)` **7.50 s** (8 CPU). **Nessun guadagno** dal parallelismo su questa macchina. |
| M6 | `save_image` (`ui/image_io.py:21-34`) non scrive né ICC né EXIF, e `load_image` (`:14-18`) scarta il profilo. Una foto iPhone in Display P3 viene mostrata e salvata come se fosse sRGB, quindi con colori desaturati (dedotto dal codice, da verificare in F3 con un profilo P3 reale). |
| M7 | Le miniature non tengono conto del DPR. `THUMB_MAX_SIDE = 48` (`ui/window/constants.py:6`) contro icone da 32 px (`ui/layers_panel.py:35`) o 28 px (`ui/window/build.py:44`), create con `QPixmap.fromImage` senza `setDevicePixelRatio` (`ui/window/preview.py:224`, `ui/layers_panel.py:224-237`). La preview usa `editing/preview_max_side` = 1024 indipendentemente dal DPR: su Retina, in modalità Fit, il canvas viene ingrandito. |

### 1.3 Grafica/UX — cosa manca o è debole

| Area | Evidenza (file:riga) | Problema |
|---|---|---|
| Token | `ui/theme.py:62-510`: font-size letterali 11/12/13/14/24 px. Spaziature nei layout: 2/4/6/8/10/12/18 (`grep setSpacing/setContentsMargins`) | Nessuna scala tipografica né di spaziatura. Ogni widget nuovo inventa i suoi numeri. |
| Contrasto | M4 | In light il testo muted è sotto AA, e i bordi dei campi sono quasi invisibili in entrambi i temi. |
| Stati | `ui/theme.py:189-194`: `QToolButton:checked` identico per strumento attivo e toggle (Show Guides). Screenshot `main_loaded`: Pan e Guides hanno lo stesso riquadro accent | Non si capisce cosa sia lo strumento attivo e cosa un'opzione accesa. |
| Focus | `ui/theme.py:236` `QListWidget { outline: none }`. Mancano le regole `:focus` per `QToolButton`, `QCheckBox`, `QTabBar::tab` | Da tastiera il focus non si vede (fa eccezione solo la History, `:253`). |
| Checkbox delle liste | `ui/theme.py:302-312` stila solo `QCheckBox::indicator`. Screenshot dark: le voci di Layers/Steps mostrano una "✓" nuda, in light c'è la casella | Lo stesso controllo ha un aspetto diverso tra i due temi. |
| Vincolo 10 residuo | `QSpinBox` in `ui/export_options_dialog.py:69,75`, `ui/animate_dialog.py:68-90`, `ui/text_layer_dialog.py:49`, seed in `ui/window/build.py:493`. Dado del seed come `QPushButton` + `_icon_buttons` (`build.py:496-500`, `main_window.py:114`, `menus.py:376`) | Restano due idiomi per i valori numerici e un meccanismo di icone legacy. |
| Vincolo 7 residuo | `ui/variants_dialog.py:40-44` (`setStyleSheet` con il colore del tema interpolato), `ui/window/tools.py:213-217` (`palette(mid)` di Qt, non del tema) | Il colore resta congelato se il tema cambia, e il bordo dello swatch è fuori palette. |
| Toolbar | `ui/window/menus.py:278-330`: ~30 icone su una riga sola (file, storia, 13 strumenti, toggle, effetti, export, tema) con lo swatch colore in mezzo | Gerarchia piatta: strumenti, comandi e toggle sono mescolati. |
| Stati vuoti | Screenshot `main_empty`/`panels_restored`: con la welcome aperta il form Layers (Blend/Opacity/W·H/Angle) sembra attivo. La lista Steps vuota non ha nessun suggerimento, Parameters dice solo "Select a step". "0 effect(s) active" nella status bar | Il primo minuto d'uso non indica cosa fare dopo. |
| Mix & Mask | `ui/param_widgets.py:165` più lo stretch: a 1600×1000 la sezione è ancorata in fondo, ~650 px sotto i parametri | La sezione si scopre poco ed è lontana dal contesto. |
| Feedback | `ui/window/file_io.py:160-162`: "Saved X" solo nella status bar. Il render mostra "Rendering…" + cursore busy (D25), niente sul canvas | Dopo un export non c'è "Mostra nella cartella". Il lavoro in corso si vede solo nella status bar. |
| Accessibilità | `setAccessibleName`: 1 uso in tutto `ui/` (`welcome_panel.py:149`). `IconButton` (`ui/icons.py:111-121`) ha solo il tooltip, `ValueSlider` (`ui/value_slider.py`) non espone né nome né valore | Con VoiceOver un bottone-icona è solo "pulsante" e un parametro è muto. |
| Retina | M7. `ui/welcome_panel.py:41-42`: logo con DPR fisso a 2 | Miniature sfocate e preview ingrandita su Retina. |
| Animazioni | 0 usi di `QPropertyAnimation`/`QVariantAnimation` | Zoom a scatti e nessuna transizione. Va bene la sobrietà, ma lo zoom di Fit/1:1 disorienta. |
| Onboarding | `ui/welcome_panel.py`: Open/Project/Explore + Recent, nessuna immagine d'esempio. "Getting Started" è un dialog di testo (`menus.py:216`) | Senza un'immagine propria o senza rete non si può provare nulla. |
| Dimensione file | `ui/preview.py` **781** righe; `file_io.py` 581, `theme.py` 575, `tools.py` 569, `build.py` 567 | Ogni WP che tocca `preview.py` sfora le 800 righe: va diviso prima (R0). |

### 1.4 Funzionalità — cosa manca o è debole

| Area | Evidenza | Opportunità |
|---|---|---|
| Blend dei livelli | `glitcher/canvas.py:43-80`: 8 modi (normal, multiply, screen, add, subtract, difference, darken, lighten) | Mancano overlay, soft/hard light, color dodge/burn, exclusion, hue/saturation/color/luminosity, cioè quelli che un utente Photoshop cerca per primi. |
| Blend dello step | `glitcher/mask.py:295` `apply_mix`: solo mix lineare | Uno step in "difference" o "screen" sul proprio input è un effetto glitch classico, e oggi richiede di duplicare il livello. |
| Maschere | `glitcher/mask.py:27`: none/rect/radial/linear/painted | Manca la maschera per luminanza ("glitcha solo le alte luci"): è la tecnica di base del pixel sorting, e oggi esiste solo dentro `pixel_sort`. |
| Clipboard | 0 usi di `QClipboard` per le immagini (solo testo: `steps.py:258`, `explorer/detail.py`) | Incolla screenshot/immagine come livello e Copia unito sono flussi standard di ogni editor. |
| Colore/metadati | M6 | Export fedele al colore per le foto iPhone (che sono il caso d'uso dell'amico di Paolo, D9). |
| Batch | `ui/batch.py:46-48` `output_path` + `:95-100`: **sovrascrive in silenzio** un file esistente. Solo selezione di file, niente cartella o ricorsione | Rischio di perdita dati, e un flusso scomodo su cartelle grandi. |
| CLI | `glitcher/cli.py:23-88`: `gui/apply/batch/animate/render`. Mancano `--quality`/`--max-side` su apply/batch, la generazione da mood, l'elenco degli effetti e N varianti | La CLI headless (D-base del prodotto) non permette di scoprire gli effetti né di generare. |
| Mood | `glitcher/mood.py:209` `generate_pipeline`: l'intensità è fissa per mood | Manca un controllo "più leggero/più forte" senza cambiare mood. |
| Animazione | `glitcher/animate.py`: `reseed` oppure sweep lineare di **un** parametro | Mosh-Pro ha modulatori multipli (sine/noise/random). Qui serve un modello a tracce. |
| Palette comandi | `ui/command_palette.py:1`: "add an effect" soltanto | Nelle app pro Ctrl+K cerca anche i comandi. Qui il costo è basso, perché le `QAction` esistono già. |
| Confronto | `ui/preview.py:268-304`: Compare con split verticale trascinabile. Compare/Proof senza scorciatoia (`ui/keymap.py`) | Manca un "tieni premuto per vedere l'originale", il gesto più rapido di prima/dopo. |
| Apertura | M2 | Le foto grandi congelano la finestra per 0.3–1+ s. |
| Effetti | 41 effetti. "Generative & Painterly" ne ha solo 3. Mancano gradient map/duotone, halftone, interlacciato, neon sui contorni, eco "audio" sui byte, subsampling di croma | Lacune riconoscibili dell'estetica glitch (lista per Q4). |

---

## 2. Decisioni proposte da questo piano (numerate al merge, a partire da D71)

Vanno riportate in `DECISIONI.md` **quando il WP viene mergiato**, con i dettagli reali. Quelle
che dipendono da una risposta di Paolo sono segnate (→ Qn).

- **P1 Token di design.** Nuovo modulo `ui/theme_tokens.py` **senza Qt**: `Palette`, `DARK`,
  `LIGHT`, scala tipografica `TYPE` (11/13/15/20/24 px, i valori già in uso, normalizzati),
  spaziature `SPACE` (4/8/12/16/24). La QSS e ogni layout nuovo usano i token. Due test fanno
  rispettare il contrasto: testo ≥ 4.5 e `border_strong` ≥ 3.0 su `surface`/`bg`, in entrambi i
  temi. `ui/theme.py` tiene solo `build_stylesheet` e `ThemeManager`.
- **P2 Tema di sistema.** Nuovo setting `ui/follow_system_theme` (bool, default False: D10 resta
  "dark di default"). Se è vero, `ThemeManager` segue `QGuiApplication.styleHints().colorScheme`
  e ascolta `colorSchemeChanged`. La chiave `ui/dark_theme` non cambia.
- **P3 Blend unico.** `glitcher/blend.py` diventa l'unica fonte delle funzioni di blend (W3C
  compositing). `glitcher/canvas.py` lo importa e ri-esporta `BLEND_MODES`, così `serialize.py` e
  `layers_panel.py` non cambiano. Serve un modulo a parte perché `canvas → pipeline → mask`: `mask`
  non può importare `canvas` senza un ciclo.
- **P4 Blend dello step dentro la maschera.** Il blend di uno step è la chiave `blend` del dict
  `PipelineStep.mask` (nuovo `EnumParam` in `MASK_PARAMS`), non un campo nuovo di `PipelineStep`.
  Così riusa il merge tollerante di `serialize.py` e il `ParamPanel` di Mix & Mask. `is_neutral`
  richiede anche `blend == "normal"`: il fast-path resta identico per ogni preset esistente.
- **P5 Maschera per luminanza.** `shape = "luma"` con `luma_low`/`luma_high` (frazioni 0–1,
  `intensity="none"`), calcolata sull'**input dello step**, non sul livello originale.
  `mask_overlay_geometry` restituisce `None` (non c'è una geometria da disegnare).
- **P6 Batch mai distruttivo.** Di default `output_path` sceglie un nome libero (`_1`, `_2`…).
  Sovrascrivere va chiesto esplicitamente (`--overwrite` nella CLI, checkbox nel dialog).
- **P7 Niente batch parallelo** finché una nuova misura non mostra un guadagno (M5).
- **P8 Colore e metadati** (Q6 e Q7 = sì, decise da Paolo). All'apertura ogni immagine con un ICC
  non sRGB viene convertita in sRGB con `PIL.ImageCms` (già incluso in Pillow), in un punto solo
  (`ui/image_io.load_image`, che serve GUI, CLI e batch). L'export incorpora il profilo sRGB.
  L'EXIF (data, fotocamera, **GPS**) **non** viene copiato di default; il setting
  `export/keep_metadata` (default False) lo conserva, togliendo l'orientamento che
  `exif_transpose` ha già applicato. Effetto collaterale accettato: un progetto che punta a un
  file P3 si riapre con i pixel convertiti, va scritto nel changelog.
- **P9 Clipboard.** Edit ▸ Paste (Ctrl+V) crea un nuovo livello, o un nuovo documento se non ce
  n'è uno aperto. Accetta immagini e URL di file, riusando `_image_paths_from_mime`. Edit ▸ Copy
  Merged (Ctrl+Shift+C) renderizza a piena risoluzione **su un worker** (vincolo 6) e mette la
  `QImage` nella clipboard dallo slot.
- **P10 Apertura asincrona.** `OpenImageWorker` (decodifica + downscale) in `ui/workers.py`.
  `_load_path`/`_import_layer` accettano un callback di completamento, che serve al chiamante
  dell'explorer (`ui/window/explorer.py:210-213`, che oggi confronta gli id dei livelli subito
  dopo la chiamata sincrona).
- **P11 Palette comandi.** Ctrl+K cerca effetti **e** `QAction` abilitate (con la scorciatoia
  mostrata). Nessun registro nuovo: le azioni si leggono con `findChildren(QAction)`, come fa già
  l'help delle scorciatoie (`menus.py:222`).
- **P12 Intensità del mood.** `generate_pipeline(..., intensity=None)` sovrascrive il range del
  mood. La ricetta diventa `mood:seed[:lo-hi]` ed è retrocompatibile: senza il terzo campo si
  comporta come oggi.
- **P13 Retina** (Q3 = no per la preview): solo le miniature (livelli, step, custom effects, menu
  effetti, popup) vengono generate a `lato × devicePixelRatio` con `setDevicePixelRatio`.
  `editing/preview_max_side` non cambia.
- **P14 Movimento.** Solo zoom animato (≤ 150 ms) e comparsa ritardata dell'indicatore di lavoro.
  Il setting `ui/reduce_motion` li disattiva.
- **P15 Tracce di animazione.** `AnimationSpec` passa da "un parametro" a una lista di tracce
  `(step, param, forma d'onda, da, a, cicli)`. Le specifiche vecchie si convertono in una traccia
  lineare (compatibilità CLI `--param/--from/--to`).
- **P16 Due barre (Q2).** `self._toolbar` (in alto: soli comandi) e `self._tools_toolbar`
  (verticale a sinistra, `Qt.LeftToolBarArea`, objectName `toolsToolbar`: soli strumenti di
  `TOOL_SPECS` + swatch primo piano/sfondo). `ToolSpec` riceve un campo `group` (navigate /
  select / paint) e la barra mette un separatore a ogni cambio di gruppo. Ogni codice che
  nasconde o disabilita "la toolbar" (Tab, explorer) tratta entrambe. `WINDOW_STATE_KEY`
  passa a `ui/window_state_v7`, come in D51/D68.
- **P17 Mood personali (Q9).** Il modulo `glitcher/user_moods.py`, senza Qt, persiste in
  `~/.image_glitcher/moods/<id>.json` (`base_dir` iniettabile, JSON illeggibili saltati con log
  come D53), con lo stesso schema di `custom_effects.py` (D14). I mood utente hanno id
  `user_<id>` e non mutano mai `MOODS`: `all_moods(user)` restituisce un dict nuovo, e
  `generate_pipeline(..., moods=None)` lo riceve. Regole:
  - `0 ≤ lo ≤ hi ≤ 1`;
  - pesi finiti ≥ 0, almeno uno > 0;
  - solo effetti **built-in** (i custom restano esclusi dai mood, coerente con D14); un effetto
    sconosciuto al caricamento si salta con log, senza errore;
  - `step_range` con `1 ≤ min ≤ max ≤ 8`, e `max` limitato al numero di effetti con peso > 0;
  - il range d'intensità entra in `randomize_values` esattamente come per i mood built-in, quindi
    rispetta `Param.intensity` (normal/inverted/none, vincolo 3); l'editor non decide mai la
    direzione di un parametro;
  - l'override d'intensità di P12 si applica sopra al range del mood utente.
  Una ricetta `user_<id>:seed` funziona solo dove esiste quel mood (errore chiaro altrove). La CLI
  carica i mood utente in `main()`, come `register_all_custom_effects`. I mood built-in sono in
  sola lettura: si duplicano come mood utente.
- **P18 Immagine d'esempio (Q5).** Procedurale e deterministica (`glitcher/sample.py`): niente
  licenze né asset nella wheel. Se Paolo preferisce una foto CC0 si cambia solo SM.

---

## 3. Work package (ordinati per valore/costo)

Legenda: valore H/M/L, costo S (≤ ½ giornata agente), M (~1 giornata), L (> 1 giornata).

Skill di progetto (`.claude/skills/`): **TQ** = `qt-theming-qss`, **TW** = `qt-threading-workers`,
**VQ** = `visual-qa-harness`, **GE** = `glitch-effect-authoring`, **UD** = `pyqt6-ui-designer`
(solo per i token di A1). Ogni agente le carica prima di scrivere codice.

| Rank | WP | Asse | Valore | Costo | Agente + skill | Wave |
|---|---|---|---|---|---|---|
| 0 | R0 Split di `ui/preview.py` + FATTI M1-M7 | infra | abilitante | S | orchestratore Opus (+ docs-keeper Haiku) | 0 |
| 1 | A1 Token, contrasto, focus, tema di sistema | UX | H | M | ui-dev Sonnet · TQ, UD, VQ | A |
| 2 | A2 Blend mode + blend dello step + maschera luma | feat | H | M | effect-dev Sonnet · GE | A |
| 3 | A3 CLI completa + batch non distruttivo | feat | H | S-M | effect-dev Sonnet · GE | A |
| 4 | B1 Barra strumenti verticale + toolbar comandi (Q2) | UX | H | M-L | ui-dev Sonnet · TQ, VQ | B |
| 5 | B2 Stati vuoti + miniature Retina | UX | M-H | M | ui-dev Sonnet · TQ, TW, VQ | B |
| 6 | B3 Sei effetti nuovi (Q4) | feat | H | L | effect-dev Sonnet · GE | B |
| 7 | C1 Mood: core dei mood personali + intensità + seed | feat | H | M | effect-dev Sonnet · GE, TQ | C |
| 8 | C2 Export fedele (sRGB, EXIF) + toast | feat+UX | H | M | ui-dev Sonnet · TW, TQ, VQ | C |
| 9 | C3 Prima/dopo, zoom animato, indicatore di lavoro | UX | M | M | ui-dev Sonnet · TQ, TW, VQ | C |
| 10 | D1 Apertura asincrona | perf | M | M | ui-dev Sonnet · TW, VQ | D |
| 11 | D2 Clipboard + palette comandi | feat | H | S-M | ui-dev Sonnet · TW, VQ | D |
| 12 | D3 Editor dei mood personali (UI, Q9) | feat | H | M | ui-dev Sonnet · TQ, TW, VQ | D |
| 13 | E1 Tracce di animazione (modulatori) | feat | M | M-L | effect-dev Sonnet · GE, TW | E |
| 14 | E2 Coerenza dei vincoli 7/10 + accessibilità | UX | M | M | ui-dev Sonnet · TQ, VQ | E |
| 15 | E3 Immagine d'esempio (Q5) | UX | M | S | effect-dev Sonnet · GE, VQ | E |
| — | QA visivo finale | verifica | — | M | ui-qa Sonnet · VQ (solo report) | F |
| — | Review pre-merge | verifica | — | M | deep-reviewer Opus | F |

Dopo ogni merge un gate-runner (Haiku) esegue il gate del §5.

---

### R0 — Split di `ui/preview.py` + FATTI (Wave 0, orchestratore)

**Possiede**: `ui/preview.py`, `ui/preview_overlays.py` (nuovo), `FATTI.md` (#44–#50 dal §1.2).
`HANDOFF.md` è già stato corretto da Paolo/coordinatore: non si tocca.
**Non toccare**: tutto il resto.

1. Spostamento letterale (stessa tecnica di D55, via AST e non a mano) dei metodi di disegno
   overlay/compare/proof/checker di `PreviewLabel` in un mixin `PreviewOverlaysMixin` dentro
   `ui/preview_overlays.py`. API pubblica invariata.
2. Aggiungere le misure M1–M7 a `FATTI.md`.

**Accettazione**: metodi prima e dopo identici a livello `ast.unparse` (script come in Fatti #22).
`ui/preview.py` ≤ 500 righe. `pytest -q` invariato (1064/2). Harness `main zoom transform selection`
con exit 0.

---

### A1 — Token, contrasto, focus, tema di sistema (Wave A)

**Possiede**: `ui/theme.py`, `ui/theme_tokens.py` (nuovo), `tests/test_theme_tokens.py` (nuovo),
in `ui/settings.py` **solo** le righe `ui/follow_system_theme` e `ui/reduce_motion` (sezione
Interface), `scripts/ui_scenarios/theme.py` (nuovo).
**Non toccare**: `ui/window/**`, `ui/icons.py`, `glitcher/**`.

1. `ui/theme_tokens.py` (P1). Token nuovi: `border_strong` (≥ 3:1 su `surface` e `bg`) per i
   bordi dei campi, `focus` (alias di `accent`), `selection_tint`. In light `muted` va corretto
   fino a ≥ 4.5 su `bg`, `surface` e `surface_alt` (oggi 4.47/4.83/4.16, M4), con il minimo
   cambio di tinta.
2. QSS: i font-size e i padding passano dai token. `QLineEdit/QComboBox/QSpinBox` usano
   `border_strong`. Nuove regole `:focus` per `QToolButton`, `QCheckBox`, `QTabBar::tab` e
   `QListWidget` (togliere `outline: none` o sostituirlo con un bordo di focus).
   `QListView::indicator`/`QListWidget::indicator` stilati come `QCheckBox::indicator` in
   entrambi i temi. Nuova classe `QToolButton[class="toggle"]:checked` (sottolineatura accent,
   senza riempimento) distinta da `:checked` (strumento: riempimento `selection_tint` + bordo).
   **B1 applica la classe ai bottoni**, A1 scrive solo la regola.
3. `ValueSlider` legge `border_strong` (una riga in `ui/value_slider.py`: questa è l'unica
   eccezione ammessa a "non toccare" e va dichiarata nel report).
4. P2: `ThemeManager` segue il sistema se il setting è attivo, e si aggiorna dal vivo.
5. Test (senza Qt): contrasto di ogni coppia testo/sfondo e `border_strong`/sfondo nei due temi,
   nessun font-size letterale nella QSS al di fuori dei token (regex su `build_stylesheet`).

**Accettazione**: `pytest` verde con i nuovi test di contrasto. Scenario `theme`: in entrambi i
temi la checkbox delle liste è visibile e il focus via Tab è visibile su toolbar, liste, tab e
`ValueSlider` (screenshot). Cambiando `follow_system_theme` il tema si allinea (verificato da
script, simulando lo schema). `ui/theme.py` ≤ 600 righe.

---

### A2 — Blend mode, blend dello step, maschera luma (Wave A)

**Possiede**: `glitcher/blend.py` (nuovo), `glitcher/canvas.py` (solo le funzioni `_blend_*`, che
si spostano, e l'import), `glitcher/mask.py`, `tests/test_blend.py` (nuovo), `tests/test_mask.py`,
`scripts/ui_scenarios/blend.py` (nuovo). Il testo README dei blend va nel report: README è di A3.
**Non toccare**: `glitcher/serialize.py` (non deve servire: se serve, va scritto nel report),
`ui/**` (i combo si popolano da `BLEND_MODES` e da `MASK_PARAMS`).

1. P3: spostare gli 8 modi, aggiungere overlay, soft_light, hard_light, color_dodge, color_burn,
   exclusion, hue, saturation, color, luminosity (formule W3C "Compositing and Blending Level 1",
   vettorizzate, float32, senza loop per pixel).
2. P4: `EnumParam("blend", "Blend", tuple(BLEND_MODES), "normal", help=...)` in `MASK_PARAMS`.
   `apply_mix` calcola `blend(original, result)`, poi applica mix e maschera come oggi.
3. P5: `"luma"` in `MASK_SHAPES` più due `FloatParam` (`intensity="none"`, `help=`). La maschera
   viene da `0.2126R + 0.7152G + 0.0722B` dell'input con smoothstep su `feather`.
4. Misura: composito di 6 livelli a preview 1024 con modi hue/luminosity contro normal (Fatti #13
   dice 29 ms di composito per livello). Il valore va nel report.

**Accettazione**: test con valori di riferimento W3C su coppie di pixel note per ogni modo. Un
preset/progetto esistente renderizza **byte-identico** prima e dopo (test su
`tests/fixtures`). `apply_mix` con mask di default ritorna l'oggetto `result` stesso (`is`).
Maschera luma monotona (alzando `luma_low` scende l'area). Vincolo 3 e
`test_effect_and_params_are_documented` verdi. Scenario `blend`: livello in overlay e step in
difference con maschera luma, screenshot in entrambi i temi. Combo Blend del pannello Layers con
18 voci leggibile a 1280×800.

---

### A3 — CLI completa + batch non distruttivo (Wave A)

**Possiede**: `glitcher/cli.py`, `ui/batch.py`, `tests/test_cli.py`, `tests/test_batch.py`,
README (sezione CLI).
**Non toccare**: `ui/window/**`, `ui/export_options_dialog.py` (la checkbox "Overwrite" la
aggiunge C2: va descritta nel report).

1. P6: `unique_output_path(dest)` puro. `export_batch(..., overwrite=False)`.
2. Sottocomandi e opzioni nuovi: `list-effects [--json] [--category]`, `describe <effect>`
   (parametri, range, default, help, intensity), `generate SRC DEST --mood M --seed N
   [--intensity LO-HI] [--save-preset P]` (dipende da C1 solo per `--intensity`: se C1 non è
   ancora mergiato, il flag resta fuori con un TODO nel report), `variations SRC OUTDIR --preset P
   --count N` (reseed: riusa la logica di `glitcher/animate.py`, senza duplicarla). Su
   `apply`/`batch`: `--quality`, `--max-side`, `--overwrite`. Su `batch`: `--recursive` quando
   l'argomento è una cartella.
3. Exit code coerenti (0 ok, 1 errori parziali, 2 argomenti invalidi) e messaggi d'errore su
   stderr senza traceback.

**Accettazione**: test per ogni sottocomando, con `tmp_path` e nessuna rete. Un batch su una
cartella con un file già presente produce `_1` e non tocca l'originale (confronto mtime +
hash). `glitcher describe pixel_sort` elenca ogni param con il suo help. `glitcher --help` e i
sottocomandi documentati nel README. `pytest` verde, ancora in ~1–2 s.

---

### B1 — Barra strumenti verticale + toolbar comandi (Wave B, Q2)

**Possiede**: `ui/window/menus.py` (`_build_toolbar`, che ora costruisce entrambe le barre),
`ui/tools/__init__.py` (campo `ToolSpec.group`), `ui/window/tools.py` (swatch → widget
primo piano/sfondo), `ui/color_swatch.py` (nuovo), `ui/window/shortcuts.py` (`_toggle_panels`),
`ui/window/explorer.py` (riga 135: disabilita entrambe), `ui/window/docks.py`
(`WINDOW_STATE_KEY` v7 + layout di default), `ui/theme.py` (regole `QToolBar#toolsToolbar` e
`QToolButton[class="toggle"]:checked`, se A1 non le ha già messe), `ui/icons.py` +
`ui/assets/icons/phosphor/**` (solo icone nuove, es. `arrows-left-right` per lo scambio colori),
scenari `scripts/ui_scenarios/{toolbar (nuovo), keys, panels, docks, explorer}.py`.
**Non toccare**: `ui/window/build.py`, `ui/main_window.py`, `ui/window/preview.py`,
`ui/param_widgets.py`, `ui/layers_panel.py`, `ui/welcome_panel.py`, `glitcher/**`.

1. P16. Barra verticale a sinistra con i `TOOL_SPECS` visibili (`toolbar=True`), raggruppati da
   `group` con separatori: navigate (Pan, Zoom, Move), select (Marquee, Ellipse, Lasso), paint
   (Brush, Eraser, Fill, Picker, Text). Bottoni quadrati da 36 px con icone da 20 px e lo
   strumento attivo in `fill` accent (D58). Tooltip con nome e scorciatoia (già generati da
   `_finalize_action_tips`, va verificato).
2. In fondo alla barra lo swatch primo piano/sfondo (due quadrati sovrapposti stile Photoshop):
   clic sul primo piano o sullo sfondo apre `QColorDialog`, due mini-bottoni per scambio (X) e
   default (D). Colori disegnati a mano: il bordo viene da token e il widget si iscrive a
   `ThemeManager.changed` (vincolo 7).
3. Toolbar in alto con i soli comandi: File | Storia | Vista (Guides, Compare, Proof con
   `class="toggle"`) | Effetti (Add, Generate, Surprise, Keep) | Export (Animate, Batch) |
   spacer | Tema. `add_effect_action` resta qui (`steps.py:66` usa
   `self._toolbar.widgetForAction`).
4. `_toggle_panels` e lo stato explorer coprono `_tools_toolbar`. Il layout di default è
   barra a sinistra e dock come D51, con bump di `WINDOW_STATE_KEY` e commento. La barra
   verticale si può spostare o rendere flottante (`saveState` la ricorda).
5. `CLAUDE.md` non si tocca: i vincoli nuovi li scrive l'orchestratore (§8).

**Accettazione**: scenario `toolbar` in entrambi i temi e a 1280×800, 1600×1000 e scala 1.5:
- tutti i `TOOL_SPECS` con `toolbar=True` sono nella barra verticale e nessuno sta in quella in
  alto;
- nessun bottone della barra verticale è tagliato a 1280×800 (geometria dentro la barra);
- lo strumento attivo è distinguibile dal toggle Guides (screenshot);
- lo swatch cambia colore con X/D.

Scenari `keys` (V/E/B/H… invariati), `panels` (Tab nasconde dock **e due** toolbar), `docks`
(restart con v7) ed `explorer` (entrambe disabilitate sotto la pagina) verdi. Scenario `laptop`
verde: la larghezza del canvas a 1280×800 può scendere al massimo della larghezza della barra,
~44 px.

---

### B2 — Stati vuoti + miniature Retina (Wave B)

**Possiede**: `ui/layers_panel.py`, `ui/param_widgets.py`, `ui/window/build.py` (**solo**
`_build_steps_section`), `ui/window/preview.py` (`_on_preview_rendered`: icone e plurale di
"effect(s)" a `:235`), `ui/window/layers.py` (`:88` downscale di `_thumb_source`),
`ui/window/constants.py`, `ui/effects_menu.py`, `ui/effect_preview_popup.py`,
`ui/custom_effects_panel.py`, `ui/welcome_panel.py` (logo), scenari
`scripts/ui_scenarios/{empty (nuovo), laptop}.py`.
**Non toccare**: i file di B1, `ui/workers.py` (il lato delle miniature passa già come parametro
`layer_thumb_max_side`), `ui/settings.py`.

1. Stati vuoti. Senza documento il form di Layers è disabilitato. La lista Steps vuota mostra un
   placeholder muted da token ("No effects yet · + Add effect, or Mood ▸ Generate"). Parameters
   senza step dà un suggerimento con un'azione cliccabile. Il plurale è vero ("1 effect active").
2. Mix & Mask subito sotto i parametri.
3. P13: miniature a `lato × devicePixelRatioF()` della finestra (calcolato nel thread GUI e
   passato come numero al worker), con `setDevicePixelRatio`. Righe dei livelli a 40 px. Logo
   della welcome con il DPR reale.

**Accettazione**: scenario `empty` (form di Layers disabilitato senza documento, placeholder
visibile, screenshot in entrambi i temi). Con `--scale 2` le pixmap delle miniature hanno DPR 2
e una larghezza fisica doppia di quella logica. `laptop` verde (Fatti #43). Mix & Mask a ≤ 40 px
dall'ultimo parametro.

---

### B3 — Sei effetti nuovi (Wave B, Q4 = tutti)

**Possiede**: `glitcher/effects/{gradient_map,halftone,interlace,neon_edges,byte_echo,chroma_subsample}.py`
(nuovi), `glitcher/effects/__init__.py`, `glitcher/mood.py` (**solo** i pesi in `MOODS`),
`tests/test_new_effects_4.py` (nuovo), `README.md` (elenco effetti).
**Non toccare**: `glitcher/mask.py`, `glitcher/blend.py` (A2 è mergiato: si usano, non si
cambiano), `ui/**`.

Effetti (categoria):
- `gradient_map` (Color & Tone): duotone/tritone, colori come `EnumParam` di palette predefinite
  più un mix.
- `halftone` (Generative & Painterly): punti CMYK su griglie ruotate, `cell` in frazione del lato
  (lezione D34).
- `interlace` (Analog & Broadcast): righe pari/dispari sfasate, field-drop con seed.
- `neon_edges` (Generative & Painterly): Sobel + glow + colore, che rinforza la categoria più
  povera (3 effetti).
- `byte_echo` (Corruption & Compression): ritardo con feedback sul flusso di byte, cioè l'"eco
  audio" del databending, con seed.
- `chroma_subsample` (Corruption & Compression): smear di croma 4:2:0/4:1:1 a blocchi in YCbCr.

Per ciascuno valgono le regole della skill GE:
- `description` e `help` su ogni param, `intensity` corretto (vincolo 3), `category`;
- un `seed` se c'è casualità (per `reseed` in animazione);
- pesi in almeno un mood;
- profilazione su 8K sintetico (regola 5) e diff ai default su `img_test/panorama.png` e
  `sample.png` (regola 7);
- nessun loop Python per pixel.

**Accettazione**: `test_effect_and_params_are_documented` e `test_effect_has_a_known_category`
verdi. Test di forma/dtype, determinismo col seed e varianti di parametro che cambiano l'output.
Tabella dei tempi a 8K e del diff medio nel report (voce FATTI). Nessun effetto con diff medio
< 3 ai default (D34). 47 effetti registrati.

---

### C1 — Mood: core dei mood personali + intensità + seed (Wave C, Q9 parte 1)

**Possiede**: `glitcher/user_moods.py` (nuovo), `glitcher/mood.py` (`Mood.step_range`,
`all_moods`, `generate_pipeline`, `format_recipe`, `parse_recipe`), `glitcher/cli.py` (`generate`:
`--intensity` lasciato TODO da A3, mood utente), `ui/window/build.py` (**solo**
`_build_mood_section`), `ui/window/steps.py` (`_on_generate_pipeline`, `_on_recipe_submitted`,
`_on_new_seed`, `_reroll_unlocked`, `_on_surprise_me`), `tests/test_mood.py`,
`tests/test_user_moods.py` (nuovo), `scripts/ui_scenarios/mood.py` (nuovo).
**Non toccare**: `ui/main_window.py`, `ui/window/menus.py` (lì resta il dict `_icon_buttons`,
ormai vuoto: lo rimuove E2).

1. P17, parte core. `UserMoodDef` frozen, `list/load/save/delete_user_mood(base_dir=...)`,
   validazione con le regole di P17 (errori tipizzati in `save`, salto con log in `list`),
   `all_moods`. `Mood` riceve `step_range` con default `(MIN_STEPS, MAX_STEPS)`, quindi è
   retrocompatibile.
2. P12: "Intensity" (`ValueSlider` 0–100% + "Auto" = range del mood) e ricetta
   `mood:seed[:lo-hi]`.
3. Pannello Mood: combo con built-in, separatore e mood utente (ricaricati da disco ad ogni
   apertura del combo o dopo un salvataggio). Seed come `ValueSlider` intero, dado come
   `IconButton`. Lo spazio per i bottoni New/Edit/Delete resta riservato a D3, nessun dialog qui.

**Accettazione**: stesso `(mood, seed)` senza intensità → pipeline identica a oggi (regressione
sulle ricette note). Mood utente salvato e riletto uguale. JSON corrotto saltato. Pesi tutti a
0, `lo > hi`, effetto custom nei pesi → rifiutati con un messaggio chiaro. Intensità bassa → media
dei parametri `normal` più bassa su 50 seed (test deterministico). `glitcher generate --mood
user_x` funziona con un `base_dir` di test. Scenario `mood`: combo con un mood utente, Generate
con quello (screenshot).

---

### C2 — Export fedele (sRGB, EXIF) + toast (Wave C, Q6/Q7)

**Possiede**: `ui/image_io.py`, `ui/export_options.py`, `ui/export_options_dialog.py`
(checkbox Overwrite/Keep metadata + `QSpinBox` → `ValueSlider`), `ui/window/file_io.py`
(`_on_save_succeeded`, `_on_batch_succeeded`, `_on_batch_export`,
`_on_animation_succeeded`), `ui/status_toast.py` (nuovo), `ui/main_window.py` (creazione del
toast nella status bar), `ui/settings.py` (`export/keep_metadata`), `tests/test_image_io.py`,
`tests/test_export_options.py`, `scripts/ui_scenarios/feedback.py` (nuovo).
**Non toccare**: `ui/batch.py` (si usa `overwrite=` di A3), `ui/window/preview.py` (C3).

1. P8: conversione sRGB all'apertura (con fallback che logga e lascia passare i pixel), profilo
   sRGB in PNG/JPEG/WebP/TIFF, EXIF solo con `export/keep_metadata`.
2. Toast: "Exported foo.png · Show in Folder" (`QDesktopServices`), chiusura automatica dopo 8 s,
   PlainText (vincolo 11), per export, batch e animazione.

**Accettazione**: con un file che incorpora `/System/Library/ColorSync/Profiles/Display P3.icc`
(`skip` se manca): pixel convertiti (diff > 0 contro i grezzi) ed export con ICC sRGB. Senza ICC
i pixel sono byte-identici a oggi. Export senza EXIF di default (nemmeno GPS, test con un JPEG con
EXIF GPS sintetico), con EXIF quando il setting è attivo. Scenario `feedback`: export → toast con
il bottone (screenshot nei due temi).

---

### C3 — Prima/dopo, zoom animato, indicatore di lavoro (Wave C)

**Possiede**: `ui/preview.py`, `ui/preview_overlays.py`, `ui/busy_indicator.py` (nuovo, figlio
del viewport di `PreviewLabel`), `ui/window/preview.py` (`keyPressEvent`, `keyReleaseEvent`,
inizio e fine della catena di render), `ui/keymap.py`, `tests/test_keymap.py`,
`tests/test_zoom.py`, `scripts/ui_scenarios/compare.py` (nuovo).
**Non toccare**: `ui/value_slider.py`, `ui/settings.py` (`ui/reduce_motion` esiste già da A1).

1. Tenere premuto `\` (con un'alternativa nella keymap per la tastiera italiana, dove richiede
   Option) mostra la `clean` di Compare (D50) su tutto il canvas. Scorciatoie per Compare/Proof
   senza conflitti.
2. Zoom animato per Fit/1:1/Ctrl+=/− (`QVariantAnimation` ≤ 150 ms; istantaneo con
   `reduce_motion`). La rotella resta immediata.
3. Indicatore di lavoro: compare solo se il render dura più di 200 ms, colore da token, iscritto a
   `changed`, statico con `reduce_motion`. Nessuna preview progressiva (Q3 = no).

**Accettazione**: scenario `compare`: pressione → pixel del canvas = clean, rilascio → di nuovo
il render. L'indicatore è visibile dopo 200 ms su un render lento simulato e sparisce alla fine.
Lo zoom arriva esattamente al fattore richiesto (test della funzione pura). `test_keymap` senza
conflitti. `ui/preview.py` ≤ 800 righe.

---

### D1 — Apertura asincrona (Wave D)

**Possiede**: `ui/workers.py` (`OpenImageWorker`), `ui/window/file_io.py` (`_on_open`,
`_load_path`, `_import_layer`), `ui/window/explorer.py` (`:210-213`, callback),
`scripts/ui_harness.py` (`Harness.load`), `scripts/ui_scenarios/open_async.py` (nuovo).
**Non toccare**: `ui/image_io.py`, la firma pubblica (il callback è opzionale: `layers.py:233` e
`preview.py:298` non cambiano).

P10 come prima: decodifica e downscale sul worker, slot che fa ciò che fa oggi, busy a contatore
(Fatti #32), apertura nuova che scarta la precedente, drop multipli in coda, messaggio amichevole
per `DecompressionBombError`.

**Accettazione**: scenario `open_async` con gap massimo di `processEvents` < 50 ms durante
l'apertura di `panorama.png` (metodo Fatti #11). `explorer` (compreso il caso "load fallito",
`scenarios/explorer.py:267-272`), `smoke`, `keys` e `paint` verdi.

---

### D2 — Clipboard + palette comandi (Wave D)

**Possiede**: `ui/window/clipboard.py` (nuovo mixin: Paste, Paste as New Document, Copy Merged,
creazione di un livello da un array), `ui/main_window.py` (riga del mixin), `ui/window/menus.py`
(blocco del menu Edit), `ui/keymap.py`, `tests/test_keymap.py`, `ui/command_palette.py`,
`scripts/ui_scenarios/clipboard.py` (nuovo).
**Non toccare**: `ui/workers.py` (Copy Merged usa `ToolOpWorker`, che restituisce il valore
dell'operazione), `ui/window/file_io.py` (D1), `ui/window/steps.py` (D3: la palette prende le
`QAction` dal `parent` che già riceve, `steps.py:83`, e le esegue lei stessa alla chiusura).

P9 e P11 come prima.

**Accettazione**: `test_keymap` verde in entrambi gli schemi. Scenario `clipboard`:
`setImage` → Ctrl+V → +1 livello con le stesse dimensioni; Copy Merged → immagine delle
dimensioni del documento, render passato da `ToolOpWorker`; Ctrl+K → "merge" → Enter esegue
Merge Down.

---

### D3 — Editor dei mood personali (Wave D, Q9 parte 2)

**Possiede**: `ui/mood_editor.py` (nuovo dialog), `ui/window/build.py` (**solo**
`_build_mood_section`: bottoni New/Edit/Duplicate/Delete come `IconButton`),
`ui/window/steps.py` (handler `_on_new_mood`, `_on_edit_mood`, `_on_delete_mood`),
`scripts/ui_scenarios/mood_editor.py` (nuovo).
**Non toccare**: `glitcher/mood.py`, `glitcher/user_moods.py` (C1: si usano e basta),
`ui/workers.py`.

Il dialog contiene:
1. Nome e "Start from" (copia i pesi e il range di un mood esistente, built-in o utente).
2. Ricerca e lista degli effetti **built-in** per categoria, ciascuno con un `ValueSlider` del
   peso 0–10 (0 = mai). Gli effetti nuovi compaiono da soli perché la lista viene da
   `all_effects()`.
3. Intensità Low/High e Steps min/max come `ValueSlider`, vincolati tra loro (Low ≤ High, min ≤
   max).
4. Una striscia di 4 anteprime (seed 1–4) sulla miniatura del documento, generate con
   `SurpriseWorker` (vincolo 6, debounce).
5. Save, che passa dalla validazione di `save_user_mood` e mostra i suoi errori in linea.

I mood built-in non si modificano: "Edit" su un built-in apre "Duplicate as new".

**Accettazione**: scenario `mood_editor`: crea un mood con 2 effetti → compare nel combo → Generate
usa solo quegli effetti; modifica e cancellazione; un built-in non è modificabile. Nessun render
sul thread GUI (le anteprime arrivano da worker). Screenshot del dialog nei due temi a 1280×800
(nessun controllo tagliato).

---

### E1 — Tracce di animazione (Wave E)

**Possiede**: `glitcher/animate.py`, `glitcher/cli.py` (sottocomando `animate`),
`ui/animate_dialog.py` (comprese le `QSpinBox` → `ValueSlider`), `tests/test_animate.py`.
**Non toccare**: `ui/workers.py` (`AnimationWorker` invariato).

P15 come prima: onde linear, sine, triangle, saw, noise e random, tracce multiple combinabili con
`reseed`, `--track` ripetibile nella CLI, anteprima del primo e dell'ultimo frame su worker.

**Accettazione**: le specifiche vecchie producono frame byte-identici. Loop chiuso per onde
periodiche con cicli interi. Test di forma per ogni onda. Screenshot del dialog.

---

### E2 — Coerenza dei vincoli 7/10 + accessibilità (Wave E)

**Possiede**: `ui/text_layer_dialog.py`, `ui/variants_dialog.py`, `ui/icons.py`,
`ui/value_slider.py`, `ui/param_widgets.py`, `ui/theme.py` (regola `selected`),
`ui/main_window.py` e `ui/window/menus.py` (rimozione di `_icon_buttons`: init e ciclo in
`_on_theme_changed`), `scripts/ui_scenarios/a11y.py` (nuovo).
**Non toccare**: `ui/animate_dialog.py` (E1), `ui/window/file_io.py` (E3).

1. Vincolo 10: le ultime `QSpinBox` (text layer). Vincolo 7: `variants_dialog` via proprietà +
   QSS.
2. Accessibilità: `IconButton` riceve `accessibleName` = tooltip. `ValueSlider(label=...)`
   imposta `accessibleName`, e l'`accessibleDescription` segue il valore. `ParamPanel` passa
   `label`.
3. Rimozione del dict `_icon_buttons` (vuoto dopo C1).

**Accettazione**: scenario `a11y` (ogni `IconButton` e `ValueSlider` visibile con
`accessibleName`, toggle con `class="toggle"`). `grep -rn "QSpinBox\|_icon_buttons" ui/` → 0.
Nessun `setStyleSheet` con colori del tema. `keys` invariato.

---

### E3 — Immagine d'esempio (Wave E, Q5)

**Possiede**: `glitcher/sample.py` (nuovo, senza Qt), `ui/welcome_panel.py` (bottone "Try a
Sample"), `ui/window/file_io.py` (`_open_sample`), `tests/test_sample.py` (nuovo).
**Non toccare**: `ui/image_io.py`.

P18: "test card" deterministica 2400×1600 in numpy (barre colore, gradienti, cerchi, griglia
fine, tonalità neutre), aperta come nuovo documento senza path.

**Accettazione**: generazione < 300 ms, hash stabile. Il bottone apre il documento e la welcome
sparisce (screenshot nei due temi).

---

### F — Verifica finale (Wave F)

- **ui-qa (Sonnet, skill VQ, solo report)**: tutti gli scenari × {dark, light} × {100%, 150%} ×
  {1600×1000, 1280×800} + `main` a 200%. Report `execution/2026-11-xx-qa-report-v3.md`.
- **deep-reviewer (Opus)**: review di `feature/v3` contro `main`.
- **Paolo (A17 v3)**: Retina reale, VoiceOver su 3 controlli, barra strumenti verticale con la
  mano, incolla da Anteprima, `\` tenuto premuto, foto iPhone P3 aperta ed esportata (colori ed
  EXIF), creazione di un mood personale.

---

## 4. Dipendenze e possesso dei file

### 4.1 Dipendenze

```
R0 ──► C3 (preview_overlays.py)
A1 ──► tutti i WP UI (token, classe toggle, reduce_motion)
A2 ──► B3 (blend per neon_edges, se serve)
A3 ──► C1 (generate) e C2 (overwrite=)
C1 ──► D3 (user_moods)        B3 ──► D3 (gli effetti nuovi compaiono nell'editor)
C1 ──► E2 (_icon_buttons ormai vuoto)
D1 non dipende da nessuno, ma va dopo C2 perché entrambi toccano file_io.py
```

### 4.2 Possesso dei file: disgiunto dentro ogni wave

Ogni riga è un file condiviso da più WP: in ogni colonna (wave) compare **un solo** WP. I file
che non compaiono qui li possiede un solo WP in tutto il piano.

| File | 0 | A | B | C | D | E |
|---|---|---|---|---|---|---|
| `ui/preview.py` | R0 | — | — | C3 | — | — |
| `ui/theme.py` | — | A1 | B1 | — | — | E2 |
| `ui/settings.py` | — | A1 | — | C2 | — | — |
| `ui/value_slider.py` | — | A1 | — | — | — | E2 |
| `ui/icons.py` | — | — | B1 | — | — | E2 |
| `ui/window/menus.py` | — | — | B1 | — | D2 | E2 |
| `ui/main_window.py` | — | — | — | C2 | D2 | E2 |
| `ui/window/build.py` | — | — | B2 | C1 | D3 | — |
| `ui/window/steps.py` | — | — | — | C1 | D3 | — |
| `ui/window/preview.py` | — | — | B2 | C3 | — | — |
| `ui/window/file_io.py` | — | — | — | C2 | D1 | E3 |
| `ui/window/explorer.py` | — | — | B1 | — | D1 | — |
| `ui/keymap.py` + `tests/test_keymap.py` | — | — | — | C3 | D2 | — |
| `ui/workers.py` | — | — | — | — | D1 | — |
| `ui/param_widgets.py` | — | — | B2 | — | — | E2 |
| `ui/welcome_panel.py` | — | — | B2 | — | — | E3 |
| `ui/export_options_dialog.py` | — | — | — | C2 | — | — |
| `glitcher/mood.py` | — | — | B3 | C1 | — | — |
| `glitcher/cli.py` | — | A3 | — | C1 | — | E1 |
| `README.md` | — | A3 | B3 | — | — | — |
| `scripts/ui_harness.py` | — | — | — | — | D1 | — |

Verifica eseguita su questa tabella e sulle liste "Possiede" del §3: nessun file è posseduto da
due WP della stessa wave. Un agente che ha bisogno di un file non suo lo scrive nel report, e la
modifica la fa l'orchestratore dopo il merge.

---

## 5. Orchestrazione e gate

```
Wave 0 (orchestratore) ─ R0 split preview + FATTI ─ gate
  (prima: prova a mano di Paolo su v0.6.0, Q1)
Wave A ─ A1 token ─┐
         A2 blend   ├─ merge: A2 → A3 → A1 ─ gate (screenshot completi: A1 cambia tutto)
         A3 CLI     ┘
Wave B ─ B1 barra verticale ─┐
         B2 stati vuoti+HiDPI ├─ merge: B3 → B2 → B1 ─ gate
         B3 sei effetti       ┘
Wave C ─ C1 mood core ─┐
         C2 export+toast ├─ merge: C1 → C2 → C3 ─ gate
         C3 prima/dopo   ┘
Wave D ─ D1 open async ─┐
         D2 clipboard    ├─ merge: D3 → D2 → D1 ─ gate
         D3 editor mood  ┘
Wave E ─ E1 animazione ─┐
         E2 coerenza+a11y ├─ merge: E1 → E3 → E2 ─ gate
         E3 esempio       ┘
Wave F ─ ui-qa (report) + deep-reviewer → Paolo (A17 v3) → decide merge su main / tag
```

- Branch di integrazione `feature/v3` creato da `main` @ `8f37812` (v0.6.0). Branch di WP
  `v3-<id>-<slug>` creati da `feature/v3` **dopo** il merge della wave precedente, in worktree
  isolato. Commit piccoli `feat:|fix:|refactor:|test:|docs:` con trailer Co-Authored-By.
  **Nessun agente mergia, pusha o tocca `main`.**
- **Gate** (gate-runner Haiku, poi l'orchestratore guarda gli screenshot):
  1. `.venv/bin/python -m pytest -q` verde (base 1064/2, solo in crescita);
  2. `.venv/bin/python -m pyflakes ui glitcher scripts`: solo le 3 segnalazioni volute (Fatti #38);
  3. `PYTHONPATH=. .venv/bin/python scripts/ui_harness.py OUT` con tutti gli scenari, exit 0, in
     dark e `--theme light`, `--size 1280x800` e default, `--scale 1.5`;
  4. screenshot guardati con Read (almeno `main`, `laptop` e lo scenario del WP, nei due temi);
  5. nessun file oltre 800 righe (`wc -l ui/**/*.py glitcher/**/*.py`);
  6. wheel costruita e importata in un venv pulito solo se un WP aggiunge file non `.py` (B1, se aggiunge SVG Phosphor: vanno in `package-data`, Fatti #25).
- Un gate fallito torna all'agente con il difetto preciso (output o screenshot), mai con un
  generico "riprova".

### Preambolo comune per ogni agente

> Lavori su `image_glitcher` (PySide6, Python 3.10+). Prima di scrivere codice leggi per intero
> `CLAUDE.md` (vincoli 1–14), `DECISIONI.md` D51–D70, `FATTI.md` #18–#50, e di questo piano
> (`execution/2026-11-01-plan-v3-improvements.md`) i §1–2 e il tuo WP, poi le skill indicate nella
> tabella del §3 (`.claude/skills/<nome>/SKILL.md`). Regole: `.venv/bin/python`
> sempre; `glitcher/` senza Qt; nessuna mutazione in place (dataclass frozen/`replace`, dict
> nuovi); render di pipeline solo su un worker di `ui/workers.py`; colori solo via QSS/token o
> iscrizione a `ThemeManager.changed`; valori numerici con `ValueSlider`, bottoni-icona con
> `IconButton`; ogni `Param` con `help=` e `intensity=` corretto; scorciatoie solo in
> `ui/keymap.py`; nessun file oltre 800 righe; nessuna dipendenza nuova. Prima di toccare una
> funzione, `grep` di tutti i chiamanti. Tocca solo i file e le funzioni del tuo WP (se ti serve
> altro, scrivilo nel report). Guarda quello che fai: screenshot dell'harness letti col Read tool
> prima di dichiarare finito. Report finale ≤ 40 righe: cosa hai fatto, file toccati, test
> prima/dopo, screenshot, scostamenti, cosa non hai potuto verificare, voci proposte per
> FATTI/DECISIONI. Non inventare verifiche.

---

## 6. Rischi

| Rischio | Dove | Mitigazione |
|---|---|---|
| `ui/preview.py` supera le 800 righe | C3 | R0 prima di tutto. L'indicatore è un widget a parte (`ui/busy_indicator.py`). |
| Il cambio di QSS (A1) sposta pixel ovunque e rompe i check dell'harness sulle altezze (Fatti #43) | A1, B2 | Gate della Wave A con `laptop`/`docks` a 1280×600/800, padding invariati salvo dove serve il contrasto. |
| Il blend dello step rallenta ogni pipeline | A2 | `is_neutral` con `blend == "normal"` e test d'identità (`is`). |
| I blend hue/luminosity sono costosi nel composito (29 ms per livello oggi) | A2 | Misura obbligatoria nel report; vettorizzazione in float32. |
| La conversione ICC cambia l'aspetto dei progetti che puntano a file con profilo | C2 | Scelta di Paolo (Q7). Nota nel changelog. Cambiano solo i file con un ICC non sRGB. |
| L'apertura asincrona rompe chi assume la sincronia (explorer 210-213, scenari) | D1 | Callback esplicito, scenari esistenti verdi come criterio. `Harness.load` già pompa 1.5 s. |
| La barra verticale toglie ~44 px al canvas e cambia il layout salvato | B1 | `laptop` a 1280×800 nei criteri. Bump di `WINDOW_STATE_KEY` v7. Scenari `panels`/`explorer` aggiornati per le due barre. |
| Mood utente con pesi non validi o effetti spariti | C1, D3 | Validazione in un solo punto (`save_user_mood`). In `list` si salta con log (D53). |
| L'editor dei mood con 47 slider è lungo | D3 | Ricerca + raggruppamento per categoria + scroll. Screenshot a 1280×800. |
| Conflitti di tastiera (Ctrl+V, Ctrl+Shift+C, `\` su layout italiano) | D2, C3 | `tests/test_keymap.py` + verifica `QTest.keyClick` (Fatti #23). `\` su tastiera IT richiede Option: alternativa in keymap. |
| Il lavoro v3 si aggiunge a una superficie non ancora vista da Paolo (A17) | tutto | Q1 = sì: la prova a mano su v0.6.0 viene prima della Wave A; c'è poi la verifica A17-v3 in Wave F. |
| Agenti paralleli sugli stessi file condivisi | §4.2 | Possesso disgiunto per file dentro ogni wave. Merge in ordine. |

---

## 7. Domande per Paolo (testo originale; risposte in fondo, incorporate nella revisione)

1. **Q1 (A17).** Fai la prova a mano di v0.5.0 + Wave 3 (lista in `HANDOFF.md`) **prima** che
   parta la Wave B, e vuoi il tag `v0.6.0` su `main` com'è adesso, prima di v3? Raccomandazione:
   sì a entrambe, così v3 parte da una base già vista.
2. **Q2 Toolbar.** Strumenti in una barra verticale a sinistra (stile Photoshop) o riga unica
   raggruppata (default di B1)? La barra verticale resetta il layout salvato una volta.
3. **Q3 Retina.** La preview "Auto" (1024 × DPR, fino a 2048) di default? È più nitida, ma il
   render costa ×4 (62 → 248 ms, M3) e, per A12, i parametri in pixel cambiano aspetto rispetto
   alla preview a 1024. Alternativa: "Auto" disponibile ma il default resta 1024.
4. **Q4 Effetti.** Quali dei 6 candidati di D1 (gradient_map, halftone, interlace, neon_edges,
   byte_echo, chroma_subsample), o tutti?
5. **Q5 Esempio.** Immagine d'esempio procedurale (raccomandata: niente licenze, niente peso) o
   una foto CC0 inclusa nell'app?
6. **Q6 Metadati.** EXIF (data, fotocamera, **GPS**) non copiato di default nell'export, con
   l'opzione per tenerlo: va bene?
7. **Q7 Colore.** Convertire in sRGB all'apertura (raccomandato: preview ed export coerenti, si
   perde il gamut P3) o conservare il profilo originale e incorporarlo all'export (la preview
   resta sbagliata a schermo)?
8. **Q8 Video.** L'export MP4/WebM richiede una dipendenza nuova (ffmpeg, ~30 MB). Lo vuoi?
   Default del piano: no, restano GIF/WebP/sequenza PNG (D42).
9. **Q9 Mood personali.** Un editor di mood propri (pesi + intensità, salvati come i custom
   effect, D14), oltre all'intensità di C1?
10. **Q10 v4.** Maschere per livello (non per step) e gruppi di livelli: da pianificare dopo v3?
11. **Q11 (A12).** Resta aperta e nessun WP la risolve. Va decisa prima di Q3 se scegli "Auto"
    di default.

---

## 8. Dopo l'esecuzione

L'orchestratore aggiorna `DECISIONI.md` (P1–P15 diventano D71+ con i dettagli reali),
`FATTI.md` (M1–M7 già in Wave 0, più le voci verificate dei report), `CLAUDE.md`. Vincoli
nuovi proposti:

- 15: colori, font e spaziature solo dai token di `ui/theme_tokens.py`;
- 16: ogni widget interattivo nuovo ha un `accessibleName`;
- 17: un blend nuovo si aggiunge solo in `glitcher/blend.py`;
- 18 (Q2): due barre. Uno strumento nuovo è una `ToolSpec` (con `group`) in `TOOL_SPECS` e
  compare **solo** nella barra verticale `_tools_toolbar`. Un comando va nella toolbar in alto o
  in un menu, mai nella barra strumenti. Ogni codice che nasconde o disabilita le toolbar le
  tratta entrambe. Va aggiornata anche la frase sull'harness del vincolo 4 (scenari nuovi:
  `theme`, `blend`, `toolbar`, `empty`, `mood`, `feedback`, `compare`, `open_async`,
  `clipboard`, `mood_editor`, `a11y`);
- 19 (Q9): i mood utente vivono in `glitcher/user_moods.py` (`~/.image_glitcher/moods/`), non
  mutano mai `MOODS`, contengono solo effetti built-in e passano dalla validazione unica di
  `save_user_mood`;
- 20 (Q6/Q7): ogni immagine entra in sRGB da `load_image`, e l'EXIF non esce senza
  `export/keep_metadata`.

Aggiorna anche `HANDOFF.md`, poi lancia l'app per Paolo (`python -m glitcher` con
`run_in_background: true`) con la lista A17-v3.

---

## Risposte di Paolo (2026-11-01, §7)

Q1 sì (prova a mano + tag v0.6.0 PRIMA di v3) · Q2 strumenti in barra verticale stile Photoshop · Q3 no (niente preview più nitida a costo di render 4x) · Q4 tutti e 6 gli effetti candidati · Q5 immagine d'esempio · Q6 sì (EXIF/GPS esclusi dall'export di default) · Q7 sì (sRGB all'apertura) · Q8 no (niente MP4/ffmpeg) · Q9 sì (editor di mood propri) · Q10 no (maschere per livello dopo v3: no) · Q11 da spiegare a Paolo (A12 resta aperta; con Q3 = no non blocca nulla).
