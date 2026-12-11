# 2026-10-04 — Piano "prodotto pro, vendibile" (Opus 5.5)

Richiesta di Paolo: "usa graphify sul progetto. poi riprendiamo da dove eravamo rimasti e
miglioriamolo. Voglio un prodotto spaziale, da professionisti, da poter mettere in vendita."

Branch: `feature/pro-product` (da `docs/split-claude-md`). Un commit per stage.

## Strumenti usati

- `graphify update .` → `graphify-out/` (gitignored): 1694 nodi, 5150 archi, 88 community.
  God node #1: `MainWindow` (207 archi, `ui/main_window.py` 3147 righe).
- **Screenshot offscreen**: `QT_QPA_PLATFORM=offscreen` + `widget.grab().save(png)` funziona
  senza permesso di screen-recording — per la prima volta in questo progetto si può *vedere*
  la UI senza Paolo. Harness in scratchpad (`harness.py` + `sc_*.py`).

## Difetti trovati guardando (2026-10-04, finestra 1600x1000, layout di default)

1. Canvas schiacciato a ~320px: `_apply_default_dock_layout` dà 940px al dock Parameters.
2. "Mix _Mask": la `&` di "Mix & Mask" interpretata come mnemonic.
3. Gergo interno visibile: "Pick a tool … (Stage 4)".
4. Toolbar incoerente: "Save Project" e "Export Animation" come testo (nessuna icona collegata,
   l'icona `animate` esiste ma non è usata).
5. Icone sfocate su Retina: `make_icon` disegna a 20px fisici senza devicePixelRatio.
6. Riga bottoni Steps più larga del dock → "Remove" fuori vista + scrollbar orizzontale.
7. Zoom bar: slider schiacciato a ~30px.
8. Param float = solo spinbox, param int = slider+spinbox: incoerente.
9. Testo descrittivo dei dock troncato ("applied top to botto").

## Stage

- [x] **A — Layout/shell**: canvas dominante, colonne laterali strette, Tool Options in tab con
      Parameters (auto-raise al cambio tool), zoom + info documento nella status bar, toolbar
      solo icone, icone HiDPI, fix mnemonic/gergo, riga Steps a icone.
- [x] **B — Controlli parametri**: campo "scrub" unico per Int/Float (drag per cambiare,
      Shift = fine, doppio clic = digita, reset al default).
- [x] **C — Robustezza**: dati utente corrotti (custom effect JSON, progetti, settings) non
      devono mai bloccare l'avvio.
- [x] **D — Identità**: icona app, About con versione.
- [x] **E — Spezzare `main_window.py`** sotto le 800 righe guidati dal grafo.
- [x] **F — Benvenuto + Open Recent**: `ui/welcome_panel.py` al posto del testo dipinto nel
      canvas vuoto (logo, Open Image/Open Project, recenti cliccabili, hint drop), alternato al
      canvas con un `QStackedWidget`; File ▸ Open Recent (`ui/recent_files.py`, QSettings).
