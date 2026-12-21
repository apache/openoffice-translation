#!/usr/bin/env python3
# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

import shutil
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import validate_po  # noqa: E402


PO_HEADER = (
    'msgid ""\n'
    'msgstr ""\n'
    '"Content-Type: text/plain; charset=UTF-8\\n"\n'
    '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n'
)


class ValidatePoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="aoo-po-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _write(self, rel_path: str, content: str) -> Path:
        full = self.tmp / rel_path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")
        return full

    def test_valid_ui_po_allows_angle_brackets(self) -> None:
        self._write(
            "POT-UI/svtools/source/plugapp.pot",
            PO_HEADER
            + 'msgctxt "testtool.src#DisplayHidToolBox.TT_SHOW.toolboxitem.text"\n'
            + 'msgid "Show <All> IDs"\n'
            + 'msgstr ""\n',
        )
        po = self._write(
            "PO-Files/de/svtools/source/plugapp.po",
            PO_HEADER
            + 'msgctxt "testtool.src#DisplayHidToolBox.TT_SHOW.toolboxitem.text"\n'
            + 'msgid "Show <All> IDs"\n'
            + 'msgstr "<Alle> IDs anzeigen"\n',
        )
        errors = validate_po.validate_po_file(self.tmp, po, check_msgfmt=False)
        self.assertEqual(errors, [])

    def test_valid_help_po_with_xml_nbsp_ampersand_and_emph(self) -> None:
        self._write(
            "POT-HELP/helpcontent2/source/text/sbasic/shared.pot",
            PO_HEADER
            + 'msgctxt "03080302.xhp#par_id3125864.help.text"\n'
            + 'msgid "Choose <item type=\\"menuitem\\">Numbering</item> for 640x480."\n'
            + 'msgstr ""\n',
        )
        po = self._write(
            "PO-Files/de/helpcontent2/source/text/sbasic/shared.po",
            PO_HEADER
            + 'msgctxt "03080302.xhp#par_id3125864.help.text"\n'
            + 'msgid "Choose <item type=\\"menuitem\\">Numbering</item> for 640x480."\n'
            + 'msgstr "Wählen Sie <emph><item type=\\"menuitem\\">Gliederung & Nummerierung</item></emph> für 640&nbsp;x&nbsp;480."\n',
        )
        errors = validate_po.validate_po_file(self.tmp, po, check_msgfmt=False)
        self.assertEqual(errors, [])

    def test_broken_help_xml_tag_is_caught(self) -> None:
        self._write(
            "POT-HELP/helpcontent2/source/text/sbasic/shared.pot",
            PO_HEADER
            + 'msgctxt "03080302.xhp#par_id3125864.help.text"\n'
            + 'msgid "Returns a <emph>random</emph> number."\n'
            + 'msgstr ""\n',
        )
        po = self._write(
            "PO-Files/de/helpcontent2/source/text/sbasic/shared.po",
            PO_HEADER
            + 'msgctxt "03080302.xhp#par_id3125864.help.text"\n'
            + 'msgid "Returns a <emph>random</emph> number."\n'
            + 'msgstr "Gibt eine <emph>Zufallszahl</emph_broken> zurück."\n',
        )
        errors = validate_po.validate_po_file(self.tmp, po, check_msgfmt=False)
        self.assertEqual(len(errors), 1)
        self.assertIn("invalid Help XML in msgstr", errors[0])

    def test_unknown_help_tag_is_caught(self) -> None:
        self._write(
            "POT-HELP/helpcontent2/source/text/sbasic/shared.pot",
            PO_HEADER
            + 'msgctxt "03080302.xhp#par_id3125864.help.text"\n'
            + 'msgid "Returns a <emph>random</emph> number."\n'
            + 'msgstr ""\n',
        )
        po = self._write(
            "PO-Files/de/helpcontent2/source/text/sbasic/shared.po",
            PO_HEADER
            + 'msgctxt "03080302.xhp#par_id3125864.help.text"\n'
            + 'msgid "Returns a <emph>random</emph> number."\n'
            + 'msgstr "Gibt eine <bogustag>Zufallszahl</bogustag> zurück."\n',
        )
        errors = validate_po.validate_po_file(self.tmp, po, check_msgfmt=False)
        self.assertEqual(len(errors), 1)
        self.assertIn("unknown Help XML tag(s)", errors[0])

    def test_unknown_key_not_in_pot_is_caught(self) -> None:
        self._write(
            "POT-UI/svtools/source/plugapp.pot",
            PO_HEADER
            + 'msgctxt "testtool.src#DisplayHidToolBox.TT_SHOW.toolboxitem.text"\n'
            + 'msgid "Show IDs"\n'
            + 'msgstr ""\n',
        )
        po = self._write(
            "PO-Files/de/svtools/source/plugapp.po",
            PO_HEADER
            + 'msgctxt "testtool.src#DisplayHidToolBox.CORRUPTED.toolboxitem.text"\n'
            + 'msgid "Show IDs"\n'
            + 'msgstr "IDs anzeigen"\n',
        )
        errors = validate_po.validate_po_file(self.tmp, po, check_msgfmt=False)
        self.assertEqual(len(errors), 1)
        self.assertIn("not found in POT-UI/svtools/source/plugapp.pot", errors[0])

    def test_missing_pot_template_is_caught(self) -> None:
        po = self._write(
            "PO-Files/de/svtools/source/missing.po",
            PO_HEADER + 'msgid "Hello"\nmsgstr "Hallo"\n',
        )
        errors = validate_po.validate_po_file(self.tmp, po, check_msgfmt=False)
        self.assertEqual(len(errors), 1)
        self.assertIn("missing matching template", errors[0])


if __name__ == "__main__":
    unittest.main()
