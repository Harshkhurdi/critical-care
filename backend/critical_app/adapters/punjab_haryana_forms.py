"""Read the two institutional Web Forms without executing publisher scripts."""

from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.parse import urljoin
from urllib.request import HTTPCookieProcessor, HTTPSHandler, ProxyHandler, build_opener

from .public_http import HTML_LIMIT, NoRedirect, TLS_CONTEXT, check_robots, has_captcha, public_form_post, public_get
from .types import FetchError


class PublicForm(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url = url
        self.active = self.closed = False
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            if (self.active or self.closed or attrs.get("id") != "form1"
                    or attrs.get("method", "").lower() != "post"
                    or urljoin(self.url, attrs.get("action", "")) != self.url):
                raise ValueError("The publisher changed its public form.")
            self.active = True
        if self.active and tag == "input" and attrs.get("type") == "hidden":
            key = attrs.get("name")
            if key in {"__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"}:
                if key in self.fields or not attrs.get("value"):
                    raise ValueError("Invalid public form state.")
                self.fields[key] = attrs["value"]

    def handle_endtag(self, tag):
        if tag == "form" and self.active:
            self.closed = True
            self.active = False


def read_form(html, url):
    form = PublicForm(url)
    form.feed(html)
    form.close()
    if not form.closed or not {"__VIEWSTATE", "__VIEWSTATEGENERATOR"} <= form.fields.keys():
        raise ValueError("The publisher did not provide a complete form.")
    return form.fields


class ListingSession:
    """Keep cookies and hidden form values in memory for a single checkpoint."""

    def __init__(self, url):
        self.url = url
        self.opener = build_opener(
            ProxyHandler({}), HTTPSHandler(context=TLS_CONTEXT), NoRedirect(), HTTPCookieProcessor(CookieJar()),
        )
        check_robots(url, urljoin(url, "/robots.txt"))
        self.byte_length = 0

    def read(self, fields=None):
        if fields is None:
            body = public_get(self.url, content_type="text/html", limit=HTML_LIMIT, opener=self.opener)
        else:
            body = public_form_post(self.url, fields, limit=HTML_LIMIT, opener=self.opener, referer=self.url)
        self.byte_length += len(body)
        html = body.decode("utf-8-sig")
        if has_captcha(html):
            raise FetchError("CAPTCHA_REQUIRED", "The institutional register requested human verification.")
        return html
