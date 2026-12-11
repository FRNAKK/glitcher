# Esecuzione — 2026-09-01 — piano del canvas a livelli (planning con Opus 5)

Log forense append-only. Non necessario per riprendere il lavoro (vedi `HANDOFF.md`), utile
per audit/rollback. Contiene il piano completo prodotto da un agente Opus 5 (`subagent_type:
Plan`, invocato in planning mode — non ha scritto codice) più le decisioni confermate da Paolo
subito dopo.

## Contesto di partenza

Sessione precedente (stesso giorno): 4 nuovi effetti + fix di 2 bug di responsività UI (vedi
CLAUDE.md D21–D25), poi Paolo ha deciso di procedere col progetto "canvas a livelli" stile
Photoshop chiedendo esplicitamente che la pianificazione fosse fatta da Opus 5, non dal modello
che aveva fatto il lavoro precedente. `main` pushato, branch `feature/layered-canvas` creato e
pushato, `HANDOFF.md` preparato con requisiti raccolti + vincoli + una bozza di architettura non
impegnativa + 5 domande aperte per il planner.

## Cosa ha trovato l'agente Opus leggendo il codice (non solo l'handoff)

- `Pipeline.apply(img) -> img` è una funzione pura di un singolo array — una pipeline per
  livello è "gratis" a livello di core: un `Layer` conterrebbe semplicemente una `Pipeline`.
- `ui/main_window.py` ha 55 riferimenti a `self._pipeline` ma solo 7 assegnazioni, tutte del
  tipo "sostituisci l'intera pipeline". Questo rende il multi-livello trattabile: trasformare
  `_pipeline` in una property (getter/setter) che punta alla pipeline del livello selezionato —
  10 righe, i 55 punti d'uso restano intatti.
- `UndoStack` fa `deepcopy` di ogni snapshot — uno snapshot di documento non deve quindi
  contenere pixel, solo layer per id, immagini tenute in un dict separato scoped alla sessione.
- `dropEvent` in `ui/main_window.py` già raccoglie una lista di path e scarta tutto tranne
  `paths[0]` — l'import multiplo di livelli è una riga cancellata, non nuovo codice.
- `PreviewLabel` è un `QGraphicsView` con `setDragMode(ScrollHandDrag)` — intercetta i click
  prima che un `QGraphicsItem` li veda. La bozza "livelli trascinabili nativamente via
  `ItemIsMovable`" della sessione precedente **non funzionerebbe così com'era scritta**: serve
  un toggle esplicito Pan / Sposta livello nella zoom bar (stile Photoshop), con Spazio per pan
  temporaneo mentre si è in modalità Sposta.
- Un livello RGBA a 8K sono ~132MB — con più livelli il compositing deve liberare ogni livello
  renderizzato subito dopo averlo fuso (naturale con un loop ad accumulatore, disastroso con
  una list comprehension che tiene tutto in memoria insieme).
- La bozza "pipeline globale sul composito" della sessione precedente **non copre la
  motivazione dichiarata da Paolo** (glitchare i livelli uno alla volta, non tutti insieme) —
  da qui la raccomandazione di pipeline per-livello fin dalla v1.

## Decisioni — raccomandazione dell'agente, poi confermate da Paolo via AskUserQuestion

Nota: l'agente Plan non aveva `AskUserQuestion` disponibile nel suo ambiente, quindi ha scritto
le 5 domande dell'handoff (+ una sesta emersa leggendo il codice, il toggle Pan/Sposta) come
raccomandazioni con "override if" espliciti. Le prime 4 sono state poi girate a Paolo dal
modello coordinatore via `AskUserQuestion` — tutte confermate come raccomandato:

1. **Pipeline per-livello, non globale sul composito.** `Layer.pipeline`; Steps/Parameters
   nella sidebar editano la pipeline del livello selezionato, nessuna UI nuova per gli effetti.
   Globale-su-composito resta deliberatamente fuori scope v1 (aggiungibile dopo come una riga
   extra in cima alla lista livelli — ~20 righe quando/se servirà).
2. **Il canvas a livelli sostituisce l'editor a singola immagine**, non convive come modalità
   separata. Un'immagine singola = "un documento con un solo livello", stessa UI di oggi in
   quel caso. Motivazione esplicita per evitare una seconda finestra: due copie dello stesso
   codice preview/undo/save è esattamente la classe di bug vista in D22/D24 (fix in un posto,
   dimenticato nell'altro) — CLAUDE.md "come lavorare bene" §6 lo dice già in altro contesto.
3. **Formato di progetto persistente sì, ma in fase 6** (ultima) — `.glitchproj`, layer
   referenziati per path (non incorporati), ~40 righe che riusano lo stile di
   `glitcher/serialize.py`.
4. **Scala/rotazione per livello inclusa fin dalla fase 3**, non rimandata — campo `scale` sul
   `Layer` + resize PIL nel compositing, ~5 righe extra. Raccomandazione dell'agente: quasi
   certamente servirà subito, dato che le immagini quasi mai combaciano per dimensione.

Decisioni implicite dell'agente non rimesse in discussione esplicitamente (nessun "override if"
forte, o dettaglio implementativo più che di scope):
- **Presets**: formato `Pipeline` JSON invariato, si carica nel livello selezionato — nessun
  bump di schema, i preset esistenti restano validi.
- **Undo**: snapshot dell'intero documento (livelli, posizioni, blend, opacità, ordine,
  pipeline per livello) invece del solo pipeline dict — `UndoStack` non cambia, aggiungi/
  elimina/riordina/sposta livello diventano annullabili gratis. Un drag sul canvas pusha una
  entry di history al rilascio del mouse, non ad ogni movimento.
- **Batch export**: invariato — resta "una pipeline su N file" usando la pipeline del livello
  selezionato. "Applica un'intera composizione a livelli su N set di immagini" non è un caso
  d'uso descritto da Paolo, non va costruito.
- **Compositing**: numpy resta l'unica fonte di verità (non `QPainter` compositing modes per
  livello — Qt non ha "subtract", e ciò che si vede in preview deve essere identico a ciò che
  si esporta). Durante un drag si ricompone a risoluzione preview da array per-livello **già
  renderizzati e in cache** (nessun re-run di pipeline), fallback a trascinare un "ghost" item e
  ricomporre solo al rilascio se con molti livelli risultasse comunque lento.
- **Import livelli**: sia drag&drop multiplo (cancellando lo scarto di `paths[0]`) sia
  `File → Add layer…` con selezione multipla; `File → Open` resta "nuovo documento, sostituisce
  tutto". Pannello livelli con un "+" in cima, stesso pattern di Custom Effects.

## Piano in fasi (confermato)

- **Fase 0 — Loader (D25/A5).** Indipendente, va fatta per prima (~1h): messaggio "Rendering…"
  in status bar all'avvio del render (non solo a fine), cursore busy bilanciato col coalescing
  esistente, sia in `main_window.py` che in `custom_effect_editor.py`.
- **Fase 1 — `glitcher/canvas.py` (Qt-free).** `Layer`/`Document` (dataclass frozen),
  `BLEND_MODES` (dict di funzioni numpy su float32 [0,1], formula standard W3C source-over per
  alpha/opacità corrette — normal, multiply, screen, add, subtract, difference, darken,
  lighten), `render_document(doc, scale)`, `layer_at(doc, x, y)` per l'hit-testing.
  `document_to_dict`/`document_from_dict` in `glitcher/serialize.py`. `tests/test_canvas.py`
  completo e indipendente dall'UI.
- **Fase 2 — Documento dietro l'UI esistente, un livello, zero cambi visibili.** `_pipeline`/
  `_source` diventano property sul livello selezionato; preview e save passano da
  `render_document`. Criterio di accettazione: "non cambia nulla a schermo" — il refactor
  rischioso isolato da solo, prima di aggiungere qualunque feature visibile.
- **Fase 3 — Livelli veri.** Nuovo `ui/layers_panel.py` (quinta `CollapsibleSection`, stesso
  scheletro di `ui/custom_effects_panel.py`), import multiplo, cache di render per-livello
  (chiave: id livello + pipeline dict + scala) così solo il livello toccato ri-renderizza,
  scala/rotazione per livello (decisione 4). Undo passa a snapshottare il documento.
- **Fase 4 — Trascinamento libero.** Toggle Pan/Sposta livello nella zoom bar, Spazio per pan
  temporaneo, hit-testing via `layer_at`, ricomposizione da cache durante il drag, una entry di
  history al rilascio. Dimensione canvas v1 = dimensione del primo livello, livelli più grandi
  vengono ritagliati in export.
- **Fase 5 — Export.** `SaveWorker` renderizza il documento a piena risoluzione con segnale di
  progresso per livello ("Layer 2/5") nel progress dialog esistente. Opzionale: "Export layers
  separately" come N PNG.
- **Fase 6 — Progetto persistente.** `.glitchproj` (decisione 3), save/open per riferimento.

Poi: sezione README sui livelli, decisioni D26+ / chiusura A4 e A5 in `CLAUDE.md` a fine lavoro,
per coerenza con la convenzione del progetto.

**Esplicitamente fuori scope v1**: maschere livello, gruppi, layer di testo/regolazione,
import/export PSD, batch su documenti a livelli, UI per la dimensione del canvas, snap/guide/
allineamento, blend mode oltre agli 8 base, compositing GPU.

## File critici

- `glitcher/canvas.py` (nuovo) — Layer/Document/blend mode/`render_document`/`layer_at`
- `ui/main_window.py` — `_pipeline`/`_source` → property; stato documento; snapshot undo;
  drop handler; `_start_preview_render`
- `ui/workers.py` — `PreviewWorker` → compositore con cache per-livello; `SaveWorker` →
  render documento a piena risoluzione
- `ui/preview.py` — split modalità drag: pan vs. sposta-livello, Spazio-per-pan
- `glitcher/serialize.py` — documento ↔ dict, riusato sia da undo che dal formato progetto
- `ui/layers_panel.py` (nuovo) — modellato su `ui/custom_effects_panel.py`
