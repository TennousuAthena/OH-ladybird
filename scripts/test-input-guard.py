import unittest
from input_guard import Ledger


POWER = 'C02902/powermgr/PowerSvc'
MSG = 'PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1'


def pulse(ledger, stamp):
    ledger.event(stamp,'1842','5953',POWER,MSG)


def click(ledger):
    ledger.begin(['uitest','uiInput','click','1367','356'],'10701',90)
    for offset, pressed, action, pointer, serial in [(100,1,'D',2,185),(202,0,'U',4,186)]:
        ledger.event(offset,'123','123','C03100/uitest/UiTestKit_Server',f'Add touchItem, finger:0, pressed:{pressed}, location:1367, 356')
        ledger.event(offset,'986','3427','C02805/multimodalinput/InputKeyFlow',f'[P:{action}:{serial}|586]SendMsg:10701, pointerAc:{pointer}, PI:10000')
        if pressed: pulse(ledger,offset)
    ledger.end(225)


class InputGuardTests(unittest.TestCase):
    def test_home_and_volume_keys_match_only_the_registered_key(self):
        for code, other in [('1','22'), ('22','1')]:
            ledger=Ledger()
            ledger.begin(['uitest','uiInput','keyEvent',code],None,90)
            tag='C03100/uitest/UiTestKit_Server'
            with self.assertRaisesRegex(InterruptedError,'未知键码'):
                ledger.event(100,'123','123',tag,'Inject keyEvent down, keycode:'+other)
            for stamp,phase,serial in [(100,'down',30),(160,'up',31)]:
                ledger.event(stamp,'123','123',tag,f'Inject keyEvent {phase}, keycode:{code}')
                ledger.event(stamp,'986','2','C02805/multimodalinput/InputDeviceManager',
                             f'[K:{phase[0].upper()}:{serial}|1]Find keyboard device')
            pulse(ledger,100); ledger.end(180); pulse(ledger,1100)
            self.assertEqual(ledger.settle(2600)[0]['args'],['keyEvent',code])
        with self.assertRaises(InterruptedError):
            Ledger().begin(['uitest','uiInput','keyEvent','2'],None,90)

    def test_four_swipes_only_settle_after_last(self):
        ledger=Ledger()
        for index in range(4):
            start=2000*index
            ledger.begin(['uitest','uiInput','swipe','1600','1640','1600','600','900'],'99',start)
            for offset,pressed,phase,action,y in [(10,1,'D',2,1640),(60,1,'M',3,1100),(110,0,'U',4,600)]:
                ledger.event(start+offset,'10','10','C03100/uitest/UiTestKit_Server',f'Add touchItem, finger:0, pressed:{pressed}, location:1600, {y}')
                ledger.event(start+offset,'20','20','C02805/multimodalinput/InputKeyFlow',f'[P:{phase}:{offset//50}|1]SendMsg:99, pointerAc:{action}, PI:10000')
                if phase=='D': pulse(ledger,start+offset)
            ledger.end(start+120); pulse(ledger,start+1010)
        self.assertEqual(len(ledger.settle(9000)),4)

    def test_factors_and_stability(self):
        for gap in (992,1000,1001):
            ledger=Ledger(); click(ledger); pulse(ledger,100+gap)
            with self.assertRaises(InterruptedError): ledger.settle(1599+gap)
            self.assertEqual(len(ledger.settle(1600+gap)),1)
            with self.assertRaises(InterruptedError): pulse(ledger,2100+gap)

    def test_isolated_service_or_missing_chain(self):
        ledger=Ledger()
        with self.assertRaises(InterruptedError): pulse(ledger,1000)
        ledger.begin(['uitest','uiInput','click','1','2'],'1',900); pulse(ledger,1000)
        with self.assertRaises(InterruptedError): ledger.check_first_pulses(1011)
        ledger.end(1100); pulse(ledger,2000)
        with self.assertRaises(InterruptedError): ledger.settle(4000)

    def test_extra_or_missing_pulse(self):
        ledger=Ledger(); click(ledger)
        with self.assertRaises(InterruptedError): ledger.settle(5000)
        with self.assertRaises(InterruptedError): pulse(ledger,2000)
        pulse(ledger,1100)
        with self.assertRaises(InterruptedError): pulse(ledger,2100)

    def test_foreign_target_or_publisher(self):
        ledger=Ledger(); click(ledger)
        with self.assertRaises(InterruptedError): ledger.event(1100,'1842','999',POWER,MSG)
        with self.assertRaises(InterruptedError): ledger.event(200,'986','2','C02805/multimodalinput/InputKeyFlow','[P:U:186|586]SendMsg:10702, pointerAc:4, PI:10000')


if __name__=='__main__': unittest.main()
