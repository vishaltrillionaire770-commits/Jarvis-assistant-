# JARVIS Android app (WebView wrapper)

A real, complete Android Studio project — not a mockup — that wraps the
JARVIS web UI (chat, mic, tool/memory panels) in a native app with its own
launcher icon. It was written and reviewed carefully, but **could not be
compiled in the sandbox this was built in**: this environment has no
Android SDK and its network access is restricted to plain package
registries (npm/pip), not Google's Maven repo (`dl.google.com`) that the
Android Gradle Plugin needs. Trying to build it here fails immediately
with "connect_rejected, HTTP 403" on `dl.google.com` — that's a sandbox
limitation, not a problem with this code.

## What it actually does
- First launch: asks for your JARVIS server's address (e.g.
  `http://192.168.1.23:8777` — your computer's LAN IP + the port from
  `.env`) and saves it.
- After that: loads that address in a full-screen WebView with the same
  dark/cyan UI, pull-to-refresh, a progress bar, and the back button
  navigating in-page history before exiting.
- Requests the microphone permission the page asks for.

## Known limitation (platform, not a bug here)
Android's system WebView does **not** implement the Web Speech
`SpeechRecognition` API that the web UI's mic button uses — Chrome itself
supports it, embedded WebView does not. So inside this wrapper app, the
mic button in the UI won't produce text (it's silently a no-op). Voice
still works two other ways: (1) the PWA installed from Chrome directly
(see the main README) gets full Chrome, so its mic button works, or (2)
the Python backend's own `python run.py --voice` always-listening loop on
your computer, independent of any phone app.

## Option A — build it yourself with Android Studio (most control)
1. Install [Android Studio](https://developer.android.com/studio) (it
   installs the Android SDK for you).
2. File → Open → select this `android-app/` folder.
3. Let it sync (first time downloads Gradle + the Android SDK/AGP —
   needs a real internet connection, a few minutes).
4. Build → Build Bundle(s)/APK(s) → Build APK(s).
5. Find it at `app/build/outputs/apk/debug/app-debug.apk`, or click
   "locate" in the notification that appears when the build finishes.
6. Copy that file to your phone (USB, email, cloud drive, etc.) and open
   it there to install (Android will ask you to allow installs from that
   source the first time).

## Option B — let GitHub build it for you (no Android Studio needed)
1. Push this whole project (including `android-app/` and
   `.github/workflows/build-apk.yml`) to a GitHub repository you own.
2. Open the repo's **Actions** tab — "Build JARVIS Android APK" runs
   automatically (GitHub's own runners have real internet access to
   Google's Maven repo, which this sandbox doesn't).
3. When it finishes, open that run → **Artifacts** → download
   `jarvis-debug-apk` → unzip it → you have `app-debug.apk`.
4. Transfer it to your phone and install it the same way as Option A.

## Signing for release / the Play Store
This project only builds a debug APK (self-signed with Android's default
debug key — fine for installing on your own phone, not for distribution).
If you want a signed release build later, say so and I'll add the release
signing config and keystore instructions.
