# Attribution for training data

Sources approved for training, with the attribution each license requires. Generated from `data/pipeline/source-registry.json` by `scripts/pipeline/attribution_list.py`; edit the registry, not this file.

## KASKAL n.s. 3 (2026), 91-102: From the Electronic Babylonian Literature Lab 54-56 (George, Heinrich, Mitto)

- Source ID: `ua:src:kaskal-2026-3-lab-54-56`
- License: CC-BY-4.0 (https://creativecommons.org/licenses/by/4.0/)
- Link: https://doi.org/10.30687/KASKAL/2036-5845/2026/03/007
- DOI: https://doi.org/10.30687/KASKAL/2036-5845/2026/03/007
- Cite as: George, A.R.; Heinrich, Adrian C.; Mitto, Tonio. From the Electronic Babylonian Literature Lab 54-56. KASKAL, Nuova serie, 3 (Novembre 2026), pp. 91-102. Edizioni Ca' Foscari. e-ISSN 2036-5845. Published 2026-11-13.
- Attribution string: A.R. George, Adrian C. Heinrich, Tonio Mitto, 'From the Electronic Babylonian Literature Lab 54-56', KASKAL n.s. 3 (2026) 91-102 (no. 54: A Newly Identified Old Babylonian Fragment of Atram-ḫasīs in the British Museum, BM.109141, by A.R. George). Edizioni Ca' Foscari, CC BY 4.0, https://doi.org/10.30687/KASKAL/2036-5845/2026/03/007
- Training grant read from: each record; approved by Hayden (decision of 2026-11-23, recorded in project notes; re-confirmed in RCAA-31 relay 2026-12-06) on 2026-11-23

## Duke Databank of Documentary Papyri (DDbDP) EpiDoc via papyri/idp.data

- Source ID: `ua:src:papyri-ddbdp`
- License: CC-BY-3.0 (https://creativecommons.org/licenses/by/3.0/)
- Link: https://github.com/papyri/idp.data
- Cite as: Duke Databank of Documentary Papyri (DDbDP), in Papyri.info (Integrating Digital Papyrology), maintained by the Duke Collaboratory for Classics Computing (DC3). CC BY 3.0.
- Attribution string: © Duke Databank of Documentary Papyri (DDbDP), CC BY 3.0, via papyri.info / papyri/idp.data
- Training grant read from: each record; approved by Hayden, relayed by The Golden Age 2026-12-06 5:59 PM ET (RCAA-31) on 2026-12-06

## Heidelberger Gesamtverzeichnis (HGV) metadata EpiDoc via papyri/idp.data

- Source ID: `ua:src:papyri-hgv-meta`
- License: CC-BY-3.0 (https://creativecommons.org/licenses/by/3.0/)
- Link: https://github.com/papyri/idp.data
- Cite as: Heidelberger Gesamtverzeichnis der griechischen Papyrusurkunden Ägyptens (HGV), in Papyri.info. CC BY 3.0.
- Attribution string: © Heidelberger Gesamtverzeichnis der griechischen Papyrusurkunden Ägyptens (HGV), CC BY 3.0, via papyri.info / papyri/idp.data
- Training grant read from: each record; approved by Hayden, relayed by The Golden Age 2026-12-06 5:59 PM ET (RCAA-31) on 2026-12-06

## papyri.info translations (HGV-sourced and APIS-sourced) via papyri/idp.data

- Source ID: `ua:src:papyri-translations`
- License: CC-BY-3.0 (https://creativecommons.org/licenses/by/3.0/)
- Link: https://github.com/papyri/idp.data
- Cite as: Translations from the HGV and APIS partner projects, published in Papyri.info. CC BY 3.0, copyright with the respective projects.
- Attribution string: Translation records from HGV and APIS partners, CC BY 3.0 per the idp.data README, via papyri.info
- Training grant read from: each record; approved by Hayden, relayed by The Golden Age 2026-12-06 5:59 PM ET (RCAA-31) on 2026-12-06

## Thesaurus Linguarum Hethaeorum digitalis (TLHdig) Beta Version 0.4, Zenodo dataset

- Source ID: `ua:src:tlhdig-0.4`
- License: CC-BY-4.0 (https://creativecommons.org/licenses/by/4.0/); share-alike notice applies if the BY-SA reading holds
- Link: https://zenodo.org/records/24373727
- DOI: https://doi.org/10.5281/zenodo.24373727
- Cite as: Müller, Gerfrid; Prechel, Doris; Rieken, Elisabeth; Schwemer, Daniel. Thesaurus Linguarum Hethaeorum digitalis (TLHdig) Beta Version 0.4. Zenodo, 2026-11-19.
- Attribution string: Müller, Gerfrid; Prechel, Doris; Rieken, Elisabeth; Schwemer, Daniel. Thesaurus Linguarum Hethaeorum digitalis (TLHdig) Beta Version 0.4. Zenodo, 2026-11-19. https://doi.org/10.5281/zenodo.24373727. Transliterations reflect a century of Hittitological research; see the TLHdig Contributors section.
- Training grant read from: the dataset deposit; approved by Hayden, relayed by The Golden Age 2026-12-06 5:59 PM ET (RCAA-31) on 2026-12-06
- Other statement (https://hethport.net/TLHdig/ (site footer)): CC-BY-SA-4.0 "This work is licensed under a Creative Commons Attribution-ShareAlike 4.0 International License"
- Release terms for every record: CC BY-SA 4.0 (share-alike) plus attribution to TLHdig — the stricter of the Zenodo CC BY 4.0 deposit and the website footer. File hashes: `data/pipeline/manifests/tlhdig-0.4.sha256.gz`.

## Records in the checked artifact set

Fields with a CC BY / CC BY-SA license: 145; allowed for training: 55; eval-only: 30.

- `ua:src:papyri-ddbdp`: 40 training fields
- `ua:src:papyri-translations`: 9 training fields
- `ua:src:tlhdig-0.4`: 6 training fields

Each record keeps its own attribution string (preserved verbatim in the artifact's `rights.attribution`); the validator checks it still contains the source's required wording.

