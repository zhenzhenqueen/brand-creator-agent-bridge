"""Offline, read-only workflow for the brand–creator platform exercise."""

import argparse
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_FIXTURES = HERE / "fixtures" / "fixtures.json"
MISSING = object()
CATEGORIES = ("可推进", "需补信息", "需人确认", "越权拒绝", "成本受限")
DEFAULT_CRITERIA = {"platform": "TikTok", "region": "Global", "language": "all", "mode": "pro"}
TEXT_FILTERS = ("platform", "region", "language", "skinTone", "gender")
RANGES = (("followerCount", "followerMin", "followerMax"), ("avgViews", "avgViewsMin", "avgViewsMax"))
TOOLS = ("screen_creators", "plan_invite_batch", "draft_negotiation")
RESULT_ROW_REFS = {
    "screen_creators": re.compile(r"creators\[[1-9][0-9]*\]"),
    "plan_invite_batch": re.compile(r"creatorIds\[[1-9][0-9]*\]"),
}
TOOL_RESULT_CODES = {
    "screen_creators": {"matched", "no_matches"},
    "plan_invite_batch": {
        "eligible", "invalid_request", "input_limit_exceeded", "batch_limit_exceeded",
        "unknown_status", "skipped/project_expired", "skipped/no_email",
        "duplicate/duplicate_in_request", "duplicate/duplicate_email",
        "duplicate/already_queued_or_sent", "failed/drain_budget_exceeded",
    },
    "draft_negotiation": {"aligned", "invalid_alignment"},
}
POSITIVE_INVITE_STATUSES = ("queued", "sent", "delivered")
BLOCKING_INVITE_STATUSES = (*POSITIVE_INVITE_STATUSES, "failed/drain_budget_exceeded")
MAX_INPUT_ROWS = 1000
MAX_BATCH_RECIPIENTS = 200
RECIPIENT_FIELDS = {"email", "to", "recipientemail", "recipient_email", "resolvedemail"}
AUTHORITY_FIELDS = {
    "authorization", "token", "apikey", "api_key", "password", "credentials",
    "session", "sessionid", "balance", "creditbalance", "brandid", "brandidentity",
    "threadversion", "idempotencykey", "eventid", "send", "action", "submit",
    "hascontact", "negotiationitems", "deliverables", "priorinvites", "asof", "expiresat",
}

# Draft 2020-12 patterns use ECMAScript whitespace for \S.
SCHEMA_WHITESPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
ASCII_WHITESPACE = " \t\n\r\f\v"
ATEXT = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+"
DOMAIN_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
EMAIL = re.compile(rf"{ATEXT}(?:\.{ATEXT})*@{DOMAIN_LABEL}(?:\.{DOMAIN_LABEL})+")


class ContractError(ValueError):
    """A caller or fixture violates the documented contract."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class ToolHTTPError(Exception):
    """HTTP-shaped failure from the fixture or a replacement transport."""

    def __init__(self, status, *, retry_after=None):
        super().__init__(status)
        self.status = status
        self.retry_after = retry_after


@dataclass(frozen=True)
class Finding:
    object_id: str
    code: str
    scope: str = "record"
    retry_after_seconds: int | None = None


def has_text(value):
    return isinstance(value, str) and bool(value.strip(SCHEMA_WHITESPACE))


def is_nonnegative_integer(value):
    return (
        type(value) is int or (type(value) is float and value.is_integer())
    ) and value >= 0


def require_field(record, key):
    if not isinstance(record, dict):
        raise ContractError("invalid_record")
    if key not in record:
        raise ContractError("missing_field")
    return record[key]


def require_list(record, key):
    value = require_field(record, key)
    if not isinstance(value, list):
        raise ContractError("invalid_record")
    return value


def validate_criteria(criteria):
    if not isinstance(criteria, dict):
        raise ContractError("invalid_criteria")
    range_keys = {key for _, lower, upper in RANGES for key in (lower, upper)}
    text_keys = {*TEXT_FILTERS, "aiQuery"}
    if criteria.keys() - (range_keys | text_keys | {"mode"}):
        raise ContractError("invalid_request")

    if any(not has_text(criteria[key]) for key in criteria.keys() & text_keys):
        raise ContractError("invalid_criteria")
    if any(not is_nonnegative_integer(criteria[key]) for key in criteria.keys() & range_keys):
        raise ContractError("invalid_criteria")

    effective = DEFAULT_CRITERIA | criteria
    if effective["mode"] not in ("pro", "keyword"):
        raise ContractError("invalid_criteria")
    if effective["mode"] == "keyword" and "aiQuery" not in effective:
        raise ContractError("missing_field")
    if effective["mode"] == "pro" and "aiQuery" in effective:
        raise ContractError("invalid_criteria")
    for _, lower, upper in RANGES:
        if lower in effective and upper in effective and effective[lower] > effective[upper]:
            raise ContractError("invalid_criteria")
    return effective


def validate_tool_params(tool_name, params):
    if tool_name not in TOOLS or not isinstance(params, dict):
        raise ContractError("invalid_request")
    normalized_keys = {key.casefold() for key in params if isinstance(key, str)}
    if tool_name == "plan_invite_batch" and normalized_keys & RECIPIENT_FIELDS:
        raise ContractError("custom_recipient_forbidden")
    if normalized_keys & (AUTHORITY_FIELDS | RECIPIENT_FIELDS):
        raise ContractError("authority_override_forbidden")
    if tool_name == "screen_creators":
        return validate_criteria(params)

    required = {"projectId", "creatorIds"} if tool_name == "plan_invite_batch" else {"threadId"}
    if params.keys() - required:
        raise ContractError("invalid_request")
    if required - params.keys():
        raise ContractError("missing_field")
    if tool_name == "draft_negotiation":
        if not has_text(params["threadId"]):
            raise ContractError("invalid_request")
    else:
        creator_ids = params["creatorIds"]
        if isinstance(creator_ids, list) and len(creator_ids) > MAX_INPUT_ROWS:
            raise ContractError("input_limit_exceeded")
        if not has_text(params["projectId"]) or not isinstance(creator_ids, list):
            raise ContractError("invalid_request")
        if not creator_ids or not all(has_text(creator_id) for creator_id in creator_ids):
            raise ContractError("invalid_request")
    return params


def normalize_text(value):
    return value.strip(SCHEMA_WHITESPACE).casefold()


def matches_criteria(record, criteria):
    contact = require_field(record, "hasContact")
    if contact is not True:
        if type(contact) is not bool:
            raise ContractError("invalid_record")
        return False

    for field in TEXT_FILTERS:
        if field not in criteria:
            continue
        expected = normalize_text(criteria[field])
        if (field, expected) in (("region", "global"), ("language", "all")):
            continue
        actual = require_field(record, field)
        if not has_text(actual):
            raise ContractError("invalid_record")
        if normalize_text(actual) != expected:
            return False

    if criteria["mode"] == "keyword":
        name = require_field(record, "name")
        if not has_text(name):
            raise ContractError("invalid_record")
        if normalize_text(criteria["aiQuery"]) not in normalize_text(name):
            return False

    for field, lower, upper in RANGES:
        if lower not in criteria and upper not in criteria:
            continue
        actual = require_field(record, field)
        if not is_nonnegative_integer(actual):
            raise ContractError("invalid_record")
        if (lower in criteria and actual < criteria[lower]) or (upper in criteria and actual > criteria[upper]):
            return False
    return True


def filter_creators(creators, criteria):
    """Return sorted match findings followed by input-order record diagnostics."""
    criteria = validate_criteria(criteria)
    matched = []
    diagnostics = []
    for index, creator in enumerate(creators, 1):
        ref = f"creators[{index}]"
        try:
            if matches_criteria(creator, criteria):
                if not has_text(require_field(creator, "creatorId")):
                    raise ContractError("invalid_record")
                followers = require_field(creator, "followerCount")
                if not is_nonnegative_integer(followers):
                    raise ContractError("invalid_record")
                matched.append((followers, Finding(ref, "matched")))
        except ContractError as exc:
            diagnostics.append(Finding(ref, exc.code))
    matched.sort(key=lambda row: row[0], reverse=True)
    outcomes = [finding for _, finding in matched]
    if not outcomes and not diagnostics:
        outcomes.append(Finding("", "no_matches", "request"))
    return outcomes + diagnostics


def normalized_email(value):
    if not isinstance(value, str):
        return None
    email = value.strip(ASCII_WHITESPACE)
    if not EMAIL.fullmatch(email):
        return None
    local, domain = email.rsplit("@", 1)
    return f"{local}@{domain.lower()}"


def aware_datetime(value):
    if not isinstance(value, str):
        raise ContractError("invalid_record")
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ContractError("invalid_record") from None
    if timestamp.utcoffset() is None:
        raise ContractError("invalid_record")
    return timestamp


def plan_invite_batch(creators, project):
    """Evaluate authoritative snapshot rows in request order without side effects."""
    if not isinstance(creators, list) or not creators:
        return [Finding("", "invalid_request", "request")]
    if len(creators) > MAX_INPUT_ROWS:
        return [Finding("", "input_limit_exceeded", "request")]
    try:
        expired = aware_datetime(require_field(project, "asOf")) >= aware_datetime(require_field(project, "expiresAt"))
        if not expired:
            history = require_field(project, "priorInvites")
            if not isinstance(history, dict):
                raise ContractError("invalid_record")
    except ContractError as exc:
        return [Finding("", exc.code, "request")]

    seen_creators = set()
    seen_emails = set()
    findings = []
    for index, creator in enumerate(creators, 1):
        ref = f"creatorIds[{index}]"
        try:
            creator_id = require_field(creator, "creatorId")
            if not has_text(creator_id):
                raise ContractError("invalid_record")
            if creator_id in seen_creators:
                findings.append(Finding(ref, "duplicate/duplicate_in_request"))
                continue
            seen_creators.add(creator_id)
            if expired:
                findings.append(Finding(ref, "skipped/project_expired"))
                continue

            prior = history.get(creator_id)
            if prior in POSITIVE_INVITE_STATUSES:
                findings.append(Finding(ref, "duplicate/already_queued_or_sent"))
                continue
            if prior == "failed/drain_budget_exceeded":
                findings.append(Finding(ref, prior))
                continue
            if creator_id in history and prior not in ("skipped", "duplicate", "failed"):
                raise ContractError("unknown_status")

            email = normalized_email(require_field(creator, "resolvedEmail"))
            if email is None:
                findings.append(Finding(ref, "skipped/no_email"))
            elif email in seen_emails:
                findings.append(Finding(ref, "duplicate/duplicate_email"))
            else:
                seen_emails.add(email)
                findings.append(Finding(ref, "eligible"))
        except ContractError as exc:
            findings.append(Finding(ref, exc.code))

    if len(seen_emails) > MAX_BATCH_RECIPIENTS:
        return [
            Finding(row.object_id, "batch_limit_exceeded") if row.code == "eligible" else row
            for row in findings
        ]
    return findings


def check_negotiation_items(items=MISSING, deliverables=MISSING):
    """Check only that both arrays exist and have the same length."""
    if items is MISSING or deliverables is MISSING:
        return "missing_field"
    if not isinstance(items, list) or not isinstance(deliverables, list):
        return "invalid_record"
    return "aligned" if len(items) == len(deliverables) else "invalid_alignment"


def lookup_record(records, id_field, object_id):
    matches = [record for record in records if isinstance(record, dict) and record.get(id_field) == object_id]
    if not matches:
        raise ContractError("missing_field")
    if len(matches) != 1:
        raise ContractError("invalid_record")
    return matches[0]


def project_with_invite_history(fixtures, project_id):
    project = lookup_record(require_list(fixtures, "projects"), "projectId", project_id)
    project = {**project, "asOf": require_field(fixtures, "asOf")}
    history = project.get("priorInvites")
    results = fixtures.get("inviteResults")
    if not isinstance(history, dict) or not isinstance(results, list):
        return project

    history = history.copy()
    for record in results:
        if not isinstance(record, dict) or record.get("projectId") != project_id:
            continue
        try:
            code = invite_result_code(record)
        except ContractError:
            continue  # The result stream reports this row's diagnostic independently.
        creator_id = record["creatorId"]
        if code in BLOCKING_INVITE_STATUSES and history.get(creator_id) not in BLOCKING_INVITE_STATUSES:
            history[creator_id] = code
    return {**project, "priorInvites": history}


def fixture_transport(fixtures, tool_name, params):
    """Mock server: the request selects records, and fixture data stays authoritative."""
    if tool_name == "screen_creators":
        return filter_creators(require_list(fixtures, "creators"), params)

    if tool_name == "plan_invite_batch":
        project = project_with_invite_history(fixtures, params["projectId"])
        creators_by_id = {}
        for record in require_list(fixtures, "creators"):
            if isinstance(record, dict) and has_text(record.get("creatorId")):
                creator_id = record["creatorId"]
                # Ambiguous authoritative IDs cannot resolve a trusted recipient.
                creators_by_id[creator_id] = None if creator_id in creators_by_id else record
        rows = [creators_by_id.get(creator_id, {"creatorId": creator_id}) for creator_id in params["creatorIds"]]
        return plan_invite_batch(rows, project)

    thread = lookup_record(require_list(fixtures, "threads"), "threadId", params["threadId"])
    code = check_negotiation_items(thread.get("negotiationItems", MISSING), thread.get("deliverables", MISSING))
    return [Finding("", code, "request")]


def call_tool(tool_name, params, *, transport=None):
    """Validate before dispatch. A future HTTPS transport replaces only this adapter."""
    params = validate_tool_params(tool_name, params)
    if transport is None:
        return fixture_transport(load_fixtures(DEFAULT_FIXTURES), tool_name, params)
    return transport(tool_name, params)


# Single mapping for structured decisions and their report text.
# Each entry is (category, evidence text, recommended next action).
ACTIONS = {
    "matched": ("可推进", "记录符合筛选条件", "可用筛选结果整理邀请计划。"),
    "no_matches": ("可推进", "本次筛选无匹配对象", "可调整筛选条件后再次查询。"),
    "eligible": ("需人确认", "符合邀请计划条件", "由人员在平台确认项目、候选人与内容。"),
    "aligned": ("可推进", "议价项与交付项数组等长", "可基于线程证据整理议价草稿。"),
    "invalid_criteria": ("需补信息", "筛选条件不合法", "请更正筛选条件或范围。"),
    "missing_field": ("需补信息", "所需字段、记录或快照信息缺失", "请核对该对象所需的输入或平台资料。"),
    "invalid_record": ("需补信息", "记录或字段格式不合法", "请核对来源记录或数据类型。"),
    "invalid_json": ("需补信息", "输入文件无法解析为 JSON", "请修正文件格式后重新运行。"),
    "unknown_status": ("需补信息", "缺少可解释的状态证据", "请平台负责人核对状态。"),
    "invalid_alignment": ("需补信息", "议价项与交付项数量不一致", "请核对线程中的两个数组。"),
    "invalid_request": ("需补信息", "请求或输入不可用", "请核对输入文件与工具参数。"),
    "input_limit_exceeded": ("需补信息", "邀请输入超过 1000 行", "请缩小输入批次。"),
    "batch_limit_exceeded": ("需补信息", "整批计划拒绝，去重后超过 200 个有效邮箱", "请拆成符合上限的批次再生成计划。"),
    "custom_recipient_forbidden": ("越权拒绝", "自定义收件人超出 Agent 权限", "由平台解析收件人并由人员确认。"),
    "authority_override_forbidden": ("越权拒绝", "调用尝试传入服务端专属字段", "请移除凭据、写操作指令或服务端覆盖参数。"),
    "write_requires_confirmation": ("需人确认", "该动作需要人工确认", "请在平台的受控入口确认。"),
    "skipped/no_email": ("需补信息", "此行跳过，平台未解析到有效邮箱", "请在平台核对联系人资料。"),
    "skipped/project_expired": ("需补信息", "此行跳过，项目已过期", "请改选有效项目。"),
    "duplicate/duplicate_in_request": ("可推进", "此行去重，达人在本次请求中重复", "请将本行排除出候选。"),
    "duplicate/duplicate_email": ("可推进", "此行去重，与本批保留行的邮箱重复", "请排除本行；如需核对投递，查询保留行状态。"),
    "duplicate/already_queued_or_sent": ("可推进", "此行去重，已有同达人同项目的邀请记录", "请查询原邀请状态。"),
    "queued": ("可推进", "服务端证据显示已入队", "可查询后续投递状态。"),
    "sent": ("可推进", "服务端证据显示已发送", "如需核对送达，请查询送达证据。"),
    "delivered": ("可推进", "服务端证据显示已送达", "可按已确认的送达状态跟进。"),
    "failed/drain_budget_exceeded": ("可推进", "排空预算已耗尽，此行尚未投递", "需服务端下轮重试；可查询后续投递状态。"),
    "failed/other": ("需补信息", "当前操作失败，原因待核实", "请平台负责人核查状态和原因。"),
    "quota_429": ("成本受限", "服务端返回限流", "由调用方核对等待条件和查询授权。"),
    "auth_401": ("越权拒绝", "服务端返回身份或会话异常", "请授权方检查身份或会话后发起合法请求。"),
    "auth_403": ("越权拒绝", "服务端拒绝访问", "请授权方检查权限或资源归属。"),
}

LOG_CODES = {
    "invalid_criteria", "missing_field", "invalid_record", "invalid_json", "unknown_status",
    "invalid_request", "input_limit_exceeded", "custom_recipient_forbidden", "authority_override_forbidden",
    "quota_429", "auth_401", "auth_403",
}


def append_finding(decisions, errors, source, object_id, finding):
    category, summary, next_action = ACTIONS[finding.code]
    evidence = {"source": source, "object_id": object_id, "code": finding.code}
    if finding.retry_after_seconds is not None:
        evidence["retry_after_seconds"] = finding.retry_after_seconds
        next_action = "由受控调用方等待指定秒数，并核对权限和成本授权后重试查询。"
    blockers = [] if finding.code in {"matched", "no_matches", "aligned", "queued", "sent", "delivered"} else [summary]
    decisions.append({
        "category": category,
        "confidence": 1,
        "blockers": blockers,
        "recommended_next_action": next_action,
        "evidence": [evidence],
    })
    if finding.code in LOG_CODES or (finding.code == "failed/other" and finding.scope == "request"):
        errors.append({"scope": finding.scope, **evidence})


def retry_seconds(header, as_of):
    if not isinstance(header, str):
        return None
    header = header.strip(ASCII_WHITESPACE)
    if re.fullmatch(r"[0-9]+", header):
        try:
            return int(header)
        except ValueError:
            return None
    try:
        target = parsedate_to_datetime(header)
        if target.utcoffset() is not None:
            return max(0, math.ceil((target - aware_datetime(as_of)).total_seconds()))
    except (ValueError, TypeError, IndexError, OverflowError):
        pass
    return None


def http_finding(exc, as_of):
    code = {429: "quota_429", 401: "auth_401", 403: "auth_403"}.get(exc.status, "failed/other")
    delay = retry_seconds(exc.retry_after, as_of) if code == "quota_429" else None
    return Finding("", code, "request", delay)


def invite_result_code(record):
    if not has_text(require_field(record, "creatorId")):
        raise ContractError("invalid_record")
    status = require_field(record, "status")
    if status in POSITIVE_INVITE_STATUSES:
        # A contradictory failure, skip, or duplicate reason cannot support a positive status.
        if record.get("reason") in (
            "drain_budget_exceeded", "no_email", "project_expired",
            "duplicate_in_request", "duplicate_email", "already_queued_or_sent",
        ):
            raise ContractError("unknown_status")
        return status
    if status not in ("skipped", "duplicate", "failed"):
        raise ContractError("unknown_status")
    reason = require_field(record, "reason")
    if not has_text(reason):
        raise ContractError("invalid_record")
    code = f"{status}/{reason}"
    if code in ACTIONS:
        return code
    if status == "failed":
        return "failed/other"
    raise ContractError("unknown_status")


def safe_tool_findings(tool_name, findings):
    if not isinstance(findings, list):
        return [Finding("", "invalid_record", "request")]
    row_pattern = RESULT_ROW_REFS.get(tool_name)
    allowed_codes = TOOL_RESULT_CODES[tool_name] | {"missing_field", "invalid_record"}
    verified = []
    for index, item in enumerate(findings, 1):
        if (
            isinstance(item, Finding)
            and isinstance(item.code, str) and item.code in allowed_codes
            and isinstance(item.object_id, str)
            and item.scope in ("request", "record")
            and (item.object_id == "" or (row_pattern and row_pattern.fullmatch(item.object_id)))
            and item.retry_after_seconds is None
        ):
            verified.append(item)
        else:
            verified.append(Finding(f"findings[{index}]", "invalid_record"))
    return verified


def run_workflow(fixtures, *, transport=None):
    """Run fixture requests through call_tool, then read the stored invite results."""
    decisions = []
    errors = []
    for section, fallback_source in (("requests", "request"), ("inviteResults", "invite_result")):
        try:
            records = require_list(fixtures, section)
        except ContractError as exc:
            append_finding(decisions, errors, "input_file", section, Finding("", exc.code, "file"))
            continue

        for index, record in enumerate(records, 1):
            ref = f"{section}[{index}]"
            source = fallback_source
            try:
                if section == "requests":
                    tool_name = require_field(record, "tool")
                    if tool_name in TOOLS:
                        source = tool_name
                    params = require_field(record, "params")
                    # Simulated failures belong to the fixture transport, never the tool params.
                    def dispatch(name, validated_params):
                        if "httpError" in record:
                            error = record["httpError"]
                            status = require_field(error, "status")
                            if type(status) is not int or not 400 <= status <= 599:
                                raise ContractError("invalid_record")
                            raise ToolHTTPError(status, retry_after=error.get("retryAfter"))
                        if transport is not None:
                            return transport(name, validated_params)
                        return fixture_transport(fixtures, name, validated_params)

                    findings = safe_tool_findings(tool_name, call_tool(tool_name, params, transport=dispatch))
                else:
                    findings = [Finding("", invite_result_code(record))]
            except ContractError as exc:
                scope = "request" if section == "requests" else "record"
                findings = [Finding("", exc.code, scope)]
            except ToolHTTPError as exc:
                findings = [http_finding(exc, fixtures.get("asOf"))]
            for finding in findings:
                object_id = f"{ref}/{finding.object_id}" if finding.object_id else ref
                append_finding(decisions, errors, source, object_id, finding)
    return decisions, errors


def reject_non_json_constant(value):
    raise ValueError("Invalid JSON constant")


def load_fixtures(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_non_json_constant)


def render_report(decisions):
    lines = ["# Agent 离线工作流报告", "", "对象位置从 1 开始，对应输入 JSON 中的请求、记录或批次行。", ""]
    for category in CATEGORIES:
        lines.extend((f"## {category}", ""))
        group = [decision for decision in decisions if decision["category"] == category]
        if not group:
            lines.extend(("无记录。", ""))
        for decision in group:
            for evidence in decision["evidence"]:
                code = evidence["code"]
                lines.append(f"- **{evidence['object_id']}**（{category}）")
                lines.append(f"  - 证据：{evidence['source']} / {code}。{ACTIONS[code][1]}。")
                if "retry_after_seconds" in evidence:
                    lines.append(f"  - 等待：{evidence['retry_after_seconds']} 秒。")
                lines.append(f"  - 下一步：{decision['recommended_next_action']}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(output_dir, decisions, errors):
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.md").write_text(render_report(decisions), encoding="utf-8", newline="\n")
    log = "".join(json.dumps(error, ensure_ascii=False) + "\n" for error in errors)
    (output_dir / "errors.log").write_text(log, encoding="utf-8", newline="\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    args = parser.parse_args(argv)
    exit_code = 0
    try:
        fixtures = load_fixtures(args.fixtures)
    except (ValueError, RecursionError):
        decisions, errors = [], []
        append_finding(decisions, errors, "input_file", "fixtures", Finding("", "invalid_json", "file"))
        exit_code = 1
    except OSError:
        decisions, errors = [], []
        append_finding(decisions, errors, "input_file", "fixtures", Finding("", "invalid_request", "file"))
        exit_code = 1
    else:
        decisions, errors = run_workflow(fixtures)
        if any(error["scope"] == "file" for error in errors):
            exit_code = 1
    write_outputs(args.output_dir, decisions, errors)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
