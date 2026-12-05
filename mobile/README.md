# Break the Bot on phones: the iOS and Android apps

This folder wraps the web game (`../static`) in a native shell built with
[Capacitor](https://capacitorjs.com) 8. The app is the same HTML/JS as the website, bundled
inside the app. It calls the **hosted backend** over HTTPS for everything else: sessions,
bots and the sandbox. The model API key stays on the server and never ships in the app.

```
mobile/
  capacitor.config.ts      app id game.breakthebot.app, splash/status bar/keyboard settings
  scripts/build-www.mjs    copies ../static into www/ with the API base set   (npm run build)
  scripts/serve-www.mjs    serves www/ in a desktop browser, for checking a build
  scripts/bump-version.mjs sets the version and bumps the build number on both platforms
  scripts/make_assets.py   icon + splash sources from static/icons/icon.svg -> assets/
  assets/                  icon-only/foreground/background.png (1024), splash(-dark).png (2732)
  ios/                     Xcode project (Swift Package Manager, no CocoaPods)
  android/                 Android Studio / Gradle project
  www/                     build output, git-ignored
```

Native features, each with a web fallback in `static/native.js`:

| Plugin | What the game uses it for |
| --- | --- |
| Haptics | taps, wins and lockouts (on the web: `navigator.vibrate`) |
| Share + Filesystem | sharing clips as video files and replay links through the share sheet |
| App | deep links `breakthebot://replay/<id>`, `breakthebot://feed`, `breakthebot://trap`; the Android back button |
| StatusBar, SplashScreen | dark status bar; the splash stays up until the page has loaded |
| Keyboard | the webview resizes, so the chat box stays above the keyboard |

## 1. One-time setup on the Mac

1. **Xcode** (for iOS). Install it from the Mac App Store (about 15 GB). Open it once, accept
   the license and let it install components. Then run:
   ```sh
   sudo xcode-select -s /Applications/Xcode.app/Contents/Developer
   xcodebuild -downloadPlatform iOS        # the iOS simulator runtime, if Xcode didn't add it
   ```
   You don't need CocoaPods: the project uses Swift Package Manager.
2. **Android Studio** (for Android). Download it from https://developer.android.com/studio. On
   first launch, the setup wizard installs the Android SDK, platform tools and an emulator. In
   *Settings › Languages & Frameworks › Android SDK*, make sure **Android 16 (API 36)** is
   installed, which is the compile/target SDK here. Android Studio comes with its own JDK 21,
   so leave Gradle's JDK on the bundled one. Add the SDK to your shell:
   ```sh
   echo 'export ANDROID_HOME="$HOME/Library/Android/sdk"; export PATH="$ANDROID_HOME/platform-tools:$PATH"' >> ~/.zshrc
   ```
3. **Store accounts** (only needed for testers, not for simulators):
   [Apple Developer Program](https://developer.apple.com/programs/) ($99/year, required for
   TestFlight and for running on your own iPhone for more than 7 days) and a
   [Google Play Console](https://play.google.com/console) account ($25 once).
4. Install the JS dependencies:
   ```sh
   cd mobile && npm install
   ```

## 2. Build the web bundle and sync it into the projects

The app needs to know where the backend is. Repeat these steps every time `static/` changes:

```sh
cd mobile
BTB_API_BASE=https://break-the-bot.fly.dev npm run build    # writes www/
npx cap sync                                                # copies www/ + plugins into ios/ and android/
```

| Env (build time) | Meaning |
| --- | --- |
| `BTB_API_BASE` | **required.** `https://host[:port]` of the backend. No path and no trailing slash. |
| `BTB_PUBLIC_URL` | the website used in share links and the clip watermark. Defaults to `BTB_API_BASE`. |
| `BTB_DEV_HTTP=1` | dev builds only: lets Android load an `http://` API (mixed content plus cleartext). |
| `CAP_SERVER_URL` | dev only: the app loads this URL instead of `www/`, so you get live reload (see §5). |

The backend must be served over **HTTPS** for release builds, because iOS App Transport
Security blocks plain http. The backend accepts the app's origins (`capacitor://localhost` on
iOS, `https://localhost` on Android) by default. You only need to set `BTB_CORS_ORIGINS` on the
server to add more origins, for example a local `serve:www` check.

| Env (server) | Meaning |
| --- | --- |
| `BTB_CORS_ORIGINS` | comma list of origins that may call the API. Default `capacitor://localhost,https://localhost`; `off` disables it. |
| `BTB_API_BASE` | only if the *website* calls an API on another origin: it's added to CSP `connect-src` and served in `/static/config.js`. |
| `BTB_IOS_APP_ID` | `TEAMID.game.breakthebot.app`, which turns on `/.well-known/apple-app-site-association` (universal links). |
| `BTB_ANDROID_CERT_SHA256` | the app-signing cert fingerprint, which turns on `/.well-known/assetlinks.json` (App Links). |

## 3. Run on a simulator or a device

**iOS**
```sh
npm run ios                  # build + sync + opens Xcode
```
In Xcode, pick a simulator (for example iPhone 16) in the toolbar and press ▶. To run on your
own iPhone, plug it in, select it, and under *App › Signing & Capabilities* choose your Team.
Xcode creates the signing certificate and profile. On the phone, turn on
*Settings › Privacy & Security › Developer Mode* the first time.
From the CLI: `npx cap run ios --list`, then `npx cap run ios --target <id>`.

**Android**
```sh
npm run android              # build + sync + opens Android Studio
```
Wait for the Gradle sync to finish. Create an emulator in *Device Manager* (for example a
Pixel 9 on API 36) and press ▶. For a real phone, turn on *Developer options › USB debugging*,
plug it in and pick it in the device list.
From the CLI: `npx cap run android --list`, then `npx cap run android --target <id>`.

**Try the deep links**
```sh
xcrun simctl openurl booted "breakthebot://replay/<attempt id>"
adb shell am start -a android.intent.action.VIEW -d "breakthebot://replay/<attempt id>"
```

## 4. Ship to testers

### iOS: TestFlight
1. In [App Store Connect](https://appstoreconnect.apple.com), go to *Apps › ＋ New App* and pick
   the bundle id `game.breakthebot.app`. If it isn't listed, register it first under
   *Certificates, IDs & Profiles › Identifiers*.
2. Bump the build number: `npm run bump` (see §6). Then build and sync with the production
   `BTB_API_BASE`.
3. In Xcode, set the run destination to *Any iOS Device (arm64)*, then choose
   *Product › Archive*. In the Organizer, choose *Distribute App › App Store Connect › Upload*.
4. When processing finishes (about 10 to 30 minutes), go to *TestFlight*, add yourself under
   *Internal Testing*, and install the build with the TestFlight app on your phone. The
   encryption-export question is already answered in `Info.plist`
   (`ITSAppUsesNonExemptEncryption = false`).
5. Before **external** testing or App Store review you need a privacy policy URL and the
   *App Privacy* answers. Players' messages are stored and may be shared, so the consent work
   must land first. Also expect review to ask what the app does beyond the website
   (guideline 4.2). Haptics, native sharing of clips and deep links are the answers to point to.

### Android: Play internal testing
1. Create an upload key once, and keep it **out of git** with a backup somewhere safe:
   ```sh
   keytool -genkey -v -keystore ~/breakthebot-upload.jks -alias upload -keyalg RSA -keysize 2048 -validity 10000
   ```
2. Bump the build number (`npm run bump`), then build and sync with the production `BTB_API_BASE`.
3. In Android Studio, choose *Build › Generate Signed App Bundle or APK › Android App Bundle*,
   pick the keystore and choose *release*. The output is
   `android/app/release/app-release.aab`.
4. In [Play Console](https://play.google.com/console), go to *Create app*, accept *Play App
   Signing*, then *Testing › Internal testing › Create new release* and upload the `.aab`.
   Add testers by email list, then open the opt-in link on your phone.
5. Fill in *App content*: the privacy policy, *Data safety* (user-generated text that is stored
   and not linked to an identity), the content rating questionnaire and ads (none).

## 5. Develop against your Mac

Plain http to a LAN address is blocked by default on both platforms (iOS ATS, Android
cleartext and mixed-content rules). There are two easy ways around that.

**Live reload (recommended while editing `static/`):** the app loads the dev server itself, so
the API is same-origin and nothing needs CORS.
```sh
HOST=0.0.0.0 PORT=8000 uv run python -m app                   # repo root
cd mobile && CAP_SERVER_URL=http://<your-mac-ip>:8000 npx cap run ios     # or android
```
Use the Mac's LAN IP (`ipconfig getifaddr en0`). The Android emulator can also use
`http://10.0.2.2:8000`. Run `npx cap sync` without `CAP_SERVER_URL` afterwards so the
projects go back to the bundled `www/`.

**Bundled build against a tunnel:** `cloudflared tunnel --url http://localhost:8000` (or
ngrok) gives an https URL that works on any device:
`BTB_API_BASE=https://<tunnel>.trycloudflare.com npm run build && npx cap sync`.

**Check a build in a desktop browser** (this is how the cross-origin path was verified):
```sh
BTB_CORS_ORIGINS=http://127.0.0.1:8812 LLM_PROVIDER=puppet PORT=8811 uv run python -m app   # repo root
cd mobile && BTB_API_BASE=http://127.0.0.1:8811 npm run build && PORT=8812 npm run serve:www
uv run --with playwright python scripts/check_shell.py http://127.0.0.1:8812 --app http://127.0.0.1:8811
```

## 6. Versions, icons, upgrades

- **Version and build number:** `npm run bump -- 1.2.0` sets the version shown in the stores
  and increases the build number on both platforms. Run `npm run bump` alone for another build
  of the same version, since every TestFlight or Play upload needs a higher build number.
  Commit the changed `project.pbxproj`, `build.gradle` and `package.json`.
- **Icons and splash:** edit `static/icons/icon.svg`, then
  `uv run --with pillow python mobile/scripts/make_assets.py && cd mobile && npm run assets`.
  This writes `assets/`, every iOS/Android icon and splash size, the PWA shortcut icons and the
  iOS PWA launch images.
- **Universal links / App Links** (`https://<domain>/replay/<id>` opening the app): once the
  game has its domain, set `BTB_IOS_APP_ID` and `BTB_ANDROID_CERT_SHA256` on the server. Take
  the SHA-256 from *Play Console › App integrity › App signing*. In Xcode, add the *Associated
  Domains* capability `applinks:<domain>`. On Android, uncomment the `autoVerify` intent filter
  in `android/app/src/main/AndroidManifest.xml` and put the domain in it. Without the app
  installed, `/replay/<id>` redirects to the web replay.
- **Capacitor upgrades:** `npx cap migrate`, then `npx cap sync`. Keep `@capacitor/*` versions
  matched.

## What changed in the web app for this

- `static/config.js` is the API base (`BTB.api(path)`) and public URL (`BTB.publicUrl(path)`).
  Every `fetch` goes through it. The build rewrites its one `BTB_CONFIG` line.
- `static/native.js` is the bridge above. On the website it falls back to browser APIs, so
  web behaviour is unchanged.
- PWA, website only: `/sw.js` caches static files per deploy (the build id is a hash of
  `static/`). It is network-first for pages, scripts and `/api`, and shows an offline screen
  when there is no connection. `static/pwa.js` shows the install chip on Android/Chrome and the
  "Add to Home Screen" hint on iOS Safari, on the home screen from the second visit. The app
  build leaves all of this out.
