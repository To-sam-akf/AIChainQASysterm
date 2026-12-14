# 2026-12-14 Neo4j Community 权限隔离探针

目的：确认动态图只读/写凭据能否在 Neo4j 侧做服务器端角色隔离，为生产权限边界决策提供证据。全程在隔离实例进行，未接触生产数据。

环境：`/tmp/aika-graph-services-hMDAKU` 下 Neo4j Community 5.26.0，复制独立 `conf` 并启用 `dbms.security.auth_enabled=true`，监听 `bolt://127.0.0.1:57688`，独立 data/logs/run 目录；初始管理员密码通过 `neo4j-admin dbms set-initial-password` 设置，未记录在仓库。

探针命令与观察（使用官方 Python driver，连接密码仅存在于本机）：

1. 管理员连接并 `RETURN 1`：成功。
2. `CREATE USER dg_reader SET PASSWORD ...`、`CREATE USER dg_writer ...`：成功。
3. `GRANT ROLE reader TO dg_reader`：失败，`Neo.ClientError.Statement.UnsupportedAdministrationCommand`（Community 不支持角色授权）。
4. `SHOW USERS`：新建用户的 `roles` 为 `null`。
5. 以 `dg_writer` 普通会话 `CREATE (n:AIKAAuthTest {id:'w1'})`：成功。
6. 以 `dg_reader` 普通（写）会话 `CREATE (n:AIKAAuthTest {id:'by-reader-user'})`：**成功**，说明无角色的 Community 用户仍可写。
7. 以 `dg_reader` 的 `default_access_mode='READ'` 会话尝试 `CREATE`：失败，`Neo.ClientError.Statement.AccessMode`（`Writing in read access mode not allowed`）。
8. 清理测试节点、停止该实例。

结论：

- Neo4j Community 5.26 不提供可用的服务器端 RBAC；只读隔离只能依赖客户端 `READ` 访问模式、独立实例/namespace、网络与凭据分发，而不是数据库角色。
- 应用的只读查询已显式使用 `READ` 会话，但它不是数据库强制权限；若生产需要读账号无法写，应使用 Neo4j Enterprise RBAC，或为动态图查询部署独立只读实例/只读副本和网络策略。
- 本探针不代表生产账号、网络或 Enterprise 权限验收；未测试 Enterprise。

复现提示：启动第二个 auth 实例需要独立 `server.directories.run`，否则 `neo4j` 脚本会误判“已在运行”；`server.pid` 在 5.26 不是有效配置项。实例与数据目录仅用于本次探针，探针后已停止。
