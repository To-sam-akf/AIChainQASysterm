# Lightweight 重构前归档

[pre-lightweight-20261130.tar.gz](pre-lightweight-20261130.tar.gz) 保存本次修改前的12个规则、状态、入口及测试文件，包含既有未提交修改，原字节和仓库相对路径不变。SHA-256：`2b53fc9f8069772ea2eb59bf0844418df7aea86de8ac95a46626424ac513e86f`。

归档包含根 AGENTS/README、docs/QUALITY、project-tracking 的 AGENTS/HANDOFF/PROGRESS/DECISIONS/features/task_gate/init/HYBRID-RETRIEVAL-HANDOFF，以及 tests/test_task_gate。原实验目录、审查报告、失败、批准记录和哈希清单未移动或改写。

按需用 `tar -tzf docs/project-tracking/archive/pre-lightweight-20261130.tar.gz` 查看目录，用 `tar -xOzf docs/project-tracking/archive/pre-lightweight-20261130.tar.gz docs/project-tracking/HANDOFF.md` 读取旧交接。核对旧哈希可对归档成员原始字节计算，不要对持续演进的活动文件强求旧哈希，也不要重写旧 manifest。

如需浏览全部历史相对链接，请只在独立的仓库副本中按原路径解包，并保留该副本原有实验目录，链接仍按原仓库路径解析；不要解包覆盖当前工作区。归档中的旧阶段合同、WIP、白名单、复审及重复封存要求已由当前根 AGENTS 和 DECISIONS D-024 替代。
