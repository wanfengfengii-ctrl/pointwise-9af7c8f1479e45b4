from pathlib import Path
from issue.http import initialize_workspace
from tests.support import WorkshopCase


class ReviewTests(WorkshopCase):
    def test_actuals_required(self):
        self.issue(self.prepare())
        self.advance(6)
        lead = self.lead(7)['receipt']
        pending = self.close(status=202)
        self.assertEqual(pending['reason'], 'response_actual_pending')
        self.assertIsNone(pending['review_id'])
        self.call('/archive', review_id='review-1', status=404)
        response = self.advance(9)['actions'][0]
        sealed = self.close()
        self.assertEqual(sealed['outcome'], 'completed')
        review = self.call('/archive', review_id=sealed['review_id'])['snapshot']
        self.assertEqual(review['lead'], lead)
        self.assertEqual(review['response'], response)
        self.assertEqual(self.close(), sealed)

    def test_no_lead(self):
        self.issue(self.prepare())
        self.demo(7)
        self.advance(6)
        self.assertIsNone(self.close(status=202)['review_id'])
        self.advance(7)
        review = self.call('/archive', review_id=self.close()['review_id'])['snapshot']
        self.assertEqual(review['outcome'], 'no_lead')
        self.assertIsNone(review['lead'])
        self.assertIsNone(review['response'])
        self.assertEqual(self.activity(review['timeline']), [('demo', 7)])

    def test_pending_no_archive(self):
        self.issue(self.prepare((4,)))
        self.demo(10)
        self.advance(3)
        self.lead(4)
        self.advance(6)
        self.assertEqual(self.close(status=202)['reason'], 'demonstrations_pending')
        self.call('/archive', review_id='review-1', status=404)
        self.advance(10)
        self.call('/fixture/links', coordinator=False)
        self.assertEqual(self.close(status=202)['reason'], 'stations_unavailable')
        self.call('/fixture/links', coordinator=True)
        self.assertEqual(self.close()['review_id'], 'review-1')

    def test_archived_reopen(self):
        revision = self.prepare()
        original = self.issue(revision)['permit']
        self.demo(7)
        self.advance(6)
        self.lead(7)
        self.advance(9)
        sealed = self.close()
        saved = self.call('/archive', review_id=sealed['review_id'])
        timeline = saved['snapshot']['timeline']
        self.assertEqual(self.activity(timeline)[:2], [('lead', 7), ('demo', 7)])
        self.assertIn(timeline[2]['beat'], (8, 9))
        self.assertEqual(timeline[2]['source_id'], timeline[0]['action_id'])
        self.assertEqual(saved['snapshot']['permit'], original)
        self.reopen()
        self.assertEqual(self.close(), sealed)
        self.assertEqual(self.call('/archive', review_id=sealed['review_id']), saved)
        self.assertEqual(self.call('/lookup', permit_id='follow')['permit'], original)

    def test_unknown_archive(self):
        for review_id in ('review-1', 'review-0001', 'other-1'):
            self.call('/archive', review_id=review_id, status=404)

    def test_reinitialize_preserves(self):
        sample = Path(__file__).resolve().parents[1] / 'samples' / 'workshop.json'
        initialize_workspace(self.root, sample)
        seeded = self.call('/get-draft', draft_id=1)
        self.assertEqual(seeded['candidates'], [4, 7])
        revision = self.call('/freeze', session_id='morning', draft_id=seeded['draft_id'])
        self.issue(revision['revision_id'])
        self.advance(6)
        self.lead(7)
        self.advance(9)
        before_actions = self.state()
        sealed = self.close()
        old_archive = self.call('/archive', review_id=sealed['review_id'])
        user_draft = self.draft([12], [13])
        self.stop()
        self.workspace = initialize_workspace(self.root, sample)
        self.start()
        self.assertEqual(self.call('/get-draft', draft_id=1), seeded)
        self.assertEqual(self.call('/get-draft', draft_id=user_draft['draft_id']), user_draft)
        self.call('/get-draft', draft_id=user_draft['draft_id'] + 1, status=404)
        self.assertEqual(self.state(), before_actions)
        self.assertEqual(self.call('/archive', review_id=sealed['review_id']), old_archive)
