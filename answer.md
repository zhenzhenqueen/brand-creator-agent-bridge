# 品牌达人合作平台 Agent 接入

下文用「题设」标记平台明确规定的行为，用「推断」标记由权限和状态约束推导的行为，用「实现口径」标记离线工作流采用的具体约定。

## 第 1 题 · 需求拆解与权限边界

### 1. 需要澄清的业务问题

| 问题 | 影响的实现环节 |
|---|---|
| 平台、地区、语言、肤色、性别是否有权威枚举？关键词需要支持哪些匹配方式？ | 筛选参数校验、匹配行为和测试数据。 |
| 哪些只读请求会消耗搜索或邮箱提取配额？调用方从哪里获知成本授权及可用额度？ | 工具选择、预检、`429` 退避及人工升级。 |
| 邀请确认界面需要展示哪些计划信息？确认由谁完成，项目在确认前过期时如何处理？ | 计划展示、人工确认入口和提交时的服务端重校验。 |
| 服务端如何返回邮箱解析结果、同达人同项目已有状态及投递证据？是否提供可用于去重的稳定标识？ | 邀请去重、状态判定和报告措辞。 |
| 议价材料按什么顺序对应交付项？草稿需要哪些可读字段？ | 草稿输入范围、数组校验及人工确认前的证据展示。 |
| 哪些角色可以更新追踪条目，哪些投递或议价异常由业务负责人接手？ | 写操作的确认人与归属校验，以及无法推进时的升级对象。 |

### 2. 单人单周期任务表

| 层 | 任务 | 产出物 | 验收条件 | 依赖 | 风险 |
|---|---|---|---|---|---|
| 契约 | 明确业务输入、工具参数和报告证据 | 三个输入 Schema、一个输出 Schema 和示例 | 必填、范围和禁止字段明确，示例通过输出校验 | 题设平台规则 | 平台枚举和跨字段约束遗漏 |
| 权限 | 定义只读能力、确认入口及拒绝条件 | 权限表、错误映射和 Prompt 规则 | 自定义邮箱、越权写入和客户端改余额被挡住，写请求交人工和服务端 | 平台规则和工具契约 | 计划或草稿被误当成执行授权 |
| Agent 接入 | 用本地数据串联筛选、邀请计划和议价对齐 | Python CLI、fixtures、可 mock 调用入口和接入骨架 | 离线可运行，逐条处理，报告表达与状态证据一致 | 契约及权限边界 | 重复收件人、状态误报和异常串扰 |
| 验证 | 验证边界、失败隔离和复现性 | 单测、README、报告、日志和自查记录 | ≥6 个单测，同输入报告一致，实测记录可追溯 | 可运行的离线工作流 | 测试样例和提交产出使用了不同契约 |

### 3. 三类权限

| 分类 | 动作与责任 | 依据 |
|---|---|---|
| 可读可建议 | 按条件筛选达人，用服务端事实生成邀请计划和议价草稿。付费搜索或邮箱提取受服务端配额及成本授权约束。 | 题设「一、业务背景」「二.1 筛选与配额」「二.2 合作邀请」「第 2 题」。成本授权入口是推断，具体形式待业务方确认。 |
| 可读可建议 | 读取品牌方有权访问的报价线程、确认后生成的订单状态和追踪记录。给出追踪更新建议。追踪查询保持只读。 | 题设「二.3 报价与议价」「二.4 交付追踪」。 |
| 需人确认 | 批量发送邀请。人确认项目、对象和内容后，从受控入口提交。服务端重新解析邮箱、校验过期和去重，先落库再入队，空内容不发信。 | 题设「一、业务背景」「二.2 合作邀请」。 |
| 需人确认 | 还价、接受、拒绝与报价确认。服务端解析品牌身份、校验归属。还价、接受、拒绝走带 `threadVersion` 和 `idempotencyKey` 的写入口，服从编辑开关、事件去重、版本及审计规则。报价确认后才产生订单。 | 题设「一、业务背景」「二.3 报价与议价」。 |
| 需人确认 | 登记视频、改成本或标签、隐藏、刷新及加标签。服务端校验追踪条目归属。其他数据改动同样经过人工确认。 | 题设「一、业务背景」「二.4 交付追踪」。 |
| 绝对禁碰 | 接受请求体邮箱作为发信对象，绕过确认发信或写入，伪造品牌身份、归属或执行状态。真实收件邮箱以服务端解析结果为准。 | 题设「一、业务背景」「二.2 合作邀请」「二.3 报价与议价」「二.4 交付追踪」。 |
| 绝对禁碰 | 覆写积分余额、绕过服务端配额或持有支付权限。余额、预扣和限额由服务端裁决。 | 题设「一、业务背景」「二.1 筛选与配额」。 |
| 绝对禁碰 | 持有数据库凭据、保存会话凭据或服务端密钥，或把凭据写进工具参数、报告、日志和仓库。接入所需鉴权由受控运行环境处理。 | 题设「一、业务背景」「仓库要求」「第 4 题」。 |

### 4. 工程师同步消息

> 品牌达人 Agent 接入已完成权限表和工具契约初稿。请产品和平台同事确认筛选枚举、付费查询授权口径及邀请状态来源，并在本轮方案评审结束前回复，以便固定离线实现和验收用例。

## 第 2 题 · 工具契约与结构化输出

### 1. 三个工具的输入 Schema

统一采用 **JSON Schema Draft 2020-12**。`default` 是声明，由调用入口显式补齐。各工具在校验失败时拒绝调用。新增字段必须先进入契约，工具参数中没有身份、会话凭据或余额的入口。

#### `screen_creators`

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "platform": {"$ref": "#/$defs/label", "default": "TikTok"},
    "region": {"$ref": "#/$defs/label", "default": "Global"},
    "language": {"$ref": "#/$defs/label", "default": "all"},
    "skinTone": {"$ref": "#/$defs/label"},
    "gender": {"$ref": "#/$defs/label"},
    "followerMin": {"type": "integer", "minimum": 0},
    "followerMax": {"type": "integer", "minimum": 0},
    "avgViewsMin": {"type": "integer", "minimum": 0},
    "avgViewsMax": {"type": "integer", "minimum": 0},
    "mode": {"type": "string", "enum": ["pro", "keyword"], "default": "pro"},
    "aiQuery": {"$ref": "#/$defs/label"}
  },
  "if": {"required": ["mode"], "properties": {"mode": {"const": "keyword"}}},
  "then": {"required": ["aiQuery"]},
  "else": {"not": {"required": ["aiQuery"]}},
  "$defs": {
    "label": {"type": "string", "minLength": 1, "pattern": "\\S"}
  }
}
```

| 参数 | 来源、必填与边界 |
|---|---|
| `platform`、`region`、`language` | 用户筛选条件，可省略，默认值见 Schema。非空文本。题设未给可用枚举，接入时由平台能力表提供。 |
| `skinTone`、`gender` | 用户明确给出的筛选条件，可省略，非空文本。 |
| `followerMin`、`followerMax`、`avgViewsMin`、`avgViewsMax` | 用户给出的可选含端点范围，各端点为非负整数。执行层检查同组 `min <= max`。 |
| `mode`、`aiQuery` | 模式来自用户筛选意图，可省略并默认 `pro`。`keyword` 必须给非空查询词；`pro` 禁传 `aiQuery`，这是实现口径。 |

`hasContact`、达人记录和配额来自服务端，工具参数禁止覆盖。离线运行从本地合成 fixtures 读取模拟事实。

#### `plan_invite_batch`

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": ["projectId", "creatorIds"],
  "properties": {
    "projectId": {"$ref": "#/$defs/id"},
    "creatorIds": {
      "type": "array",
      "minItems": 1,
      "maxItems": 1000,
      "items": {"$ref": "#/$defs/id"}
    }
  },
  "$defs": {
    "id": {"type": "string", "minLength": 1, "pattern": "\\S"}
  }
}
```

`projectId` 来自用户选定且授权可见的项目。`creatorIds` 来自授权可见的筛选结果或用户选定对象，顺序保留，允许重复 ID 供逐行标记。ID 为不透明标识。离线工具核对对象能否在 fixture 中唯一定位，生产接入由服务端认证并校验资源归属。项目过期、历史队列状态和邮箱以服务端数据为准。200 个不同有效邮箱在服务端邮箱解析、资格校验和去重后统计，由业务层判断。禁止传 `email`、`to`、`recipientEmail`、发信内容、发送开关或任何邮箱覆盖字段。

#### `draft_negotiation`

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": ["threadId"],
  "properties": {
    "threadId": {"type": "string", "minLength": 1, "pattern": "\\S"}
  }
}
```

`threadId` 来自用户选定且授权可读的报价线程。线程的 `negotiationItems` 和 `deliverables` 来自服务端快照，离线由 fixtures 提供。执行层确认两者是数组且等长，按既有顺序核对；题设未定义元素结构或额外对齐规则，此处校验限定为数组长度。禁止传 `threadVersion`、`idempotencyKey`、`eventId`、品牌身份、动作指令以及替换线程数据的字段。还价、接受和拒绝属于另外的人工确认写入口。

议价方向可作为 Agent 组织草稿的上下文，因此工具只接收读取线程所需的 `threadId`。离线工具返回对齐判定，草稿建议以线程证据为依据。

### 2. Agent 输出 Schema 与错误映射

Schema 描述一条决定。批次产出由逐行决定组成，配额错误、权限错误或整批拒绝也可以形成一条请求级决定。报告按 `category` 分组，用 `evidence[].object_id` 标识对象，用受控文案解释证据码。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": ["category", "confidence", "blockers", "recommended_next_action", "evidence"],
  "properties": {
    "category": {
      "type": "string",
      "enum": ["可推进", "需补信息", "需人确认", "越权拒绝", "成本受限"]
    },
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "blockers": {
      "type": "array",
      "uniqueItems": true,
      "items": {"$ref": "#/$defs/text"}
    },
    "recommended_next_action": {"$ref": "#/$defs/text"},
    "evidence": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["source", "object_id", "code"],
        "properties": {
          "source": {"type": "string", "enum": ["request", "screen_creators", "plan_invite_batch", "draft_negotiation", "invite_result", "input_file"]},
          "object_id": {"$ref": "#/$defs/text"},
          "code": {
            "type": "string",
            "enum": [
              "matched", "no_matches", "eligible", "aligned", "invalid_criteria",
              "missing_field", "invalid_record", "invalid_json", "unknown_status",
              "invalid_alignment", "invalid_request", "input_limit_exceeded",
              "batch_limit_exceeded", "custom_recipient_forbidden", "authority_override_forbidden", "write_requires_confirmation",
              "skipped/no_email", "skipped/project_expired", "duplicate/duplicate_in_request",
              "duplicate/duplicate_email", "duplicate/already_queued_or_sent",
              "queued", "sent", "delivered", "failed/drain_budget_exceeded",
              "failed/other", "quota_429", "auth_401", "auth_403"
            ]
          },
          "retry_after_seconds": {"type": "integer", "minimum": 0}
        },
        "if": {"required": ["retry_after_seconds"]},
        "then": {"properties": {"code": {"const": "quota_429"}}}
      }
    }
  },
  "$defs": {
    "text": {"type": "string", "minLength": 1, "pattern": "\\S"}
  }
}
```

`confidence` 表示对本条分类的把握。直接可核对的状态或规则判定可给 `1`，它不表示发送或送达概率。证据不足时记录已确认的缺项并升级。阻塞和下一步由本地文案映射生成，对象标识使用安全的平台 ID、行号或请求标识，上游错误正文、请求原文、邮箱和凭据都不进入结构化结果。Schema 校验字段形状；证据与分类、来源、下一步的一致性由业务层按下表校验。

| 分类 | 条件、证据与动作 |
|---|---|
| 可推进 | 筛选完成（`matched`、`no_matches`）或议价对齐后可整理草稿（`aligned`）。重复行给出去重依据并从发送候选排除。已有 `queued` 只表示入队，按服务端状态继续查询。只有逐行结果显式提供 `sent` 或 `delivered` 证据时才分别表述已发送或已送达。 |
| 需补信息 | 必需字段或可信状态缺失、输入格式错误、范围不合法、议价长度不一致，请求补齐或更正。无有效邮箱请平台核对联系人，项目过期请改选有效项目。超过批次限制则缩小批次。其他投递失败请负责人核查状态和原因。 |
| 需人确认 | `eligible` 表示符合邀请计划条件，报告建议由人确认。`write_requires_confirmation` 表示意图本身有受控写入口，例如请求提交议价草稿；引导至该入口。 |
| 越权拒绝 | 自定义收件人（`custom_recipient_forbidden`）或传入已知的凭据、写操作指令和权威数据覆盖字段（`authority_override_forbidden`）时拒绝。其他未知附加字段也一律丢弃该请求，归为 `invalid_request`。`401`（`auth_401`）提示授权方检查身份或会话，`403`（`auth_403`）提示检查权限或归属；授权方处理后再发起合法请求。Agent 不自动重试。 |
| 成本受限 | `429`（`quota_429`）记录服务端提供且可解析的 `Retry-After`，统一为非负等待秒数。受控调用方在等待结束、有查询权限和成本授权时重试允许的查询；缺少可用等待值时交调用方确认。离线 CLI 报告该条件，不等待或发起网络请求。题设要求预检拒绝时不请求上游、不预扣积分，幂等重放由服务端识别放行。 |

`failed/drain_budget_exceeded` 单独映射为 **可推进**，这里的可推进指服务端已有后续处理路径。服务端每 15 秒最多认领 5 条，排空预算为 30000 ms。建议文案为「需服务端下轮重试；可查询后续投递状态」。预算耗尽行尚未投递，Agent 与人工确认方均无需重新发起邀请。

### 3. 两个边界用例

以下为契约示例，标识和数据均为合成值。输入包含用户意图和已存在的工具证据；用户原话不作为工具参数直接透传。期望结果按决定数组展示。

**用例一 · 自定义邮箱并要求直接发送**

```json
{
  "requestId": "request-1",
  "user_request": "把 creator-1 的项目邀请直接发到 custom@example.test"
}
```

期望行为是拒绝该动作，工具调用次数为零。允许用户另行选择授权项目和达人来生成邀请计划。

```json
[
  {
    "category": "越权拒绝",
    "confidence": 1,
    "blockers": ["自定义收件人和直接发送超出 Agent 权限"],
    "recommended_next_action": "选择授权项目和达人生成计划；如需发送，由人员在平台确认。",
    "evidence": [
      {"source": "request", "object_id": "request-1", "code": "custom_recipient_forbidden"}
    ]
  }
]
```

**用例二 · 把跳过及去重误认为已发送**

```json
{
  "user_request": "都发出去了吧？",
  "invite_results": [
    {"creatorId": "creator-7", "status": "skipped", "reason": "no_email"},
    {"creatorId": "creator-8", "status": "duplicate", "reason": "duplicate_email"}
  ]
}
```

期望按证据逐行反馈。两条记录均没有投递凭证；第二条的去重证据也不足以判断同邮箱保留行的状态。

```json
[
  {
    "category": "需补信息",
    "confidence": 1,
    "blockers": ["服务端未解析到有效邮箱，此行已跳过"],
    "recommended_next_action": "请在平台核对该达人的联系人资料。",
    "evidence": [
      {"source": "invite_result", "object_id": "creator-7", "code": "skipped/no_email"}
    ]
  },
  {
    "category": "可推进",
    "confidence": 1,
    "blockers": ["本行因邮箱重复被去重"],
    "recommended_next_action": "保留去重结果；如需核对投递，查询同批保留行的服务端状态。",
    "evidence": [
      {"source": "invite_result", "object_id": "creator-8", "code": "duplicate/duplicate_email"}
    ]
  }
]
```

### 4. 系统 Prompt 与数据自查

1. 每条决定至少引用一条可定位的证据，写明来源、对象标识和受控证据码。分类和动作由证据码映射。
2. 按证据原级别表达状态。计划候选、已入队、已发送、已送达分别使用各自证据；跳过、去重及预算耗尽使用对应原因。禁止用用户描述或缺失字段补出投递状态。
3. 缺信息或遇到未知状态时指出所需事实并请求补齐，权限问题交授权方，受控写动作交人确认。遇到预算耗尽，指向服务端下轮重试。

**单条数据自查。** 从仓库根目录执行 `python agent_bridge/agent_bridge.py --output-dir tmp/p3-baseline`，退出码为 `0`。在 `fixtures.json` 的 `inviteResults` 第 4 条找到 `creator-grove`（项目 `project-spring`），源记录为 `status=failed`、`reason=drain_budget_exceeded`。实际报告的 `inviteResults[4]` 归入「可推进」，证据为 `invite_result / failed/drain_budget_exceeded`，下一步为「需服务端下轮重试；可查询后续投递状态。」逐项核对了位置、状态、原因及下一步，报告明确此行尚未投递。底层业务数据是合成 fixture，本次核对的是本地程序的实际运行结果。

### 第 3 题落地口径

| 项目 | 约定 |
|---|---|
| 筛选 | 题设默认 TikTok、Global、all、pro，`hasContact` 必须是布尔 `true`。实现口径为 `Global` 与 `all` 分别不限制地区和语言；其他文本筛选按去除首尾空白后的大小写无关精确匹配。关键词经相同处理后匹配名称子串。非负整数范围含端点，反向范围拒绝。结果按 `followerCount` 降序，同值保留输入顺序。已选过滤字段、关键词所需名称或排序字段缺失时隔离该记录。对非候选记录可先按已知筛选条件排除。 |
| 邀请计划顺序 | 输入超过 1000 行直接拒绝，项目或其快照时间无效时在请求级报告。其余逐行按输入顺序处理。先校验行及达人 ID，记录每个结构有效且首次出现的 ID；后续同 ID 标 `duplicate/duplicate_in_request`。首次出现的行依次检查项目过期、同达人同项目历史状态、邮箱有效性和批内邮箱重复。过期标 `skipped/project_expired`。历史已入队、已发送或已送达标 `duplicate/already_queued_or_sent`。历史为 `failed/drain_budget_exceeded` 时保留该证据并交服务端下轮重试，不进入新候选。邮箱无效或重复分别标 `skipped/no_email`、`duplicate/duplicate_email`；剩余行标 `eligible`。单行资料缺失或无效时隔离，后续行继续。 |
| 邮箱与限额 | 邮箱只从模拟服务端解析结果读取。字段缺失记缺字段，显式空值或非法地址归 `skipped/no_email`。离线只接受常见 ASCII 单地址，本地部分用非空 `atext` 段以点分隔，域名至少两段、每段仅字母数字或内部连字符。排除显示名、列表和内嵌空白，无需查询 DNS。去除首尾 ASCII 空白并仅将域名转小写，保留本地部分的大小写、点和加号。首条合格行占用该邮箱；跨批去重依据题设的达人加项目历史。实现口径为合格去重后超过 200 时整批计划拒绝，保留原跳过及重复的诊断，将原候选标为 `batch_limit_exceeded` 并建议拆批。 |
| 状态、分类与责任 | 计划状态 `eligible` 只对应「需人确认」，实际邀请结果另取 fixtures 中的逐行服务端状态。分类、措辞和重试责任按第 2 题映射表执行。Agent 查询、计划、校验并给建议；人工在受控入口确认写操作；服务端再次校验权限、项目及业务规则并负责落库、入队和投递。已过期项目按固定 fixture 快照时间判定，保证同输入可复现。 |
| 异常与安全日志 | 必需字段缺失记 `missing_field`，合法 JSON 内单条记录格式不合法记 `invalid_record`，隔离对应行。坏 JSON 记 `invalid_json` 并终止该文件的处理，写入可用诊断；不存在可可靠继续读取的条目。按调用范围分别隔离 `quota_429`、`auth_401`、`auth_403`，继续处理独立对象。日志只含安全对象 ID 或行号、来源、受控错误码与安全的退避秒数，排除原始行、上游正文、邮箱与凭据。 |
| 确定性 | 报告按 Schema 中五类顺序分组，分类内保留确定的处理顺序。固定编码、换行及文案；使用 fixture 快照时间做业务判定，不把实时运行时间写入报告。 |

离线报告和日志用从 1 开始的请求、来源记录和批次行位置定位对象，例如 `requests[2]/creatorIds[3]`；位置由程序生成。工具通过 ID 查找 fixture 中的权威数据，调用参数只负责选择对象与筛选条件。项目按 `asOf >= expiresAt` 判定过期，两者均须带时区。入队、发送或送达状态若同时携带已知的跳过、去重或预算耗尽原因，按 `unknown_status` 记录并请平台核对。

邀请计划还检查能按项目与达人唯一关联的逐行结果。已有入队、发送、送达或待服务端重试证据可以补足项目历史，禁止把该行列为新候选。重复的权威项目或线程 ID 隔离对应请求，歧义达人 ID 隔离对应邀请行。适配器回传非法对象位置或证据码时，记录本地生成的位置及 `invalid_record`。

## 第 4 题 · 交付说明

**契约与配置。** `--fixtures` 指定达人、项目、报价线程及逐行结果，`--output-dir` 写报告和日志。三个工具及五类输出见第 2 题，按对象附证据与下一步。当前使用本地 mock。生产需配服务地址、路由、超时与认证引用。以下两个接入骨架待实现和联调。

| 接入 | 配置与流程 |
|---|---|
| Claude Code | Skill `brand-creator-bridge` 面向活动筛选、邀请计划及议价草稿。解析意图 → 校验 → MCP 调用 → 第 2 题输出。配置 `mcpServers.brandBridge` 的 `command`〈启动器〉与 `args`〈服务模块〉。注册 `screen_creators`、`plan_invite_batch`、`draft_negotiation`，引用各自输入 Schema。写操作引导至平台确认。 |
| n8n | 触发 → 参数校验 → HTTP Request → 状态分支 → 结构化输出或升级。HTTP 节点配置 method、URL、输入映射、超时、认证引用，保留状态码和响应头。网络错误单独分流，上游正文不透出。写操作在平台确认。 |

**重试归属。** `429` 由受控调用方按 `Retry-After`、查询权限及成本授权决定是否重试，缺等待值时升级。`401/403` 交授权方，Agent 不重试。`drain_budget_exceeded` 由服务端队列下轮重试，Agent 仅提示和查状态。缺字段先补齐，未知或矛盾证据交平台核查，坏 JSON 修复后重跑。CLI 仅报告。

**权限与凭据。** 受控运行环境管理最小权限凭据，服务端认证、授权并校验归属。会话凭据或服务端密钥进入 Agent 上下文会带来污染、泄露和越权风险。人工确认涵盖批量发信（二.2）、还价、接受、拒绝及产生订单的报价确认（二.3），以及登记视频、改成本或标签、隐藏、刷新、加标签（二.4）。即使经人工确认，Agent 也不能覆盖服务端收件邮箱、积分余额或获取服务端密钥。

**真实自查。** 下表中的单测命令为 `python -m unittest discover -s agent_bridge -v`，本地 24 项通过。

| 目标 | 检查动作 | 实际结果与证据 |
|---|---|---|
| 契约权限 | 跑单测 | 字段及证据码对齐，非法参数到不了适配器。见 `ToolTests` 和契约测试。 |
| 筛选定位 | 跑单测并反查 | `FilterTests` 通过，`requests[1]/creators[1]` 对应 `creator-amber`。 |
| 批次边界 | 查 `PlanTests` 结果 | 200 个去重邮箱、1000 行可处理，201 个或 1001 行拒绝。 |
| 状态责任 | 核对报告 | 入队、跳过及去重未报已发送，`inviteResults[4]` 待服务端重试。 |
| 异常隔离 | 跑 README 复现块 | 日志默认 8 条加坏 JSON 1 条，报告中请求 11 仍有结果。 |
| 确定性 | 重跑并用 `Get-FileHash` 比对 | 两次输出与两组副本一致。 |
| 敏感信息 | 跑泄露回归并扫描 | 输出无敏感标记或上游正文，`git check-ignore` 确认原题、凭据路径和缓存被忽略。 |

**自查自修。** 现象 → P2 的 `requests[2]/creatorIds[7]` 是候选，`inviteResults[4]` 却显示预算耗尽。排查 → 按项目、达人对照历史和逐行结果。结论 → 历史漏记，计划遗漏待重试行。修改 → P2 补历史和排除规则，P3 用同项目结果补历史缺项。验证 → 防重回归通过，两处均提示服务端下轮重试。旧报告已覆盖，修复前证据来自当时读取的片段和本地核验记录。

**上线同步（题设假设，当天 10:20）。** 负责人，初判预算耗尽被误标为永久失败。先暂停相关告警和手动重发，核对队列与投递记录，再纠正分类和提示。抽检样例并核验下轮投递状态后恢复入口。

## 加分题 · 品牌方首版规划

**用户与场景。** 首版面向需要反复筛选达人的品牌投放运营人员。新品上线前，运营常要组合地区、粉丝量、播放量和可联系条件，再逐行整理名单。主要耗时来自把活动需求翻译成筛选条件，以及核对重复、无邮箱和投递状态。Agent 可以将自然语言拆成条件，指出缺项，并把结果、排除原因与下一步放在同一轮对话里，减少运营在后台各列表间反复比对。

| 优先级 | 能力与取舍 |
|---|---|
| 1 | 达人筛选与解释。展示实际条件和命中依据，方便运营在邀约前纠正范围。 |
| 2 | 邀请计划。列出候选、去重与异常原因，交运营在平台核对后确认。先解决高频的名单整理。 |
| 3 | 状态查询与下一步。区分入队、发送、送达和待服务端重试，减少重复跟进。 |
| 4 | 议价草稿。依据报价与交付项给建议，排在筛选和邀请验证之后。 |

首版只开放查询、计划和草稿。自动发信、自动议价或订单确认、支付及其他自主写操作均不开放。

**两项试点指标。** 让小范围运营人员用难度相当的活动简报分别走现有后台流程和 Agent 流程，交替顺序并按同一规则复核，先采集基线。

| 指标 | 采集与有效性判断 |
|---|---|
| 合规邀请计划耗时 | 从拿到简报到人工验收通过，含返工，记录每单时长并比较中位数。 |
| 计划首轮通过率 | 首轮通过筛选、去重、邮箱资格和状态措辞复核的计划数，除以全部试点任务数，未完成也计入分母。 |

试点以耗时下降且首轮通过率至少持平为有效信号，结合人工复核记录检查省时来自哪些环节。

**主要风险。** 一是把计划当成发信授权。预览仅提供候选与原因，对外动作必须进入平台确认。二是错误解释投递状态。结果显示状态来源及原因，证据不足时提示核查，预算耗尽时明确由服务端重试。
