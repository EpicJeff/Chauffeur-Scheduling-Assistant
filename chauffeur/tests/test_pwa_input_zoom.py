"""iOS Safari zooms the page when a text field under 16px takes focus (owner bug:
the app zoomed in after typing to Argyle). Every PWA stylesheet rule that sizes a
text field keeps it at 16px or more, and the iOS guard catches fields sized by
utility classes. The ask field's computed size is checked live in
test_pwa_argyle_home_live.py."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHEETS = ('static/pwa_shell.css', 'static/pwa_child_shell.css')
FIELD = re.compile(r'\b(input|textarea|select)\b|\.ah-input\b|#thread-input\b|\.pwa-argyle-input\b')


def _px(value):
    value = value.strip().replace('!important', '').strip()
    if value.endswith('rem'):
        return float(value[:-3]) * 16
    if value.endswith('px'):
        return float(value[:-2])
    return None


def test_no_text_field_rule_under_16px():
    small = []
    for name in SHEETS:
        css = open(os.path.join(ROOT, name), encoding='utf-8').read()
        for m in re.finditer(r'([^{}]*)\{([^{}]*)\}', css):
            selector, body = m.group(1), m.group(2)
            size = re.search(r'font-size:\s*([^;]+)', body)
            if not size or not FIELD.search(selector) or '::placeholder' in selector:
                continue
            px = _px(size.group(1))
            if px is not None and px < 16:
                small.append(f'{name}:{css[:m.start()].count(chr(10)) + 1} {selector.strip()[-70:]} {px}px')
    assert not small, 'text fields under 16px zoom the page on iOS:\n' + '\n'.join(small)


def test_ios_guard_present():
    css = open(os.path.join(ROOT, 'static/pwa_shell.css'), encoding='utf-8').read()
    guard = css[css.index('@supports (-webkit-touch-callout: none)'):]
    assert 'textarea' in guard and 'max(16px, 1em)' in guard


def test_scoped_editors_sized_to_16px():
    # These fields bypassed the guard: the emoji ID and Argyle typography
    # outranked it; textarea/select utility classes outrank their bare guard
    # selectors. Keep phone editor rules explicit, without resizing display text.
    css = open(os.path.join(ROOT, 'static/pwa_shell.css'), encoding='utf-8').read()
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    rules = []
    for match in re.finditer(r'([^{}]*)\{([^{}]*)\}', css):
        selectors = [s.strip() for s in match[1].split(',\n')]
        size = re.search(r'font-size:\s*([^;]+)', match[2])
        if size:
            rules.append((selectors, _px(size[1])))
    selectors = (
        'body #emoji-picker-search',
        ':is(#library-container, #projects-container) :is(textarea, select)',
        '[data-setup-sheet] :is(textarea, select)',
        '#mw-player',
        '.sit-draft',
        '#thread-messages select[data-q]',
        'html[data-audience="adult"] #pwa-home:not([data-active-card]) '
        ':is(.ah-card-host, .ah-sheet-body.ah-sheet-chat) '
        ':is(input, select, textarea):is(.text-xs, .text-sm)',
    )
    for selector in selectors:
        sizes = [size for names, size in rules if selector in names]
        assert sizes and all(size is not None and size >= 16 for size in sizes), (
            f'{selector} must size editable fields at 16px or more: {sizes}')


if __name__ == '__main__':
    test_no_text_field_rule_under_16px()
    test_ios_guard_present()
    test_scoped_editors_sized_to_16px()
    print('ok')
