# Glitcher per Mac

La build per Mac la fa GitHub (non serve un Mac): workflow `.github/workflows/macos.yml`.

## Creare una nuova build
1. Su GitHub: scheda **Actions** > **macos** > **Run workflow** (ramo `main`).
2. Il workflow costruisce l'app per Apple Silicon e per Intel, le fonde in un solo Glitcher.app
   (`fuse_apps.py` + il lanciatore `launcher.c`), la prova su entrambi e pubblica
   `Glitcher-Mac.dmg` (dentro c'è solo Glitcher.app, che parte da lì con doppio clic; il
   workflow lo prova montando il .dmg in sola lettura) nella release **mac-test**.
3. Per aggiornare il file nella cartella principale: scaricare `Glitcher-Mac.dmg` dalla release
   mac-test e committarlo al posto del vecchio (resta sotto i 100 MB di GitHub).
4. Con un tag `v...` la build Mac si aggiunge alla release di quella versione.

## Prima apertura
Senza notarizzazione Apple, macOS blocca l'app la prima volta: Impostazioni di Sistema >
Privacy e sicurezza > in fondo **Apri comunque**. È l'unico passaggio: lo splash su Mac è
un'animazione in una finestra sua, non cattura lo schermo e non chiede permessi.

## Togliere anche "Apri comunque" (firma + notarizzazione)
Serve l'Apple Developer Program (99 $/anno). Poi, in GitHub > Settings > Secrets and variables >
Actions, cinque secret; il workflow li usa da solo (`sign_and_notarize.sh`):
- `MACOS_CERT_P12`: certificato "Developer ID Application" esportato da Accesso Portachiavi
  come .p12, in base64 (`base64 -i cert.p12 | pbcopy`);
- `MACOS_CERT_PASSWORD`: la password scelta all'esportazione del .p12;
- `APPLE_ID`: l'Apple ID dell'account sviluppatore;
- `APPLE_TEAM_ID`: il Team ID (10 caratteri, in developer.apple.com > Account > Membership);
- `APPLE_APP_PASSWORD`: una password per app creata su appleid.apple.com.

Log degli errori: `~/.image_glitcher/logs/glitcher.log`.
