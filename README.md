# Ping Pong Android build project

This is an Android packaging project for the supplied `ping_pong_v13.py` game.
The game source is included as `main.py`; it has not been rewritten.

## Build the APK with GitHub Actions

1. Create a new GitHub repository.
2. Extract this ZIP and upload **all its contents** to the repository.
3. Open the repository's **Actions** tab.
4. Select **Build Android APK** and press **Run workflow** (or push to `main`).
5. When the workflow finishes, open its run and download the
   `ping-pong-debug-apk` artifact. The APK is inside that downloaded ZIP.

The first Android build can take a while because Android build tools and
Python-for-Android dependencies must be downloaded.

## Build locally

Install the Android SDK/NDK, Java 17, Buildozer and its system dependencies,
then run:

    buildozer -v android debug

The resulting APK is placed in `bin/`.

## Notes

- The build requests internet permission because online multiplayer connects
  to the game's MQTT relay.
- This is a debug APK for testing, not a Play Store release build.
- The build workflow uses the Pygame Android recipe. If upstream Android
  packaging dependencies change, the build may need a recipe/version update.
