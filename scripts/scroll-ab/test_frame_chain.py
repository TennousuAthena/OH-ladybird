import unittest
from frame_chain import analyze


class FrameChainTest(unittest.TestCase):
    def test_reuse_drop_early_and_cross_process(self):
        lines = []
        def emit(time, pid, stage, context, related, identity):
            lines.append(f'{time/1000:.6f}: tracing_mark_write: C|{pid}|H:LB12/{stage}/{context}/{related}|{identity}|M')
        emit(1, 2, 20, 0, 0, 111)
        emit(2, 2, 21, 0, 0, 111)
        emit(3, 2, 22, 8, 1, 111)
        emit(4, 3, 23, 8, 1, 1)
        for number, offset in [(1, 10), (2, 25)]:
            frame = 200 + number
            for i, stage in enumerate([24, 25, 26, 27, 1, 2, 3, 4, 13, 14, 5, 9]):
                pid = 3 if stage >= 24 else (8 if stage == 1 else 4)
                context = 8 if stage in [24, 25, 26, 27, 1] else 0
                related = {24: 1, 25: 1, 27: 7, 1: 7, 13: 6, 14: number}.get(stage, 0)
                emit(offset+i, pid, stage, context, related, frame)
            emit(offset+4, 4, 29, 8, 7, frame)
            emit(offset+4, 8, 32, 10, 7, frame)
            emit(offset+4, 4, 30, 6, 0, number)
            emit(offset+7, 4, 31, 6, 0, 0)
        emit(50, 7, 24, 8, 1, 999)
        emit(51, 7, 30, 6, 0, 1)
        result = analyze(lines, 4)
        self.assertEqual(result['joined'], 2)
        self.assertEqual(result['segmentsMs']['webRecord']['n'], 1)
        self.assertEqual(result['exclusions']['noUniqueTargetReceipt'], 1)
        first = result['frames'][0]
        self.assertEqual(first['nextRequestFrameId'], 202)
        self.assertEqual(first['recordingId'], 111)
        self.assertIn('hubSendToQtReceive', first['ms'])
        self.assertEqual(first['ms']['requestMinusPaintStart'], -1)
        self.assertEqual(first['ms']['flushReturnToNextNativeRequest'], 8)
        self.assertEqual(first['gapUncoveredMs'], 4)
        self.assertEqual(analyze(lines, 99)['joined'], 0)
