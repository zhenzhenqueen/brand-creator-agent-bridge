import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import agent_bridge as bridge


def creator(creator_id, *, email=None, followers=100, **fields):
    return {
        "creatorId": creator_id, "name": "Sample Studio", "platform": "TikTok",
        "region": "GB", "language": "en", "gender": "female", "skinTone": "medium",
        "followerCount": followers, "avgViews": 10, "hasContact": True,
        "resolvedEmail": email, **fields,
    }


def project(**fields):
    return {"asOf": "2027-01-05T12:00:00Z", "expiresAt": "2027-01-06T12:00:00Z",
            "priorInvites": {}, **fields}


def codes(findings):
    return [finding.code for finding in findings]


def decisions_by_code(decisions):
    return {item["evidence"][0]["code"]: item for item in decisions}


def run_cli(output_dir, fixtures=bridge.DEFAULT_FIXTURES):
    return subprocess.run(
        [sys.executable, str(bridge.HERE / "agent_bridge.py"),
         "--fixtures", str(fixtures), "--output-dir", str(output_dir)],
        check=False, capture_output=True, text=True,
    )


class FilterTests(unittest.TestCase):
    def test_defaults_contact_is_strict_and_sort_is_stable(self):
        rows = [
            creator("first", followers=150, region="JP"),
            creator("no-contact", hasContact=False),
            creator("third", followers=150, language="fr"),
            creator("truthy", hasContact=1),
            creator("largest", followers=180),
            creator("other-platform", platform="YouTube"),
        ]
        result = bridge.filter_creators(rows, {})
        self.assertEqual([item.object_id for item in result],
                         ["creators[5]", "creators[1]", "creators[3]", "creators[4]"])
        self.assertEqual(codes(result), ["matched", "matched", "matched", "invalid_record"])

    def test_keyword_and_inclusive_ranges_with_all_text_filters(self):
        criteria = {
            "platform": "tiktok", "region": " GB ", "language": "EN", "gender": "Female",
            "skinTone": "medium", "followerMin": 100, "followerMax": 110,
            "avgViewsMin": 10, "avgViewsMax": 12, "mode": "keyword", "aiQuery": " STUDIO ",
        }
        rows = [
            creator("lower"),
            creator("upper", followers=110, avgViews=12),
            creator("out", followers=111),
            creator("wrong-views", avgViews=9),
            creator("other-name", name="Film Lab"),
            creator("wrong-region", region="CA"),
            creator("wrong-lang", language="FR"),
            creator("wrong-tone", skinTone="light"),
            creator("wrong-gender", gender="male"),
        ]
        self.assertEqual([item.object_id for item in bridge.filter_creators(rows, criteria)],
                         ["creators[2]", "creators[1]"])

    def test_malformed_records_do_not_block_a_later_match(self):
        no_contact_field = creator("no-field")
        del no_contact_field["hasContact"]
        result = bridge.filter_creators([no_contact_field, None, creator("valid")], {})
        self.assertEqual(codes(result), ["matched", "missing_field", "invalid_record"])
        self.assertEqual(codes(bridge.filter_creators([creator("only", hasContact=False)], {})),
                         ["no_matches"])

    def test_invalid_criteria(self):
        invalid = [
            {"followerMin": 20, "followerMax": 10}, {"avgViewsMin": -1}, {"followerMax": True},
            {"followerMax": 0.1}, {"mode": "keyword"}, {"mode": "keyword", "aiQuery": " "},
            {"aiQuery": "implicit-pro"}, {"mode": []}, {"gender": 5},
        ]
        for criteria in invalid:
            with self.subTest(criteria=criteria):
                with self.assertRaises(bridge.ContractError):
                    bridge.filter_creators([], criteria)


class PlanTests(unittest.TestCase):
    def test_priorities_and_missing_field_with_later_rows(self):
        rows = [
            creator("first", email=" studio@EXAMPLE.TEST "),
            creator("first", email="other@example.test"),
            creator("second", email="studio@example.test"),
            creator("missing-email"),
            {"creatorId": "missing-field"},
            creator("historical", email="studio@example.test"),
            creator("later", email="later@example.test"),
        ]
        result = bridge.plan_invite_batch(rows, project(priorInvites={"historical": "sent"}))
        self.assertEqual(codes(result), [
            "eligible", "duplicate/duplicate_in_request", "duplicate/duplicate_email",
            "skipped/no_email", "missing_field", "duplicate/already_queued_or_sent", "eligible",
        ])
        self.assertEqual(result[-1].object_id, "creatorIds[7]")
        self.assertNotIn("@", repr(result))

    def test_expiry_at_snapshot_time_and_repeat_precede_email(self):
        result = bridge.plan_invite_batch(
            [{"creatorId": "history"}, {"creatorId": "history"}, {"creatorId": "unique"}],
            project(expiresAt="2027-01-05T13:00:00+01:00", priorInvites={"history": "queued"}),
        )
        self.assertEqual(codes(result), [
            "skipped/project_expired", "duplicate/duplicate_in_request", "skipped/project_expired",
        ])
        bad_time = bridge.plan_invite_batch([creator("valid")], project(asOf="2027-01-05"))
        self.assertEqual((bad_time[0].code, bad_time[0].scope), ("invalid_record", "request"))

    def test_preserve_local_part_and_reject_non_single_addresses(self):
        addresses = [
            "abc@EXAMPLE.TEST", "Abc@example.test", "a.bc@example.test", "abc+tag@example.test",
            "X <abc@example.test>", "a@x.test,b@x.test", "a..b@example.test", "a@-example.test",
            "a@localhost", "a\u00a0b@example.test", " abc@example.test\t",
        ]
        result = bridge.plan_invite_batch(
            [creator(str(index), email=email) for index, email in enumerate(addresses)], project()
        )
        self.assertEqual(codes(result), ["eligible"] * 4 + ["skipped/no_email"] * 6
                         + ["duplicate/duplicate_email"])

    def test_200_eligible_limit_is_after_deduplication(self):
        rows = [creator(str(index), email=f"case{index}@example.test") for index in range(200)]
        rows.append(creator("duplicate", email="case0@EXAMPLE.TEST"))
        self.assertEqual(codes(bridge.plan_invite_batch(rows, project())),
                         ["eligible"] * 200 + ["duplicate/duplicate_email"])
        over_limit = bridge.plan_invite_batch(rows + [creator("extra", email="extra@example.test")], project())
        self.assertEqual(codes(over_limit),
                         ["batch_limit_exceeded"] * 200 + ["duplicate/duplicate_email", "batch_limit_exceeded"])

    def test_1000_rows_allowed_and_1001_rejected_before_row_checks(self):
        rows = [creator("repeated", email="one@example.test")] * 1000
        self.assertEqual(codes(bridge.plan_invite_batch(rows, project())),
                         ["eligible"] + ["duplicate/duplicate_in_request"] * 999)
        result = bridge.plan_invite_batch(rows + [None], {})
        self.assertEqual(codes(result), ["input_limit_exceeded"])

    def test_service_retry_row_cannot_become_a_new_candidate(self):
        retry_row = creator("retry", email="retry@example.test")
        result = bridge.plan_invite_batch(
            [retry_row, retry_row], project(priorInvites={"retry": "failed/drain_budget_exceeded"})
        )
        self.assertEqual(codes(result), ["failed/drain_budget_exceeded", "duplicate/duplicate_in_request"])


class ToolTests(unittest.TestCase):
    def test_negotiation_alignment(self):
        self.assertEqual(bridge.check_negotiation_items([{}], ["video"]), "aligned")
        self.assertEqual(bridge.check_negotiation_items([], []), "aligned")
        self.assertEqual(bridge.check_negotiation_items([], [1]), "invalid_alignment")
        self.assertEqual(bridge.check_negotiation_items({}, []), "invalid_record")
        self.assertEqual(bridge.check_negotiation_items([], None), "invalid_record")
        self.assertEqual(bridge.check_negotiation_items(deliverables=[]), "missing_field")

    def test_contract_rejections_do_not_reach_transport(self):
        transport = Mock()
        plan = {"projectId": "p", "creatorIds": ["c"]}
        draft = {"threadId": "t"}
        cases = [
            ("send_invite", plan, "invalid_request"),
            ("plan_invite_batch", {**plan, "recipientEmail": "user@example.test"}, "custom_recipient_forbidden"),
            ("plan_invite_batch", {**plan, "extra": True}, "invalid_request"),
            ("plan_invite_batch", {**plan, "creatorIds": ["c"] * 1001}, "input_limit_exceeded"),
            ("plan_invite_batch", {**plan, "creatorIds": [{"creatorId": "c"}]}, "invalid_request"),
            ("plan_invite_batch", {**plan, "creatorIds": []}, "invalid_request"),
            ("draft_negotiation", {**draft, "threadVersion": 1}, "authority_override_forbidden"),
            ("draft_negotiation", {**draft, "idempotencyKey": "sample"}, "authority_override_forbidden"),
            ("draft_negotiation", {**draft, "action": "accept"}, "authority_override_forbidden"),
            ("draft_negotiation", {**draft, "brandId": "b"}, "authority_override_forbidden"),
            ("screen_creators", {"token": "sample"}, "authority_override_forbidden"),
            ("screen_creators", {"balance": 0}, "authority_override_forbidden"),
            ("screen_creators", {"hasContact": False}, "authority_override_forbidden"),
            ("draft_negotiation", {}, "missing_field"),
        ]
        for name, params, expected in cases:
            with self.subTest(name=name, params=list(params)):
                with self.assertRaises(bridge.ContractError) as raised:
                    bridge.call_tool(name, params, transport=transport)
                self.assertEqual(raised.exception.code, expected)
        transport.assert_not_called()

    def test_validated_params_and_authoritative_fixture_lookup(self):
        transport = Mock(return_value=[bridge.Finding("", "no_matches", "request")])
        self.assertEqual(codes(bridge.call_tool("screen_creators", {}, transport=transport)), ["no_matches"])
        transport.assert_called_once_with("screen_creators", bridge.DEFAULT_CRITERIA)
        result = bridge.call_tool(
            "plan_invite_batch", {"projectId": "project-spring", "creatorIds": ["c"] * 1000},
        )
        self.assertEqual(codes(result), ["missing_field"] + ["duplicate/duplicate_in_request"] * 999)
        self.assertEqual(codes(bridge.call_tool("draft_negotiation", {"threadId": "thread-aligned"})),
                         ["aligned"])

    def test_scoped_invite_results_prevent_new_candidates_without_project_history(self):
        fixtures = bridge.load_fixtures(bridge.DEFAULT_FIXTURES)
        del fixtures["projects"][0]["priorInvites"]["creator-grove"]
        fixtures["inviteResults"].extend([
            {"projectId": "project-spring", "creatorId": "creator-amber", "status": "sent"},
            {"projectId": "other-project", "creatorId": "creator-birch", "status": "queued"},
        ])
        decisions, _ = bridge.run_workflow(fixtures)
        outcomes = {item["evidence"][0]["object_id"]: item["evidence"][0]["code"] for item in decisions}
        self.assertEqual(outcomes["requests[2]/creatorIds[1]"], "duplicate/already_queued_or_sent")
        self.assertEqual(outcomes["requests[2]/creatorIds[3]"], "eligible")
        self.assertEqual(outcomes["requests[2]/creatorIds[7]"], "failed/drain_budget_exceeded")
        self.assertNotIn("creator-grove", fixtures["projects"][0]["priorInvites"])

    def test_duplicate_snapshot_ids_reject_ambiguous_records(self):
        fixtures = bridge.load_fixtures(bridge.DEFAULT_FIXTURES)
        params = {"projectId": "project-spring", "creatorIds": ["creator-amber", "creator-birch"]}
        fixtures["creators"].append(creator("creator-amber", email="other@example.test"))
        self.assertEqual(codes(bridge.fixture_transport(fixtures, "plan_invite_batch", params)),
                         ["invalid_record", "eligible"])
        fixtures["projects"].append({**fixtures["projects"][0], "priorInvites": {"creator-amber": "sent"}})
        with self.assertRaises(bridge.ContractError) as raised:
            bridge.fixture_transport(fixtures, "plan_invite_batch", params)
        self.assertEqual(raised.exception.code, "invalid_record")


class WorkflowTests(unittest.TestCase):
    def test_injected_http_errors_are_isolated_and_workflow_uses_call_tool(self):
        tool = "screen_creators"
        unsafe = "not-for-output@example.test"
        attempts = [
            bridge.ToolHTTPError(429, retry_after="Tue, 05 Jan 2027 12:00:30 GMT"),
            bridge.ToolHTTPError(401, retry_after=unsafe),
            bridge.ToolHTTPError(403),
            [bridge.Finding("", "no_matches", "request")],
        ]
        transport = Mock(side_effect=attempts)
        fixtures = {
            "asOf": "2027-01-05T12:00:00Z",
            "requests": [{"tool": tool, "params": {}}] * len(attempts),
            "inviteResults": [],
        }
        with patch.object(bridge, "call_tool", wraps=bridge.call_tool) as call:
            decisions, errors = bridge.run_workflow(fixtures, transport=transport)
        self.assertEqual(call.call_count, 4)
        self.assertEqual(transport.call_count, 4)
        self.assertEqual([item["evidence"][0]["code"] for item in decisions],
                         ["quota_429", "auth_401", "auth_403", "no_matches"])
        self.assertEqual([row["scope"] for row in errors], ["request"] * 3)
        self.assertEqual(errors[0]["retry_after_seconds"], 30)
        self.assertNotIn("retry_after_seconds", errors[1])
        self.assertNotIn(unsafe, json.dumps([decisions, errors]))

    def test_retry_after_missing_or_invalid_value_stays_cost_limited(self):
        for header, seconds in ((None, None), ("secret-marker", None), ("-2", None), (" 0 ", 0),
                                ("Tue, 05 Jan 2027 11:59:30 GMT", 0)):
            with self.subTest(header=header):
                finding = bridge.http_finding(bridge.ToolHTTPError(429, retry_after=header),
                                              "2027-01-05T12:00:00Z")
                self.assertEqual(finding.code, "quota_429")
                self.assertEqual(finding.retry_after_seconds, seconds)

    def test_invalid_transport_findings_are_isolated_without_echoing_raw_values(self):
        fixture = {"requests": [{"tool": "screen_creators", "params": {}}], "inviteResults": []}
        unsafe = "synthetic@example.test"
        transport = Mock(return_value=[
            bridge.Finding(unsafe, "missing_field"),
            bridge.Finding("creators[2]", "unknown-upstream-error"),
            bridge.Finding("creators[3]", "sent"),
            bridge.Finding("creators[3]", "matched"),
        ])
        decisions, errors = bridge.run_workflow(fixture, transport=transport)
        self.assertEqual([e["object_id"] for e in errors], [f"requests[1]/findings[{i}]" for i in (1, 2, 3)])
        self.assertEqual([e["code"] for e in errors], ["invalid_record"] * 3)
        self.assertEqual(decisions[-1]["evidence"][0]["object_id"], "requests[1]/creators[3]")
        for raw in (unsafe, "unknown-upstream-error"):
            self.assertNotIn(raw, bridge.render_report(decisions) + json.dumps(errors))
        self.assertNotIn("已发送", bridge.render_report(decisions))

    def test_missing_sections_and_request_or_record_errors_are_separate(self):
        fixture = {
            "requests": [None, {"tool": "screen_creators"},
                         {"tool": "screen_creators", "params": {"extra": True}}],
            "inviteResults": [{"status": "skipped"}, {"creatorId": "c", "status": "?"}, None,
                              {"creatorId": "later", "status": "queued"}],
        }
        decisions, errors = bridge.run_workflow(fixture)
        self.assertEqual([item["scope"] for item in errors],
                         ["request", "request", "request", "record", "record", "record"])
        self.assertEqual([item["code"] for item in errors],
                         ["invalid_record", "missing_field", "invalid_request",
                          "missing_field", "unknown_status", "invalid_record"])
        self.assertEqual(decisions[-1]["evidence"][0]["code"], "queued")
        _, file_errors = bridge.run_workflow({"requests": []})
        self.assertEqual(file_errors[0]["scope"], "file")

    def test_conflicting_status_and_reason_are_not_delivery_evidence(self):
        fixtures = {
            "requests": [],
            "inviteResults": [{"creatorId": "synthetic-conflict", "status": "sent",
                               "reason": "drain_budget_exceeded"}],
        }
        decisions, errors = bridge.run_workflow(fixtures)
        self.assertEqual(decisions[0]["category"], "需补信息")
        self.assertEqual(errors[0]["code"], "unknown_status")
        self.assertNotIn("已发送", bridge.render_report(decisions))

    def test_classification_matches_answer_schema_enums_and_decision_fields(self):
        answer = (bridge.HERE.parent / "answer.md").read_text(encoding="utf-8")
        schemas = [json.loads(block) for block in re.findall(r"(?ms)^" + chr(96)*3 + r"json\n(.*?)^" + chr(96)*3 + r"$", answer)]
        schema = schemas[3]
        for input_schema in schemas[:3]:
            self.assertFalse(input_schema["additionalProperties"])
        screen, plan, draft = (item["properties"] for item in schemas[:3])
        criteria_keys = set(bridge.TEXT_FILTERS) | {"aiQuery", "mode"} | {
            key for _, minimum, maximum in bridge.RANGES for key in (minimum, maximum)
        }
        self.assertEqual(set(screen), criteria_keys)
        self.assertEqual({key: spec["default"] for key, spec in screen.items() if "default" in spec},
                         bridge.DEFAULT_CRITERIA)
        self.assertEqual(set(plan), {"projectId", "creatorIds"})
        self.assertEqual(plan["creatorIds"]["maxItems"], bridge.MAX_INPUT_ROWS)
        self.assertEqual(set(draft), {"threadId"})
        properties = schema["properties"]
        evidence_shape = properties["evidence"]["items"]
        self.assertEqual(list(bridge.CATEGORIES), properties["category"]["enum"])
        self.assertEqual(set(bridge.ACTIONS), set(evidence_shape["properties"]["code"]["enum"]))

        decisions, _ = bridge.run_workflow(bridge.load_fixtures(bridge.DEFAULT_FIXTURES))
        for decision in decisions:
            self.assertEqual(set(decision), set(schema["required"]))
            self.assertIn(decision["category"], properties["category"]["enum"])
            self.assertTrue(0 <= decision["confidence"] <= 1)
            self.assertTrue(decision["recommended_next_action"])
            self.assertTrue(decision["evidence"])
            for evidence in decision["evidence"]:
                self.assertTrue(set(evidence_shape["required"]) <= set(evidence) <= set(evidence_shape["properties"]))
                self.assertIn(evidence["source"], evidence_shape["properties"]["source"]["enum"])
                self.assertIn(evidence["code"], evidence_shape["properties"]["code"]["enum"])
                self.assertTrue(evidence["object_id"])
                if "retry_after_seconds" in evidence:
                    self.assertEqual(evidence["code"], "quota_429")
                    self.assertGreaterEqual(evidence["retry_after_seconds"], 0)

    def test_report_uses_precise_status_and_never_discloses_raw_values(self):
        fixtures = bridge.load_fixtures(bridge.DEFAULT_FIXTURES)
        unsafe = "secret-marker@example.test"
        fixtures["requests"].append({
            "tool": "plan_invite_batch",
            "params": {"projectId": "p", "creatorIds": ["c"], "email": unsafe},
        })
        fixtures["inviteResults"].append({"creatorId": unsafe, "status": "failed", "reason": unsafe})
        decisions, errors = bridge.run_workflow(fixtures)
        by_code = decisions_by_code(decisions)
        self.assertEqual(by_code["custom_recipient_forbidden"]["category"], "越权拒绝")
        for code, required in {
            "queued": "已入队",
            "skipped/no_email": "跳过",
            "duplicate/duplicate_email": "去重",
            "failed/drain_budget_exceeded": "需服务端下轮重试",
            "sent": "已发送",
            "delivered": "已送达",
        }.items():
            with self.subTest(code=code):
                section = bridge.render_report([by_code[code]])
                self.assertIn(required, section)
                if code not in ("sent", "delivered"):
                    self.assertNotIn("已发送", section)
                    self.assertNotIn("已送达", section)
        self.assertNotIn(unsafe, bridge.render_report(decisions))
        self.assertNotIn(unsafe, json.dumps(errors))
        self.assertFalse(any("@" in item["evidence"][0]["object_id"] for item in decisions))


class CLITests(unittest.TestCase):
    def test_cli_produces_deterministic_outputs(self):
        with tempfile.TemporaryDirectory(dir=bridge.HERE, suffix=".tmp") as directory:
            output_dir = Path(directory)
            first = run_cli(output_dir)
            self.assertEqual(first.returncode, 0, first.stderr)
            report = (output_dir / "report.md").read_bytes()
            errors = (output_dir / "errors.log").read_bytes()
            self.assertEqual({json.loads(line)["code"] for line in errors.splitlines()},
                             {"missing_field", "quota_429", "auth_401", "auth_403"})
            self.assertEqual(run_cli(output_dir).returncode, 0)
            self.assertEqual(report, (output_dir / "report.md").read_bytes())
            self.assertEqual(errors, (output_dir / "errors.log").read_bytes())
            self.assertNotIn(b"\r\n", report)
            self.assertNotIn(b"@example.test", report + errors)

    def test_cli_reports_file_level_bad_json_without_exposing_text(self):
        with tempfile.TemporaryDirectory(dir=bridge.HERE, suffix=".tmp") as directory:
            temporary = Path(directory)
            malformed = temporary / "broken.json"
            malformed.write_text('{"unsafe":"do-not-echo@example.test",', encoding="utf-8")
            result = run_cli(temporary / "out", malformed)
            self.assertEqual(result.returncode, 1, result.stderr)
            errors = (temporary / "out" / "errors.log").read_text(encoding="utf-8")
            self.assertEqual(json.loads(errors),
                             {"scope": "file", "source": "input_file", "object_id": "fixtures", "code": "invalid_json"})
            report = (temporary / "out" / "report.md").read_text(encoding="utf-8")
            self.assertIn("invalid_json", report)
            self.assertNotIn("@example.test", errors + report + result.stderr)


if __name__ == "__main__":
    unittest.main()
