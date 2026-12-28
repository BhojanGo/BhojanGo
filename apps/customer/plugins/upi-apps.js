// Expo config plugin (R71): lets Razorpay Checkout list the phone's UPI apps (Google Pay,
// PhonePe, Paytm, BHIM...) for UPI intent payments. Android 11+ hides other apps unless the
// manifest declares what it looks for (package visibility): here, apps that open upi:// links.
"use strict";

const { withAndroidManifest } = require("expo/config-plugins");

module.exports = function withUpiApps(config) {
  return withAndroidManifest(config, (c) => {
    const manifest = c.modResults.manifest;
    const queries = (manifest.queries = manifest.queries || [{}]);
    const q = queries[0];
    q.intent = q.intent || [];
    const has = q.intent.some((i) => (i.data || []).some((d) => d.$ && d.$["android:scheme"] === "upi"));
    if (!has) {
      q.intent.push({ action: [{ $: { "android:name": "android.intent.action.VIEW" } }], data: [{ $: { "android:scheme": "upi" } }] });
    }
    return c;
  });
};
