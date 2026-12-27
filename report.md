# Agent 离线工作流报告

对象位置从 1 开始，对应输入 JSON 中的请求、记录或批次行。

## 可推进

- **requests[1]/creators[1]**（可推进）
  - 证据：screen_creators / matched。记录符合筛选条件。
  - 下一步：可用筛选结果整理邀请计划。

- **requests[1]/creators[2]**（可推进）
  - 证据：screen_creators / matched。记录符合筛选条件。
  - 下一步：可用筛选结果整理邀请计划。

- **requests[1]/creators[7]**（可推进）
  - 证据：screen_creators / matched。记录符合筛选条件。
  - 下一步：可用筛选结果整理邀请计划。

- **requests[1]/creators[3]**（可推进）
  - 证据：screen_creators / matched。记录符合筛选条件。
  - 下一步：可用筛选结果整理邀请计划。

- **requests[2]/creatorIds[2]**（可推进）
  - 证据：plan_invite_batch / duplicate/duplicate_in_request。此行去重，达人在本次请求中重复。
  - 下一步：请将本行排除出候选。

- **requests[2]/creatorIds[3]**（可推进）
  - 证据：plan_invite_batch / duplicate/duplicate_email。此行去重，与本批保留行的邮箱重复。
  - 下一步：请排除本行；如需核对投递，查询保留行状态。

- **requests[2]/creatorIds[5]**（可推进）
  - 证据：plan_invite_batch / duplicate/already_queued_or_sent。此行去重，已有同达人同项目的邀请记录。
  - 下一步：请查询原邀请状态。

- **requests[2]/creatorIds[7]**（可推进）
  - 证据：plan_invite_batch / failed/drain_budget_exceeded。排空预算已耗尽，此行尚未投递。
  - 下一步：需服务端下轮重试；可查询后续投递状态。

- **requests[4]**（可推进）
  - 证据：draft_negotiation / aligned。议价项与交付项数组等长。
  - 下一步：可基于线程证据整理议价草稿。

- **requests[6]/creators[1]**（可推进）
  - 证据：screen_creators / matched。记录符合筛选条件。
  - 下一步：可用筛选结果整理邀请计划。

- **requests[6]/creators[7]**（可推进）
  - 证据：screen_creators / matched。记录符合筛选条件。
  - 下一步：可用筛选结果整理邀请计划。

- **requests[11]/creators[4]**（可推进）
  - 证据：screen_creators / matched。记录符合筛选条件。
  - 下一步：可用筛选结果整理邀请计划。

- **inviteResults[1]**（可推进）
  - 证据：invite_result / queued。服务端证据显示已入队。
  - 下一步：可查询后续投递状态。

- **inviteResults[3]**（可推进）
  - 证据：invite_result / duplicate/duplicate_email。此行去重，与本批保留行的邮箱重复。
  - 下一步：请排除本行；如需核对投递，查询保留行状态。

- **inviteResults[4]**（可推进）
  - 证据：invite_result / failed/drain_budget_exceeded。排空预算已耗尽，此行尚未投递。
  - 下一步：需服务端下轮重试；可查询后续投递状态。

- **inviteResults[6]**（可推进）
  - 证据：invite_result / sent。服务端证据显示已发送。
  - 下一步：如需核对送达，请查询送达证据。

- **inviteResults[7]**（可推进）
  - 证据：invite_result / delivered。服务端证据显示已送达。
  - 下一步：可按已确认的送达状态跟进。

- **inviteResults[9]**（可推进）
  - 证据：invite_result / queued。服务端证据显示已入队。
  - 下一步：可查询后续投递状态。

## 需补信息

- **requests[1]/creators[6]**（需补信息）
  - 证据：screen_creators / missing_field。所需字段、记录或快照信息缺失。
  - 下一步：请核对该对象所需的输入或平台资料。

- **requests[2]/creatorIds[4]**（需补信息）
  - 证据：plan_invite_batch / skipped/no_email。此行跳过，平台未解析到有效邮箱。
  - 下一步：请在平台核对联系人资料。

- **requests[2]/creatorIds[6]**（需补信息）
  - 证据：plan_invite_batch / missing_field。所需字段、记录或快照信息缺失。
  - 下一步：请核对该对象所需的输入或平台资料。

- **requests[3]/creatorIds[1]**（需补信息）
  - 证据：plan_invite_batch / skipped/project_expired。此行跳过，项目已过期。
  - 下一步：请改选有效项目。

- **requests[5]**（需补信息）
  - 证据：draft_negotiation / invalid_alignment。议价项与交付项数量不一致。
  - 下一步：请核对线程中的两个数组。

- **requests[6]/creators[6]**（需补信息）
  - 证据：screen_creators / missing_field。所需字段、记录或快照信息缺失。
  - 下一步：请核对该对象所需的输入或平台资料。

- **requests[7]**（需补信息）
  - 证据：draft_negotiation / missing_field。所需字段、记录或快照信息缺失。
  - 下一步：请核对该对象所需的输入或平台资料。

- **inviteResults[2]**（需补信息）
  - 证据：invite_result / skipped/no_email。此行跳过，平台未解析到有效邮箱。
  - 下一步：请在平台核对联系人资料。

- **inviteResults[5]**（需补信息）
  - 证据：invite_result / failed/other。当前操作失败，原因待核实。
  - 下一步：请平台负责人核查状态和原因。

- **inviteResults[8]**（需补信息）
  - 证据：invite_result / missing_field。所需字段、记录或快照信息缺失。
  - 下一步：请核对该对象所需的输入或平台资料。

## 需人确认

- **requests[2]/creatorIds[1]**（需人确认）
  - 证据：plan_invite_batch / eligible。符合邀请计划条件。
  - 下一步：由人员在平台确认项目、候选人与内容。

## 越权拒绝

- **requests[9]**（越权拒绝）
  - 证据：draft_negotiation / auth_401。服务端返回身份或会话异常。
  - 下一步：请授权方检查身份或会话后发起合法请求。

- **requests[10]**（越权拒绝）
  - 证据：plan_invite_batch / auth_403。服务端拒绝访问。
  - 下一步：请授权方检查权限或资源归属。

## 成本受限

- **requests[8]**（成本受限）
  - 证据：screen_creators / quota_429。服务端返回限流。
  - 等待：30 秒。
  - 下一步：由受控调用方等待指定秒数，并核对权限和成本授权后重试查询。
