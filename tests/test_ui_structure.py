from collections import Counter
from html.parser import HTMLParser

from app import app, init_app

PAGES = [
    '/',
    '/hardlink',
    '/hardlink/new',
    '/mapping',
    '/cron',
    '/downloader',
    '/notifier',
    '/recycle',
    '/logs',
    '/logs?panel_view=executions',
    '/settings',
    '/settings/devops',
    '/diagnostics',
    '/delete-monitor',
]


class _Inspector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = Counter()
        self.form_depth = 0
        self.nested_forms = 0
        self.images_without_alt = []
        self.icon_buttons = []
        self._buttons = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id'):
            self.ids[attrs['id']] += 1
        if tag == 'form':
            self.form_depth += 1
            if self.form_depth > 1:
                self.nested_forms += 1
        if tag == 'img' and 'alt' not in attrs:
            self.images_without_alt.append(attrs.get('src', ''))
        if tag == 'button':
            self._buttons.append({'attrs': attrs, 'text': ''})

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self._buttons:
            self._buttons[-1]['text'] += data

    def handle_endtag(self, tag):
        if tag == 'form':
            self.form_depth = max(0, self.form_depth - 1)
        if tag == 'button' and self._buttons:
            button = self._buttons.pop()
            text = (button['text'] or '').strip()
            name = button['attrs'].get('aria-label') or button['attrs'].get('title')
            if not text and not name:
                self.icon_buttons.append(button['attrs'].get('class', ''))


def _client():
    init_app()
    return app.test_client()


def test_pages_have_unique_ids_and_valid_structure():
    client = _client()
    for path in PAGES:
        response = client.get(path)
        assert response.status_code == 200, path
        parser = _Inspector()
        parser.feed(response.get_data(as_text=True))
        duplicates = [key for key, count in parser.ids.items() if count > 1]
        assert not duplicates, f'{path} duplicate ids: {duplicates}'
        assert parser.nested_forms == 0, path
        assert not parser.images_without_alt, f'{path} images without alt: {parser.images_without_alt}'
        assert not parser.icon_buttons, f'{path} icon-only buttons missing accessible name: {parser.icon_buttons}'
