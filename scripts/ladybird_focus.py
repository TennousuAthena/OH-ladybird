import re


def focused_window(shell, pid, *, qt_dialog=False):
    dump = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
    focus = re.search(r'^Focus window:\s*(\d+)\s*$', dump, re.M)
    if not focus:
        return None
    for line in dump.splitlines():
        columns = line.split()
        if (len(columns) < 15 or not (columns[0].startswith('ladybird') or
                (qt_dialog and columns[4] == '1001' and re.fullmatch(r'QtWindow_WIID_[0-9]+_[0-9]+', columns[0])))
                or columns[2:4] != [str(pid), focus[1]] or '[' not in columns):
            continue
        start = columns.index('[') + 1
        left, top, width, height = map(int, columns[start:start + 4])
        if width > 0 and height > 0:
            return int(focus[1]), (left, top, width, height)
    return None
