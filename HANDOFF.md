# Handoff — image_glitcher

> **Documento di ripresa da contesto pulito — leggere SOLO questo file per sapere dove si è e
> cosa fare ora.** Base di conoscenza stabile (vincoli, decisioni aperte) in `CLAUDE.md`; decisioni
> prese in `DECISIONI.md` (append-only); misure in `FATTI.md` (append-only); dettaglio forense di
> ogni sessione in `execution/<data>-<argomento>.md` (mai riscritto).
>
> Aggiornare la checklist dopo ogni passo verificabile, non solo a fine sessione.

---

## Checklist di ripresa

### Stato (verificato 2026-11-02)

- Branch `main` (locale): **64 commit davanti a `origin/main`**, nessuno pushato. Contiene le wave
  del piano v3: **0, A, B, C** (fino a `e492f45`), poi **D** (D1 apertura asincrona, D2 clipboard e
  command palette, D3 editor mood), **E** (E1 tracce di animazione, E2 accessibilità, E3 immagine
  d'esempio). Ultimo merge: `fbb19f8` (E2). Dettaglio delle decisioni in D71–D76, delle misure in
  FATTI #59–#63.
- Tag `v0.6.0` locale, annotato, su `8f37812` (non pushato).
- `.venv/bin/python -m pytest -q`: **1429 passed, 2 skipped** (2,06 s).
- Pyflakes: **3 warning** su `glitcher ui scripts` (tutti unused import), **13** includendo `tests/`.
- File più lungo nel perimetro: `ui/window/file_io.py`, **717 righe** (sotto gli 800).
- **Harness `scripts/ui_harness.py` (2026-11-02, un run alla volta, HEAD `3fed40a`):** 626/626 in tutte e 5 le modalità (dark, light, scale 1.5, scale 2, 1280x600), exit 0. I blocchi dei run precedenti erano dovuti a harness paralleli di altri agenti (FATTI #62).
- Working tree: `animation.gif` è untracked e non è committato (da decidere a mano).

### In corso

- **2026-12-10, interfaccia più leggera (D77)**: tema arrotondato e più arioso, layout v8 (Effetti sopra Livelli, Mood sotto Parametri, Custom Effects nascosto), opzioni avanzate del Mood sotto "More options", menu Effects, tutorial a 9 passi. Manca il riscontro a mano dell'utente.
- **Wave F**: gate verde, fix del QA mergiati. Mancano i residui minori del QA (lista Layers a 1280x600, swatch, hint dell'explorer) e la prova a mano di Paolo.
- **Piano v4 (wizard)**, `execution/2026-11-01-plan-v4-wizard-intuitive-ui.md`: in attesa delle
  risposte di Paolo alle 9 domande (Q1–Q9), soprattutto Q6 (lingua) e Q7.

### Prossimo passo

1. Residui QA a 1280x600 (`execution/2026-11-02-qa-report.md`).
2. Prova a mano di Paolo (lista sotto).
3. Attendere le risposte di Paolo alle 9 domande del piano v4.

### Da fare a mano da Paolo (non delegabile)

1. Provare l'app (`python -m glitcher` in background), in particolare della v3:
   - barra strumenti verticale e swatch del colore;
   - tasto C/`\` per vedere prima/dopo su tastiera italiana;
   - zoom animato;
   - sRGB ed EXIF con una foto iPhone in Display P3 (apertura, salvataggio, verifica dei metadati);
   - mood personali (`~/.image_glitcher/moods/`), intensità e seed;
   - toast "Show in Folder";
   - miniature su Retina;
   - tema chiaro e "follow system theme".
2. Riscontro della Wave A (focus da tastiera sulla toolbar: 1 bottone su 26 raggiungibile con Tab,
   Fatti #52; contrasto dei token light; blend mode nel pannello Layers e nello step).
3. Scrub dei valori (drag, Shift, doppio clic, clic destro); explorer con rete vera e con
   `~/.image_glitcher/explorer_keys.json`; History con pennellate; layout su 1280×800.
4. Provare Wave D/E: apertura asincrona (file grande, file corrotto), palette Ctrl+K, editor mood,
   tracce di animazione dal dialog, "Try an Example".
5. Decidere la release v0.6.0 (tag locale, push solo su richiesta).
6. Decidere **come si vende** (A15) e verificare le licenze degli algoritmi portati (A16).

### Residui aperti

- Anteprima del primo e dell'ultimo frame nel dialog di animazione.
- EXIF opt-in nel batch.
- Precisione dell'intensità nell'editor mood.
- 30 worktree vecchi in `.claude/worktrees/` (gitignorati) da ripulire.

### Decisioni aperte che bloccano

A15 e A16 bloccano solo la spedizione commerciale. A17 (riscontro a mano di Paolo sul lavoro v3)
blocca la release. Il gate harness (Prossimo passo 1) blocca il merge di Wave F. A12 (fedeltà
preview↔export dei parametri in pixel) non è bloccante.

### Limiti noti

- Annullare un download non ferma quello già nel pool: `cancel_download` agisce sui job in coda.

### Come lavorare con gli agenti (`.claude/agents/`, gitignorati)

- Opus 5 (`claude-opus-5-5`): `architect` pianifica, `deep-debugger` cerca cause radice, `deep-reviewer` fa review pre-merge.
- Sonnet 5 (`claude-sonnet-5-5`): `ui-dev` per `ui/`, `effect-dev` per `glitcher/`, `test-writer` per i test, `ui-qa` per il QA visivo (solo report).
- Haiku 5.5 (`claude-haiku-5-5`): `gate-runner` (pytest, pyflakes, righe >800), `docs-keeper` (questi documenti), `repo-scout` (dove vive un simbolo).

---

## Note di processo

- Il piano v2 (§1) assegna D58–D65 alle decisioni di Wave 1–3, ma in `DECISIONI.md` non ci sono
  quelle numerazioni: la tabella passa da D57 a D66 (release v0.5.0), e il lavoro Wave 3 è D67–D70.
  Il piano resta la fonte di quei dettagli (D64 = explorer, D65 = History).
- Le etichette di wave del piano v3 (D1–D3, E1–E3) non sono numeri di `DECISIONI.md`: D1 è già la
  decisione del 2026-08-21. Le decisioni prese in quelle wave sono D71–D76.

## Storia in breve

- Ondate 1–5 (CLI, UX, tema, mood, sidebar, formati) fino al 2026-08-21; sesta–quindicesima
  (effetti, canvas a livelli `v0.3.0`, effetti da `generateme`, bump 0.4.0) fino al 2026-09-14.
- Pro-UI (D43–D50, piano `execution/2026-09-13-pro-ui-tools-plan.md`); sessione pro-product del
  2026-10-04 (D51–D57) e Wave 1 del piano v2 con release `v0.5.0` (D66, 2026-10-04).
- Wave 2 (`ce0c5bb`, `581be81`, `3813576`) il 2026-10-06; Wave 3 (D67–D70) il 2026-10-31.
- Piano v3 (`execution/2026-11-01-plan-v3-improvements.md`): Wave 0, A, B, C mergiate su `main` in
  locale il 2026-11-01 (`e492f45`); Wave D (`4c44569`, `51f2ea3`, `14246c9`) ed E (fino a
  `fbb19f8`) mergiate il 2026-11-01/02. Wave F in corso.
