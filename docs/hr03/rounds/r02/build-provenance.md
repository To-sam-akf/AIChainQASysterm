# HR-03 r02 构建/绑定 provenance

本文件补充 r01 审查 P3-07 的可复现性缺口。r01 的 corpus/graph/vector/binding 构建命令只存在于 `docs/hr03/operation-ledger.json` 的叙述中，没有逐字 argv；r02 不重写旧记录，也不重建 160 MB 级别资产，只记录**当前可重放的只读校验**和**未来重建的边界**。

## 当前可直接重放的只读命令

```bash
cd /home/sanmu/AIQASYS-hybrid-retrieval-plan
python3 -B docs/hr03/verify.py                 # r01 结构一致性；因 r02 代码改动，最后旧 manifest 哈希检查预期失败
python3 -B docs/hr03/rounds/r02/verify_r02.py  # r02 证据/实现封存检查（应通过）
python3 -B -m unittest discover -s tests -p test_hybrid_runtime.py -v
python3 -B -m unittest discover -s tests -p test_hybrid_runtime_r02.py -v
python3 -B docs/hr03/rounds/r02/seal_vector_manifest_r02.py  # 已运行；拒绝覆盖，重复运行会失败
```

## r01 资产的当前身份

- corpus-v3：`1711` 完整页、`9` 报告、`3,370,373` 原字符；`corpus-v3.sqlite` SHA-256 `55d07285625597e35372bc4123c7f2ab53e75a2342ef6a66631b381e054ee852`。
- graph：`918` 条同页引文可定位有向边；`corpus-v3.graph.sqlite` SHA-256 `50caa4948470f882080a0b56b62947f479e7c9f882b6599cbf5cd2a21ff4beb8`。
- vectors：`1711 × 512` float32，`14897` 段；`vectors.npz` SHA-256 `f9de344d129a4ba28e47440aef36c104a4b1e883dbcf8ab885b0f5a49a755b96`。
- vector manifest r02：`docs/hr03/vector-manifest-r02.json`，在旧 manifest 上追加 `tokenizers=0.23.3`，不覆盖旧文件；源 manifest SHA-256 `fa51544cd9cf4a9e63c605b5d9b6a7d2791695d94a6480523854f0230635545f`。
- binding：`bound-v2` 的 `bound_cases_sha256`/`input_cases_sha256` 与当前文件一致；本 r02 不重建绑定。

## 未重放/未提交的构建

- 没有重新运行 `build_corpus`、`build_vectors` 或 `binding.bind`；这些会写新的大文件，且本轮没有模型/embedding 授权。旧资产原样保留。
- 没有保存 r01 的逐字构建 argv；这是遗留技术债务（P3-07 部分修复）。若要完整重建，应在新的输出路径使用 `build_corpus(root,target,data/curated_merged/relations.csv)`、`build_vectors(corpus,vectors,model-cache)` 和 `binding.bind(...)`，拒绝覆盖旧文件，并把 argv/输出哈希追加到本文件或新的构建记录。
- 运行时资产在 `docs/hr03/runtime/`，被 `.gitignore` 忽略；Git 不能恢复它们，只能依据 manifest/证据清单核对身份。
