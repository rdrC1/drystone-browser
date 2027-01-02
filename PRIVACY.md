# Drystone privacy policy

Last updated: 2 January 2027

Drystone is an open-source web browser for Android, based on Chromium. This policy describes what
the app stores on your phone, what it sends, and who receives it.

## Summary

- The Drystone project runs no servers for the app and receives no data from it.
- Drystone has no account, no sync, no advertising, no analytics and no crash reporting.
- Websites, your search engine, GitHub and a few Google services receive the data listed under
  [Data the app sends](#data-the-app-sends), which they need in order to work.

## Data stored on your phone

History, bookmarks, open tabs, downloads, cookies, site data, settings, and any addresses or payment
methods you save in the browser are stored on your phone. You can delete browsing data in the
settings. Uninstalling the app removes all of it except the files you downloaded.

Drystone does not take part in Android's cloud backup. If you set up a new phone by copying the old
one directly, some phones copy app data as well.

## Passwords and passkeys

Drystone leaves passwords and passkeys to the password manager you have chosen in Android. To fill in
or save a login, that app receives the address of the site and the fields of the sign-in form. For a
passkey, it receives the site's request. Your password manager's own privacy policy applies. The
private key of a passkey stays with the password manager or security key and is never available to
Drystone.

## Data the app sends

| When | Recipient | What the recipient can see |
|---|---|---|
| You open a page | The website and the services it uses | What every browser sends, such as your IP address, the address you request, your browser version, and cookies the site has set |
| You search from the address bar | Your search engine: [DuckDuckGo](https://duckduckgo.com/privacy), unless you choose another | Your search terms and IP address. Suggestions while you type are off unless you turn them on |
| The address of a website is looked up | The DNS server of your phone or network | The name of the website. The request is encrypted if the server supports it |
| Drystone checks for or downloads an app update | [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement) | Your IP address and that the request comes from Drystone. Your phone model and Android version are not sent |
| Drystone checks for or downloads new lists of dangerous sites | GitHub (`raw.githubusercontent.com`) | Your IP address, the name "Drystone" and which version of the file you have. No address you visit and no identifier |
| Drystone updates Chromium's data files, which are mostly security lists such as revoked certificates | [Google](https://policies.google.com/privacy) (`update.googleapis.com`, `dl.google.com`, `gvt1.com`) | Your IP address, the app version, the Android version, the type of processor and device, the amount of memory, which data files you have and when they were last checked, and a group label assigned by Google. No address you visit and no account |
| A connection fails | Google's connectivity check (`connectivitycheck.gstatic.com`) | Your IP address. The check finds the sign-in page of public Wi-Fi networks |
| A page plays protected video and you allow it | Google | A device identifier used for video protection. The address of the page is not sent |
| You allow a site to send notifications | Google, whose service delivers them on Android, and the site | That notifications are delivered to your phone |

**App updates** are checked about every six hours, and shortly after you open Drystone if the last
successful check was more than six hours ago. They are downloaded automatically only on unmetered
connections such as Wi-Fi, and otherwise only when you tap "Update now".

**Lists of dangerous sites** are checked about every three hours, and shortly after you open Drystone if
the last check is older than that. On metered connections, the full list is downloaded at most once a
week.

Some of Chromium's data files are downloaded without encryption, as in Chrome. The app verifies their
signature before using them.

Drystone blocks the other requests that Chromium itself would make to Google, such as those for
autofill, page hints and translation. It does not stop websites from contacting Google.
[Google addresses in the app](docs/google-addresses.md) lists every Google address in the app and
its purpose.

## Services on your phone

Drystone uses services of your phone for passkeys, location, voice input and speech recognition,
one-time codes in text messages, scanning codes, casting, and one of Android's fonts. Depending on
your phone, these are provided by Google Play services or another app, and that provider's privacy
policy applies. A website gets your location only if you allow it.

Google Play Protect may offer to scan an update of Drystone. If you agree, Google receives the app
file.

## Permissions

Drystone asks for access to the camera, microphone, location and similar functions only when you or a
site you allow needs them. It asks for permission to install apps so that it can update itself. Like
Chromium, it can see which apps are installed, which it needs to open links in other apps.

## Warnings about dangerous sites

Drystone does not use Google Safe Browsing. It compares each page with lists stored on your phone, and
no address you visit is sent anywhere for this. The lists are made from public lists by HaGeZi, CERT
Polska, MetaMask and PhishDestroy; your phone does not contact these providers. If a site is listed,
Drystone shows a warning, which you can choose to ignore.

The warnings are on by default. You can turn them off, together with the downloads of the lists, in
**Settings > Privacy and security**. The lists do not contain every dangerous site, and miss most new
ones.

## Children

Drystone is a general-purpose browser and is not directed at children. The project collects no
personal data from anyone, whatever their age.

## Changes to this policy

Changes are published in this file, and its history on GitHub shows every earlier version.

## Contact

Please open an [issue](https://github.com/rdrC1/drystone-browser/issues) for questions about this
policy. Issues are public, so do not include personal information.
