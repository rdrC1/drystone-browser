# Drystone help

Drystone works like other Chromium browsers. This page describes what is different.

## Passwords and passkeys

Drystone does not store passwords. It uses the password manager you have chosen in Android, such as
Bitwarden or KeePassDX. To choose or change it, open **Settings > Autofill and passwords > Passwords and
passkeys**.

Google Password Manager does not offer passkeys in Drystone, because Google has to approve each browser
first. Other password managers can. Some ask you to trust Drystone first, and some refuse browsers they
do not know.

KeePassDX asks the first time. Allow it, then sign in once more, because that first attempt can fail. To
allow it beforehand, open the settings of KeePassDX, then **Form filling > Privileged apps**, and select
Drystone.

## Updates

Drystone updates itself. To check for an update manually, open **Settings > About Drystone > Updates**.

Google Play Protect may offer to scan a new version, because it does not know it yet. If it stops an
update, tap **Update now** on the same page to try again. Please install updates promptly, as they fix
security vulnerabilities.

## A site is slow or does not work

- **The site is slow on the first day.** Drystone limits JavaScript optimisation on sites you have not
  used before, because it is a frequent target of attacks. Games and other demanding pages can be
  noticeably slower. The limit ends after about a day, except on pages without encryption. To turn it
  off for all sites, open **Settings > Privacy and security > Limit sites you don't know yet**.
- **3D graphics or AI features do not work.** The site may need WebGPU, which is off by default. You can
  turn it on under **Settings > Privacy and security**.
- **The site is hard to read when darkened.** Turn off **Dark theme** in the menu for this site, or for
  all sites under **Settings > Appearance > Theme**.

## A red warning page appears

The site is on a public list of dangerous sites. Go back unless you are certain that the site is safe. The
lists miss many dangerous sites, so a page without a warning is not necessarily safe.

If a site is listed by mistake, please contact the [providers of the lists](../safe_browsing/about-the-list.md).

## Features that are not available

- **Sync and browser sign-in with a Google account.** You can still sign in to Google's websites.
- **Page translation**, because Chromium's translation sends the text of the page to Google.
- **Checking passwords for known leaks.** Many password managers offer this.

## Moving the address bar

The address bar is at the bottom by default. To move it, touch and hold it, or open **Settings > Address
bar**.

## Reporting a problem

Please open an [issue](https://github.com/rdrC1/drystone-browser/issues) and describe what you did, what
happened, and which version you use (**Settings > About Drystone**). Issues are public, so leave out
passwords and other private information.

Please report security vulnerabilities [privately](../SECURITY.md).

[Privacy policy](../PRIVACY.md) · [Terms of use](../TERMS.md)
