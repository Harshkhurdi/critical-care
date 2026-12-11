"""Read the ordinary public NIC seven-day bid-submission form."""

from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

FORM = "ListTendersbyDate"
ACTION = "LinkSubmit_0"
SCOPE = "Tenders/Auctions Closing within 7 Days"
TODAY_SCOPE = "Tenders/Auctions Closing Today"
EXPECTED = {"component": FORM, "page": "FrontEndListTendersbyDate", "service": "direct",
            "session": "T", "submitmode": ""}
OPTIONAL_HIDDEN = re.compile(r"If(?:_[0-9]+)*|iterRows_[0-9]+|iterPage_[0-9]+|condCurrent_[0-9]+")
REQUIRED_HIDDEN = set(EXPECTED) | {"formids", "seedids", "submitname", "tokenSecret"}


class ClosingForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.form_count = 0
        self.form_attrs = None
        self.in_form = False
        self.fields = []
        self.in_type = False
        self.bid_submission_selected = False
        self.button = False
        self.in_heading = False
        self.heading = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "td" and "pageheader" in (attrs.get("class") or "").split():
            self.in_heading = True
        if tag == "form" and attrs.get("id") == FORM:
            self.form_count += 1
            self.in_form = True
            self.form_attrs = attrs
        if not self.in_form:
            return
        if tag == "input" and attrs.get("type") == "hidden" and attrs.get("name"):
            self.fields.append((attrs["name"], attrs.get("value") or ""))
        if tag == "a" and attrs.get("id") == ACTION:
            self.button = attrs.get("href") == f"javascript:tapestry.form.submit('{FORM}', '{ACTION}');"
        if tag == "select":
            self.in_type = attrs.get("name") == "typeSearch"
        if tag == "option" and self.in_type and attrs.get("value") == "0" and "selected" in attrs:
            self.bid_submission_selected = True

    def handle_endtag(self, tag):
        if tag == "td":
            self.in_heading = False
        if tag == "select":
            self.in_type = False
        if tag == "form":
            self.in_form = False

    def handle_data(self, value):
        if self.in_heading:
            self.heading.append(value)


def read_form(html):
    parser = ClosingForm()
    parser.feed(html)
    parser.close()
    return parser


def close_within_week_fields(html, endpoint):
    form = read_form(html)
    attrs = form.form_attrs or {}
    if (form.form_count != 1 or attrs.get("method") != "post" or attrs.get("action") != urlsplit(endpoint).path
            or not form.button or not form.bid_submission_selected or len(form.fields) > 100):
        raise ValueError("The public seven-day closing controls changed.")
    required = [(name, value) for name, value in form.fields if name in REQUIRED_HIDDEN]
    values = dict(required)
    if (len(required) != len(REQUIRED_HIDDEN) or set(values) != REQUIRED_HIDDEN
            or any(values[key] != value for key, value in EXPECTED.items()) or values["submitname"]
            or not values["formids"] or not values["tokenSecret"]
            or any(len(value) > 8192 or (name not in REQUIRED_HIDDEN and not OPTIONAL_HIDDEN.fullmatch(name))
                   for name, value in form.fields)):
        raise ValueError("The public seven-day closing form fields changed.")
    return [(name, ACTION if name == "submitname" else value) for name, value in form.fields] + [("typeSearch", "0")]


def has_week_scope(html):
    return has_closing_scope(html, SCOPE)


def has_closing_scope(html, label=TODAY_SCOPE):
    return " ".join(" ".join(read_form(html).heading).split()).casefold() == label.casefold()
