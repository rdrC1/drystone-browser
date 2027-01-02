# Lists of dangerous sites

Drystone warns about dangerous sites by comparing each page with lists stored on the phone. The lists are
made from the following public sources:

| Source | Licence |
| --- | --- |
| [Threat Intelligence Feeds](https://github.com/hagezi/dns-blocklists) by HaGeZi, full version. By far the largest source | GNU General Public License 3.0 (`LICENSE`) |
| [Warning list](https://cert.pl/en/warning-list/) of CERT Polska | Free to use for any purpose |
| [eth-phishing-detect](https://github.com/MetaMask/eth-phishing-detect) by MetaMask, blocklist | `LICENSE-metamask` |
| [destroylist](https://github.com/phishdestroy/destroylist) by PhishDestroy, primary list | MIT (`LICENSE-phishdestroy`) |

These providers are not affiliated with Drystone and do not endorse it.

## Reporting a mistake

A site can be listed by mistake. Please report it to the provider of the list. Once it is removed there,
it usually disappears from Drystone within a day or two.

To see the warning without visiting a dangerous site, open <https://example.net>, a harmless page that is
included for testing.

## Files

Drystone downloads two files. A workflow of this repository checks the sources several times a day.

- `sites.bin.z`, in the branch `dangerous-sites`, contains all entries and changes about once a day. The
  branch also contains each source as it was downloaded.
- `new.bin.z`, in the branch `dangerous-sites-new`, contains what CERT Polska, MetaMask and PhishDestroy
  added in the last 8 days. `new.txt` is its readable form.

The sources were changed as follows: the 100,000 most popular sites according to
[Tranco](https://tranco-list.eu), the domains of the [Public Suffix List](https://publicsuffix.org) and a
few other shared domains are left out, and `example.net` is added. The entries are stored as shortened
hashes. The script
[pack_danger_list.py](https://github.com/rdrC1/drystone-browser/blob/main/scripts/pack_danger_list.py)
makes the files and documents their format.

Both files are distributed under the GNU General Public License 3.0. They come without any warranty.
