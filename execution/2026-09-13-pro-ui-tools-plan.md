# Piano — UI professionale, hint per l'artista, strumenti di disegno

> Scritto da Opus 5 il 2026-09-13 su richiesta di Paolo, **da implementare con un agente
> Sonnet 5**. Contesto stabile: `CLAUDE.md`. Stato corrente: `HANDOFF.md`.
> Punto di partenza: `main` + il lavoro non committato di D39-D42 (mix/maschere, comandi
> livello, aggiustamenti, animazione), `pytest -q` **415/415**, **41 effetti**.

## Come usare questo documento (istruzioni per l'agente)

1. **Leggi prima `CLAUDE.md` § Vincoli e § Come lavorare bene su questo progetto.** Questo
   piano non li ripete: li dà per acquisiti. I più rilevanti qui sono il **vincolo 1**
   (`glitcher/` resta Qt-free), il **2** (mai mutare in place — con l'unica eccezione
   deliberata introdotta allo Stage 4, documentata lì), il **6** (ogni handler UI che applica
   una pipeline gira su un `QThread` dedicato), il **7** (colori dal tema, mai
   `setStyleSheet(f"color:{HEX}")` inline; chi disegna a mano si iscrive a
   `ThemeManager.changed`) e l'**8** (un nuovo campo di `Layer` va specchiato in
   `layer_to_dict`/`layer_from_dict` **e** in `ui/project_io.py`).
2. **Uno stage alla volta, in ordine.** Gli stage sono ordinati per dipendenza, non per
   importanza. Alla fine di ogni stage: `pytest -q` verde, più la verifica manuale descritta
   nello stage. Non iniziare lo stage N+1 con lo stage N rotto.
3. **Aggiorna `HANDOFF.md` dopo ogni stage completato** (checklist di ripresa), non solo a
   fine lavoro. Le decisioni tecniche non banali vanno in `CLAUDE.md` § Decisioni come nuove
   voci (D43, D44, …), non riscrivendo le esistenti.
4. **Le decisioni in questo piano sono già prese con Paolo: non ridiscuterle.** Dove c'è
   scritto "deliberatamente non facciamo X", non farlo. Se durante l'implementazione una
   decisione si rivela sbagliata, fermati e segnalalo invece di inventare un'alternativa.
5. **Verifica UI**: questo progetto non ha una suite automatica per `ui/`. Il pattern che
   funziona (vincolo 4) è uno script usa-e-getta nello scratchpad che istanzia `MainWindow()`
   sotto una `QApplication` reale, chiama i metodi privati, pompa
   `QCoreApplication.processEvents()`. Esiste già un esempio completo di questa sessione:
   riusane la struttura (setup → `check(label, cond)` → conteggio finale).
6. **Niente nuove dipendenze runtime.** Tutto quanto segue si fa con PySide6 + numpy + Pillow,
   già presenti. Se pensi che serva una dipendenza, fermati e chiedi.

---

## Stage 0 — Due bug da chiudere prima di tutto

Piccolo, ma va prima: lo Stage 4 (strumenti di disegno) peggiora entrambi se restano lì.

### 0.1 `Save Project…` si rompe dopo Merge Down / Flatten

`ui/project_io.py:save_project` solleva `ValueError("layer(s) with no source file to
reference")` per ogni livello non presente in `layer_paths`. I livelli generati da
`merge_down`/`flatten` (D40) non hanno un file d'origine, quindi **oggi un documento
mergiato non è più salvabile come progetto**. Con testo/pennello (Stage 4) ogni livello
dipinto avrebbe lo stesso problema.

**Soluzione decisa**: i livelli senza path vengono salvati come PNG sidecar in una cartella
accanto al progetto, `<nome>.glitchproj.assets/<layer id>.png`, e referenziati con lo stesso
campo `path` (relativo alla cartella del progetto, non assoluto — così la coppia
file+cartella resta spostabile). `load_project` risolve un path relativo rispetto alla
posizione del `.glitchproj`. I livelli che *hanno* un file d'origine continuano a essere
referenziati per path assoluto come oggi: nessun cambio di formato, solo un caso in più.

- Toccati: `ui/project_io.py` (entrambe le funzioni), `tests/` (nuovo test: salva e ricarica
  un documento con un livello generato, verifica che i pixel tornino identici e che la
  cartella assets venga creata; e un test che un progetto vecchio con path assoluti carica
  ancora).
- `MainWindow._on_save_project` non cambia: continua a passare `self._layer_paths`.
  Dopo un salvataggio riuscito, registra i path sidecar in `_layer_paths` così un secondo
  salvataggio non riscrive inutilmente gli stessi PNG (confronta il contenuto? no: riscrivi
  e basta, è un'operazione esplicita dell'utente e un PNG costa millisecondi).

### 0.2 Il bottone Move non mostra lo stato premuto

Causa verificata: in `ui/theme.py:build_stylesheet` la regola `QPushButton[class="ghost"]`
è dichiarata **dopo** `QPushButton:checked`; hanno la stessa specificità CSS (un selettore
di tipo + un qualificatore), quindi vince l'ultima dichiarata e lo stato checked sparisce.

**Fix**: aggiungere regole esplicite `QPushButton[class="ghost"]:checked` e
`QToolButton:checked` dopo il blocco ghost — sfondo `surface_alt`, bordo e testo `accent`,
`font-weight: 600`. Lo Stage 2 sposterà comunque Move in una toolbar di strumenti, ma la
regola QSS serve lo stesso (e serve a ogni futuro bottone checkable).

---

## Stage 1 — Hint visivi sul canvas

Obiettivo: l'artista deve capire **sempre** cosa è selezionato, dove agisce la maschera, e
cosa fa il click in questo momento.

### 1.1 Un solo punto di disegno per tutti gli overlay

Implementare gli overlay in `PreviewLabel.drawForeground(painter, rect)` (`ui/preview.py`),
**non** con `QGraphicsItem` separati: `drawForeground` dipinge in coordinate di scena sopra
il pixmap, senza gestione di z-order né item da tenere sincronizzati. Un solo metodo,
ridisegnato a ogni update del viewport.

`PreviewLabel` non conosce il documento: `MainWindow` gli passa già pronto tutto ciò che
serve, in **coordinate di scena** (= coordinate documento × `_preview_scale()`):

```python
preview.set_layer_outline(rect: QRectF | None, active: bool)   # livello selezionato
preview.set_mask_overlay(geometry: dict | None)                # forma già convertita in scena
preview.set_overlays_visible(bool)                             # toggle globale (1.4)
```

I colori vengono dal tema e il widget **deve** iscriversi a `ThemeManager.changed` per
ridisegnarsi (vincolo 7: `drawForeground` non passa dalla QSS). `PreviewLabel` ha già
`apply_palette()` per lo sfondo: estendi quella strada.

### 1.2 Overlay della maschera

Mostra il bordo della zona realmente coinvolta dalla maschera dello **step selezionato**
(non di tutti gli step): contorno pieno al 50% della maschera, contorno tratteggiato più
tenue al limite del feather, riempimento `accent` a ~12% di opacità dentro la zona attiva.
Quando `invert` è true, il riempimento va **fuori** dalla zona.

La geometria va derivata dalle stesse formule di `glitcher/mask.py:build_mask`, convertite
in pixel documento (W, H = dimensioni canvas; cx, cy, size, feather come nei parametri):

| shape | geometria in pixel documento |
|---|---|
| `rect` | box centrato in `(cx*W, cy*H)`, semi-larghezza `size*W`, semi-altezza `size*H`; il feather allarga di `feather*H` px su **entrambi** gli assi |
| `radial` | cerchio vero centrato in `(cx*W, cy*H)`, raggio `size*H`; anello di feather fino a `(size+feather)*H` |
| `linear` | retta passante per `(cx*W, cy*H)` con normale `(cos θ, sin θ)`; le due linee di feather sono spostate di `±(feather/2)*H` px lungo la normale |

> Perché `*H` anche sull'asse x: `build_mask` normalizza x moltiplicando per l'aspect ratio
> (`gx = (x - cx*W)/H`), proprio perché una maschera radiale resti un cerchio su un'immagine
> non quadrata. Se qui usi `*W` per il raggio, l'overlay mentirà su ogni immagine non
> quadrata. **Questo va testato**, non solo guardato: test Qt-free che per una decina di
> punti presi sul contorno disegnato verifica che `build_mask(...)` valga ≈0.5 lì
> (tolleranza ±0.08), per tutte e tre le forme e per almeno un'immagine non quadrata.

Aggiorna l'overlay a ogni modifica dei parametri di maschera (`_on_step_mask_changed`) e a
ogni cambio di step selezionato — **senza** passare dal debounce del render: l'overlay è
geometria pura, deve seguire lo slider in tempo reale mentre la preview arriva dopo.

### 1.3 Livello selezionato e livello sotto il cursore

- Il livello selezionato ha sempre un contorno (1px, `accent`, ~70% opacità) più 8 maniglie
  d'angolo/lato piene disegnate ma **non interattive** in questa fase (il resize a maniglie
  non è in questo piano: servono solo a comunicare "questo è l'oggetto selezionato").
  Rettangolo da `glitcher.canvas._layer_placement(layer, 1.0)` — già esiste, è economico,
  nessun pixel lavorato.
- Con lo strumento Move attivo: il livello **sotto il cursore** (usa `layer_at`, già
  esistente) prende un contorno tratteggiato tenue in `muted`, così si capisce cosa si sta
  per afferrare prima di premere. Durante il trascinamento mostra anche le coordinate
  correnti (`x, y`) in un piccolo badge vicino al cursore.
- Il nome del livello selezionato va scritto in un angolo del canvas (in alto a sinistra,
  testo `muted`, sfondo `surface` semitrasparente) — risponde a "quale è selezionato" anche
  quando il pannello Livelli è nascosto o in una tab.

### 1.4 Toggle degli overlay

Un'azione checkable **Show Guides** (scorciatoia `Ctrl+H`, menu View + bottone nella barra
del canvas) nasconde/mostra *tutti* gli overlay in un colpo, così l'artista guarda l'immagine
pulita dopo aver posizionato la maschera — è esattamente ciò che Paolo ha chiesto. Stato
persistito in `QSettings` come le altre preferenze UI. Default: acceso.

Regola aggiuntiva: gli overlay si nascondono da soli durante un export/anteprima a schermo
intero? **No** — non inventare comportamenti automatici. Un solo toggle esplicito.

### 1.5 Cursori e feedback di stato

- Cursore diverso per strumento: Pan = mano aperta/chiusa (già nativo con `ScrollHandDrag`),
  Move = `SizeAllCursor`, Brush/Fill = `CrossCursor` (più l'anello del pennello, Stage 4),
  Picker = `CrossCursor`, Testo = `IBeamCursor`.
- Riga di hint contestuale nella status bar, che cambia con lo strumento attivo — es.
  `"Move: trascina un livello · Spazio per fare pan · Esc per tornare a Pan"`. Deve essere
  un widget permanente a sinistra della status bar, distinto dal messaggio temporaneo già
  usato (`showMessage`), altrimenti i due si sovrascrivono a vicenda.

**Verifica Stage 1**: `pytest -q` (con i nuovi test di geometria maschera); script UI che
carica un'immagine, imposta una maschera radiale su un'immagine non quadrata, verifica che
`preview` riceva la geometria giusta e che `Ctrl+H` la azzeri; poi lancia l'app
(`run_in_background: true`) e fa guardare a Paolo maschera + selezione livello.

---

## Stage 2 — Toolbar e icone

### 2.1 Ridisegno del set di icone

`ui/icons.py` resta com'è concettualmente (QPainter su griglia 24×24, pen-only, ricolorabile
dal tema — D4): cambia la *qualità*. Regole da rispettare per tutte, vecchie e nuove:

- Griglia 24×24, area utile 20×20 (2px di margine su ogni lato): oggi alcune icone
  (`_draw_open`, `_draw_batch`) sforano o toccano il bordo, e a fianco di altre sembrano di
  dimensione diversa. Uniformare **la massa visiva**, non solo il bounding box.
- Spessore pen 1.8 costante, `RoundCap`/`RoundJoin` (già così), nessun riempimento tranne
  dove è semanticamente un solido (il dado, il secchiello).
- Niente dettaglio sotto i 2px: a 20px di rendering sparisce e diventa sporco.
- Ogni icona deve essere riconoscibile **in silhouette**, senza testo a fianco.

Icone da rifare: `open`, `save`, `batch`, `reset`, `star` (oggi è una stella generica per
"Save as Custom Effect": va sostituita con qualcosa che dica "salva questa ricetta", es. un
badge con un `+`). Icone nuove necessarie: `move`, `brush`, `fill`, `picker`, `text`,
`mask`, `guides`, `animate`, `layers`, `duplicate`, `merge`, `flatten`, `flip_h`, `flip_v`,
`proof`, `compare`, `help`.

### 2.2 Toolbar raggruppata per funzione

Una sola toolbar in alto, con `addSeparator()` tra i gruppi, nell'ordine:

```
[File: Open · Save · Save Project]  |  [History: Undo · Redo · Reset]
|  [Strumenti: Pan · Move · Brush · Fill · Picker · Text]   ← QActionGroup esclusivo
|  [Canvas: Guides · Compare · Proof]
|  [Crea: Add effect · Generate · Surprise me · Save as Custom Effect]
|  [Export: Save Image As · Animate · Batch]
|  ←──── spacer espandibile ────→   [Tema]
```

Il tema va **tutto a destra** come chiesto: un `QWidget` vuoto con
`sizePolicy(QSizePolicy.Expanding, …)` aggiunto alla toolbar prima dell'azione tema
(`toolbar.addWidget(spacer)`) — è il modo nativo Qt, niente layout custom.

Ogni azione: `setToolTip(f"{descrizione} ({scorciatoia})")` e `setStatusTip(...)` — il
secondo popola da solo la status bar all'hover, gratis, ed è metà del lavoro di "hint
ovunque".

Il gruppo Strumenti è un `QActionGroup(exclusive=True)`: risolve alla radice il problema del
Move che non sembra attivo (un'azione checkable in un action group mostra sempre lo stato) e
rende evidente **quale** strumento è attivo. `QToolButton:checked` va stilizzato in
`ui/theme.py` con sfondo `surface_alt` + bordo `accent` (vedi 0.2).

Il vecchio bottone Move nella zoom bar sparisce (diventa lo strumento Move). La zoom bar
resta per zoom/fit/100% e guadagna lo slider di confronto (Stage 7.4).

**Verifica Stage 2**: script UI che verifica che il gruppo strumenti sia esclusivo (attivare
Brush disattiva Move), che ogni `QAction` abbia tooltip e statusTip non vuoti (assert su
tutte, è un test facile e cattura le dimenticanze future), e che l'azione tema sia l'ultima
della toolbar. Poi rendering delle icone: genera un PNG a griglia con tutte le icone a 20px
nello scratchpad e **fallo guardare a Paolo** — le icone sono una cosa che si valuta a
occhio, non per assert.

---

## Stage 3 — Pannelli riordinabili (dock)

Obiettivo di Paolo: "permettere il riarrangiamento di tutte le sezioni per disporre i tool
come si preferisce".

**Decisione**: usare `QDockWidget` nativi, non un sistema di layout custom. `QMainWindow` dà
già trascinamento, aggancio ai quattro lati, tab automatiche quando due dock si sovrappongono,
finestre fluttuanti, e `saveState()`/`restoreState()` per la persistenza.

- Le 5 sezioni attuali (Layers, Steps, Parameters, Mood, Custom Effects) diventano 5
  `QDockWidget`, più un 6° dock **Tool Options** (Stage 4). Il canvas + zoom bar restano il
  `centralWidget`.
- `CollapsibleSection` **non sparisce**: resta per "Mix & Mask" dentro Parameters (D39). Va
  però tolta dai 5 pannelli che diventano dock — un dock ha già il suo titolo e si chiude da
  solo, avere due meccanismi di collasso annidati confonde.
- Il contenuto di ogni dock va dentro un `QScrollArea` individuale. Ragione: D29 (la sidebar
  sforava l'altezza schermo perché un `QSplitter` verticale richiede la *somma* dei minimi).
  Con i dock il rischio è lo stesso per i dock impilati sullo stesso lato.
- `View ▸ Panels` ← `self.createPopupMenu()` (Qt lo costruisce da solo con le checkbox di
  ogni dock e della toolbar), più **`View ▸ Reset Layout`** che riapplica il layout di
  default: obbligatorio, altrimenti un artista che trascina un dock fuori schermo non ha
  modo di recuperarlo.
- Persistenza: `QSettings` `ui/window_state` ← `saveState()`; sostituisce il salvataggio
  delle dimensioni dello splitter in `_save_layout`/`_restore_layout`. Attenzione:
  `restoreState` va chiamato **dopo** che tutti i dock esistono, e va protetto (se ritorna
  `False` perché lo stato salvato è di una versione precedente con altri dock, applica il
  layout di default invece di lasciare una finestra rotta). Versiona la chiave
  (`ui/window_state_v2`) così un layout salvato prima di questo stage viene semplicemente
  ignorato invece di produrre un aggancio parziale.

Layout di default (deve stare in ~920px di altezza, vedi D29): colonna sinistra Layers +
Steps; colonna destra Parameters + Tool Options; Mood e Custom Effects **in tab insieme** in
basso a sinistra. Canvas al centro.

**Verifica Stage 3**: script UI che conta 6 dock, ne sposta uno via
`addDockWidget(Qt.RightDockWidgetArea, dock)`, salva/ripristina lo stato e verifica che la
posizione sopravviva; più il controllo di `minimumSizeHint().height()` della finestra (deve
restare ben sotto gli 900px, come dopo il fix D29). Poi Paolo lo guarda: il riordino a mano è
esattamente la cosa che va provata a mano.

---

## Stage 4 — Strumenti di disegno (testo, pennello, riempimento, color picker)

È lo stage più grosso e quello con le decisioni architetturali più delicate. **Sono già
prese, qui sotto: non reinventarle.**

### 4.1 Il modello: dove finiscono i pixel dipinti

Oggi: `Layer.source` sono pixel immutabili, `Layer.pipeline` è la parte non distruttiva,
l'undo salva la *struttura* del documento (`document_to_dict`, senza pixel) e i pixel vivono
in `MainWindow._layer_sources` indicizzati per id.

Decisioni:

1. **Il pennello e il riempimento dipingono sul livello selezionato**, come in Photoshop.
   Non si crea un livello speciale "paint": se l'artista vuole dipingere su un livello
   separato, aggiunge un livello e dipinge lì (vedi 4.6, "New Empty Layer").
2. **Una pennellata muta `layer.source` in place.** È l'unica eccezione al vincolo 2 di
   `CLAUDE.md`, ed è deliberata: creare un array nuovo per ogni pennellata su una foto da
   24MP significherebbe ~96MB a tratto. La regola diventa: *gli effetti non mutano mai i
   pixel; solo gli strumenti di disegno lo fanno, e solo sull'array del livello selezionato*.
   Documentala nel docstring di `glitcher/canvas.py` e come nuova voce in `CLAUDE.md`.
3. **Conseguenza obbligatoria — `duplicate_layer` deve copiare l'array, non condividerlo.**
   Oggi lo condivide (D40, era sicuro perché nessuno mutava). Con il pennello, dipingere su
   una copia dipingerebbe anche sull'originale. Cambia `duplicate_layer` in
   `np.array(layer.source)` e **aggiorna il test** `test_duplicate_layer_inserts_a_copy_above_with_a_new_id`
   che oggi asserisce `copy.source is original.source`: deve diventare `is not` + confronto
   di uguaglianza dei valori. Stessa attenzione ovunque un array venga condiviso tra due id.
4. **La pennellata "bagnata" non tocca i pixel finché non si rilascia il mouse.** Durante il
   trascinamento il tratto si accumula in un buffer trasparente delle dimensioni del livello
   (una `QImage` ARGB32 su cui si disegna con `QPainter`, che dà linee antialiasate e
   pennello morbido gratis) e viene mostrato dall'overlay dello Stage 1. Al rilascio: il
   buffer viene composto sull'array del livello (una sola volta, sul solo bounding box
   toccato) e si registra un'entry di undo. Questo dà: zero copie per movimento del mouse, un
   solo `_render_preview` per tratto, e un undo per tratto invece che per pixel.
5. **Coordinate.** Il click arriva in coordinate di scena → documento (dividi per
   `_preview_scale()`) → **locali al livello**. Serve una funzione pura nuova in
   `glitcher/canvas.py`:
   ```python
   def document_to_layer_point(layer: Layer, x: float, y: float) -> tuple[float, float]
   ```
   che inverta posizione, scala e rotazione del livello (l'inverso esatto di
   `_layer_placement`: sottrai x/y, ruota di `-rotation` attorno al centro, dividi per
   `scale`). **Va testata a parte** (Qt-free, andata e ritorno su livelli scalati e ruotati,
   tolleranza sub-pixel), perché un errore qui si manifesta come "il pennello dipinge nel
   punto sbagliato" ed è frustrante da diagnosticare dall'UI. Anche il *diametro* del
   pennello va diviso per `layer.scale`.

### 4.2 Undo dei pixel

`ui/history.py` oggi tiene dizionari e li confronta con `==` per deduplicare. Una patch di
pixel numpy lì dentro solleverebbe *"truth value of an array is ambiguous"* — lo stesso
motivo per cui `Layer` è `@dataclass(eq=False)` (vincolo 8).

Decisione: introdurre un tipo di entry esplicito.

```python
@dataclass(eq=False)          # eq=False: identità, mai confronto sui pixel
class PixelPatch:
    layer_id: str
    x: int
    y: int
    before: np.ndarray        # (h, w, 4) del solo bounding box toccato
    after: np.ndarray
    def __deepcopy__(self, memo): return self   # immutabile per contratto: niente copie
```

`UndoStack` resta agnostico (tiene `Any`); `MainWindow._restore` diventa un dispatch: dict →
ripristino documento come oggi, `PixelPatch` → riscrive il rettangolo con `before` (undo) o
`after` (redo). **Attenzione**: `UndoStack.undo()` restituisce lo stato *precedente*, quindi
per le patch serve sapere in che direzione si sta andando — la via più semplice è che
`_undo`/`_redo` guardino l'entry attraversata, non solo quella di destinazione. Progetta
questo pezzo con cura e coprilo con un test dedicato (dipingi → undo → i pixel tornano;
redo → tornano dipinti; dipingi due volte → due undo distinti).

Ricorda che `_capture_history` è chiamato dentro `_render_preview`: dopo una pennellata il
documento (struttura) è invariato, e `UndoStack.push` deduplica gli stati identici, quindi
non si creerà un'entry doppia. **Verificalo invece di darlo per scontato.**

### 4.3 I quattro strumenti

Tutti vivono in `ui/tools/` (nuovo package: un file per strumento più un `base.py`), e sono
oggetti semplici con un'interfaccia minima — niente gerarchia elaborata, niente registry
dinamico: sono quattro, si importano per nome.

```python
class CanvasTool:
    name, label, icon, shortcut, cursor, hint      # hint = riga per la status bar
    def options_widget(self) -> QWidget            # per il dock Tool Options
    def press(self, ctx, point) / move(...) / release(...)
```
`ctx` è un piccolo oggetto passato da `MainWindow` con quello che serve (livello selezionato,
colore corrente, funzione per committare una patch, funzione per richiedere un re-render) —
**non** passare `MainWindow` stesso, altrimenti gli strumenti diventano impossibili da
testare.

- **Brush** (`B`): dimensione (1-500px, in pixel documento), durezza (0-100%, resa come
  gradiente radiale nel `QBrush`), opacità, colore. Traccia interpolata tra i punti di
  `move` (altrimenti a mouse veloce escono puntini staccati). Tasto `[` / `]` per
  dimensione ±, come in ogni editor.
- **Fill** (`G`): riempimento a secchiello con tolleranza (0-255) e opzione "riempi tutto il
  livello". Usa `PIL.ImageDraw.floodfill(img, xy, value, thresh=tolleranza)` — è già in
  Pillow, non scrivere un flood fill a mano. Lavora sul livello a piena risoluzione.
- **Picker** (`I`): preleva il colore **dal composito renderizzato** (quello che l'artista
  vede, effetti inclusi), non dai pixel sorgente del livello — è ciò che ci si aspetta da un
  contagocce. Aggiorna il colore corrente; mostra il valore RGB/HEX nella status bar mentre
  si passa sopra.
- **Text** (`T`): click sul canvas → dialog (testo multilinea, font via `QFontComboBox`,
  dimensione, colore, allineamento) → **crea un nuovo livello** con il testo rasterizzato
  (bbox del testo + 8px di margine), posizionato al punto cliccato, nominato con le prime
  parole del testo.
  Perché un livello e non pixel sul livello corrente: il testo diventa spostabile con Move,
  glitchabile con la sua pipeline, cancellabile e ri-modificabile — tutto riusando i livelli
  che già esistono, invece di inventare un modello di oggetti-testo.
  Per la ri-modifica: nuovo campo `Layer.text_spec: dict | None` (testo, font, size, colore,
  allineamento). **Vincolo 8**: specchialo in `layer_to_dict`/`layer_from_dict` e gestiscilo
  in `ui/project_io.py` (un livello di testo si salva comunque come PNG sidecar per lo
  Stage 0.1, ma con lo spec resta ri-editabile dopo la riapertura). Doppio click sul livello
  nel pannello Livelli → se ha `text_spec`, riapre il dialog invece del rinomina.
  Rasterizzazione con `QPainter` su `QImage` (font di sistema, niente file .ttf da cercare).

### 4.4 Colore corrente e Tool Options

- Il colore corrente è stato di `MainWindow` (foreground + background, con scambio su `X`
  come da convenzione), mostrato in un widget swatch nella toolbar che apre `QColorDialog`.
- Il dock **Tool Options** mostra il `options_widget()` dello strumento attivo e nient'altro
  (stesso pattern di `_replace_param_panel`). Quando lo strumento non ha opzioni (Pan, Move),
  mostra un `EmptyPanel` con una riga che spiega cosa fa lo strumento — non lasciarlo vuoto.

### 4.5 Threading

Pennello e riempimento lavorano su array a piena risoluzione: il commit di un tratto su una
foto 24MP è comunque solo il bbox toccato (millisecondi), quindi **può restare sincrono**.
Il riempimento "tutto il livello" e il flood fill su 24MP no: profilali su
`img_test/panorama.png` e, se superano ~150ms, spostali su `DocumentOpWorker` (esiste già,
generico, D40). Non decidere a priori: misura.

### 4.6 Contorno

- Nuova voce **Layer ▸ New Empty Layer** (livello trasparente a dimensione canvas) — serve
  per avere dove dipingere senza rovinare una foto.
- `Layer.source` di un livello dipinto non ha un file: lo Stage 0.1 lo copre già.

**Verifica Stage 4**: `pytest -q` con i nuovi test Qt-free (`document_to_layer_point` andata
e ritorno; `PixelPatch` undo/redo; flood fill che non esce dai bordi); script UI che simula
una pennellata chiamando press/move/release con coordinate note e verifica che (a) i pixel
cambino solo dentro il bbox atteso, (b) un undo li riporti identici byte per byte, (c)
dipingere su un livello duplicato non tocchi l'originale, (d) il testo crei un livello nuovo
con `text_spec` valorizzato che sopravvive a un round-trip di `document_to_dict`. Poi Paolo
prova gli strumenti a mano: questo stage **non è finito** finché non l'ha fatto.

---

## Stage 5 — Maschere dipinte a mano

Dipende dallo Stage 4 (riusa il motore di pennellata) e lo Stage 1 (riusa l'overlay).

Aggiungere alle forme esistenti di `glitcher/mask.py` la forma `"painted"`: la maschera non
è più geometria ma un canale raster in scala di grigi, alla risoluzione del livello.

Decisioni:

- Il raster **non** finisce nel JSON del preset: `step.mask["shape"] == "painted"` porta con
  sé una chiave `mask_id` (uuid) e i pixel vivono in un dizionario in memoria
  (`MainWindow._mask_rasters[mask_id]`), salvati su disco come PNG in scala di grigi accanto
  al preset/progetto (stesso meccanismo sidecar dello Stage 0.1: `<file>.assets/mask_<id>.png`).
  Un preset condiviso senza la sua cartella assets deve caricare comunque, degradando la
  maschera a `"none"` con un avviso in status bar — mai un errore bloccante.
- `build_mask` accetta un parametro opzionale `raster: np.ndarray | None` e, per
  `shape="painted"`, lo ridimensiona alla dimensione richiesta (`PIL` bilineare) invece di
  calcolare geometria. Il ridimensionamento è quello che fa funzionare la stessa maschera a
  scala di preview e a piena risoluzione, senza altro lavoro.
- UI: nella sezione "Mix & Mask" un bottone **Paint Mask** attiva una modalità in cui il
  pennello dipinge *sulla maschera dello step selezionato* invece che sui pixel; il canvas
  mostra la maschera come sovrapposizione rossa semitrasparente (convenzione quick-mask, la
  riconosce chiunque venga da Photoshop). Uscita dalla modalità con `Esc` o rilasciando il
  bottone.
- La cache di render per-livello (`_layer_cache_key`, D36) usa `tuple(sorted(step.mask.items()))`:
  con una maschera dipinta la chiave contiene solo `mask_id`, che non cambia quando i pixel
  della maschera cambiano → **la cache restituirebbe un render stale**. Aggiungi al dizionario
  della maschera un contatore di revisione (`rev`, incrementato a ogni pennellata) che entra
  nella chiave. È il tipo di bug che passa i test e si vede solo a mano: mettilo nel test.

**Verifica Stage 5**: test Qt-free (una maschera raster a metà immagine produce un mix a metà
immagine; la stessa maschera a scala 0.25 copre la stessa frazione; `rev` diverso ⇒ chiave di
cache diversa); prova a mano con Paolo.

---

## Stage 6 — Hint e descrizioni ovunque

Richiesta esplicita di Paolo: "strutturata per aiutare con ogni hint possibile l'artista".

- **Ogni sezione/dock** ha una riga di descrizione in cima (`class="muted-sm"`, una frase:
  cosa fa questo pannello e quando serve) e un tooltip sul titolo. Contenuto da scrivere per
  tutti e 6 i dock — non lasciare testo generico tipo "Layers panel".
- **Stati vuoti guidati**: ogni pannello vuoto spiega il passo successivo invece di mostrare
  una lista vuota (il pannello Custom Effects lo fa già, gli altri no). Il canvas vuoto
  sostituisce `"Open an image to begin"` con i tre passi iniziali (apri un'immagine →
  aggiungi un effetto → salva), disegnati in `paintEvent` con i colori del tema.
- **Verifica di completezza come test** (stessa idea di
  `test_effect_and_params_are_documented`, che ha funzionato bene): un test che itera su tutti
  gli effetti e fallisce se `description` è più corta di ~40 caratteri o se un `help` di
  parametro è più corto di ~20 — oggi il test controlla solo che non siano vuoti, e alcune
  descrizioni sono monche. Sistema quelle che il nuovo test fa fallire.
- **Help ▸ Keyboard Shortcuts**: dialog con l'elenco completo, generato **leggendo le
  `QAction` reali** (`self.findChildren(QAction)` + `shortcut()`), non da una lista scritta a
  mano che diventerà stale. Raggruppato per menu.
- **Help ▸ Getting Started**: una pagina breve (QTextBrowser con HTML statico) che spiega il
  modello mentale dell'app: livelli → pipeline per livello → mix/maschera → export. Cinque
  paragrafi, non un manuale.
- Il tooltip di ogni voce del menu "+ Add effect" mostra già l'anteprima (D37): aggiungi
  anche la `description` dell'effetto sotto l'immagine nel popup.

---

## Stage 7 — Extra confermati da Paolo

Indipendenti tra loro; fanne uno alla volta, ognuno è piccolo.

### 7.1 Scacchiera per la trasparenza
Disegnata in `PreviewLabel.drawBackground` (non un pixmap tileato costruito a mano: usa un
`QBrush` con un `QPixmap` 16×16 generato una volta), solo nell'area del canvas, con i due
grigi presi dal tema (`surface`/`surface_alt`) così cambia con light/dark. Aggiungi anche un
bordo 1px `border` attorno al canvas, così si vede dove finisce il documento.

### 7.2 Miniature nel pannello Livelli
`PreviewWorker` già produce le thumbnail per-step; estendilo per produrre anche una
thumbnail per livello (48px, stesso `THUMB_MAX_SIDE`) e passale a `LayersPanel.set_layers`.
**Non** renderizzarle sul thread UI (vincolo 6). Se il numero di livelli è alto, riusa la
`layer_cache` esistente invece di renderizzare due volte.

### 7.3 Autosave e recupero
`QTimer` ogni 3 minuti: se il documento è "sporco" (esiste già
`_has_unsaved_document_changes`, D32), salva in `~/.image_glitcher/autosave.glitchproj`
(più la cartella assets dello Stage 0.1) **su un worker**, non sul thread UI. All'avvio, se
il file esiste ed è più recente dell'ultimo salvataggio esplicito, proponi il recupero con un
dialog. Cancella l'autosave a chiusura pulita — è la sua assenza a dire "l'app è morta male".

### 7.4 Confronto prima/dopo con slider
Barra verticale trascinabile sul canvas: a sinistra l'originale (il composito senza le
pipeline), a destra il glitchato. Richiede un secondo render "pulito" — fallo **nello stesso
`PreviewWorker`** (che ha già il documento in mano: renderizza una seconda volta con le
pipeline svuotate) e tienilo in cache finché i livelli non cambiano, invece di lanciare un
secondo worker. Attivo solo quando la modalità Compare è accesa (azione nella toolbar,
gruppo Canvas), altrimenti non costa nulla.

### 7.5 Proof a 100% (risolve A12)
Un'azione **Proof** renderizza la sola porzione di documento attualmente visibile nel
viewport a `scale=1.0` e la mostra al posto della preview finché non si tocca qualcosa.
Serve perché oggi i parametri espressi in pixel (raggio di blur, `dx` di `rgb_shift`,
`block_size`…) rendono più forti nella preview che nell'export: la pipeline viene applicata
*dopo* il ridimensionamento del livello (`_render_layer_pixels`).
**Non** cambiare il comportamento di rendering degli effetti per "aggiustare" la cosa:
cambierebbe l'aspetto di ogni preset e di ogni effetto esistente. Il proof mostra la verità,
punto. Va su worker (è un render a piena risoluzione), con l'indicatore di stato già
esistente, e la status bar deve dire chiaramente che si sta guardando un proof.

---

## Fuori scope (deciso, non dimenticato)

- **Strumento di selezione (marquee/lazo)**: Paolo l'ha escluso, si sovrappone alle maschere
  dipinte dello Stage 5.
- **Maniglie di resize/rotazione interattive** sul livello selezionato: lo Stage 1 disegna le
  maniglie come indicatore visivo, ma non le rende trascinabili. Scala e rotazione restano
  nei campi del pannello Livelli.
- **Righelli, guide, snap**.
- **Gruppi di livelli**, maschere di livello (diverse dalle maschere per-step).
- **Editor di curve** (D41: `levels` copre il caso, un editor di curve richiede un widget
  dedicato).
- **Cambiare il modello di rendering preview↔export** (vedi 7.5 e `CLAUDE.md` A12).

## Rischi noti, in ordine di probabilità

1. **Lo Stage 3 (dock) tocca `_build_ui` e la persistenza del layout**: è il cambio con più
   probabilità di rompere qualcosa di invisibile ai test. Fai commit prima di iniziarlo e
   verifica a mano che tutti i pannelli funzionino ancora (selezione step, parametri, mood,
   custom effects) prima di passare oltre.
2. **Lo Stage 4 introduce la mutazione dei pixel** in un codebase costruito sull'immutabilità.
   Il punto di rottura più probabile è un array condiviso tra due livelli (duplicate, undo,
   `snapshot_document` verso un worker). Quando un pixel "appare dove non dovrebbe", cerca lì.
3. **La geometria della maschera (1.2) sulle immagini non quadrate**: il test suggerito esiste
   proprio per questo, non saltarlo.
4. **La cache di render per-livello (D36) è invisibile finché non dà un frame stale**: ogni
   volta che aggiungi uno stato nuovo che influenza i pixel di un livello (maschera dipinta,
   pennellate, `text_spec`), chiediti se entra in `_layer_cache_key`.
