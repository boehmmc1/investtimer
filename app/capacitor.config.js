// Capacitor-Konfiguration. RevenueCat (Kauf) kommt nur in das native Projekt, wenn mit IT_APP_KAUF=1 gebaut wird:
// "npx cap sync ios" traegt dann genau diese Plugins in ios/App/CapApp-SPM/Package.swift ein.
const { dependencies } = require("./package.json");
const KAUF = process.env.IT_APP_KAUF === "1";
const plugins = Object.keys(dependencies).filter(n => !["@capacitor/core", "@capacitor/ios", "@capacitor/android"].includes(n))
  .filter(n => KAUF || !n.startsWith("@revenuecat/"));
module.exports = {
  "appId": "net.investtimer.app",
  "appName": "InvestTimer",
  "webDir": "www",
  "includePlugins": plugins,
  "ios": {
    "contentInset": "never",
    "scheme": "InvestTimer",
    "limitsNavigationsToAppBoundDomains": false
  },
  "plugins": {
    "PushNotifications": {
      "presentationOptions": [
        "banner",
        "sound",
        "list"
      ]
    },
    "SplashScreen": {
      "launchShowDuration": 600,
      "backgroundColor": "#f6f6f1",
      "showSpinner": false
    }
  }
};
