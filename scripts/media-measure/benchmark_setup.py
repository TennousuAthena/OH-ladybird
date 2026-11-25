import json
import time

from conditions import read_conditions


def settled_after_mute(session, shell, directory, expected):
    directory.mkdir()
    session.volume('check', directory / 'mute-before')
    baseline = read_conditions(shell, directory / 'start.txt', expected)
    started = time.monotonic()
    sample = 0
    while True:
        time.sleep(.5)
        sample += 1
        current = read_conditions(shell, directory / f'sample-{sample}.txt', baseline,
                                  idle_since=baseline['lastRefresh'])
        if time.monotonic() - started >= 4:
            break
    session.volume('check', directory / 'mute-after')
    current = read_conditions(shell, directory / 'end.txt', baseline, idle_since=current['lastRefresh'])
    (directory / 'settled.json').write_text(json.dumps(dict(seconds=time.monotonic()-started,
                                                            samples=sample, conditions=current), indent=2))
    return current
