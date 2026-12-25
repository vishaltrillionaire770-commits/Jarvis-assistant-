# JARVIS Android app (standalone, Gemini-powered)

No server, no LAN address, no Python backend to run anywhere. Open the
app, paste a free Gemini API key once, and chat — that's the whole setup.

## How it works
- The whole app is this APK: a WebView loading a small bundled
  HTML/CSS/JS chat UI (`app/src/main/assets/`), served from a real
  `https://appassets.androidplatform.net/` origin via
  `androidx.webkit`'s `WebViewAssetLoader` (not `file://`, so `fetch()`
  and `localStorage` behave exactly like a normal website).
- Your message first goes through a few deterministic, instant, on-device
  actions (no network, no Gemini call) handled by a Kotlin↔JS bridge:
  "open `<app>`" / "`<app>` kholo" (launches any installed app by name),
  "open `<url>`", "battery"/"storage" status, "vibrate". These call real
  Android APIs (`PackageManager`, `BatteryManager`, `StatFs`) directly.
- Anything else is sent straight to the Gemini API
  (`generativelanguage.googleapis.com`) from the phone using your own
  key, for real conversational understanding in English/Hindi/Hinglish.
- Chat history is kept in the WebView's own `localStorage`, so it
  survives closing and reopening the app.

## Get a Gemini API key
Go to **aistudio.google.com/apikey** (free), sign in, create a key, paste
it into the app on first launch. It's stored only in the app's private
storage on your phone (`SharedPreferences`) and sent only to Google's
API — nothing else sees it, and there's no server of mine in between.

## Building the APK
Same two options as any Android project — see the root `README.md` for
the full explanation of why this can't be compiled directly in the
sandbox this was authored in (no Android SDK / blocked Google Maven):

- **Android Studio**: open `android-app/`, Build → Build APK(s).
- **GitHub Actions** (`.github/workflows/build-apk.yml`, already
  included): push this repo to your own GitHub, the workflow builds it
  automatically and commits the result to `dist/app-debug.apk` in the
  repo (artifact *downloads* go through Azure blob storage, which some
  sandboxes — including mine — can't reach; a plain committed file
  avoids that entirely and is `git pull`-able from anywhere).

## What's NOT in this version (by request — kept intentionally simple)
No LAN server, no file/system/computer-control tools beyond the few
listed above, no voice. If you want the fuller desktop assistant (file
management, documents, system monitoring, web research, computer
control, voice) see the Python project in the repo root — that's a
separate, independent thing from this phone app and still needs its own
machine to run on.
