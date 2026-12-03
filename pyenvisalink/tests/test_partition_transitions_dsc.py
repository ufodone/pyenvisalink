"""Regression tests for mutually exclusive DSC partition states."""

import asyncio
import unittest
from unittest.mock import MagicMock

from pyenvisalink import AlarmState
from pyenvisalink.dsc_client import DSCClient


class TestDSCPartitionTransitions(unittest.TestCase):
    def setUp(self):
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        self.panel = MagicMock()
        self.panel.alarm_state = AlarmState.get_initial_alarm_state(64, 8)
        self.panel._zoneBypassEnabled = False
        self.client = DSCClient(self.panel, loop)
        self.status = self.panel.alarm_state['partition'][1]['status']

    def receive(self, code, data='1'):
        payload = code + data
        checksum = '%02X' % (sum(payload.encode('ascii')) & 0xff)
        self.client.data_received((payload + checksum + '\r\n').encode('ascii'))

    def test_bell_cutoff_restores_each_armed_mode(self):
        # TPI 652 is repeated after the bell cutoff timer, without a disarm.
        for mode in '0123':
            with self.subTest(mode=mode):
                self.receive('652', '1' + mode)
                self.receive('654')
                self.assertTrue(self.status['alarm'])
                self.receive('652', '1' + mode)
                self.assertFalse(self.status['alarm'])
                self.assertEqual(self.status['armed_away'], mode in '02')
                self.assertEqual(self.status['armed_stay'], mode in '13')
                self.assertEqual(self.status['armed_zero_entry_delay'], mode in '23')
                self.panel.callback_partition_state_change.assert_called_with(1)

    def test_ready_states_clear_stale_alarm_and_armed_flags(self):
        for code in ('650', '651', '653'):
            with self.subTest(code=code):
                self.receive('652', '12')
                self.receive('654')
                self.receive(code)
                for flag in ('alarm', 'armed_away', 'armed_stay',
                             'armed_zero_entry_delay', 'exit_delay', 'entry_delay'):
                    self.assertFalse(self.status[flag], flag)
                self.assertEqual(self.status['ready'], code != '651')

    def test_delay_states_replace_previous_partition_state(self):
        for code, active_flag in (('656', 'exit_delay'), ('657', 'entry_delay')):
            with self.subTest(code=code):
                self.receive('652', '13')
                self.receive('654')
                self.receive(code)
                self.assertTrue(self.status[active_flag])
                for flag in ('alarm', 'armed_away', 'armed_stay',
                             'armed_zero_entry_delay', 'exit_delay', 'entry_delay'):
                    self.assertEqual(self.status[flag], flag == active_flag, flag)

    def test_mode_changes_clear_opposite_armed_mode(self):
        for previous in '0123':
            for current in '0123':
                with self.subTest(previous=previous, current=current):
                    self.receive('652', '1' + previous)
                    self.receive('652', '1' + current)
                    self.assertEqual(self.status['armed_away'], current in '02')
                    self.assertEqual(self.status['armed_stay'], current in '13')

    def test_state_transition_preserves_trouble_power_and_other_partitions(self):
        self.receive('652', '20')
        self.receive('654', '2')
        other = self.panel.alarm_state['partition'][2]['status'].copy()
        self.status.update({'trouble': True, 'bat_trouble': True, 'ac_present': False})
        self.receive('654')
        self.receive('650')
        self.assertTrue(self.status['trouble'])
        self.assertTrue(self.status['bat_trouble'])
        self.assertFalse(self.status['ac_present'])
        self.assertEqual(self.panel.alarm_state['partition'][2]['status'], other)

    def test_non_state_partition_update_does_not_clear_alarm(self):
        self.receive('652', '10')
        self.receive('654')
        self.receive('840')
        self.assertTrue(self.status['alarm'])
        self.assertTrue(self.status['armed_away'])

    def test_new_alarm_still_reports_after_ready(self):
        self.receive('650')
        self.receive('654')
        self.assertTrue(self.status['alarm'])
        self.assertEqual(self.status['alpha'], 'Alarm')


if __name__ == '__main__':
    unittest.main()
