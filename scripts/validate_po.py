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

"""Lightweight validator for Apache OpenOffice PO translation files.

Checks performed on each PO file under PO-Files/<lang>/:
  1. Path and POT template mapping (POT-UI/ for UI, POT-HELP/helpcontent2/ for Help).
  2. Gettext syntax and duplicate key verification via `msgfmt --check-format`.
  3. Template key preservation (non-obsolete msgctxt + msgid must exist in matching .pot).
  4. OpenOffice Help XML well-formedness and allowed-tag check for helpcontent2/ PO files
     (handling po2oo-compatible bare ampersands and HTML entities like &nbsp;).
     When --base-ref is given, pre-existing unchanged entries from the base commit are
     skipped for Help XML checks so legacy typos elsewhere in a file do not block PRs.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple


_PO_STRING_RE = re.compile(r'^"((?:[^"\\]|\\.)*)"\s*$')
_ENTITY_RE = re.compile(r"&(#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")
_XML_BUILTIN_ENTITIES = frozenset({"amp", "lt", "gt", "quot", "apos"})
_ALLOWED_HELP_TAGS = frozenset(
    {
        "ahelp",
        "alt",
        "bookmark_value",
        "br",
        "caseinline",
        "comment",
        "defaultinline",
        "embedvar",
        "emph",
        "image",
        "item",
        "link",
        "object",
        "sub",
        "sup",
        "switchinline",
        "variable",
    }
)
_ESCAPE_MAP = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    '"': '"',
    "\\": "\\",
}


@dataclass
class PoEntry:
    line: int
    msgctxt: str
    msgid: str
    msgstrs: List[str]
    obsolete: bool = False


def _unescape_po_string(raw: str) -> str:
    out: List[str] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            out.append(_ESCAPE_MAP.get(nxt, nxt))
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _extract_quoted(text: str, label: str, line_no: int) -> str:
    m = _PO_STRING_RE.match(text.strip())
    if not m:
        raise ValueError(f"{label}:{line_no}: malformed quoted PO string: {text.strip()}")
    return _unescape_po_string(m.group(1))


def parse_po_lines(lines: Iterable[str], label: str) -> List[PoEntry]:
    """Parse PO/POT lines into a list of PoEntry objects using Python stdlib only."""
    entries: List[PoEntry] = []
    cur_line: Optional[int] = None
    cur_field: Optional[str] = None
    cur_msgctxt: List[str] = []
    cur_msgid: List[str] = []
    cur_msgstrs: Dict[int, List[str]] = {}
    cur_obsolete = False
    has_msgid = False

    def flush() -> None:
        nonlocal cur_line, cur_field, cur_msgctxt, cur_msgid, cur_msgstrs, cur_obsolete, has_msgid
        if has_msgid and cur_line is not None:
            msgstr_list = ["".join(cur_msgstrs[k]) for k in sorted(cur_msgstrs)]
            entries.append(
                PoEntry(
                    line=cur_line,
                    msgctxt="".join(cur_msgctxt),
                    msgid="".join(cur_msgid),
                    msgstrs=msgstr_list,
                    obsolete=cur_obsolete,
                )
            )
        cur_line = None
        cur_field = None
        cur_msgctxt = []
        cur_msgid = []
        cur_msgstrs = {}
        cur_obsolete = False
        has_msgid = False

    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            flush()
            continue

        if stripped.startswith("#~"):
            cur_obsolete = True
            stripped = stripped[2:].lstrip()
            if not stripped:
                continue
        elif stripped.startswith("#"):
            continue

        if stripped.startswith("msgctxt "):
            if has_msgid:
                flush()
            cur_line = cur_line or line_no
            cur_field = "msgctxt"
            cur_msgctxt.append(_extract_quoted(stripped[8:], label, line_no))
        elif stripped.startswith("msgid_plural "):
            cur_field = "msgid_plural"
            _extract_quoted(stripped[13:], label, line_no)
        elif stripped.startswith("msgid "):
            if has_msgid:
                flush()
            cur_line = cur_line or line_no
            cur_field = "msgid"
            has_msgid = True
            cur_msgid.append(_extract_quoted(stripped[6:], label, line_no))
        elif stripped.startswith("msgstr["):
            bracket_end = stripped.find("]")
            if bracket_end == -1:
                raise ValueError(f"{label}:{line_no}: malformed msgstr plural header")
            idx = int(stripped[7:bracket_end])
            cur_field = f"msgstr:{idx}"
            cur_msgstrs.setdefault(idx, []).append(
                _extract_quoted(stripped[bracket_end + 1 :], label, line_no)
            )
        elif stripped.startswith("msgstr "):
            cur_field = "msgstr:0"
            cur_msgstrs.setdefault(0, []).append(_extract_quoted(stripped[7:], label, line_no))
        elif stripped.startswith('"'):
            val = _extract_quoted(stripped, label, line_no)
            if cur_field == "msgctxt":
                cur_msgctxt.append(val)
            elif cur_field == "msgid":
                cur_msgid.append(val)
            elif cur_field and cur_field.startswith("msgstr:"):
                idx = int(cur_field.split(":", 1)[1])
                cur_msgstrs.setdefault(idx, []).append(val)
            elif cur_field == "msgid_plural":
                pass
            else:
                raise ValueError(f"{label}:{line_no}: unexpected continuation string")

    flush()
    return entries


def parse_po_file(path: Path) -> List[PoEntry]:
    with path.open("r", encoding="utf-8-sig") as fh:
        return parse_po_lines(fh, str(path))


def resolve_pot_path(repo_root: Path, po_path: Path) -> Tuple[Path, bool]:
    """Map PO-Files/<lang>/.../*.po to its matching POT-UI or POT-HELP template.

    Returns (pot_path, is_help).
    """
    rel = po_path.resolve().relative_to(repo_root.resolve())
    parts = rel.parts
    if len(parts) < 3 or parts[0] != "PO-Files" or po_path.suffix != ".po":
        raise ValueError(f"{rel}: expected path under PO-Files/<lang>/.../*.po")

    component_parts = parts[2:]
    if component_parts[0] == "helpcontent2":
        pot_rel = Path("POT-HELP", *component_parts).with_suffix(".pot")
        return repo_root / pot_rel, True
    pot_rel = Path("POT-UI", *component_parts).with_suffix(".pot")
    return repo_root / pot_rel, False


def _normalize_help_xml(text: str) -> str:
    """Normalize po2oo-compatible bare ampersands and HTML entities for XML parsing."""
    # First replace named HTML entities (such as &nbsp;) with a space, keeping XML built-ins.
    def _replace_entity(match: re.Match[str]) -> str:
        name = match.group(1)
        if name.startswith("#") or name in _XML_BUILTIN_ENTITIES:
            return match.group(0)
        return " "

    normalized = _ENTITY_RE.sub(_replace_entity, text)
    # Escape remaining bare '&' (e.g. 'Gliederung & Nummerierung'), matching po2oo behavior.
    normalized = re.sub(r"&(?!#?\w+;)", "&amp;", normalized)
    return normalized


def _parse_xml_fragment(text: str) -> Optional[ET.Element]:
    try:
        return ET.fromstring(f"<root>{_normalize_help_xml(text)}</root>")
    except ET.ParseError:
        return None


def _collect_tag_names(elem: ET.Element) -> Set[str]:
    return {child.tag for child in elem.iter() if child is not elem}


def _load_base_msgstrs(
    repo_root: Path, rel_po_path: Path, base_ref: str
) -> Optional[Dict[Tuple[str, str], Tuple[str, ...]]]:
    """Read (msgctxt, msgid) -> msgstrs from base_ref via git show, or None if unavailable."""
    git_spec = f"{base_ref}:{rel_po_path.as_posix()}"
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "show", git_spec],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    try:
        entries = parse_po_lines(proc.stdout.splitlines(), git_spec)
    except ValueError:
        return None
    return {
        (e.msgctxt, e.msgid): tuple(e.msgstrs)
        for e in entries
        if not e.obsolete and not (e.msgctxt == "" and e.msgid == "")
    }


def run_msgfmt_check(po_path: Path) -> Optional[str]:
    msgfmt = shutil.which("msgfmt")
    if not msgfmt:
        return f"{po_path}: msgfmt not found on PATH (install gettext or pass --no-msgfmt)"
    proc = subprocess.run(
        [msgfmt, "--check-format", "-o", os.devnull, str(po_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        return f"{po_path}: msgfmt failed:\n{detail}"
    return None


def validate_po_file(
    repo_root: Path,
    po_path: Path,
    *,
    check_msgfmt: bool = True,
    base_ref: Optional[str] = None,
    pot_cache: Optional[Dict[Path, Set[Tuple[str, str]]]] = None,
) -> List[str]:
    """Validate a single PO file and return a list of error strings (empty if valid)."""
    errors: List[str] = []
    rel_display = po_path
    try:
        rel_display = po_path.resolve().relative_to(repo_root.resolve())
    except ValueError:
        pass

    if not po_path.is_file():
        return [f"{rel_display}: file does not exist"]

    # 1. Path & POT template mapping
    try:
        pot_path, is_help = resolve_pot_path(repo_root, po_path)
    except ValueError as exc:
        return [str(exc)]

    if not pot_path.is_file():
        errors.append(
            f"{rel_display}: missing matching template {pot_path.relative_to(repo_root)}"
        )
        return errors

    # 2. Gettext syntax check
    if check_msgfmt:
        msgfmt_err = run_msgfmt_check(po_path)
        if msgfmt_err:
            errors.append(msgfmt_err)

    # 3. Parse PO and matching POT
    try:
        po_entries = parse_po_file(po_path)
    except ValueError as exc:
        errors.append(str(exc))
        return errors

    if pot_cache is None:
        pot_cache = {}
    if pot_path not in pot_cache:
        try:
            pot_entries = parse_po_file(pot_path)
        except ValueError as exc:
            errors.append(f"template parse error: {exc}")
            return errors
        pot_cache[pot_path] = {
            (e.msgctxt, e.msgid)
            for e in pot_entries
            if not e.obsolete and not (e.msgctxt == "" and e.msgid == "")
        }
    valid_keys = pot_cache[pot_path]

    base_msgstrs: Optional[Dict[Tuple[str, str], Tuple[str, ...]]] = None
    if is_help and base_ref:
        base_msgstrs = _load_base_msgstrs(repo_root, Path(rel_display), base_ref)

    # 4. Template key preservation & Help XML validation
    for entry in po_entries:
        if entry.obsolete or (entry.msgctxt == "" and entry.msgid == ""):
            continue

        key = (entry.msgctxt, entry.msgid)
        if key not in valid_keys:
            errors.append(
                f"{rel_display}:{entry.line}: key (msgctxt={entry.msgctxt!r}) not found in "
                f"{pot_path.relative_to(repo_root)}"
            )

        if is_help:
            if base_msgstrs is not None and base_msgstrs.get(key) == tuple(entry.msgstrs):
                continue
            src_xml = _parse_xml_fragment(entry.msgid)
            if src_xml is not None and len(src_xml) > 0:
                allowed_tags = _ALLOWED_HELP_TAGS | _collect_tag_names(src_xml)
                for translated in entry.msgstrs:
                    if not translated:
                        continue
                    try:
                        dst_xml = ET.fromstring(f"<root>{_normalize_help_xml(translated)}</root>")
                    except ET.ParseError as exc:
                        errors.append(
                            f"{rel_display}:{entry.line}: invalid Help XML in msgstr "
                            f"(msgctxt={entry.msgctxt!r}): {exc}"
                        )
                        continue
                    unknown_tags = _collect_tag_names(dst_xml) - allowed_tags
                    if unknown_tags:
                        errors.append(
                            f"{rel_display}:{entry.line}: unknown Help XML tag(s) "
                            f"{sorted(unknown_tags)} in msgstr (msgctxt={entry.msgctxt!r})"
                        )

    return errors


def _iter_targets(repo_root: Path, files: Iterable[str], lang: Optional[str]) -> List[Path]:
    targets: List[Path] = []
    if lang:
        lang_dir = repo_root / "PO-Files" / lang
        if not lang_dir.is_dir():
            raise SystemExit(f"Language directory not found: {lang_dir}")
        targets.extend(sorted(lang_dir.rglob("*.po")))
    for item in files:
        p = Path(item)
        if not p.is_absolute():
            p = repo_root / p
        targets.append(p)
    return targets


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Apache OpenOffice PO files against POT templates, gettext, and Help XML."
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Path to apache/openoffice-translation repository root (default: .)",
    )
    parser.add_argument(
        "--lang",
        default=None,
        help="Validate all .po files under PO-Files/<lang>/",
    )
    parser.add_argument(
        "--base-ref",
        default=None,
        help="Git ref to diff against so unchanged legacy Help XML entries do not fail PRs",
    )
    parser.add_argument(
        "--no-msgfmt",
        action="store_true",
        help="Skip invoking msgfmt (useful locally without gettext)",
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="Specific PO files to validate (relative to --repo-root or absolute)",
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    targets = _iter_targets(repo_root, args.files, args.lang)
    if not targets:
        print("No PO files specified.")
        return 0

    pot_cache: Dict[Path, Set[Tuple[str, str]]] = {}
    all_errors: List[str] = []
    for po_file in targets:
        all_errors.extend(
            validate_po_file(
                repo_root,
                po_file,
                check_msgfmt=not args.no_msgfmt,
                base_ref=args.base_ref,
                pot_cache=pot_cache,
            )
        )

    if all_errors:
        print(f"PO validation FAILED ({len(all_errors)} error(s) across {len(targets)} file(s)):")
        for err in all_errors:
            print(f"  - {err}")
        return 1

    print(f"PO validation OK ({len(targets)} file(s) checked, 0 errors).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
