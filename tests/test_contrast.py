def _luminance(hex_color):
    value = hex_color.lstrip('#')
    channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]

    def channel(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = _luminance(a), _luminance(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def test_light_text_and_muted_contrast():
    assert _contrast('#2b4456', '#ffffff') >= 4.5
    assert _contrast('#2b4456', '#f2f7fb') >= 4.5
    assert _contrast('#5f7082', '#ffffff') >= 4.5
    assert _contrast('#5f7082', '#f2f7fb') >= 4.5
    assert _contrast('#5f7082', '#f6faff') >= 4.5


def test_dark_text_and_muted_contrast():
    assert _contrast('#c9d1d9', '#161b22') >= 4.5
    assert _contrast('#c9d1d9', '#0d1117') >= 4.5
    assert _contrast('#9aa7b4', '#161b22') >= 4.5
    assert _contrast('#9aa7b4', '#1b2430') >= 4.5


def test_status_pill_contrast_light_and_dark():
    assert _contrast('#166534', '#e7f6ec') >= 4.5
    assert _contrast('#b45309', '#fff4e0') >= 4.5
    assert _contrast('#b91c1c', '#fdeaea') >= 4.5
    assert _contrast('#1d4ed8', '#e8f0ff') >= 4.5
    assert _contrast('#4ade80', '#13261a') >= 4.5
    assert _contrast('#fbbf24', '#2a2212') >= 4.5
    assert _contrast('#f87171', '#2a1414') >= 4.5
    assert _contrast('#60a5fa', '#13203a') >= 4.5


def test_brand_button_text_contrast():
    assert _contrast('#ffffff', '#0f766e') >= 4.5
    assert _contrast('#ffffff', '#1d4e89') >= 4.5
    assert _contrast('#052e2b', '#2dd4bf') >= 4.5
    assert _contrast('#052e2b', '#60a5fa') >= 4.5
