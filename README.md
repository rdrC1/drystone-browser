# Lists of dangerous sites

Drystone downloads two files and compares each page with them on the phone. `sites.bin.z` in the
branch `dangerous-sites` has everything and changes about once a day. `new.bin.z` in the branch
`dangerous-sites-new` has what three of the lists added in the last 8 days, and a workflow of this
repository replaces it every three hours. `new.txt` is its readable form.

The names come from these lists. The branch `dangerous-sites` also has each of them as it was
downloaded.

- [HaGeZi's Threat Intelligence Feeds](https://github.com/hagezi/dns-blocklists), full version,
  under the GNU General Public License 3.0, see `LICENSE` there. It is by far the largest.
- The [warning list](https://cert.pl/en/warning-list/) of CERT Polska, free for any use. CERT
  Polska has nothing to do with Drystone.
- The blacklist of [eth-phishing-detect](https://github.com/MetaMask/eth-phishing-detect) by
  MetaMask, see `LICENSE-metamask` there.
- The primary list of [destroylist](https://github.com/phishdestroy/destroylist) by PhishDestroy,
  under the MIT licence, see `LICENSE-phishdestroy` there.

Changed: the 100,000 most popular sites of [Tranco](https://tranco-list.eu) and the domains of the
[Public Suffix List](https://publicsuffix.org) and a few other shared names are left out, and one
name for tests is added. The rest is stored as shortened hashes.
[pack_danger_list.py](https://github.com/rdrC1/drystone-browser/blob/main/scripts/pack_danger_list.py)
does this and describes the format. The two files together are under the GNU General Public License
3.0 as well.

There is no warranty. A site can be on a list by mistake. Please tell those who make the list, then
it disappears here within a day or two.

To see the warning without visiting a dangerous site, open <https://example.net>. It is a harmless
page for examples.
