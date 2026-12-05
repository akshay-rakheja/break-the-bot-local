import type { CapacitorConfig } from "@capacitor/cli";

// Break the Bot native shell. The web game is copied into ./www by `npm run build`
// (scripts/build-www.mjs) with BTB_API_BASE pointing at the hosted backend.
// App origins: iOS capacitor://localhost, Android https://localhost; the backend's CORS
// allowlist (BTB_CORS_ORIGINS) accepts both by default.
//
// Dev only: CAP_SERVER_URL=http://<your-mac-ip>:8000 loads the live site instead of ./www
// (live reload while you edit static/), and BTB_DEV_HTTP=1 allows a plain-http API base.
const devServer = process.env.CAP_SERVER_URL;
const devHttp = process.env.BTB_DEV_HTTP === "1" || !!devServer;

const config: CapacitorConfig = {
  appId: "game.breakthebot.app",
  appName: "Break the Bot",
  webDir: "www",
  backgroundColor: "#0d0b1a",
  loggingBehavior: "debug",
  ios: {
    contentInset: "never",          // the page already pads for the notch (viewport-fit=cover)
    backgroundColor: "#0d0b1a",
    limitsNavigationsToAppBoundDomains: false,
  },
  android: {
    // Keep "https" (origin https://localhost): the backend's CORS default expects it.
    allowMixedContent: devHttp,     // https://localhost page -> http://<lan ip> API, dev builds only
    backgroundColor: "#0d0b1a",
    webContentsDebuggingEnabled: devHttp,
  },
  server: devServer
    ? { url: devServer, cleartext: true }
    : { androidScheme: "https", iosScheme: "capacitor", cleartext: devHttp },
  plugins: {
    SplashScreen: {
      launchAutoHide: false,        // native.js hides it once the page has loaded
      launchShowDuration: 3000,
      backgroundColor: "#0d0b1a",
      showSpinner: false,
      androidScaleType: "CENTER_CROP",
      splashFullScreen: false,
      splashImmersive: false,
    },
    StatusBar: {
      style: "DARK",
      backgroundColor: "#0d0b1a",
      overlaysWebView: false,
    },
    Keyboard: {
      resize: "native",             // the webview shrinks; the composer follows visualViewport
      resizeOnFullScreen: true,
      style: "DARK",
    },
  },
};

export default config;
