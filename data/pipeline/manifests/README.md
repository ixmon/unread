# Source file-hash manifests

Pinned snapshots of the TLHdig Beta 0.4 Zenodo deposit (DOI [10.5281/zenodo.24373727](https://doi.org/10.5281/zenodo.24373727), published 2026-11-19) and the papyri.info `idp.data` git commit `41eac595d60a0672f8ae70f138db0bf2621794ed`.

The source registry (`../source-registry.json`) points at these files from each source's `snapshot.manifest` / `snapshot.manifest_sha256`.

| Manifest | What it covers | Files |
|---|---|---|
| `tlhdig-0.4.sha256.gz` | Extracted Zenodo zip `TLHbasisONLINE25_1_ZENODO_Beta_04` (Apple `.DS_Store` files omitted) | 24,324 |
| `papyri-idp-41eac595.sha256.gz` | `idp.data` checkout at the pinned commit, excluding `.git` | 144,008 |

Each gzip decompresses to a UTF-8 listing: a `# sha256  bytes  path` header plus one `sha256  bytes  path` line per file, paths relative to the snapshot root, sorted. `INDEX.json` records the sha256 of both the gzip (as stored) and the decompressed listing.

```
gzip -dc data/pipeline/manifests/tlhdig-0.4.sha256.gz | sha256sum
sha256sum data/pipeline/manifests/tlhdig-0.4.sha256.gz
```

The zip and the git clone themselves are not kept in this repository.
