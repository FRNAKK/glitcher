# Glitcher per Mac

La build per Mac la fa GitHub (non serve un Mac): workflow `.github/workflows/macos.yml`.

## Creare una nuova build
1. Su GitHub: scheda **Actions** > **macos** > **Run workflow** (ramo `main`).
2. Il workflow costruisce l'app per Apple Silicon e per Intel, le fonde in un solo Glitcher.app
   (`fuse_apps.py` + il lanciatore `launcher.c`), la prova su entrambi e pubblica
   `Glitcher-Mac.dmg` (con sfondo guida, `make_dmg_background.py`) nella release **mac-test**.
3. Per aggiornare il file nella cartella principale: scaricare `Glitcher-Mac.dmg` dalla release
   mac-test e committarlo al posto del vecchio (resta sotto i 100 MB di GitHub).
4. Con un tag `v...` la build Mac si aggiunge alla release di quella versione.

## Prima apertura (app non firmata)
L'app non è firmata da Apple (serve l'Apple Developer Program, 99 $/anno), quindi macOS la blocca
la prima volta. Una delle due:
- **Impostazioni**: apri il `.dmg`, trascina Glitcher in Applicazioni, prova ad aprirla, chiudi
  l'avviso, poi Impostazioni di Sistema > Privacy e sicurezza > in fondo **Apri comunque**.
  (Su macOS 14 e precedenti basta anche: tasto destro sull'app > Apri > Apri.)
- **Terminale** (anche quando macOS dice che l'app "è danneggiata"):
  `xattr -cr /Applications/Glitcher.app` e poi aprirla normalmente.

## Differenze rispetto a Windows
- L'animazione d'avvio parte da uno schermo scuro invece che dal desktop "che si rompe": catturare
  lo schermo su Mac richiede il permesso Registrazione schermo, e chiederlo a ogni prima
  apertura sarebbe solo un fastidio.
- Log degli errori: `~/.image_glitcher/logs/glitcher.log`.
