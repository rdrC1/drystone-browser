# Privacy policy of Drystone

Last changed: 26 December 2026

Drystone is an open-source web browser for Android, built on Chromium. This page says what the
app sends, to whom, and what stays on your phone. All of it can be checked against the code in
this repository.

## The short version

- The Drystone project has no servers and receives no data from the app.
- There is no account, no sync, no advertising, and no usage or crash reports.
- Websites, your search engine, your phone and a few services listed below still get what they
  need to work.

## What stays on your phone

History, bookmarks, open tabs, downloads, cookies, site data and settings are stored on your
phone. You can delete browsing data in the settings. If Android's backup is on, Android may keep
some of the browser's settings in your phone's backup.

## Passwords and passkeys

Drystone leaves saving and filling passwords and passkeys to the password manager of your phone,
which you choose in Android. To do its job, that app receives the address of the site, the
fields of its sign-in form, and for passkeys the site's request. Its own privacy policy applies.
Private keys of passkeys are kept by the password manager or security key, not by Drystone.

## What the app sends

| When | To | What they can see |
|---|---|---|
| You open a page | The website, and the services it loads | What any browser shows them, such as your IP address, the address you ask for, your browser version and their cookies |
| You search from the address bar | Your search engine, DuckDuckGo unless you change it | What you search for. Suggestions while typing are off until you turn them on |
| A site's address is looked up | The name server of your phone or network | The name of the site, encrypted if that server offers it |
| The app looks for its own update about every six hours, and shortly after you open it if the last successful check is more than six hours old. It downloads the update by itself only on an unmetered connection such as Wi-Fi, and on other connections only when you tap "Update now" | GitHub | Your IP address and that Drystone asks. Not your phone model or Android version |
| The app looks for new lists of dangerous sites about every three hours, and shortly after you open it if the last check is older than that. A small file has the newest sites. The full list comes at most once a week on a connection with a data limit | GitHub (`raw.githubusercontent.com`) | Your IP address, the fixed name "Drystone" and a mark of the file version you have. No address you visit, no identifier |
| The app updates its data files, mostly lists that protect you, such as withdrawn certificates | Google (`update.googleapis.com`, `dl.google.com`, `gvt1.com`) | Your IP address, the app's version, your Android version, the kind of processor and device, the amount of memory, which data files you have and when they were last checked, and a group label that Google gave the copy. No address of any page, no account |
| A connection has failed | Google's connectivity check | Your IP address. Used to find the sign-in page of a public Wi-Fi |
| A page plays protected video and you agree | Google | A number of your phone for the video protection. Not the page |
| You allow a site to send notifications | Google, which delivers them on Android, and the site | That messages are sent to your phone |

Some of these data files are downloaded without encryption, as in Chrome. The app checks their
signature before it uses them.

Drystone stops the other requests that Chromium itself would make to Google, such as those for
filling in forms, for hints about pages and for translation. So Drystone cannot translate pages. It does not stop websites from
contacting Google. [docs/google-addresses.md](docs/google-addresses.md) lists every Google
address in the app.

## Your phone's own services

Passkeys, location (only for a site you allow), text message codes, scanning codes, casting and
one of Android's fonts are handled by Google Play services or another part of your phone. They
are separate from Drystone and have their own privacy terms. Google Play
Protect may offer to scan an update. If you let it, Google receives the app file.

## Permissions

Drystone asks for the camera, the microphone, your location and similar things only when you or
a site you allow needs them. To update itself it asks once for permission to install apps.
If you switch on "Reopen after an update", it also asks for the permission to display over other
apps. It uses that only to open again after an update, and never draws over other apps.

## Dangerous sites

Drystone does not use Google Safe Browsing. It warns about dangerous sites with lists that it
keeps on your phone. They are made from the public lists of HaGeZi, CERT Polska, MetaMask and
PhishDestroy, which your phone doesn't contact. The check happens on your phone, and no address
you visit is sent anywhere. A listed site shows a warning page, and you can still go on. The
warning is on by default. You can switch it off in Settings > Privacy and security, which also
stops the downloads. The lists miss many dangerous sites, above all new ones.

## Children

Drystone is a general web browser. The project collects no data about anyone.

## Changes and questions

Changes to this policy appear in this file, and its history shows what changed. For questions,
open an [issue](https://github.com/rdrC1/drystone-browser/issues). Issues are public, so don't
put personal information in them.
