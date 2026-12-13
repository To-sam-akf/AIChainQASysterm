# P15 独立审查、兼容与回滚交接

2026-12-12，Strict。交接基线为 `415eb15`，本步在当前工作树修复独立审查发现的发布边界问题。实验根 `/home/sanmu/.codex/experiments/aika-p15-AmG8AA19`。

## 独立审查与修复

新独立审查核对发布合同、旧 attempt/generation、实时来源脱敏、通知登记/唤醒竞态、连接清理、锁与真实后台线程退出。审查记录和最终15份业务源码哈希见 [results/independent-review-v3.md](results/independent-review-v3.md)、[results/review-source-pins.txt](results/review-source-pins.txt)。

审查以真实本地图和假外部服务复现了 Store 接受调用方替换可见正文的问题。原最终成果对象及合同仍有效，但可见 answer/result.answer 可被独立替换。现由 `validate_audit_transition` 返回同次已核验的 final，Store 在写盘前核对两份可见正文与 final.answer。回归同时覆盖缺少 result.answer、伪造 partial 为 complete 的终态事件和发布中混入 answer_delta，拒绝后会话原字节保持，合法发布可继续。独立探针三例均验证拒绝发生在写盘前，正常发布独立专项2项通过，审查范围内无剩余阻断。

曾额外尝试直接比对 graph 原始 result，专项暴露了图检查点分片编码不适用该比较，已移除该误判。初次专项2失败及中间组合7失败/14错误均保留，最终发布/审计/选证组合92 passed（45.63秒）。

| Strict增量 | 既有独立审查与已处理发现 | 证据 |
| --- | --- | --- |
| P3阶段审计 | 冻结时机、隐藏元数据、gap闭包、跨候选投影、阶段链与generation绑定修复，最终无阻断 | HANDOFF的改进p3段、D-045 |
| P4/P5选证发布 | 贪心丢支持、同分稳定性、附录假覆盖、公司别名、孤立观察及伪造/漏挂gap修复 | HANDOFF的p4+p5段、D-046，当前publication专项 |
| P7/P8局部复用及错误 | 锁域身份、跨线程重入、unknown隔离、取消与存储错误优先级核对，最终无阻断 | [P7审查](../remediation-p7/results/review.json)、[P8审查](../remediation-p8/results/review.json) |
| P9/P10 SSE与快照 | 发送失败漏清连接、shutdown提交竞态修复，来源600组/投影2422组独立差分 | [审查摘要](../remediation-p9-p10/results/review-review-summary.json) |
| P11/P12通知与尾部 | flusher快照竞态、计量浅复制、跨传输重复调用、未启动线程登记修复 | [实施报告](../remediation-p11-p12/report.md)，实验根review-p11 |
| P13合并 | adapter与sink所有权、关闭取消时有效尾部、重复提交反例修复 | [P13报告](../remediation-p13/report.md)，当前尾刷/合并回归 |

P2合同及P6紧邻局部复用采用Standard，P14采用Explore，各阶段的模式与验证强度按原记录汇总。历史审查结论由本轮集成独立审查再次覆盖重点边界。

## 完整备份与兼容验证

[rollback.py](rollback.py)只接受新的输出根，完整普通复制会话目录。`restore-v3`保存旧格式1文件、原完整备份182文件、优化后带审计成果43文件的独立备份及恢复副本。核对完整研究JSON、计划、预算、receipt、manifest对象、事件和schema/runner/config身份哈希。带合同成果另解析并重算发布合同，正文与结果及最终对象一致。

旧读者为独立Git worktree `/home/sanmu/.codex/worktrees/p15-compat/AIQASYS`，提交`3b6c532`。以独立进程读取新合同副本，兼容检查返回只读，标题写入明确拒绝，启动恢复写入0，JSON和Markdown导出成功。原件、三份备份、恢复目录和旧读者副本最终字节保持。新成果也有单独完整备份，恢复历史备份没有覆盖新增成果。

当前实现依次以通知/合并 true/true、false/true、true/false、false/false启动全新进程，实际SSE重放和final正文哈希一致。检查原成果字节保持，关闭合并线程及SSE池后 running/queued/connections/threads和通知订阅/待唤醒均0。来源状态在该回放实验中显式固定为已知有效夹具，实时来源删除/不可用由协议和独立审查用例覆盖。结果见[rollback.json](results/rollback.json)。

另以本次真实任务的独立副本构造schema1/2、runner1合成旧格式投影，真实Store读取、JSON/Markdown导出成功，拒绝执行且文件字节保持，见[legacy-formats.json](results/legacy-formats.json)。这些投影用于旧合同读取兼容验证。

初期工具两次分别因旧版无source_policy_inputs及list返回摘要而失败，均在新目录修正重跑。restore-v1/v2保留，v3成功。

复现命令，`NEW_ROOT`须为尚不存在的目录。

```bash
.venv/bin/python plan/archive/remediation-p15/rollback.py NEW_ROOT \
  /home/sanmu/.codex/worktrees/p15-compat/AIQASYS \
  /home/sanmu/.codex/experiments/aika-p14-20261211T155718Z/backup \
  /home/sanmu/.codex/experiments/aika-p14-20261211T155718Z/audit-v2/audit-probe/1-current/conversations
```

回退操作顺序为停止准入，等待有效尾刷、interrupted保存及真实线程退出，完整备份当前会话和工作区并核对哈希，向新目录恢复目标备份，再用匹配合同的版本读取。旧版拒绝新合同时，保留新目录给兼容版本，读取/导出后另建任务。开关通过停机后新进程配置生效，D默认关闭，原250ms sink保留。

## 实际验证

- 默认`init.sh check`退出2，task-gate通过，六个既有data CSV空白在pytest前阻断，完整日志保留实验根check.log。
- 发布、审计与选证最终92 passed，独立重点边界11 passed，独立合法发布2 passed。集合可能重叠。
- 初始扩展435 passed/3 failed，三项TCP子进程边界超时。最终串行TCP独立11 passed（83.25秒），原超时保留，不改变20秒观察阈值。
- 前端lint/build通过，图谱chunk大于500kB告警保持。实际Chrome离线浏览器最终12 passed（31.34秒），含后端generation事件与实际reducer、真实本机HTTP及假服务路径，保留两条websockets弃用告警。
- 修复后的最终扩展定向467 passed（216.95秒），交付检查结果见[validation.json](results/validation.json)。

## 交付边界

审计、选证发布、局部读取复用、错误传播、SSE线程/锁外快照、提交通知及有效尾刷已实现，本轮验证覆盖上述离线合同。D合并保持实验性，P14的5/s拖尾候选与完整消费1.77%改善分别保留。默认check空白阻断和真实生产、冷缓存/慢磁盘/跨FS边界仍在。P16真实模型到浏览器链路另有专用配置、额度和实际结果。
