import importlib
import unittest

from replay_input_guard_45 import CandidateLedger


original = importlib.import_module('test-input-guard')


def click_pair(delay_a, lag, *, publisher=('1842', '5953')):
    guard = CandidateLedger(lambda: 0)
    guard.begin(['uitest', 'uiInput', 'click', '1', '2'], '99', 90)
    for stamp, pressed, phase, pointer, serial in [(100, 1, 'D', 2, 1), (202, 0, 'U', 4, 2)]:
        guard.event(stamp, '10', '10', 'C03100/uitest/UiTestKit_Server',
                    f'Add touchItem, finger:0, pressed:{pressed}, location:1, 2')
        guard.event(stamp, '20', '21', 'C02805/multimodalinput/InputKeyFlow',
                    f'[P:{phase}:{serial}|586]SendMsg:99, pointerAc:{pointer}, PI:10000')
        if pressed:
            original.pulse(guard, stamp + lag)
            guard.check_first_pulses(stamp + lag)
    guard.end(220)
    guard.event(100 + delay_a, *publisher, original.POWER, original.MSG)
    return guard


class CandidateTests(unittest.TestCase):
    def test_single_constraint_boundaries(self):
        for delay_a, lag in [(999, 5), (1010, 10), (1000, 14), (1006, 1), (1000, 0), (1001, 15), (1003, 14)]:
            with self.subTest(delay_a=delay_a, lag=lag):
                guard = click_pair(delay_a, lag)
                with self.assertRaisesRegex(InterruptedError, '稳定期'):
                    guard.settle(100 + delay_a + 1499)
                self.assertEqual(len(guard.settle(100 + delay_a + 1500)), 1)
                with self.assertRaisesRegex(InterruptedError, '未登记'):
                    original.pulse(guard, 100 + delay_a + 1501)
        for delay_a, lag in [(998, 5), (1011, 10), (1000, 15), (1006, 0), (1000, -1), (1003, 16)]:
            with self.subTest(delay_a=delay_a, lag=lag), self.assertRaises(InterruptedError):
                click_pair(delay_a, lag)

    def test_registration_publisher_and_count(self):
        with self.assertRaisesRegex(InterruptedError, '未登记'):
            original.pulse(CandidateLedger(), 1003)
        for publisher in [('1843', '5953'), ('1842', '5954')]:
            with self.subTest(publisher=publisher), self.assertRaisesRegex(InterruptedError, 'USER_ACTIVITY'):
                click_pair(1003, 14, publisher=publisher)
        guard = click_pair(1003, 14)
        with self.assertRaisesRegex(InterruptedError, '重复'):
            original.pulse(guard, 1104)

    def test_matched_pair_without_up_or_end(self):
        guard = CandidateLedger(lambda: 0)
        guard.begin(['uitest', 'uiInput', 'click', '1', '2'], '99', 90)
        guard.event(100, '10', '10', 'C03100/uitest/UiTestKit_Server',
                    'Add touchItem, finger:0, pressed:1, location:1, 2')
        guard.event(103, '20', '21', 'C02805/multimodalinput/InputKeyFlow',
                    '[P:D:1|586]SendMsg:99, pointerAc:2, PI:10000')
        original.pulse(guard, 114)
        original.pulse(guard, 1103)
        with self.assertRaisesRegex(InterruptedError, '未完成'):
            guard.settle(3000)
        guard.end(1200)
        with self.assertRaisesRegex(InterruptedError, '输入序列缺失'):
            guard.settle(3000)

    def test_old_synthetic_positive_outside_a(self):
        for delay_a, lag in [(992, 0), (1014, 14)]:
            with self.subTest(delay_a=delay_a), self.assertRaisesRegex(InterruptedError, 'USER_ACTIVITY'):
                click_pair(delay_a, lag)


if __name__ == '__main__':
    original.Ledger = CandidateLedger
    loader = unittest.defaultTestLoader
    suite = loader.loadTestsFromTestCase(CandidateTests)
    for group in loader.loadTestsFromModule(original):
        for case in group:
            if case.id().split('.')[-1] not in ('test_real_click_prefix_then_synthetic_completion', 'test_factors_and_stability'):
                suite.addTest(case)
    raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())
