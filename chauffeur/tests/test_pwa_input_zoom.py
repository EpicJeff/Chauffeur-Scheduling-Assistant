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


if __name__ == '__main__':
    test_no_text_field_rule_under_16px()
    test_ios_guard_present()
    print('ok')
