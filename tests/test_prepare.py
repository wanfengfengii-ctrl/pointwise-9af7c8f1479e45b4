from tests.support import WorkshopCase


class PreparationTests(WorkshopCase):
    def test_fixed_score(self):
        revision = self.prepare((7, 4, 7), (8, 5))
        original = self.issue(revision)['permit']
        self.assertEqual(original['candidates'], [4, 7])
        self.assertEqual(original['revision_id'], revision)
        new_draft = self.draft([12], [13])
        new_revision = self.call('/freeze', session_id='morning', draft_id=new_draft['draft_id'])
        self.assertNotEqual(new_revision['revision_id'], revision)
        fixed = self.call('/get-revision', revision_id=revision)
        self.assertEqual((fixed['candidates'], fixed['demo_plan']), ([4, 7], [5, 8]))
        quote = self.call('/preview', revision_id=revision)
        self.assertEqual([row['response_beats'] for row in quote['opportunities']], [[5, 6], [8, 9]])
        self.assertEqual(self.call('/lookup', permit_id='follow'), {'status': 'delivered', 'permit': original})

    def test_score_inputs(self):
        for invalid in ([], [True], [4.0], [None], [-1], [2**63 - 1], '4'):
            with self.subTest(candidates=invalid):
                self.draft(invalid, status=400)
        self.draft([4], [None], status=400)
        self.call('/session', session_id='foreign', lead_station='missing', response_station='east', status=404)
        self.call('/draft', **{**self.pair, 'lead_station': 'wrong'}, candidates=[4], demo_plan=[], status=400)
        draft = self.draft([4], [])
        self.assertEqual(draft['draft_id'], 1)
        self.call('/session', **{**self.pair, 'session_id': 'afternoon'})
        self.call('/freeze', session_id='afternoon', draft_id=draft['draft_id'], status=400)
        fixed = self.call('/freeze', session_id='morning', draft_id=draft['draft_id'])
        self.assertEqual(fixed['demo_plan'], [])
        self.assertEqual(fixed['revision_id'], 1)
        self.assertTrue(self.call('/preview', revision_id=fixed['revision_id'])['issuable'])

    def test_preview_no_publish(self):
        revision = self.prepare((4, 5), (6,))
        quote = self.call('/preview', revision_id=revision)
        self.assertTrue(quote['issuable'])
        self.assertEqual([row['response_beats'] for row in quote['opportunities']], [[5, 6], [6, 7]])
        self.call('/preview', revision_id=revision + 1, status=404)
        self.call('/lookup', permit_id='follow', status=404)
        self.lead(4, status=404)
        self.assertEqual(self.state()['bookings'], [])

    def test_same_permit_retry(self):
        revision = self.prepare()
        original = self.issue(revision)
        self.assertEqual(self.issue(revision), original)
        alternate = self.prepare([6])
        self.issue(alternate, status=409)
        self.assertEqual(self.call('/lookup', permit_id='follow')['permit'], original['permit'])
        self.issue(revision, permit='another', status=409)
        self.call('/lookup', permit_id='another', status=404)

    def test_blocked_window(self):
        self.demo(8)
        self.demo(9)
        revision = self.prepare()
        quote = self.call('/preview', revision_id=revision)
        self.assertFalse(quote['issuable'])
        self.assertEqual([row['response_beats'] for row in quote['opportunities']], [[5, 6], []])
        self.issue(revision, status=409)
        self.call('/lookup', permit_id='follow', status=404)
        self.assertEqual(self.activity(self.advance(9)['actions']), [('demo', 8), ('demo', 9)])

    def test_issue_after_preview(self):
        revision = self.prepare()
        self.assertTrue(self.call('/preview', revision_id=revision)['issuable'])
        self.demo(8)
        self.demo(9)
        self.issue(revision, status=409)
        self.call('/lookup', permit_id='follow', status=404)
        self.assertEqual(self.activity(self.advance(9)['actions']), [('demo', 8), ('demo', 9)])
