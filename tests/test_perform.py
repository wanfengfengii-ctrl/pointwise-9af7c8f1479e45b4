import json
from tests.support import WorkshopCase


class PerformanceTests(WorkshopCase):
    def test_second_choice(self):
        self.issue(self.prepare())
        self.assertEqual(self.advance(6)['actions'], [])
        lead = self.lead(7)['receipt']
        self.assertEqual(lead['beat'], 7)
        actions = self.advance(9)['actions']
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]['kind'], 'response')
        self.assertIn(actions[0]['beat'], (8, 9))
        self.assertEqual(actions[0]['source_id'], lead['action_id'])
        self.assertEqual(actions[0]['permit_id'], 'follow')
        self.assertEqual(self.advance(9)['actions'], [])

    def test_no_prediction(self):
        self.issue(self.prepare())
        self.assertEqual(self.advance(9)['actions'], [])
        self.assertEqual(self.state()['actions'], [])

    def test_clock_order(self):
        self.issue(self.prepare((4, 5)))
        self.demo(6)
        self.advance(3)
        self.lead(4)
        self.demo(7)
        actions = self.advance(7)['actions']
        self.assertEqual(self.activity(actions), [('response', 5), ('demo', 6), ('demo', 7)])
        self.assertEqual([item['sequence'] for item in actions], [1, 2, 3])
        self.assertEqual(self.state()['closed_beat'], 7)

    def test_clock_rollback(self):
        self.demo(3)
        self.advance(3)
        previous = self.state()
        self.advance(2, status=409)
        self.advance(True, status=400)
        self.assertEqual(self.state(), previous)

    def test_outside_permit(self):
        self.issue(self.prepare())
        self.advance(5)
        self.lead(6, status=409)
        self.call('/fixture/replay', permit_id='follow', status=404)
        self.assertIsNone(self.call('/lead-state', permit_id='follow')['lead'])
        self.assertEqual(self.state()['actions'], [])

    def test_rejected_then_valid(self):
        self.issue(self.prepare())
        self.advance(5)
        self.lead(6, status=409)
        self.advance(6)
        original = self.lead(7)['receipt']
        self.assertEqual(self.lead(7)['receipt'], original)
        self.lead(4, status=409)
        actuals = self.advance(9)['actions']
        self.assertEqual(len(actuals), 1)
        self.assertIn(actuals[0]['beat'], (8, 9))
        self.assertEqual(actuals[0]['source_id'], original['action_id'])

    def test_demo_headroom(self):
        self.issue(self.prepare())
        accepted_5 = self.demo(5, demo_id='texture')
        accepted_8 = self.demo(8, demo_id='pulse')
        rejected = self.demo(6, status=409, demo_id='extra')
        self.assertEqual(rejected['reason'], 'response_opportunity_exhausted')
        self.assertEqual([accepted_5['booking']['beat'], accepted_8['booking']['beat']], [5, 8])
        self.advance(6)
        self.lead(7)
        self.advance(9)
        actual = self.activity(self.state()['actions'])
        expected = [('demo', 5), ('demo', 8), ('response', 9)]
        self.assertEqual(actual, expected)
        self.assertEqual(self.demo(5, demo_id='texture'), accepted_5)
        self.demo(10, demo_id='texture', status=409)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v5', 'input': {'candidates': [4, 7], 'demo_requests': [5, 8, 6], 'lead_beat': 7},
            'expected': ['accepted', 'accepted', 'conflict'],
            'actual': [accepted_5['status'], accepted_8['status'], rejected['status']],
            'downstream_expected': expected, 'downstream_actual': actual,
            'code_paths': ['response/demos.py', 'response/play.py', 'response/clock.py'],
            'oracle': '手算 5 占去第 4 拍的一项机会，6 须留下。8 占去第 7 拍的一项机会，故实际回振只能在 9。',
        }, ensure_ascii=False))

    def test_disconnected_duplicate_signal(self):
        self.issue(self.prepare())
        self.call('/fixture/links', coordinator=False)
        self.advance(6)
        lead = self.lead(7)
        duplicate = self.call('/fixture/replay', permit_id='follow')
        self.assertEqual(duplicate, {'signal': lead['signal'], 'delivery': 'duplicate'})
        actions = self.advance(9)['actions']
        self.assertEqual(len(actions), 1)
        self.assertIn(actions[0]['beat'], (8, 9))
        self.assertEqual(actions[0]['source_id'], lead['receipt']['action_id'])
        self.call('/fixture/links', coordinator=True)
        archive = self.call('/archive', review_id=self.close()['review_id'])['snapshot']
        self.assertEqual(archive['lead']['action_id'], lead['receipt']['action_id'])
        self.assertEqual(archive['response'], actions[0])

    def test_restart_replay(self):
        self.issue(self.prepare())
        self.call('/fixture/links', coordinator=False)
        self.advance(6)
        original = self.lead(7)
        first = self.advance(8)['actions']
        self.assertEqual(self.activity(first), [('response', 8)])
        self.reopen()
        self.call('/fixture/links', coordinator=False)
        replay = self.call('/fixture/replay', permit_id='follow')
        self.assertEqual(replay, {'signal': original['signal'], 'delivery': 'duplicate'})
        self.assertEqual(self.advance(9)['actions'], [])
        self.assertEqual(self.state()['actions'], first)

    def test_release_after_actual_lead(self):
        self.issue(self.prepare((4, 5)))
        self.demo(6)
        self.advance(3)
        self.lead(4)
        self.assertEqual(self.demo(7)['status'], 'accepted')
        executed = self.advance(7)['actions']
        self.assertEqual(self.activity(executed), [('response', 5), ('demo', 6), ('demo', 7)])

    def test_expired_choice_releases_remaining_window(self):
        self.issue(self.prepare())
        self.demo(5)
        self.advance(4)
        self.assertEqual(self.demo(6)['status'], 'accepted')
        self.assertEqual(self.activity(self.advance(6)['actions']), [('demo', 5), ('demo', 6)])
        self.lead(7)
        self.assertEqual(len(self.advance(9)['actions']), 1)

    def test_response_keeps_last_actual_opportunity(self):
        self.issue(self.prepare((4, 5)))
        self.demo(6)
        self.advance(3)
        self.lead(4)
        self.demo(5, status=409)
        self.demo(7)
        self.assertEqual(self.activity(self.advance(7)['actions']),
                         [('response', 5), ('demo', 6), ('demo', 7)])
