# Help

Drystone is Chromium for Android without Google's sign-in, usage reports and tracking. Most things
work as in any other Chromium browser. This page is about what is different.

## Passwords and passkeys

Drystone doesn't store passwords. It uses the password manager that you chose in Android, such as
Bitwarden or KeePassDX. To choose or change it, open **Settings > Autofill and passwords >
Passwords and passkeys**.

Google Password Manager doesn't offer passkeys in Drystone yet, because Google has to approve each
browser first.

## Updates

Drystone looks for updates by itself. You can also do it by hand under **Settings > About Drystone >
Updates**. Google Play Protect may offer to scan a new version, because it asks about apps that it hasn't seen yet.

Please don't leave updates out: they close security holes.

## A site is slow or doesn't work

- **Slow on the first day:** Drystone limits sites that you haven't used before, because attacks often
  come from new sites. Games and other heavy pages feel it. The limit ends by itself after about a
  day. You can switch it off under **Settings > Privacy and security > Limit sites you don't know
  yet**.
- **3D graphics or AI on a page don't work:** a few sites need WebGPU, which is off. The switch is
  under **Settings > Privacy and security**.
- **A site looks wrong when it is dark:** switch "Dark theme" off in the menu for that site, or for
  all sites under **Settings > Appearance > Theme**.

## A red warning page

The site is on a public list of dangerous sites. Go back unless you are sure that it is a mistake.
The lists miss many dangerous sites, so a page without a warning isn't always safe. If a site is
listed by mistake, the maintainers of the list can take it out:
[where the lists come from](../safe_browsing/about-the-list.md).

## What Drystone doesn't have

- **Sync and a Google account in the browser.** You can still sign in to Google on its pages.
- **Translation of pages**, because it sends their text to Google.
- **A check for leaked passwords.** Many password managers have one.

## Moving the address bar

It is at the bottom. Hold it to move it to the top, or use **Settings > Address bar**.

## Report a problem

Open an [issue](https://github.com/rdrC1/drystone-browser/issues). Say what you did, what happened,
and which version you have (**Settings > About Drystone**). Everybody can read issues, so leave out
passwords, addresses and other private things. If you found a security hole, only say that you did,
without details.

[Privacy policy](../PRIVACY.md) · [Terms of use](../TERMS.md)
