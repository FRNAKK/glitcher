# Glitcher.exe per Windows

Crea un eseguibile che apre Glitcher senza prompt dei comandi.

1. Doppio clic su `packaging\windows\build_exe.bat` (serve Python 3.10+ installato).
2. Al termine l'app è in `dist\Glitcher\` — avviarla con `dist\Glitcher\Glitcher.exe`.
   La cartella va tenuta intera (l'exe usa i file accanto a sé); per comodità creare un
   collegamento all'exe sul Desktop.

Note
- Build "one-folder" e senza console: l'avvio è rapido, gli errori finiscono in
  `%USERPROFILE%\.image_glitcher\logs\glitcher.log`.
- Dopo aver modificato il codice, rilanciare `build_exe.bat` per aggiornare l'exe.
- `.venv-build\`, `build\` e `dist\` sono generati e si possono cancellare.

Exe in un file unico (quello nella cartella principale del repository)
- Dalla root: `.venv-build\Scripts\python -m PyInstaller --noconfirm --clean packaging\windows\Glitcher_onefile.spec`
  (prima `packaging\windows\make_icon.py build\glitcher.ico` per l'icona), poi copiare
  `dist\Glitcher.exe` nella cartella principale.
