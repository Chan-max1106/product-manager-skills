# PM Research Learning · 0.1.0

为 Product Manager Skills 8.0.0 提供可选的调研复盘与经验复用。运行时使用本地 Python 3.10 及以上版本的标准库。核心 Skill 可独立使用。

## 安装

已有原版时，使用 Codex 的 skill-installer 从本仓库安装子目录 `pm-research-learning`，与 `product-manager-skills` 平级。首次使用请确认两个目录都包含自己的 SKILL.md。仅克隆仓库不会自动注册第二个入口。

```text
请使用 $skill-installer 从 Chan-max1106/product-manager-skills 的 main 分支
安装 pm-research-learning 子目录，保留已安装的 product-manager-skills。
```

## 试用

```text
请用 $pm-research-learning 和 $product-manager-skills 规划白板 App 图片导出体验研究。
本轮不读取或保存历史经验。请区分原版的必查项与额外建议。
```

在本目录运行以下命令可检查四个领域、四个专题及无记忆规划。

```bash
python -B scripts/learning.py validate
python -B scripts/learning.py plan --no-memory --task demo --goal "白板 App 导出失败后如何恢复"
python -B -m unittest discover -s tests
python -B scripts/evaluate.py tests/evalset/pilot.json
```

## 使用边界

- 选择项目并授权后，复盘程序校验指定的 8.0 运行，归并缺口并提出候选。项目用户审核后，合适的后续任务才能调用。未批准、争议、停用或到期的内容不会参与召回。
- 默认私有库位于用户主目录下的 `.pm-learning/<scope>/learning.sqlite`。不同项目使用独立目录。勿提交个人偏好、数据库、回执或原始报告。
- 检索使用关键词和适用条件，需要核对复杂的排除要求和跨领域判断。历史经验仅作检查建议。模块不训练模型，不在后台读取会话。
- 评测模板含 20 道合成问题，未填入实际评分。首次运行显示“无法评估”符合预期。原版集成测试需安装 8.0.0。

[Skill 入口](SKILL.md) · [命令与回滚](references/commands.md) · [复盘方法](references/review.md) · [效果评估](references/evaluation.md) · [核心使用手册](https://github.com/Chan-max1106/product-manager-skills/blob/main/README.v8.zh-CN.md)
