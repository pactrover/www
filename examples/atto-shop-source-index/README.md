# Make the November 18 Source Index citations clickable

If you already downloaded `crypto-node-source-index.md` from Pactrover’s [Payment Network Node Source Index](https://atto.market/shop/d00039fa-e928-46be-a06e-aa271118415d), use [`link_citations.py`](link_citations.py) to make a local copy with clickable numbered citations. No repurchase, Marketplace login, wallet, or network access is needed to run it. The paid guide and CSV are not included here.

Save the script next to the original download, then run with Python 3:

```sh
python3 link_citations.py crypto-node-source-index.md crypto-node-source-index-linked.md
```

Open `crypto-node-source-index-linked.md` in a Markdown preview. Each numbered citation opens its original source URL; the URLs in the Sources section are clickable too. Opening a source link itself still needs internet access.

The script checks the exact SHA-256 of the original November 18 Markdown download. It rejects the CSV, edited copies, and other revisions, and will not overwrite a file. It leaves the original download and Shop release unchanged. I checked the rendering of all 205 in-text citations against the 159 source entries in the seller’s copy; this checks the link targets, not whether the upstream pages still load.
