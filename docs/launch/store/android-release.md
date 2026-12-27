# Android release builds (R69)

Play-ready builds of the three apps come from the QA task `android-release` of `.github/workflows/deploy.yml`, from dev
(jobs android-key and android-release; the build itself is tools/android/build-apk.sh with VARIANT=bundle):

    gh workflow run deploy.yml --repo BhojanGo/BhojanGo --ref dev -f qa_task=android-release -f android_app=all [-f android_version_code=N]

Each app gives a signed `.aab` (what Play takes) and the universal `.apk` that bundletool makes from that same `.aab` (to install
on a phone), plus a `.txt` with the package, versionName, versionCode, commit and SHA-256 sums. Artifacts expire after 3 days
(the repo is public): save them as `<Product>-<versionName>-v<versionCode>.aab` in `Claude outputs\android-builds\`.

| App | Package | Play name |
| --- | --- | --- |
| customer | com.bhojango.app | BhojanGo |
| partner | com.bhojango.partner | BhojanGo Restaurant |
| rider | com.bhojango.rider | BhojanGo Delivery |

## The upload key

- One upload key for all three apps, made by the first run and kept only in SSM Parameter Store (us-west-2):
  `/bhojango/qa/deploy/android-upload-key/keystore` (PKCS12, base64, alias `upload`) and `.../password`. It is never in the
  repo, an artifact or a laptop. The run writes it with `--no-overwrite`, so a later run can't replace it.
- It sits in the QA deploy role's own path because that is the one AWS role deploy.yml has on dev (the role trusts only
  deploy.yml on dev in environment qa). A role of its own (trusting a release workflow on main only) needs an infra.yml
  apply from main: do it at the next dev to main release, then move the two parameters.
- Play App Signing holds the real app signing key; this is only the upload key. The upload certificate (public) is the run's
  `upload-certificate` artifact, and the run summary shows its SHA-1 and SHA-256.
- Lost or leaked: in Play Console, Test and release > App integrity > App signing > "Request upload key reset", with a new
  certificate. A new key in SSM needs the old parameters deleted first (an admin; the run never deletes).

## Version numbers

`expo.version` in apps/<app>/app.json is the versionName; `expo.android.versionCode` is the versionCode. Play refuses an
upload whose versionCode is not higher than every earlier one in that app: raise it in app.json (or pass `version_code`).
