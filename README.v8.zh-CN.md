# Product Manager Skills 8.0

**竞争情报与产品深度拆解版** · [Chan-max1106 的仓库](https://github.com/Chan-max1106/product-manager-skills) · 发布标识 `8.0.0`

[持续学习扩展 0.1.0](pm-research-learning/README.md) 支持按项目复盘、审核和复用调研经验，可独立安装。

当团队考虑为在线白板增加备用导出方式时，先确认竞品支持哪些格式、用户在哪一步遇到了问题，以及替代操作能否帮助用户保存作品。分别列出公开证据、待验证的问题与第一版建议。

**从这里开始**　[原有工作流](README.zh-CN.md) · [新增工作流](knowledge/competitive-intelligence.md) · [18 份模板](templates/competitive/fieldbook.md) · [数据字段与命令](runtime/CONTRACT.md) · [变更记录](CHANGELOG.md)

## 1. 用自然语言调用

在加载了此版本的 Codex 对话中输入以下内容。替换方括号里的产品信息即可。内部资料留在本地。

```text
使用 $product-manager-skills 做单品深度拆解。
研究对象为 [厂商、型号、地区、公开链接]。
决策问题是图片保存失败后，是否应提供复制到剪贴板的选项。
请从打开白板、编辑图形、选择格式到保存图片走查一遍。
查中英文公开资料和使用反馈，区分原厂声明、用户报告和实测。
核验对应型号的认证，给出用户价值、方案代价、验证与放弃条件。
使用 v8 执行组件记录证据与覆盖，在 30 分钟内交付 Markdown。
```

| 想解决的问题 | 模式 | 可以直接说 |
|---|---|---|
| 是否值得跟踪 | quick | 把这三款产品按用途、影响力、替代关系分别分级，列出 T1 的证据。 |
| 一款产品如何工作 | single_deep | 从用户拿到设备开始，拆解每个关键动作与失败恢复。 |
| 谁更适合采购 | compare | 对照标准版和专业版，分开看固件、套餐和实测条件，附两边的证据。 |
| 技术路线及代价 | technical | 专项研究导出流程与浏览器兼容性，列出实现约束、成本和实测计划。 |
| 是否纳入下一版 | strategy | 结合使用评价和采购门槛，给出追平、超越、差异化、跟进或放弃的依据。 |

普通公司调研、原有竞品矩阵、PRD、路线图、SaaS 诊断、增长、职业辅导和 PM Sprint 保持原入口。升级前的七个知识文件和十二个通用模板原样保留。新内容在独立目录按需读取，日常产品工作不要求运行 Python。

## 2. 怎样读一份报告

| 先看什么 | 需要核对的内容 |
|---|---|
| `report.md` | 建议、主要反证、适用型号、仍缺什么、是否建议投入 |
| `evidence.md` | 每条被引用的摘录、地址、定位、出处组、时间及被剔除的原因 |
| `coverage.md` | S01–S12 记录、每款产品的必查项、失败原因、下一步 |
| `manifest.json`、`plan.json`、`receipt.json` | 冻结范围、结果、文件摘要及执行器耗时。校验失败时优先检查 checkpoint.md |
| `industry.sqlite` | 私有历史库。按产品查历次证据、来源快照和相同条件下的数值变化 |

**DONE** 表示本轮预设检查通过。**DONE_WITH_CONCERNS** 表示只有部分结论可用。**NEEDS_CONTEXT** 要求补充型号或市场。**BLOCKED** 表示没有足够依据或无法安全交付。执行有记录不等于内容得到证实。始终复查证据适用范围。

以 Excalidraw 为例，[项目说明](https://github.com/excalidraw/excalidraw/blob/69172518099dde53f96febec45971759576f4c3a/README.md#L49)列出 PNG、SVG 和剪贴板导出选项。[公开反馈 #11370](https://github.com/excalidraw/excalidraw/issues/11370)记录了一位用户尝试保存图片时遇到的问题。单条反馈无法说明总体失败率，也不能证明问题仍然存在。可以在不同浏览器中复现保存流程，再比较提供备用选项前后的任务完成率。

## 3. 安装与运行

从 GitHub 安装时使用本分支所属仓库 `Chan-max1106/product-manager-skills`。原作者的安装源对应上游发行版。只需阅读或修改代码，可在空目录执行以下命令。

```bash
git clone https://github.com/Chan-max1106/product-manager-skills.git
cd product-manager-skills
```

Codex 用户可让 `$skill-installer` 将该仓库根目录安装为 `product-manager-skills`。已有同名版本时先检查自定义修改并备份，保留单一启用版本；重新打开会话核对技能目录下的 VERSION 为 `8.0.0`。仅克隆代码不会自动启用全局 Skill。

### 运行一次可复核的演示

在包含 SKILL.md 的目录中使用 Python 3.10 或更新版本，运行组件只依赖标准库。Windows 若 `python` 指向商店别名，可改用实际解释器的完整路径。下列两种演示可任选。

```bash
python -B -m runtime run examples/competitive/whiteboard-offline.json
python -B -m runtime run examples/competitive/whiteboard-live.json
```

第一条使用预置的公开短摘。第二条从Excalidraw 公开仓库核对 README 和问题原文，并检索 Issues 与 Releases。宿主或网络不允许访问时会单列缺口。实际执行结果里的 `path` 指向本次私有目录。用该路径替换下方占位符。

```bash
python -B -m runtime verify "<path>"
python -B -m runtime query --product "Excalidraw" --kind claims
python -B -m runtime changes --since 2026-01-01
```

默认数据库在用户主目录下的 `.pm-research-v8`。可在 `-m runtime` 之后、子命令前放 `--root "自选私有目录"`。若数据库写入失败，会留下 pending.json，可用相同数据根目录执行 `replay "<path>"`。输出数据不要提交到公开仓库。

### 如何研究新产品

1. 让宿主根据目标选择模式、公开检索词和来源。用公开标识查询原厂、技术、采购、口碑、资质和行业采用资料。分开标明来源未接入、未检出和无法访问。
2. 让宿主在私有工作目录创建请求 JSON。按[字段说明](runtime/CONTRACT.md)填写可复查的原文短摘、定位及结构化分析。不要把示例的型号、摘录或 reviewed 标记套给新产品。
3. 运行后看被拒绝的证据、型号冲突、分母和时间限制。补证时沿用原任务的 started_at。每份报告需要阅读者核查关键判断。校验器检查文件、算式、字段和引用关系，无法自动判断所有语言含义。
4. 以功能卡和决策表为基础，调用原有 PRD 或路线图工作流。未经确认的结论保留在探索清单中。

## 4. 新模块的能力边界

- **分级**　消费、专业、科研、工业与医疗属于用途。行业现象级属于影响力。T1–T3 属于特定采购场景下的竞争优先级。三个结论互相独立，不能用热度推定市场份额。
- **口碑**　按事件去重和合并，按主题统计正负、混合和未知。对同一评价跨型号引用进行争议标记。用户反馈只代表获得的样本。没有全网总体就不报告全网覆盖率。
- **技术与成本**　支持功能路径、失败恢复、角色价值、技术指标、同条件对比及分币种 BOM 已知小计。未提供的采购项不会自动按零计。实物试验、拆机和报价仍需真实材料。
- **资质**　核对输入的具体文件、市场、主体、型号、原文和状态。登记库未开放自动接口时由宿主查原文或导入获准材料。匹配结果不能替代上市、临床或法律判断。
- **联网**　有宿主搜索能力时由宿主主动检索。Python 端支持指定公开 HTTPS 原文、GitHub Issues 与 Releases，可选 Brave Search 中英文发现。指定提供方可控制发送范围。API 受权限、配额和费用约束。没有额外购买或开通服务。
- **时效**　按需抓取和历史回读已实现。定时与事件使用一次性 watch 入口，由外部调度器调用，默认关闭。不会后台常驻抓取或推送。来源刷新不能消除平台发布延迟。
- **时间与隐私**　执行器预算上限 30 分钟，包含外部调研时必须由宿主传入最初开始时间。网络堵塞或资料不足时优先交付缺口。仅向外部发送公开标识和许可的地址。客户清单、私有文件、成本、凭证不应出现在查询参数或公开样本中。

## 5. 维护与测试

```bash
python -B -m unittest discover -s tests -v
bash bin/validate-release
```

自动化检查覆盖型号隔离、来源去重、证据冲突、功能与收益、样本分母、认证匹配、超时、重放、隐私、发布资产和对比条件。用例采用固定输入及模拟网络，不代表所有外部网站均可访问。发布前还要使用实际网络执行在线样例。

本版本由 Chan-max1106 的 [GitHub Fork](https://github.com/Chan-max1106/product-manager-skills) 基于 Gene Dai 的 [Product Manager Skills](https://github.com/Digidai/product-manager-skills) v0.5.4 扩展。版本号按本 Fork 约定跳至 8.0.0，保留[原项目许可 CC BY-NC-SA 4.0](LICENSE)。用于商业项目或再分发前请确认相应授权。
