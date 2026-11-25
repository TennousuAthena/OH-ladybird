"""Build an offscreen Qt unit against patched Ladybird production methods."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def method(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT/'.local/src/ladybird-d8ecca134')
    parser.add_argument('--qt', type=Path, default=ROOT/'build/host-qt-sdk/6.12.0/macos')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='responsive59-') as temp:
        work = Path(temp)
        folder = work/'UI/Qt'
        folder.mkdir(parents=True)
        revision = 'd8ecca1344ade9afc29c14992333cc32b5cabc9d'
        for name in ('Tab.cpp', 'Motion.h'):
            (folder/name).write_bytes(subprocess.check_output(['git', '-C', args.source, 'show', f'{revision}:UI/Qt/{name}']))
        for name in ('WindowToolbar', 'FindInPageWidget'):
            path = f'UI/Qt/{name}.cpp'
            base = subprocess.check_output(['git', '-C', args.source, 'show', f'{revision}:{path}'])
            (work/path).write_bytes(base)
            for patch in sorted((ROOT/'patches/ladybird').glob('*.patch')):
                if f'diff --git a/{path} b/{path}'.encode() in patch.read_bytes():
                    subprocess.run(['git', 'apply', '--include='+path, patch], cwd=work, check=True)
        toolbar = (folder/'WindowToolbar.cpp').read_text()
        find = (folder/'FindInPageWidget.cpp').read_text()
        methods = [method(toolbar, signature) for signature in (
            'void WindowToolbar::update_ohos_layout(', 'void WindowToolbar::size_navigation_buttons(',
            'void WindowToolbar::update_field_panel(', 'QMargins WindowToolbar::field_margins_at_rest(')]
        methods.append(method(find, 'void FindInPageWidget::reposition(').replace('::reposition(', '::production_reposition(', 1))
        methods.extend(method(find, signature) for signature in ('bool FindInPageWidget::event(', 'void FindInPageWidget::showEvent('))
        tab = (folder/'Tab.cpp').read_text()
        start = tab.index('    if (watched == m_view && (event->type() == QEvent::Resize', tab.index('bool Tab::eventFilter('))
        (work/'view-events.inc').write_text(tab[start:tab.index('    }', start)+5])
        constants = ('TOOLBAR_SPACING', 'FIELD_PANEL_WIDTH', 'FIELD_PANEL_MINIMUM_WIDTH', 'FIELD_PANEL_WINDOW_MARGIN',
                     'TOOLBAR_LOCATION_EDIT_MARGIN', 'TOOLBAR_LOCATION_FOCUS_RING_ROOM', 'PAGE_EDGE_INSET', 'PAGE_TOP_INSET', 'BAR_WIDTH')
        for name in constants:
            declaration, = re.findall(rf'^static constexpr int {name} = .*?;', toolbar+'\n'+find, re.M)
            methods.insert(0, declaration)
        (work/'methods.inc').write_text('\n'.join(methods))
        start = find.index('    auto* layout = new QHBoxLayout(this);', find.index('FindInPageWidget::FindInPageWidget('))
        (work/'find-layout.inc').write_text(find[start:find.index('    update_icons();', start)])
        (work/'geometry.pro').write_text(f'QT += widgets testlib\nCONFIG += console c++17\nCONFIG -= app_bundle\nTARGET = geometry\nSOURCES = "{HERE}/geometry.cpp"\nINCLUDEPATH += "{ROOT}/platform/ohos" .\n')
        subprocess.run([args.qt.resolve()/'bin/qmake', 'geometry.pro'], cwd=work, check=True)
        subprocess.run(['make', '-s'], cwd=work, check=True)
        subprocess.run([work/'geometry', '-platform', 'offscreen'], cwd=work, check=True)


if __name__ == '__main__':
    main()
