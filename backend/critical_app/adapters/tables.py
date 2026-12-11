"""Extract cells from a known public HTML table without running scripts."""

from dataclasses import dataclass, field
from html.parser import HTMLParser


@dataclass
class Cell:
    parts: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join("".join(self.parts).split())


class PublicTable(HTMLParser):
    def __init__(self, table_id: str):
        super().__init__()
        self.table_id = table_id
        self.rows: list[list[Cell]] = []
        self.depth = 0
        self.closed = False
        self.row: list[Cell] | None = None
        self.cell: Cell | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            if self.depth:
                self.depth += 1
            elif dict(attrs).get("id") == self.table_id:
                if self.closed:
                    raise ValueError("The expected table is duplicated.")
                self.depth = 1
        if self.depth != 1:
            return
        if tag == "tr":
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = Cell()
        elif tag == "a" and self.cell is not None:
            href = dict(attrs).get("href")
            if href:
                self.cell.links.append(href)
        elif tag == "br" and self.cell is not None:
            self.cell.parts.append(" ")

    def handle_data(self, data):
        if self.depth == 1 and self.cell is not None:
            self.cell.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "table" and self.depth:
            self.depth -= 1
            if not self.depth:
                self.closed = True
            return
        if self.depth != 1:
            return
        if tag in {"td", "th"} and self.row is not None and self.cell is not None:
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
            self.cell = None


def table_rows(html: str, table_id: str) -> list[list[Cell]]:
    parser = PublicTable(table_id)
    parser.feed(html)
    parser.close()
    if not parser.closed:
        raise ValueError("The expected table is missing or truncated.")
    return parser.rows
