# Signing & building RAECN for the stores

RAECN is packaged as an **offline Android app** with no internet permission (appId
`com.newfuturenow.raecn`). The **Build Android** GitHub Action makes the app
files for you — no Android Studio needed. This guide gets you a store-ready,
signed build.

- **AAB** → Google Play
- **APK** → Amazon Appstore
- One build serves both (no Google Play Services → works on Amazon Fire).

## 📱 Do it ALL from your phone (recommended)

1. **Add three repo secrets** — Settings → Secrets and variables → Actions:
   - `KEYSTORE_PASSWORD` = a strong password you choose (write it down!)
   - `KEY_PASSWORD` = the same password
   - `KEY_ALIAS` = `raecn` (or reuse the alias from your other apps)

   > **Reuse one keystore for all your apps** if you like — make it once and paste
   > the same secret values into each repo (Core Defense, Lantern, RAECN, etc.).

2. **Actions → "Make Keystore (one-time)" → Run workflow.** This generates the
   keystore on GitHub's servers.

3. Open the finished run → **download `keystore-BACK-THIS-UP-FOREVER`**:
   - **Save `release.jks` somewhere safe forever** 🔒 (the only thing that can
     ever update RAECN on the store).
   - Open `release.jks.base64`, copy the whole string → add it as a 4th secret
     named `KEYSTORE_FILE`.

4. **Actions → "Build Android (APK + AAB)" → Run workflow** (pick a version name
   + code). When it finishes, download the **RAECN-release-aab** and
   **RAECN-release-apk** artifacts.

5. Upload the **AAB** to [Google Play Console](https://play.google.com/console)
   and the **APK** to the [Amazon Developer Console](https://developer.amazon.com).
   Accept **Play App Signing** when offered — Google keeps a backup of the final
   key.

That's the whole thing, in a mobile browser.

## Just want to test on your phone first?

Run **Build Android** with no secrets set — it always produces a **debug APK**
(`RAECN-debug-apk`). Download it, tap it on your phone, allow "install unknown
apps," and you're running the real offline app. (Debug APKs can't be uploaded to
stores — that's what the signed build above is for.)

## Updating later

1. Edit content / code as usual.
2. Run **Build Android** with a **higher version code** than last time.
3. Upload the new AAB/APK (signed with the **same** keystore).

## ⚠️ Guard the keystore

If you lose `release.jks` (or its password), you can never push an update to the
published app — you'd have to ship a brand-new listing. Back it up in more than
one place. GitHub secrets are write-only and can't give it back.
