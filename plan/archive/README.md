# 已完成阶段归档

归档目录保存已结束阶段的原计划、报告、执行脚本和结果文件。归档不代表该阶段涉及的所有产品目标都已验证；请阅读每个阶段的报告及其边界说明。历史实验结果、失败日志和数据文件保留在原目录结构中。

## 2026 年 12 月

| 目录 | 状态与范围 | 结果入口 |
| --- | --- | --- |
| [`p0/`](p0/) | P0 会话研究核心行为按约定闭环；报告仍注明研究质量为 warn/partial，动态资料、Neo4j 与生产部署未验。 | [P12补验](p0/p12最终报告后追问补验.md) |
| [`perf-p7/`](perf-p7/) | 完成成本归因与规模探针，保留测量限制和日志。 | [README](perf-p7/README.md) |
| [`perf-p8/`](perf-p8/) | 完成正确性、断线/中止边界与发布缺陷诊断；不代表完整恢复验收。 | [README](perf-p8/README.md) |
| [`perf-p9/`](perf-p9/) | 完成P1～P8性能证据归纳；若干完整排空门槛因截尾无法判定。 | [报告](perf-p9/report.md) |
| [`reconstruct/`](reconstruct/) | P1～P21重构阶段收尾；P20真实集成仍待授权/未执行。 | [步骤状态](reconstruct/2026-12-05construct-steps.md) |
| [`remediation-p1/`](remediation-p1/) | 完成隔离、基线与实验驱动；保留配置、输入、摘要、校验和结果。 | [报告](remediation-p1/report.md) |
| [`remediation-p6/`](remediation-p6/)～[`remediation-p16/`](remediation-p16/) | 持久化、正确性、SSE、发布及实测阶段已收尾；各阶段的部分完成、性能限制和未验证项以报告为准。 | [P11/P12](remediation-p11-p12/report.md)、[P14](remediation-p14/report.md)、[P15](remediation-p15/report.md)、[P16](remediation-p16/report.md) |
| [`session-memory-and-answer-style/`](session-memory-and-answer-style/) | 会话记忆、成果按需读取与回答风格实施完成。 | [实施记录](session-memory-and-answer-style/实施记录.md) |
| [`ordinary-chat/`](ordinary-chat/) | 普通聊天 P1～P9 已离线实施验证；P10真实provider验收按用户决定未执行。 | [实施记录](ordinary-chat/实施记录.md)、[验证记录](ordinary-chat/validation.log) |
| [`long-time-research/`](long-time-research/恢复与持久化性能验证操作方案.md) | 长期研究与持久化优化阶段已收尾，用户接受部分链路未完整闭环，后续不再继续执行。P1～P9离线诊断和既有前后端改进保留；P10真实全链路未运行，改进方案p1～p16不代表全部步骤均已执行。 | [性能验证方案](long-time-research/恢复与持久化性能验证操作方案.md)、[改进方案](long-time-research/持久化性能与研究正确性改进方案.md)、[执行步骤](long-time-research/持久化性能与研究正确性改进执行步骤.md) |

归档前后都不删除结果数据。根目录索引与项目文档中的链接已同步到新位置。
