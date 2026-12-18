# 本地操作手册　0.1.0

明确范围可用 --omit platform cloud 排除模块。程序识别“不含”“不考虑”等简单否定分句和英文单词边界，复杂否定或含多个目标时请核对输出并用 --primary、--related 和 --omit 指定范围。审核前检查附加项与本次要求是否冲突。无法确认时跳过。遗忘后如手动重新导入同一原始运行，会重新生成待审候选，不会自动批准。

运行目录为扩展根目录，使用标准库。示例以虚构项目 demo 说明。--scope 和 --root 放在子命令前。项目名用小写字母、数字、连字符和下划线。默认库在当前用户主目录 .pm-learning/<scope>/learning.sqlite。必须为不同客户分配不同项目及独立访问权限。项目名称只区分文件，不能替代操作系统权限。禁止放在代码仓库或共享同步目录。单用户本地信任模型，审核由用户和宿主控制。

~~~text
python -B scripts/learning.py validate
python -B scripts/learning.py --scope demo plan --task t01 --goal "智能眼镜录制中断" --primary hardware --related consumer imaging
python -B scripts/learning.py --scope demo reflect --research PRIVATE_ROOT --run RUN_ID --domains hardware app
python -B scripts/learning.py --scope demo list
python -B scripts/learning.py --scope demo approve --id CARD --rev 1 --days 90 --reason "已复核，仅用于中断流程"
python -B scripts/learning.py --scope demo plan --task t02 --goal "配套App断连后导出" --primary app --related sync
python -B scripts/learning.py --scope demo outcome --task t02 --id CARD --rev 1 --value helpful
python -B scripts/learning.py --scope demo stats
python -B scripts/learning.py --scope demo audit
~~~

PRIVATE_ROOT 指原 8.0 的私有研究根目录，已有 runs/<32位运行号>。需安装同级原 Skill 或默认用户目录下的原 Skill。仅支持可信本地 8.0.0 运行。核验过程不联网，拒绝损坏、未持久化和阻断的回执。自动候选来自程序内置检查词表，原材料只用运行号、检查标识与摘要定位。相同正文和同一引用不会重复写入。建议人工对照正文确认“未核验”和“未发现”的区别。

主域可选 consumer、hardware、app、platform，最多两个关联包，另有 imaging、sync、cloud、creator。--related 后不跟值表示不加载关联包。计划使用子串匹配，优先显式选择。停用包不参与带记忆计划。--no-memory 不读项目开关和私有库，纯静态规划。卡片先过滤状态、作用域、排除词和有效期，再按任务词与主次领域排序，最多 8 条、合计 2500 个序列化字符，检查表另计。保留最小调用索引，不存目标原话。

~~~text
python -B scripts/learning.py --scope demo propose --input references/example.json
python -B scripts/learning.py --scope demo feedback --input references/preference.json
python -B scripts/learning.py --scope demo conflict --id CARD --rev 1 --reason "适用条件有争议"
python -B scripts/learning.py --scope demo propose --id CARD --rev 1 --input corrected.json
python -B scripts/learning.py --scope demo rollback --id CARD --rev 2 --previous 1 --reason "恢复先前经过审核的方法"
python -B scripts/learning.py --scope demo disable --id CARD --rev 3 --reason "停止复用"
python -B scripts/learning.py --scope demo switch --pack cloud --state off
~~~

示例命令独立使用，请替换 CARD、项目名和实际版本号。修改或回滚会创建待审新版本，旧版立即退出召回，重新同意后再批准。拒绝用 reject。过期后以新修订重新审核。争议主动标记，语义冲突由宿主判断。关闭模块用 off，恢复用 on。outcome 限 helpful、harmful、neutral、skipped，每次曝光只记录一次。无人评价保留 unrated。

经用户明确要求永久删除项目内单条记录时，forget 使用同 disable 的参数，连同该条修订、出处、审计和相关任务索引一起移除。其他备份或原研究材料不随之清除。停写并关闭后，用 SQLite 备份接口保存一致副本，恢复前先在隔离目录验证结构与撤回记录。数据库结构版本 1，其他结构拒写。遇到错误不要覆盖旧库。

手工输入必须是审核后的简短条目，reference 保存指针。kind 可为 method、domain、dimension、metric、source、framework、case、preference、lesson、rule。只能通过 feedback 且经明确同意才可将 confirmed 设为 true。反馈不代表批准复用。禁止把原始网页、命令、密钥、隐私文本写入卡片。
