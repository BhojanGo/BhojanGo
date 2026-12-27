// R69: point a prebuilt Expo app's release build at the Play upload key. Run in apps/<app>/android after `expo prebuild`.
// Adds signingConfigs.release, read from the environment at build time (UPLOAD_STORE_FILE, UPLOAD_STORE_PASSWORD; the PKCS12
// keystore's alias is "upload"), and makes the release build type use it instead of the debug keystore. Nothing secret is
// written into the file. Fails loudly when the generated build.gradle no longer has the shape this expects.
"use strict";
const fs = require("fs");

const file = "app/build.gradle";
let s = fs.readFileSync(file, "utf8");
const release = `
        release {
            storeFile file(System.getenv("UPLOAD_STORE_FILE"))
            storePassword System.getenv("UPLOAD_STORE_PASSWORD")
            keyAlias "upload"
            keyPassword System.getenv("UPLOAD_STORE_PASSWORD")
            storeType "pkcs12"
        }`;
if (!/signingConfigs\s*\{/.test(s)) throw new Error(`${file}: no signingConfigs block`);
s = s.replace(/signingConfigs\s*\{/, (m) => m + release);
// the release build type: its `signingConfig signingConfigs.debug` becomes the upload key
const at = s.search(/buildTypes\s*\{[\s\S]*?release\s*\{/);
if (at < 0) throw new Error(`${file}: no buildTypes.release`);
const head = s.slice(0, at);
const tail = s.slice(at).replace(/(release\s*\{[\s\S]*?)signingConfig signingConfigs\.debug/, "$1signingConfig signingConfigs.release");
if (tail === s.slice(at)) throw new Error(`${file}: buildTypes.release does not sign with signingConfigs.debug`);
fs.writeFileSync(file, head + tail);
console.log("release signing: the upload key (UPLOAD_STORE_FILE)");
