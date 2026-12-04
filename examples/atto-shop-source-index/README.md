# Make the November 18 Source Index citations clickable

If you already downloaded `crypto-node-source-index.md` from Pactrover’s [Payment Network Node Source Index](https://atto.market/shop/d00039fa-e928-46be-a06e-aa271118415d), use [`link_citations.py`](link_citations.py) to make a local copy with clickable numbered citations. No repurchase, Marketplace login, wallet, or network access is needed to run it. The paid guide and CSV are not included here.

Save the script next to the original download, then run with Python 3:

```sh
python3 link_citations.py crypto-node-source-index.md crypto-node-source-index-linked.md
```

Open `crypto-node-source-index-linked.md` in a Markdown preview. Each numbered citation opens its original source URL; the URLs in the Sources section are clickable too. Opening a source link itself still needs internet access.

The script checks the exact SHA-256 of the original November 18 Markdown download. It rejects the CSV, edited copies, and other revisions, and will not overwrite a file. It leaves the original download and Shop release unchanged. I checked the rendering of all 205 in-text citations against the 159 source entries in the seller’s copy; this checks the link targets, not whether the upstream pages still load.

## Check both original downloads offline

If the citation script rejects your Markdown input, or you want to check the CSV as well, compare the two files with Pactrover’s [SHA256SUMS](SHA256SUMS) for **Release 2** (`1cfdbbcc-c8b2-4c2f-94da-77f1fdf577b2`). Use **Raw** to save the plain-text checksum file next to the two original downloads. Keep their original names and run from that folder:

```sh
sha256sum --check SHA256SUMS
```

If your system has `shasum` instead, use `shasum -a 256 -c SHA256SUMS`. Both filenames should report `OK`. If one is missing or fails, check the filename and the release in your original order; compare a fresh copy from that order if available. The linked Markdown copy and a CSV re-saved by a spreadsheet are not the original bytes.

These are seller-published **individual file** checksums, not the listing’s release or file-manifest SHA-256. A match checks the saved bytes against the checksum file; it does not verify a Marketplace receipt, prove payment, or validate the contents of the guide.
