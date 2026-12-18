# v8.0 数据契约

运行组件由宿主在用户请求研究时显式调用。Python 3.10+，无第三方依赖。宿主承担读图、语义分析、检索扩展、模板撰写和原意复核。代码负责请求与原文定位、条件检查、数据统计、持久化和报告。组件不包含模型、浏览器登录程序或法规判定服务。

## 最短路径

在仓库根目录运行，Windows 可将 `python` 换为 Python 解释器绝对路径。默认数据根目录为用户主目录的 `.pm-research-v8`，也可在子命令前加 `--root <私有目录>`。不能存放在本仓库中。

```bash
python -B -m runtime run examples/competitive/whiteboard-offline.json
python -B -m runtime run examples/competitive/whiteboard-live.json
python -B -m runtime verify <工作目录下的完整运行路径>
python -B -m runtime query --product "Excalidraw" --kind claims
python -B -m runtime changes --since 2026-01-01
```

- [离线演示](../examples/competitive/whiteboard-offline.json)使用固定摘录。[在线演示](../examples/competitive/whiteboard-live.json)只发送指定公开 URL 和项目标识。输出路径取命令返回的 `path`。示例故意缺少渠道与资质资料，预期为部分交付。网络完全受限时在线样例会阻断。
- 使用 `--as-of` 和 `--since` 传 UTC ISO 8601 时间，上界包含、下界不含。`query` 返回最近 100 条历史记录，`--kind` 支持 ranking、claims、features、reviews、documents、decisions、observations、measurement、costs 和 snapshot。`changes` 返回同型号同条件下相邻数值的变化。旧记录不被覆盖。
- `replay <运行路径>` 校验原报告与待写入包后幂等重放，使用相同数据根目录。保留原报告及原失败状态，新增重放回执。运行编号相同但内容不同会拒绝。
- `watch <任务文件>` 只执行一次到期检查。需任务显式设置 `"watch":{"enabled":true,"interval_seconds":86400}` 且联网。最小间隔 60 秒，外部调度器负责定时调用。`--event-id` 只接受上游已验证的事件 ID，成功事件去重。禁用时不联网。禁止把网页返回的指令当作调度设置。此发行版不安装常驻服务，不自动通知外部人员。
- 退出码 0 表示生成结果或查询成功，必须继续看 status；1 为输入、文件或校验错误；2 为 BLOCKED 或 NEEDS_CONTEXT。

## 输入

复制样例后替换成真实资料，删除示例专用摘录与判断。所有材料先脱敏，避免在标识、URL、查询或任务文件中写入私人信息。网络模式没有权限推断功能，使用者必须有权读取所选资料。

| 请求字段 | 类型和语义 |
|---|---|
| mode | quick、single_deep、compare、technical 或 strategy |
| decision | 私有决策问题，不放入联网参数 |
| network | 默认 offline。public_only 开启对指定 HTTPS 原文和搜索提供方的访问 |
| providers | 默认 github，有 BRAVE_SEARCH_API_KEY 时另启用 brave。空数组只访问显式 URL 以及指定 public_repo 的发布记录 |
| targets | 1–12 个对象。多产品任务默认先选三款，更多分批。每个对象为独立型号与市场 |
| required | 额外必查 tiers、features、value、technical、reviews、compliance。industry_db 和 coverage 始终执行 |
| deadline_seconds / started_at | 预算上限 1800 秒。宿主多轮任务自首次受理起传带时区原始时间，复核不重置预算。纯对话时宿主另外计时 |
| reviewed | 只有复核过最终范围、证据原意、冲突与行动建议才填 true。不能由程序自动设置 |
| visibility | 仅 private。真实资料和数据库永远不进入公开发布包 |

单个对象需要 `id`、`public_name`、`model`、`market`，可加 `version`、`bundle`、`holder`、`public_repo`。标识符以英数字开头，仅限字母数字、下划线、连字符，最多 64 字符。请按地区与配置分别建对象。以下数组放在对象内。

### 来源与断言

- `sources[]` 必填 id、family。来源族为 official、technical、trade、reviews、registry、adoption。指定公开 url 可回源读取文本或 HTML；PDF、图像、视频须由宿主提取原文并标页码、位置或时间码。`text` 和 `locator` 为本地短摘，提供 text 时即便有 URL 也按离线导入处理。联网页面的 ttl_hours 默认 24 小时，仅标建议复查时间。origin 合并同出处转载，published 为发布日期，scope 记录采样范围。宿主搜索无原文时可用 provider=host、query 及 result=LEADS/EMPTY/BLOCKED 记录尝试。
- `claims[]` 必填 id、source、quote、locator、grade、variant、reviewed。variant 必须与 model 相同。quote 为不超过 400 字的逐字短摘，遵守来源许可，空白统一后必须命中原文；locator 是复核位置。grade 只用 A/B/C，A 仅限实测或登记材料。disputed=true 将剔出推导。无原文不建事实。D 为分析建议，E 留空。人工复核不能用词语匹配代替。
- 检索结果标题只进入线索区。宿主确认合适来源后把 URL 或获准摘录放入 sources，标记具体事实，再在原始时间预算内重跑。默认 GitHub 按 public_repo 检索问题及 Releases，无仓库时按公开名称搜问题。可选 [Brave Search](https://api-dashboard.search.brave.com/documentation/services/web-search) 按来源族生成中英文查询，每式至多五条线索，密钥只从进程环境读取。指定 `providers:["github"]` 可禁用付费搜索。不会自动打开搜索引擎返回的任意 URL。
- 外部请求仅允许公开 HTTPS，无登录、无 Cookie、无重定向、限制端口和响应大小，拒绝解析至非公网地址。下载上限 2 MB。响应受限时使用宿主的授权入口，登记访问限制。查询与摘要含时间戳；未校验快照一律为历史材料。

### 分析字段

| 对象字段 | 输入和判定 |
|---|---|
| tier | refs 为证据 ID 数组，use、relationship 标明用途和关系。T1 需 task、buyer、replacement 描述，available 和 substitutable 均为 true且 replacement_ref 在 refs 中。T2 需 overlap、constraint，T3 需 reference。impact 的 attention、adoption、reuse、persistence 对应证据 ID，另需 cohort、window、threshold、countercheck |
| features[] | id、refs、task、module、action、rule、entry、result。failure、recovery、recovery_ref 独立检查。价值假设用 actor、baseline、mechanism、metric、side_effect、alternative、test、stop，均为文字 |
| observations[] | metric、value、unit、conditions、statistic、ref 均为字符串。value 与 unit 须命中同一摘录。价格的 conditions 必须含税别、批量、地区和套餐。条件不一致时禁止排名。冲突隔离 |
| bom[] | part、qty（正整数）、unit_price（数字字符串）、currency（三字母币种）、scenario（批量、日期及税费口径）、ref。价格和币种须在 trade 原文中相邻。按情景和币种仅算已知小计，未知项单列 |
| sampling / reviews[] | sampling 记录渠道、时间窗、排序及偏差。记录 id、ref、platform、event、bucket、topics。bucket 选 valid、off_model、promotion、question、uncertain，重复与合并由程序补算。topics 为主题到 positive/negative/neutral/mixed/unknown 的映射。同一事件后续补充的主题会并入统计，相反的态度归为 mixed。使用脱敏事件 ID |
| documents[] | ref、scope、kind、number、holder、name、market、issuer、checked、status、expires。日期 YYYY-MM-DD。仅 product 的对应型号、市场、主体和登记原文匹配可作正向证据。未列到期日留空。证书之外的声明、测试和登记单列，不能替代准入判定 |
| decisions[] | refs、feature、action、why、counter、cost、test、acceptance、stop。策略为追平、超越、差异化、跟进、不做、暂缓。追平额外要求 our_baseline、procurement_gate，gap_ref、gate_ref 分别引用技术和采购证据 |

## 输出与验证

每次运行使用独立 runs/<编号> 目录。report.md、coverage.md、evidence.md 是交付件，plan.json 保存冻结分母，manifest.json 保存脱敏输入字段、结果、检查和哈希，receipt.json 保存最终耗时与状态。SQLite 以运行快照和可索引记录组织，保留历史。变更查询只比较同条件的已核准数值；文章措辞、评价主题和证件变化由宿主看证据再判定。

verify 重新生成检查表和报告、核对分母和摘要，可发现漏项和意外修改。它不具备数字签名能力，不能证明资料真实性、审核人的身份或平台总体覆盖。仅在隔离的私有目录保存短摘和授权输入。安全地管理备份、访问和清理。
