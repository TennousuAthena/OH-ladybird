"""Build the muted SDK replay from the archived single-speaker volume-11 baseline."""


def muted_music_policy(baseline):
    changes = (
        (' - MUSIC: 11\n', ' - MUSIC: 0\n'),
        (' MUSIC: mute = 0  minLevel', ' MUSIC: mute = 1  minLevel'),
        ('  - AudioStreamType: 1   streamMuteStatus: 0\n', '  - AudioStreamType: 1   streamMuteStatus: 1\n'),
    )
    for previous, current in changes:
        if baseline.count(previous) != 1:
            raise ValueError('历史 MUSIC 回放基线缺行或重复：' + previous.strip())
        baseline = baseline.replace(previous, current)
    return baseline
