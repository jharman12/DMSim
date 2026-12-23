# Restoring DMSim on Linux

Use Python 3.12 with venv and pip. The desktop app requires a graphical session and the system libraries for Qt 5. The legacy OCR tool also needs Tesseract.

## Restore the four working directories

From the directory that will contain the project, run the following once on a fresh clone.

```bash
git clone -b main https://github.com/jharman12/DMSim.git DMSim
cd DMSim
git worktree add --track -b codex/combat-phases-1-2 ../DMSim-combat origin/codex/combat-phases-1-2
git worktree add --track -b codex/warcraft-characters .worktrees/warcraft origin/codex/warcraft-characters
git worktree add --track -b codex/wrath-campaign .worktrees/wrath origin/codex/wrath-campaign
git branch --track bonusAction origin/bonusAction
git branch --track walls origin/walls
git worktree list
git branch -vv
```

These commands recreate the original arrangement. The last two branches remain available without additional working directories. Each worktree shares Git history and has independent checked-out files.

## Install and run

From any of the four working directories, create its own environment.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python App/main.py
```

In the Wrath checkout append `--wrath` to the launch command to select the campaign. The Windows launchers and Windows virtual environment are unnecessary. On a headless system run the automated tests with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests`.

## Offline fallback

If GitHub is unavailable, extract the private migration archive and substitute a local clone for the first command above.

```bash
git clone -b main /path/to/DMSim.bundle DMSim
git -C DMSim remote set-url origin https://github.com/jharman12/DMSim.git
```

Continue with `cd DMSim` and the worktree commands. The archive's `local-files` folder contains loose reference files with their original relative paths. Copy them to the main checkout separately if needed. Keep the archive private. Campaign data stored outside the repository by installed applications needs a separate transfer.
