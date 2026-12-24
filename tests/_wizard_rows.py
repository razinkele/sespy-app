"""The wizard's suggestion rows as rendered (#41). Row input ids carry the
number of the suggestion set (`pol_{gen}_{table}_{i}`), so tests find a row by
its `data-row` hook and read the ids from the HTML."""
from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape


@dataclass
class Row:
    html: str
    data: dict[str, str]        # data-* attributes, e.g. data["from-id"]

    def input(self, control: str) -> str:
        """Input id of 'pol', 'swap' or 'accept', without the module prefix."""
        return re.search(rf'id="(?:wizard-)?({control}_\d+_sp\d_\d+)"', self.html).group(1)

    def cell(self, cls: str) -> str:
        inner = re.search(rf'<td class="{cls}"[^>]*>(.*?)</td>', self.html, re.S).group(1)
        return unescape(re.sub(r"<[^>]+>", "", inner)).strip()

    @property
    def glyph(self) -> str:
        return unescape(re.search(r'class="wiz-pol-label"[^>]*>([^<]*)<', self.html).group(1)).strip()

    @property
    def sign(self) -> str | None:
        """What the picker shows; None is "Choose a sign"."""
        return re.search(r'<option value="([^"]*)" selected', self.html).group(1) or None

    @property
    def source(self) -> str | None:
        m = re.search(r'sespy-sign-source"[^>]*>([^<]*)<', self.html)
        return unescape(m.group(1)) if m else None

    def checked(self, control: str) -> bool:
        tag = re.search(rf'<input[^>]*id="(?:wizard-)?{control}_\d+_sp\d_\d+"[^>]*>', self.html)
        return "checked" in tag.group(0)


def rows(html: str, table: str = "sp3") -> list[Row]:
    found = []
    for m in re.finditer(r'<tr[^>]*class="wiz-sugg".*?</tr>|<tr[^>]*data-row=.*?</tr>', html, re.S):
        head = m.group(0)[:m.group(0).index(">") + 1]
        data = {k: unescape(v) for k, v in re.findall(r'data-([\w-]+)="([^"]*)"', head)}
        if data["row"].startswith(table):
            found.append(Row(m.group(0), data))
    return found
