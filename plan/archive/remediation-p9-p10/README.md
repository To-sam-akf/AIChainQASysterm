# p9/p10 SSE 调度与一致快照

本轮为离线机制和本机 HTTP 验证，不执行研究图、付费模型、embedding 或真实数据库。Web 的研究进度仍以会话 JSON 为唯一权威，工作线程和连接摘要不是恢复缓存。历史实验目录与输入清单不修改。

顺序为当前源码基线 → p9（仅调度）→ p10（锁外恢复视图与增量投影）。每阶段冻结独立源码/配置，使用原 P3 前 8 片、真实 sink/fsync、独立生产线程与相同 B/C 调度；每阶段 8 预热、24 正式短轮。正式性能不与测试或其他重放并行；静态阅读与编辑在冻结副本之外进行。短重放不证明完整 1811 片长研究排空或投研质量。

## 运行与配置

`.env.example` 给出全部 `AIKA_SSE_*` 参数。默认 2 个工作线程、4 个物理排队项、8 条连接；每连接最多一个在途 capture。排队取消不提前释放物理队列，运行任务直到真实退出才释放线程。心跳 1 秒、补读 100ms、单次等待 30 秒、Retry-After 1 秒。配置启动生效，不参与研究配置指纹。ASGI send 本身背压期间不能保证心跳送达。

新实验根目录由本轮首次非覆盖备份建立，实际路径见 report.md。以下命令中的 ROOT 是该目录，VARIANT 是对应冻结源码名。`freeze`、`configure` 的输出必须是尚不存在的新名字；历史输出不可覆盖：

```bash
.venv/bin/python plan/archive/remediation-p9-p10/bench.py freeze "$ROOT" "$VARIANT"
.venv/bin/python plan/archive/remediation-p9-p10/bench.py configure "$ROOT" "$STAGE" "$BASELINE" "$CANDIDATE"
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$ROOT/$STAGE/driver.py" drive
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$ROOT/$STAGE/analyze.py" "$RUN_DIRECTORY"
PYTHONDONTWRITEBYTECODE=1 QA_MODE=demo QA_DISABLE_POSTGRES=true \
  DATABASE_URL= TEST_DATABASE_URL= LLM_API_KEY= OPENAI_API_KEY= EMBEDDING_API_KEY= \
  .venv/bin/python plan/archive/remediation-p9-p10/probe.py "$ROOT" "$VARIANT"
```

驱动复制并派生原 p1 脚本，保留原输入/保护清单和外部调用防护；使用当前真实 TaskEventSink（250ms），不再提取 p8 之前已移走的内嵌函数。锁计时按 capture/投影操作角色归属，不把 SSE 工作线程当成保存线程。新增独立本机 `/health` 采样，原 50ms 事件循环诊断探针保持。生产路由无新增 health API。

## 验证边界与回滚

定向入口：`tests/test_sse_workers.py`、`tests/test_sse_snapshots.py`，及原研究协议、来源、未知提交、生命周期与恢复测试。新探针纳入默认 directed/fault 门槛。`init.sh check` 若被用户既有 CSV 空白问题阻断，记录失败，不改写数据或宣称通过。

资源探针使用固定单事件会话与依赖容器 stub，并用原 LocalGuard 拒绝数据库导入、模型和非指定本机 HTTP。它只证明调度与反复断连下的资源上限；真实业务来源政策由原协议测试与独立差分核验。内存上限指固定会话大小下的在途快照/任务数量有界，不是任意大小历史会话的常量字节保证。

回滚先停止准入、等待真实工作线程和研究线程退出，再关闭来源服务；不能仅取消协程或重建池。关闭功能／回退代码使用完整会话副本及兼容读取代码，只向第三个新目录恢复，不覆盖当前会话或备份。恢复只核对保存可见性和对象完整性，不把回读视作断电持久性证明。
