#!/usr/bin/env node
// Sets the app version on both platforms and bumps the build number (which the stores require
// to go up on every upload).
//   npm run bump -- 1.2.0     version 1.2.0, build number + 1
//   npm run bump              same version, build number + 1 (a new TestFlight / internal build)
// iOS: MARKETING_VERSION / CURRENT_PROJECT_VERSION in the Xcode project.
// Android: versionName / versionCode in android/app/build.gradle. Also updates package.json.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const MOBILE = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const PBX = join(MOBILE, "ios/App/App.xcodeproj/project.pbxproj");
const GRADLE = join(MOBILE, "android/app/build.gradle");
const PKG = join(MOBILE, "package.json");

const pkg = JSON.parse(readFileSync(PKG, "utf8"));
const version = process.argv[2] || pkg.version;
if (!/^\d+\.\d+\.\d+$/.test(version)) { console.error(`version must look like 1.2.3, got ${version}`); process.exit(1); }

let pbx = readFileSync(PBX, "utf8");
let gradle = readFileSync(GRADLE, "utf8");
const iosBuild = Math.max(...[...pbx.matchAll(/CURRENT_PROJECT_VERSION = (\d+);/g)].map((m) => Number(m[1]))) + 1;
const androidBuild = Number((gradle.match(/versionCode (\d+)/) || [0, 0])[1]) + 1;
const build = Math.max(iosBuild, androidBuild);   // keep both stores on the same build number

pbx = pbx.replace(/MARKETING_VERSION = [^;]+;/g, `MARKETING_VERSION = ${version};`)
  .replace(/CURRENT_PROJECT_VERSION = \d+;/g, `CURRENT_PROJECT_VERSION = ${build};`);
gradle = gradle.replace(/versionCode \d+/, `versionCode ${build}`).replace(/versionName "[^"]*"/, `versionName "${version}"`);
pkg.version = version;
writeFileSync(PBX, pbx);
writeFileSync(GRADLE, gradle);
writeFileSync(PKG, JSON.stringify(pkg, null, 2) + "\n");
console.log(`version ${version} (build ${build}) on iOS and Android`);
