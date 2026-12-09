# Apache OpenOffice Translation Repository

## Overview
This repository holds the translations of Apache OpenOffice as PO files.
Translators change them here, and the changes are then merged into
`extras/l10n/source/<lang>/localize.sdf` in the
[OpenOffice source](https://github.com/apache/openoffice).
The files are for OpenOffice trunk and AOO50X.

The PO files used to come from the Pootle server at translate.apache.org.
They are now made from the translations in the OpenOffice source.

# Repository Structure
| Name         | Description |
| :---         | :----  |
| PO-Files     | The translations, one directory per language (`pt_BR`, not `pt-BR`) |
| POT-UI       | Templates for the user interface |
| POT-HELP     | Templates for the help, under `helpcontent2/source/text` |
| en-US.sdf    | The English strings the templates are made from |
| header.txt   | License header at the top of each `localize.sdf` |

# Translating
1. Fork this repository, or clone it.
2. Open the files for your language under `PO-Files/<lang>/` in a PO editor
   such as Poedit, Lokalize, Virtaal or OmegaT. Any text editor works too.
3. Translate empty entries and check the ones marked fuzzy. A fuzzy entry is
   not used until you clear its fuzzy mark. Do not change `msgctxt`, `msgid`
   or the `#:` lines.
4. Open a pull request. Keep it to one language.

Entries are checked with `gsicheck` before they go into the source. An entry
that breaks a tag or a placeholder is left out, and the update lists it.

Questions go to the [l10n mailing list](mailto:l10n@openoffice.apache.org).

# Updating the files
After the English strings change, or after translations are merged into the
source, the templates and PO files are made again from the source with
`update_translations.py --export-po`. The steps are in
[openoffice-devtools/translation-scripts](https://github.com/apache/openoffice-devtools/tree/main/translation-scripts).

# Project Governance
This project operates under the Apache Software Foundation guidelines and follows the ASF Code of Conduct.

For more information about Apache OpenOffice itself, see openoffice.apache.org.

# Licensing
This repository uses the Apache License, Version 2.0.
