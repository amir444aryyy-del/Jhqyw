# NEBULA RUNNER: QUANTUM EDITION v2

Android packaging starter for the existing Pygame game.

## Important
- The original game source is kept as `main.py`.
- This project uses **Pygame + SDL2**, not Kivy.
- Pydroid 3 is a way to run/test the Python source on Android; it does not itself produce a standalone APK.
- The GitHub Actions workflow attempts an Android debug build using Buildozer/python-for-android.
- Pygame's Android recipe/toolchain compatibility can vary. A green workflow run is required before considering the APK build successful. This ZIP does not contain a prebuilt APK.

## Upload to GitHub
1. Create a new empty repository on GitHub.
2. Extract this ZIP.
3. Upload the **contents** of `NEBULA-RUNNER-GITHUB` to the repository root (not the enclosing folder).
4. Open the repository's **Actions** tab.
5. Select **Build NEBULA RUNNER Android APK** and press **Run workflow**.
6. When the workflow finishes successfully, open its run and download the `NEBULA-RUNNER-APK` artifact.

## Run in Pydroid 3
Open `main.py` in Pydroid 3 and make sure its Pygame support is installed and working. The game source optionally uses NumPy; it can run without NumPy.

## Local desktop test
```bash
python -m pip install pygame
python main.py
```

## Project files
- `main.py`: original game source
- `buildozer.spec`: Android package configuration
- `.github/workflows/android.yml`: GitHub Actions build workflow
- `requirements.txt`: dependency note for desktop/Pydroid setup

## App icon
The launcher icon is `assets/icon.png` and is configured in `buildozer.spec`.
