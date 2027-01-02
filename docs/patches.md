# Changes to Chromium

The files in `patches/` are applied in the order of their numbers. Most of them start with a description.

## Passwords and passkeys

| Patch | Change |
| --- | --- |
| 0001 | Passwords and passkeys are handled by the password manager chosen in Android. Chromium supports this, but has it off by default and does not use it when the chosen manager is Google's |
| 0014 | Saved logins are also offered when the address bar is at the bottom |
| 0047 | Passkey requests go to the phone's password managers also when no autofill service is chosen. Chromium would ask Google Play services, which refuses this browser |

Google Password Manager accepts passkey requests only from browsers that Google has approved.

## Connections to Google

| Patch | Change |
| --- | --- |
| 0005 | No welcome screens, Google sign-in, news feed or suggested sites. Site icons are not requested from Google. DuckDuckGo is the default search engine, and search suggestions are off by default |
| 0006 | No Gemini, promotional cards or Google services page. The browser does not ask Google for the time, for signed-in accounts or for a video protection key at every start. Checking passwords for known leaks is off, because it requires a key from Google. Pages are not translated, because that sends their text to Google |
| 0009, 0011 | No page addresses or descriptions of forms are sent to Google, and pages are not preloaded through Google's servers |
| 0013 | All requests of the browser itself to Google are blocked, except for a short list. See [Google addresses in the app](google-addresses.md) |
| 0015 | Removes menu entries that do not work without Google |

Chromium's security data, such as revoked certificates, still comes from Google.

## Security

| Patch | Change |
| --- | --- |
| 0022 | Warns about dangerous sites, using [public lists](../safe_browsing/about-the-list.md) on the phone |
| 0040 | Every site runs in its own process. Phones with less than about 4 GB of memory keep Chromium's behaviour |
| 0041 | Uses memory tagging in website processes, on phones that support it |
| 0043, 0045 | Sites the user has not used before run without V8's optimising compilers for about a day. This can be turned off |
| 0044 | WebGPU is off by default and can be turned on |

## Appearance

| Patch | Change |
| --- | --- |
| 0010 | The address bar is at the bottom by default and can be moved to the top |
| 0030, 0031, 0046 | Light websites are darkened when the browser is dark. Text, backgrounds, borders and drawings are treated separately to keep pages readable |
| 0032 to 0036 | A pitch black theme for the browser, its internal pages and its widgets |
| 0037 | Pages that other apps open in Drystone follow its dark theme |

## Updates

| Patch | Change |
| --- | --- |
| 0020, 0021 | Connect the updater in `updater/` to the browser and show its status in the safety check |

## Name, size and media

| Patch | Change |
| --- | --- |
| 0002, 0007 | The app is called Drystone in every language. Credits to the Chromium project remain |
| 0016 | "Help" opens the [help page](help.md) of Drystone |
| 0003 | Leaves out about 20 MB of libraries for Android headsets. AR on phones is not affected |
| 0004 | Menus are available in 51 languages instead of 81, and in English for all others. Web pages are not affected |
| 0008, `ffmpeg/` | H.264 and AAC, which are covered by patents, are played with the phone's own decoders. The app contains no decoder or encoder for them |
