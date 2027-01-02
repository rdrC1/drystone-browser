# Google addresses in the app

Drystone contains more than 250 addresses of Google services, nearly all of them inherited from Chromium.
This page lists each address and its purpose. `scripts/check_google.py` reports addresses that a new
version adds.

The protection does not depend on this list. All requests of Chromium's network code pass through one
place, where `patches/0013-lock-against-requests-to-google.patch` blocks every request that the browser
itself makes to Google, unless the responsible component is on a short list of exceptions. Functions that
a later version adds are therefore blocked as well. The same applies to requests that another site
redirects to Google, requests through another company's relay, and connections opened in advance.

Web pages are not affected: a website can still contact Google.

## Allowed

| Purpose | What Google learns | Address |
|---|---|---|
| Checking for updates of Chromium's data files, mostly security lists such as revoked certificates, abusive ads and dangerous file types | The versions of these files and the details listed in the [privacy policy](../PRIVACY.md#data-the-app-sends). No page address | `update.googleapis.com` |
| Downloading these files | As above | `gvt1.com` |
| Finding the sign-in page of a public Wi-Fi network, only after a connection has failed | Nothing about the page | `connectivitycheck.gstatic.com` |
| Keys for protected video, only when a page plays it and the user allows it | A device identifier, not the page | `www.googleapis.com` |
| Searching, only if the user has chosen Google as the search engine or opens Google's pages | The search terms | `google.com`, `m.google.com`, `www.google.com` |

## Blocked

The app still contains this code, but its requests are blocked. Most of these functions are also
switched off.

| Purpose | Could reveal visited pages | Address |
|---|---|---|
| Descriptions of forms, for autofill | Yes | `content-autofill.googleapis.com` |
| Page hints, product prices, on-device models | Yes | `chromemodelexecution-pa.googleapis.com`, `chromemodelquality-pa.googleapis.com`, `memex-pa.googleapis.com`, `optimizationguide-pa.googleapis.com`, `webpermissionpredictions.googleapis.com` |
| Google's checks for dangerous sites, downloads and passwords | Yes | `androidchromeprotect.pa.googleapis.com`, `chromereporting-pa.googleapis.com`, `enterprise-safebrowsing.googleapis.com`, `passwordsleakcheck-pa.googleapis.com`, `safebrowsing.google.com`, `safebrowsing.googleapis.com`, `safesearch.googleapis.com`, `sb-ssl.google.com`, `scan.webprotect-eu.goog`, `scan.webprotect-us.goog`, `sctauditing-pa.googleapis.com` |
| Translation, image search, image descriptions | Yes | `ckintersect-pa.googleapis.com`, `lensfrontend-pa.clients6.google.com`, `lensfrontend-pa.googleapis.com`, `translate.googleapis.com` |
| Assistants and other AI functions | Yes | `agenticpermission.pa.googleapis.com`, `aicode.googleapis.com`, `aida.googleapis.com`, `aratea-pa.googleapis.com`, `assistant.google.com`, `autopush-aratea-pa.sandbox.googleapis.com`, `colab.research.google.com`, `confection.pa.googleapis.com`, `contextmemoryservice.pa.googleapis.com`, `enterprise.gemini.cloud.google.com`, `enterprise.gemini.google.com`, `gemini-autopush.corp.google.com`, `gemini-preprod.corp.google.com`, `gemini-staging.corp.google.com`, `gemini.corp.google.com`, `gemini.google.com`, `login.corp.google.com`, `oakct.transparentrelease.goog`, `pa-frontend.prod.google.com.prod.google.com.tca.pcit.goog`, `phosphor-pa.googleapis.com`, `privatearatea.pa.googleapis.com`, `sslproxy.corp.google.com`, `vertexaisearch.cloud.google.com` |
| Icons of visited sites | Yes | `t0.gstatic.com` |
| Loading pages through Google's servers | Yes | `ipprotection-ppissuer.googleapis.com`, `litepages.googlezip.net`, `tunnel-staging.googlezip.net`, `tunnel.googlezip.net` |
| Google account, sync, shared tab groups, payments, parental supervision | Yes, with an account | `accountcapabilities-pa.googleapis.com`, `accounts.google.com`, `alpha-chromesyncpreview-googleapis.pa.sandbox.google.com`, `autopush-chromesyncsharedentities-pa.sandbox.googleapis.com`, `chrome-sync.sandbox.google.com`, `chromestorage.goog`, `chromesyncephemeralkeys.pa.googleapis.com`, `chromesyncpreview.pa.googleapis.com`, `chromesyncsharedentities-pa.googleapis.com`, `classroom.googleapis.com`, `clients4.google.com`, `developers.googleapis.com`, `footprints-pa.googleapis.com`, `kidsmanagement-pa.googleapis.com`, `lh3.googleusercontent.com`, `oauth2.googleapis.com`, `oauth2.mtls.googleapis.com`, `oauthaccountmanager.googleapis.com`, `oauthaccountmanager.mtls.googleapis.com`, `onetimetoken.pa.googleapis.com`, `pay.sandbox.google.com`, `payments.google.com`, `payments.sandbox.google.com`, `people.googleapis.com`, `securegateway.goog`, `staging-chromesyncsharedentities-pa.googleapis.com`, `tasks.googleapis.com`, `wallet1ppasses.pa.googleapis.com` |
| News and backgrounds on the start page, document search | Yes | `clients3.google.com`, `clients5.google.com`, `cloudsearch.googleapis.com`, `discover-pa.googleapis.com` |
| Experiments, usage and crash reports, network time, statistics | No | `chromium-i18n.appspot.com`, `clients2.google.com`, `clientservices.googleapis.com`, `crashpad.chromium.org`, `remotedesktop.corp.google.com`, `remotedesktop.google.com`, `ssl.gstatic.com`, `www.gstatic.com` |

## Handled separately

These connections do not pass through the place described above, or are not covered by the block. Each is
handled individually.

| Purpose | Could reveal visited pages | State | Address |
|---|---|---|---|
| Reports about failed connections to Google's own sites | No | Off: requires usage reporting, which the app does not have | `beacons.gcp.gvt2.com`, `beacons.gvt2.com`, `beacons2.gvt2.com`, `beacons3.gvt2.com`, `beacons4.gvt2.com`, `beacons5.gvt2.com`, `beacons5.gvt3.com`, `gcp.gvt2.com`, `gcp.gvt6.com` |
| Fonts of the reading view | No | Removed by patch 0013 | `fonts.googleapis.com`, `fonts.gstatic.com` |
| Notifications from a website | The site, not the page | Only if the user has allowed them. Google Play services deliver them | `fcm.googleapis.com`, `fcmregistrations.googleapis.com`, `firebaseinstallations.googleapis.com`, `jmt17.google.com` |
| Certificates of Google's own sites | No | Only when the user opens such a site | `c.pki.goog`, `i.pki.goog` |
| Google's DNS server | The name of the site | Only if the user selects it, or the phone already uses it | `dns.google`, `dns.google.com`, `dns64.dns.google`, `ns.google.com` |
| Signing in on another device by QR code with a passkey from this phone | No | Only when the user does this. It connects the two devices | `ua5v.com` |
| Developer tools | No | Only while a computer is connected | `chrome-devtools-frontend.appspot.com` |

Java code can open connections of its own without showing the address. For this code,
`scripts/check_google.py` therefore looks for every class that opens a connection:

| Class | Purpose | State |
|---|---|---|
| `CctTransportBackend` | Google's logging library, used by other Google libraries for usage data | Off: patch 0013 removes its manifest entry, so it cannot send anything and deletes the data |
| `VariationsSeedFetcher` | Downloading experiments | Works only in Google Chrome |
| `FirebaseInstallationServiceClient`, `TopicSubscriptionClient`, `ImageDownload` | Notifications from websites | Only if the user has allowed them |
| `ConnectivityChecker` | Testing the connection to Google before opening the help page | Not used: patch 0013 opens the page directly |
| `ConnectivityDetector` | Testing the internet connection | Only on phones without Android's own test |
| `MediaRouteControllerDialog` | Cover image while casting to a TV | Only while casting. The address comes from the page |
| `DefaultLottieNetworkFetcher` | Downloading animations | Not used: all animations are included in the app |
| `DownloadManagerBridge` | Downloads handled by Android | Only files the user downloads |
| `Updater` | Updates of Drystone | Contacts GitHub only |
| `DangerListJob` | Lists of dangerous sites | Contacts GitHub only |
| `AndroidNetworkLibrary`, `NetworkChangeNotifierAutoDetect`, `X509Util`, `CertificateViewer` | Parts of Chromium's network code that handle network status and certificates | Make no requests on their own |

Google Play services are a separate app. Drystone uses them for passkeys, for the location if a site is
allowed to have it, for one-time codes in text messages, for scanning codes, for casting, and for one of
Android's fonts. They do not receive the address of a page, except the name of the site for passkeys and
text messages.

## Links

These pages open only when the user taps a link.

`access.workspace.google.com`, `admin.google.com`, `blog.chromium.org`, `bugs.chromium.org`, `build.chromium.org`, `chrome.com`, `chrome.google.com`, `chromeenterprise.google`, `chromestatus.com`, `chromewebstore.google.com`, `codereview.chromium.org`, `consent.google.com`, `console.cloud.google.com`, `customerreviews.google.com`, `dev.chromium.org`, `developer.android.com`, `developer.chrome.com`, `developers.google.com`, `families.google.com`, `familylink.google.com`, `g-issues.chromium.org`, `g.co`, `goo.gl`, `goto.google.com`, `history.google.com`, `issues.chromium.org`, `issuetracker.google.com`, `myaccount.google.com`, `myactivity.google.com`, `passwords.google.com`, `passwords.google`, `pay.google.com`, `play.google.com`, `policies.google.com`, `source.chromium.org`, `support.google.com`, `transparencyreport.google.com`, `wallet.google.com`, `www.chromestatus.com`, `www.chromium.org`, `www.g.co`.

## Names only

The app compares addresses with these names, for example to recognise a video or to require a secure
connection. It does not contact them.

`*.corp.google.com`, `*.google.com`, `2mdn.net`, `ad.doubleclick.net`, `admob.com`, `ampproject.com`, `ampproject.net`, `android.com`, `apis.google.com`, `app-measurement.com`, `b.mail.google.com`, `blogger.com`, `blogspot.com`, `c.android.clients.google.com`, `c.bigcache.googleapis.com`, `c.doc-0-0-sj.sj.googleusercontent.com`, `c.docs.google.com`, `c.drive.google.com`, `c.googlesyndication.com`, `c.pack.google.com`, `c.play.google.com`, `c.youtube.com`, `calendar.google.com`, `cdn.ampproject.org`, `chat.google.com`, `chatenabled.mail.google.com`, `chromecast.com`, `chromium.googlesource.com`, `clients1.google.com`, `clients6.google.com`, `cloudsearch.google.com`, `contribution-autopush.usercontent.corp.google.com`, `contribution.usercontent.google.com`, `corp.goog`, `corp.google.com`, `crashlytics.com`, `datastudio.google.com`, `dawn.googlesource.com`, `ddm.google.com`, `docs.google.com`, `doubleclick.com`, `drive.google.com`, `firebaseio.com`, `fls.doubleclick.net`, `g.doubleclick.net`, `gaiastaging.corp.google.com`, `ggpht.com`, `gmail.com`, `gmail.google.com`, `google-analytics.com`, `google-syndication.com`, `google.org`, `googleadservices.com`, `googleapis.cn`, `googleapps.com`, `googlecode.com`, `googledrive.com`, `googlegroups.com`, `googlehosted.com`, `googlesource.com`, `googletagmanager.com`, `googletagservices.com`, `googlevideo.com`, `gstatic.cn`, `gvt2.com`, `gvt3.com`, `gvt6.com`, `gvt9.com`, `ipv4.google.com`, `ipv6.google.com`, `keep.google.com`, `m.youtube.com`, `mail-attachment.googleusercontent.com`, `mail.google.com`, `meet.google.com`, `mirror1.test.mtcs.dev`, `mobile.google.com`, `mtcs.dev`, `music.youtube.com`, `news.google.com`, `oauth-redirect.googleusercontent.com`, `ogs.google.com`, `perfetto.dev`, `photos.google.com`, `pinningtest.appspot.com`, `recaptcha.net`, `redirector.googlevideo.com`, `safeframe.googlesyndication.com`, `schemas.android.com`, `script.google.com`, `sites.google.com`, `translate.googleusercontent.com`, `type.googleapis.com`, `ucs-widget.corp.google.com`, `urchin.com`, `usercontent.google.com`, `waze.com`, `webcache.googleusercontent.com`, `webrtc.googlesource.com`, `withgoogle.com`, `withyoutube.com`, `www.gmail.com`, `www.youtube.com`, `youtu.be`, `youtube-nocookie.com`, `youtube.com`, `ytimg.com`.
