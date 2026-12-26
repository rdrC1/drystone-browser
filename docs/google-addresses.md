# Google addresses in the app

The finished app contains more than 200 addresses of Google. This page says what each is
for. `scripts/check_google.py` finds new ones in a later version.

What counts is not the list, though, but the lock in
`patches/0013-lock-against-requests-to-google.patch`. Every request goes through one place.
There, a request of the browser itself to Google is stopped, unless the part of the browser
that makes it is on a short list. A new function in a later version is not on it, so it
is stopped too. The same goes for requests that another site redirects to Google, that go
through a relay of another company, or that only open a connection in advance. Pages that the
user opens are not affected: a website may contact Google.

## Used on purpose

| What for | What Google learns | Address |
|---|---|---|
| Updates of protective lists: withdrawn certificates, abusive ads, dangerous file types. No page address. | Google learns that somebody has the app, and the versions of the lists | `update.googleapis.com` |
| The same updates, the download itself | as above | `gvt1.com` |
| Finds the login page of a public Wi-Fi. Only after a connection has failed. | nothing about the page | `connectivitycheck.gstatic.com` |
| Keys for protected video. Only once a page wants to play one and the user agrees | a number of the phone, not the page | `www.googleapis.com` |
| Only if the user has chosen Google as search engine, or opens Google's pages | what the user searches for | `google.com`, `m.google.com`, `www.google.com` |

## Stopped by the lock

The code is still in the app, but its requests are refused. Most of these functions are
switched off as well.

| What for | Could tell Google about visited pages | Address |
|---|---|---|
| Descriptions of forms, for filling them in | yes | `content-autofill.googleapis.com` |
| Hints for pages, prices of products, on-device models | yes | `chromemodelexecution-pa.googleapis.com`, `chromemodelquality-pa.googleapis.com`, `memex-pa.googleapis.com`, `optimizationguide-pa.googleapis.com`, `webpermissionpredictions.googleapis.com` |
| Google's check for dangerous sites, downloads and passwords | yes | `androidchromeprotect.pa.googleapis.com`, `chromereporting-pa.googleapis.com`, `enterprise-safebrowsing.googleapis.com`, `passwordsleakcheck-pa.googleapis.com`, `safebrowsing.google.com`, `safebrowsing.googleapis.com`, `safesearch.googleapis.com`, `sb-ssl.google.com`, `scan.webprotect-eu.goog`, `scan.webprotect-us.goog`, `sctauditing-pa.googleapis.com` |
| Translation, search by picture, descriptions of pictures | yes | `ckintersect-pa.googleapis.com`, `lensfrontend-pa.clients6.google.com`, `lensfrontend-pa.googleapis.com`, `translate.googleapis.com` |
| Assistants and other AI | yes | `agenticpermission.pa.googleapis.com`, `aicode.googleapis.com`, `aida.googleapis.com`, `aratea-pa.googleapis.com`, `assistant.google.com`, `autopush-aratea-pa.sandbox.googleapis.com`, `colab.research.google.com`, `confection.pa.googleapis.com`, `contextmemoryservice.pa.googleapis.com`, `enterprise.gemini.cloud.google.com`, `enterprise.gemini.google.com`, `gemini-autopush.corp.google.com`, `gemini-preprod.corp.google.com`, `gemini-staging.corp.google.com`, `gemini.corp.google.com`, `gemini.google.com`, `login.corp.google.com`, `oakct.transparentrelease.goog`, `pa-frontend.prod.google.com.prod.google.com.tca.pcit.goog`, `phosphor-pa.googleapis.com`, `privatearatea.pa.googleapis.com`, `sslproxy.corp.google.com`, `vertexaisearch.cloud.google.com` |
| Small pictures of visited sites | yes | `t0.gstatic.com` |
| Loading pages through Google's servers | yes | `ipprotection-ppissuer.googleapis.com`, `litepages.googlezip.net`, `tunnel-staging.googlezip.net`, `tunnel.googlezip.net` |
| Google account, sync, shared groups, payments, supervision | yes, with an account | `accountcapabilities-pa.googleapis.com`, `accounts.google.com`, `alpha-chromesyncpreview-googleapis.pa.sandbox.google.com`, `autopush-chromesyncsharedentities-pa.sandbox.googleapis.com`, `chrome-sync.sandbox.google.com`, `chromestorage.goog`, `chromesyncephemeralkeys.pa.googleapis.com`, `chromesyncpreview.pa.googleapis.com`, `chromesyncsharedentities-pa.googleapis.com`, `classroom.googleapis.com`, `clients4.google.com`, `developers.googleapis.com`, `footprints-pa.googleapis.com`, `kidsmanagement-pa.googleapis.com`, `lh3.googleusercontent.com`, `oauth2.googleapis.com`, `oauth2.mtls.googleapis.com`, `oauthaccountmanager.googleapis.com`, `oauthaccountmanager.mtls.googleapis.com`, `onetimetoken.pa.googleapis.com`, `pay.sandbox.google.com`, `payments.google.com`, `payments.sandbox.google.com`, `people.googleapis.com`, `securegateway.goog`, `staging-chromesyncsharedentities-pa.googleapis.com`, `tasks.googleapis.com`, `wallet1ppasses.pa.googleapis.com` |
| News on the start page, backgrounds, search in documents | yes | `clients3.google.com`, `clients5.google.com`, `cloudsearch.googleapis.com`, `discover-pa.googleapis.com` |
| Experiments, usage and crash reports, time, the browser's own statistics | no | `chromium-i18n.appspot.com`, `clients2.google.com`, `clientservices.googleapis.com`, `crashpad.chromium.org`, `remotedesktop.corp.google.com`, `remotedesktop.google.com`, `ssl.gstatic.com`, `www.gstatic.com` |

## Outside the lock

These don't go through that one place, so each is dealt with on its own.

| What for | Could tell Google about visited pages | State | Address |
|---|---|---|---|
| Reports about failed connections to Google's own sites | no | Off: needs usage reports, which the app doesn't have | `beacons.gcp.gvt2.com`, `beacons.gvt2.com`, `beacons2.gvt2.com`, `beacons3.gvt2.com`, `beacons4.gvt2.com`, `beacons5.gvt2.com`, `beacons5.gvt3.com`, `gcp.gvt2.com`, `gcp.gvt6.com` |
| Fonts of the reading view | no | Patch 0013 takes them out | `fonts.googleapis.com`, `fonts.gstatic.com` |
| Messages that a website sends when the user has allowed them | the site, not the page | Only then. The phone's Play services pass them on | `fcm.googleapis.com`, `fcmregistrations.googleapis.com`, `firebaseinstallations.googleapis.com`, `jmt17.google.com` |
| Certificates of Google's own sites | no | Only while the user opens such a site | `c.pki.goog`, `i.pki.goog` |
| Google's name server | the name of the site | Only if the user chooses it, or already uses it on the phone | `dns.google.com`, `ns.google.com` |
| Tools for developers on a computer | no | Only while a computer is connected | `chrome-devtools-frontend.appspot.com` |

Three parts written in Java have a connection of their own: the update check of Chrome, the
download of experiments, and the upload of crash reports. Each works only in Google's own Chrome.

The phone's Play services are a program of their own. The app asks them for passkeys, for
the location if a site may have it, for text messages with a code, for reading barcodes, for
casting to a television, and for one of Android's fonts. They don't get the address of a page,
except the name of the site for passkeys and text messages.

## Links

Pages that open when the user taps a link, such as help or terms.

`access.workspace.google.com`, `admin.google.com`, `blog.chromium.org`, `bugs.chromium.org`, `build.chromium.org`, `chrome.com`, `chrome.google.com`, `chromewebstore.google.com`, `codereview.chromium.org`, `consent.google.com`, `console.cloud.google.com`, `customerreviews.google.com`, `dev.chromium.org`, `developer.android.com`, `developer.chrome.com`, `developers.google.com`, `families.google.com`, `familylink.google.com`, `g-issues.chromium.org`, `goo.gl`, `goto.google.com`, `history.google.com`, `issues.chromium.org`, `issuetracker.google.com`, `myaccount.google.com`, `myactivity.google.com`, `passwords.google.com`, `pay.google.com`, `play.google.com`, `policies.google.com`, `source.chromium.org`, `support.google.com`, `transparencyreport.google.com`, `wallet.google.com`, `www.chromium.org`.

## Names only

The app compares other addresses with these, for example to recognise a video, or knows that
they need a secure connection. It doesn't contact them.

`*.corp.google.com`, `*.google.com`, `ad.doubleclick.net`, `android.com`, `apis.google.com`, `app-measurement.com`, `b.mail.google.com`, `c.android.clients.google.com`, `c.bigcache.googleapis.com`, `c.doc-0-0-sj.sj.googleusercontent.com`, `c.docs.google.com`, `c.drive.google.com`, `c.googlesyndication.com`, `c.pack.google.com`, `c.play.google.com`, `c.youtube.com`, `calendar.google.com`, `chat.google.com`, `chatenabled.mail.google.com`, `clients1.google.com`, `clients6.google.com`, `cloudsearch.google.com`, `contribution-autopush.usercontent.corp.google.com`, `contribution.usercontent.google.com`, `corp.goog`, `corp.google.com`, `crashlytics.com`, `datastudio.google.com`, `ddm.google.com`, `docs.google.com`, `doubleclick.com`, `drive.google.com`, `fls.doubleclick.net`, `g.doubleclick.net`, `gaiastaging.corp.google.com`, `ggpht.com`, `gmail.google.com`, `google-analytics.com`, `google.org`, `googleadservices.com`, `googletagmanager.com`, `gvt2.com`, `gvt3.com`, `gvt6.com`, `gvt9.com`, `ipv4.google.com`, `ipv6.google.com`, `keep.google.com`, `m.youtube.com`, `mail-attachment.googleusercontent.com`, `mail.google.com`, `meet.google.com`, `mobile.google.com`, `music.youtube.com`, `news.google.com`, `oauth-redirect.googleusercontent.com`, `ogs.google.com`, `photos.google.com`, `pinningtest.appspot.com`, `recaptcha.net`, `safeframe.googlesyndication.com`, `schemas.android.com`, `script.google.com`, `sites.google.com`, `translate.googleusercontent.com`, `type.googleapis.com`, `ucs-widget.corp.google.com`, `usercontent.google.com`, `webcache.googleusercontent.com`, `withgoogle.com`, `www.youtube.com`, `youtube.com`, `ytimg.com`
