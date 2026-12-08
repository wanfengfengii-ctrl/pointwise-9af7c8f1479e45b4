from tests.support import WorkshopCase


class PairedWorkshop(WorkshopCase):
    second = {"session_id": "afternoon", "lead_station": "north", "response_station": "east"}
    second_station = {"session_id": "afternoon", "station_id": "east"}
    registration = {"group_id": "shared-east", "session_ids": ["morning", "afternoon"]}

    def setUp(self):
        super().setUp()
        self.call("/station", station_id="north", role="lead")
        self.call("/session", **self.second)

    def second_revision(self, candidates):
        draft = self.call("/draft", **self.second, candidates=candidates, demo_plan=[])
        return self.call("/freeze", session_id="afternoon", draft_id=draft["draft_id"])["revision_id"]

    def pair_states(self):
        return self.state(), self.call("/state", **self.second_station)

    def snapshot(self, session, permit):
        result = self.call("/close", session_id=session, permit_id=permit)
        self.assertEqual(result["status"], "sealed")
        return self.call("/archive", review_id=result["review_id"])["snapshot"]

    def assert_response(self, snapshot, receipt, actual):
        self.assertEqual(snapshot["outcome"], "completed")
        self.assertEqual(snapshot["lead"], receipt)
        self.assertEqual(snapshot["response"], actual)
        self.assertEqual(actual["source_id"], receipt["action_id"])
        self.assertEqual(actual["permit_id"], receipt["permit_id"])
        self.assertEqual(actual["session_id"], receipt["session_id"])


class LegacySharedStation(PairedWorkshop):
    def test_ordinary_sessions_keep_separate_clocks(self):
        first = self.prepare([4])
        second = self.second_revision([4])
        self.demo(6, demo_id="demonstration")
        self.issue(first)
        self.issue(second, permit="second-follow")
        self.advance(3)
        first_lead = self.lead(4)["receipt"]
        first_actions = self.advance(6)["actions"]
        self.assertEqual(self.activity(first_actions), [("response", 5), ("demo", 6)])
        self.assertEqual(self.pair_states()[1]["closed_beat"], -1)
        self.call("/advance", **self.second_station, target=3)
        second_lead = self.call("/lead", permit_id="second-follow", beat=4)["receipt"]
        second_actions = self.call("/advance", **self.second_station, target=6)["actions"]
        self.assertEqual(self.activity(second_actions), [("response", 5)])
        self.assert_response(self.snapshot("morning", "follow"), first_lead, first_actions[0])
        self.assert_response(self.snapshot("afternoon", "second-follow"), second_lead, second_actions[0])


class SharedStationScenarios(PairedWorkshop):
    def register(self):
        result = self.call("/shared-response", **self.registration)
        self.assertEqual(result["group_id"], "shared-east")
        self.assertCountEqual(result["session_ids"], self.registration["session_ids"])
        self.assertEqual(result["station_id"], "east")
        self.assertIn(result["policy"], ("fixed", "flexible"))
        return result

    def advance_pair(self, target, status=200):
        return self.call("/shared-advance", group_id="shared-east", target=target, status=status)

    def test_second_issue_cannot_sell_the_last_beat_twice(self):
        self.register()
        first = self.prepare([4])
        second = self.second_revision([4])
        self.demo(6, demo_id="demonstration")
        self.issue(first)
        self.assertFalse(self.call("/preview", revision_id=second)["issuable"])
        before = self.pair_states()
        self.issue(second, permit="second-follow", status=409)
        self.call("/lookup", permit_id="second-follow", status=404)
        self.advance_pair(6, status=202)
        self.assertEqual(self.pair_states(), before)
        self.assertEqual([(b["demo_id"], b["beat"]) for b in before[0]["bookings"]], [("demonstration", 6)])
        self.assertEqual([s["closed_beat"] for s in before], [-1, -1])
        self.assertEqual([s["actions"] for s in before], [[], []])
        self.assertEqual(self.call("/lookup", permit_id="follow")["status"], "delivered")

    def check_double_lead(self, order, delayed):
        registration = self.register()
        self.issue(self.prepare([4]))
        self.issue(self.second_revision([4]), permit="second-follow")
        self.advance(3, status=409)
        self.assertEqual(self.advance_pair(3)["closed_beat"], 3)
        self.call("/fixture/links", coordinator=False, signal=not delayed)
        receipts = {}
        for permit in order:
            lead = self.call("/lead", permit_id=permit, beat=4)
            receipts[permit] = lead["receipt"]
        if delayed:
            before = self.pair_states()
            self.advance_pair(6, status=503)
            self.assertEqual(self.pair_states(), before)
            self.call("/fixture/links", signal=True)
            self.call("/fixture/replay", permit_id=order[0])
        result = self.advance_pair(6)
        self.assertEqual(result["closed_beat"], 6)
        actions = result["actions"]
        self.assertEqual(self.activity(actions), [("response", 5), ("response", 6)])
        by_permit = {action["permit_id"]: action for action in actions}
        self.assertEqual(set(by_permit), set(order))
        self.assertEqual(len({action["action_id"] for action in actions}), 2)
        self.reopen()
        self.assertEqual(self.register(), registration)
        self.assertEqual(self.advance_pair(6)["actions"], [])
        for session, permit, state in zip(("morning", "afternoon"), ("follow", "second-follow"), self.pair_states()):
            self.assertEqual(state["closed_beat"], 6)
            self.assertEqual(state["actions"], [by_permit[permit]])
            self.assertEqual(self.call("/lead", permit_id=permit, beat=4)["receipt"], receipts[permit])
            snapshot = self.snapshot(session, permit)
            self.assert_response(snapshot, receipts[permit], by_permit[permit])

    def test_same_beat_leads_with_response_already_confirmed(self):
        self.check_double_lead(("follow", "second-follow"), delayed=False)

    def test_same_beat_leads_in_reverse_order_with_signal_interruption(self):
        self.check_double_lead(("second-follow", "follow"), delayed=True)

    def test_announced_commitment_governs_later_demonstration(self):
        policy = self.register()["policy"]
        first = self.prepare([4])
        second = self.second_revision([7])
        self.issue(first)
        self.call("/fixture/links", lead_delivery=False)
        self.issue(second, permit="second-follow", status=202)
        self.advance_pair(3, status=202)
        self.call("/fixture/links", lead_delivery=True)
        self.issue(second, permit="second-follow")
        self.advance_pair(3)
        lead = self.lead(4)["receipt"]
        self.advance_pair(4)
        fixed = policy == "fixed"
        commitment = self.state()["commitment"]
        self.assertEqual(commitment["permit_id"], "follow")
        self.assertEqual(commitment["lead_action_id"], lead["action_id"])
        self.assertEqual(commitment["window"], [5, 6])
        self.assertEqual(commitment["fixed_beat"], 5 if fixed else None)
        self.reopen()
        self.assertEqual(self.state()["commitment"], commitment)
        self.call("/demo", **self.second_station, demo_id="walkup", beat=5, status=409 if fixed else 200)
        actuals = self.advance_pair(6)["actions"]
        self.assertEqual(self.activity(actuals), [("response", 5)] if fixed else [("demo", 5), ("response", 6)])
        self.assertEqual(actuals[-1]["source_id"], lead["action_id"])
        if not fixed:
            self.assertEqual(actuals[0]["session_id"], "afternoon")
            self.assertEqual(actuals[0]["source_id"], "walkup")
        second_lead = self.call("/lead", permit_id="second-follow", beat=7)["receipt"]
        (second_actual,) = self.advance_pair(9)["actions"]
        self.assertIn(second_actual["beat"], (8, 9))
        self.assert_response(self.snapshot("afternoon", "second-follow"), second_lead, second_actual)

    def test_closed_unclaimed_choice_releases_capacity(self):
        self.register()
        self.issue(self.prepare([4, 7]))
        self.issue(self.second_revision([4, 7]), permit="second-follow")
        self.advance_pair(3)
        self.demo(5, demo_id="late-demo", status=409)
        self.advance_pair(4)
        self.demo(5, demo_id="late-demo")
        actuals = self.advance_pair(6)["actions"]
        self.assertEqual(self.activity(actuals), [("demo", 5)])
        lead = self.call("/lead", permit_id="second-follow", beat=7)["receipt"]
        (actual,) = self.advance_pair(9)["actions"]
        self.assertIn(actual["beat"], (8, 9))
        self.assert_response(self.snapshot("afternoon", "second-follow"), lead, actual)
        self.assertEqual(self.snapshot("morning", "follow")["outcome"], "no_lead")
