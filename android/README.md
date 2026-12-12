# RAECN Sandbox for Android

A minimal Android app that shows the same sandbox page, bundled inside the app, fully offline.

- **No network.** The app has no INTERNET permission and blocks network loads; its fonts are
  built into the page. No ads, tracking, analytics or
  account, in keeping with New Future Now Studios' promise.
- **Same physics as the web version.** `app/src/main/assets/index.html` is generated from
  `web/RAECN_Sandbox.html` by `python tools/build_android_assets.py`.

## Build
**Easiest:** on GitHub, Actions → "Build Android (APK + AAB)" → Run workflow. It builds a
debug APK every time, plus signed store files once the keystore secrets are set (see
`SIGNING.md` in the project root, all doable from a phone).

**On a computer:**
1. Run `python tools/build_android_assets.py` from the project root (after any change to the
   page: `python tools/build_web.py` first).
2. Open the `android` folder in Android Studio (Ladybug or newer) and let it sync. It uses the
   Android Gradle Plugin 8.7.3, compile SDK 35, minimum Android 8.0 (API 26), Java 17.
   Android Studio adds the Gradle wrapper on first sync if asked.
3. Build > Generate Signed App Bundle / APK for the store, or Run for a phone.

It uses only the platform WebView, with no extra libraries, to keep the build simple.

## Things to know
- Copy to clipboard and "Download image" may not work inside a WebView; the page falls back
  to a text box and "press and hold the picture". Hooking up Android's share sheet is a small
  next step.
- Package name `com.newfuturenow.raecn`, version 1.0.0 (code 1).
