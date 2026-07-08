"""
Dependency-free helpers for the XLIFF ⇄ gettext workflow.

We deliberately avoid gettext binaries and third-party libraries: the XLIFF is
parsed with the standard-library XML parser and the binary ``.mo`` catalog is
written by hand (the MO format is small and well documented). This keeps the
translation pipeline reproducible on any machine with just Python + Django.
"""

from __future__ import annotations

import array
import struct
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

XLIFF_NS = "urn:oasis:names:tc:xliff:document:1.2"

# Header entry (msgid "") — tells gettext the catalog is UTF-8 and how to
# pluralise Macedonian. Without a charset here, non-ASCII would be mis-decoded.
MO_METADATA = (
    "Project-Id-Version: MarketFlow ERP\n"
    "Report-Msgid-Bugs-To: \n"
    "MIME-Version: 1.0\n"
    "Content-Type: text/plain; charset=UTF-8\n"
    "Content-Transfer-Encoding: 8bit\n"
    "Language: mk\n"
    "Plural-Forms: nplurals=2; plural=(n%10==1 && n%100!=11) ? 0 : 1;\n"
)


# ---------------------------------------------------------------------------
# XLIFF
# ---------------------------------------------------------------------------
def build_xliff(translations: dict[str, str], *, source_lang="en", target_lang="mk") -> str:
    """Render an EN→target mapping as an XLIFF 1.2 document string."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<xliff version="1.2" xmlns="{XLIFF_NS}">',
        f'  <file original="django.po" source-language="{source_lang}" '
        f'target-language="{target_lang}" datatype="plaintext">',
        "    <body>",
    ]
    for i, source in enumerate(sorted(translations), start=1):
        target = translations[source]
        state = "translated" if target else "needs-translation"
        lines.append(f'      <trans-unit id="mf{i}" xml:space="preserve">')
        lines.append(f"        <source>{escape(source)}</source>")
        lines.append(f'        <target state="{state}">{escape(target)}</target>')
        lines.append("      </trans-unit>")
    lines += ["    </body>", "  </file>", "</xliff>", ""]
    return "\n".join(lines)


def parse_xliff(path: Path) -> dict[str, str]:
    """Read an XLIFF file into an ``{source: target}`` mapping."""
    tree = ET.parse(path)
    root = tree.getroot()
    ns = {"x": XLIFF_NS}
    catalog: dict[str, str] = {}
    for unit in root.iterfind(".//x:trans-unit", ns):
        source_el = unit.find("x:source", ns)
        target_el = unit.find("x:target", ns)
        if source_el is None:
            continue
        source = source_el.text or ""
        target = (target_el.text if target_el is not None else "") or ""
        catalog[source] = target
    return catalog


# ---------------------------------------------------------------------------
# .po (human-readable, for reference / tooling like Rosetta)
# ---------------------------------------------------------------------------
def _po_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def build_po(translations: dict[str, str]) -> str:
    lines = [
        'msgid ""',
        'msgstr ""',
    ]
    for header_line in MO_METADATA.rstrip("\n").split("\n"):
        lines.append(f'"{_po_escape(header_line)}\\n"')
    lines.append("")
    for source in sorted(translations):
        target = translations[source]
        lines.append(f'msgid "{_po_escape(source)}"')
        lines.append(f'msgstr "{_po_escape(target)}"')
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# .mo (binary catalog Django loads at runtime)
# ---------------------------------------------------------------------------
def write_mo(translations: dict[str, str], path: Path) -> int:
    """Write a GNU gettext ``.mo`` file. Returns the number of messages.

    Only entries with a non-empty translation are emitted; the metadata header
    is always included so the charset is declared.
    """
    catalog = {"": MO_METADATA}
    for source, target in translations.items():
        if target:
            catalog[source] = target

    keys = sorted(catalog, key=lambda s: s.encode("utf-8"))
    offsets = []
    ids = b""
    strs = b""
    for key in keys:
        value = catalog[key]
        kb = key.encode("utf-8")
        vb = value.encode("utf-8")
        offsets.append((len(ids), len(kb), len(strs), len(vb)))
        ids += kb + b"\x00"
        strs += vb + b"\x00"

    keystart = 7 * 4 + 16 * len(keys)
    valuestart = keystart + len(ids)
    koffsets = []
    voffsets = []
    for o1, l1, o2, l2 in offsets:
        koffsets += [l1, o1 + keystart]
        voffsets += [l2, o2 + valuestart]

    output = struct.pack(
        "Iiiiiii",
        0x950412DE,          # magic
        0,                   # version
        len(keys),           # number of strings
        7 * 4,               # offset of key table
        7 * 4 + len(keys) * 8,  # offset of value table
        0, 0,                # hash table size / offset (unused)
    )
    output += array.array("i", koffsets + voffsets).tobytes()
    output += ids
    output += strs

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(output)
    return len(keys)
