from tests.support import WorkshopCase


class RecoveryTests(WorkshopCase):
    def test_issue_resumes_after_lead_delivery_interruption(self):
        revision = self.prepare()
        self.call('/fixture/links', lead_delivery=False)
        pending = self.issue(revision, status=202)
        self.assertEqual(pending['reason'], 'lead_delivery_unavailable')
        recorded = self.call('/lookup', permit_id='follow')
        self.assertEqual(recorded['status'], 'recorded')
        self.lead(4, status=404)
        self.demo(5)
        self.demo(6, status=409)
        alternate = self.prepare([8])
        self.issue(alternate, status=409)
        self.reopen()
        self.assertEqual(self.issue(revision)['permit'], recorded['permit'])
        self.advance(6)
        self.assertEqual(self.lead(7)['receipt']['beat'], 7)
        self.assertEqual(self.call('/lookup', permit_id='follow')['status'], 'delivered')

    def test_missing_coordinator_connection_keeps_issue_unpublished(self):
        revision = self.prepare()
        self.call('/fixture/links', coordinator=False)
        self.call('/preview', revision_id=revision, status=503)
        self.issue(revision, status=202)
        self.call('/lookup', permit_id='follow', status=404)
        self.demo(8)
        self.demo(9)
        self.call('/fixture/links', coordinator=True)
        self.issue(revision, status=409)
        self.assertEqual(self.activity(self.advance(9)['actions']), [('demo', 8), ('demo', 9)])

    def test_persisted_signal_reaches_response_at_beat_open(self):
        self.issue(self.prepare((4,)))
        self.advance(3)
        self.call('/fixture/links', signal=False)
        original = self.lead(4)
        self.assertEqual(original['delivery'], 'pending')
        self.advance(6, status=503)
        self.assertEqual(self.state()['closed_beat'], 3)
        self.assertEqual(self.state()['actions'], [])
        self.reopen()
        actuals = self.advance(6)['actions']
        self.assertEqual(self.activity(actuals), [('response', 5)])
        self.assertEqual(actuals[0]['source_id'], original['receipt']['action_id'])
        self.assertEqual(self.call('/fixture/replay', permit_id='follow')['signal'], original['signal'])
