# SkillBench-100K

Skill 检索实验使用的固定候选库，包含 **100,000 个不同的 Skill，来自 34,820 个 GitHub 仓库**。任务是从同一个十万库中找出能共同解决用户请求的 Skill。每条 Query 的目标组合包含 2–4 个 Skill。

**快速查看**　[索引 1–50,000](skills-1.csv) · [索引 50,001–100,000](skills-2.csv) · [快照和校验值](manifest.json) · [正文重建程序](rebuild.py) · [上游固定快照](https://huggingface.co/datasets/mvaccargiu/gitskills/tree/ae4ecf2e96889dbf258c9af3a3e77e1f3ff95eb3)

公开版本采用索引加本地重建的方式。两个 CSV 各有 50,000 条，脚本会自动合并并核验原始索引。每行对应一个真实样本，保留实验顺序、来源和内容校验值。需要名称、描述及正文时，运行下方脚本从固定快照恢复。上游各仓库的逐文件许可范围尚未核完，因此这里没有直接再分发第三方正文。仓库也不含模型向量、Query、运行账本或密钥。

## 如何得到这十万条

| 处理阶段 | 保留条数 | 具体操作 |
| --- | ---: | --- |
| 原始记录 | 3,797,117 | 读取 mvaccargiu/gitskills 的 31 个 artifacts 分片，核对分片校验值，关联仓库元数据 |
| 初筛 | 595,285 | 只保留主要副本，检查路径、许可标签、文件完整性、元数据、正文及敏感内容 |
| 正文精确去重 | 560,759 | 相同规范化正文只留一条，优先选择星标数较高的来源 |
| 暂排近重复风险项 | 456,604 | 暂排 104,155 条需要进一步比对的记录 |
| 固定抽样 | 100,000 | 按种子 42 确定顺序，无放回取前十万条 |
| 其中可进入 Gold 评分 | 68,258 | 排除预先列入禁用清单的样本以及带 scripts 或 references 标记的样本 |

最后一行是十万库的子集。其余 **31,742 条仍参与检索**。可评分只表示允许进入后续质量审核，不能据此断定某条 Skill 是正确答案。未被标为 Gold 的样本也可能与任务相关。

### 初筛与去重细节

1. 仅接受安全相对路径下的 `SKILL.md`，要求 `dedup_primary` 为真。仓库许可元数据限定为 MIT、Apache-2.0、BSD-2-Clause、BSD-3-Clause、ISC、CC0-1.0。检查非空内容、上游校验标志和 Git blob SHA-1。
2. 要求 YAML 头有效，名称和描述非空。移除至多三层头部，正文保留 300–120,000 个字符，至少 25 个不同的空白分隔词项。筛掉指定占位符、疑似密钥、邮箱和部分提示注入模式。规则筛查无法保证内容安全。
3. 对正文做 Unicode NFKC、casefold 和空白合并，再以 UTF-8 计算 SHA-256，得到稳定的 Skill ID。名称与描述不参与 ID 计算。
4. 用连续五个词项构造 64 维 MinHash 签名，分为 8 段，每段 8 维。任一分桶超过 24 条时暂排整桶，其余同桶候选对若至少 48 个签名位置一致则暂排双方。这是近似筛查，不能保证完全消除近重复。
5. 对候选按 `SHA256("42:" + id)` 升序排序并取前 100,000 条。单仓上限等于样本总数，未做仓库或领域均衡。抽样单位是 Skill，收录较多 Skill 的仓库可能占更大比例。

### 和 Query 生成有什么关系

实验使用 Qwen3-Embedding-8B 生成 4,096 维向量。**两两余弦相似度低于 0.6** 只适用于后续挑选同一任务的 2–4 个 Skill，不用于十万库去重。正式批次的生成模型只接收 Skill 名称和描述作为能力依据，审核阶段可查阅正文。早期 44 条 Pilot 单独保留。

## 本地使用

推荐 Python 3.12。克隆后进入仓库根目录。只核验索引无需安装依赖，无需 API Key。

```bash
python3 rebuild.py
```

预期输出为 `Verified 100000 IDs, 68258 candidates, 34820 repos`。GitHub 网页可能无法直接预览完整 CSV，可在本地打开。

需要全文时请先确认上游数据使用条件。以下命令通过 curl 下载约 6.45 GB 的 Parquet 分片，请为分片和 SQLite 留出额外磁盘空间。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install pyarrow==25.0.1
.venv/bin/python rebuild.py --rebuild
```

已有固定版本的原始分片可用 `--rebuild --source /path/to/artifacts`。中断后执行相同命令，已提交的分片会跳过。所有重建结果保存在本地。脚本核对分片、原始文本和规范化正文校验值，不执行 Skill 内容。重建以冻结索引为准，不重新判定近重复或 Gold 资格。

在 SQLite 中查看前三个样本：

```bash
sqlite3 -header -column local/corpus.sqlite \
  'SELECT idx, name, substr(description,1,80) AS description, gold_candidate FROM skills ORDER BY idx LIMIT 3;'
```

## 索引字段

| 字段 | 含义 |
| --- | --- |
| idx | 从 0 开始的实验行号，可对齐原始向量矩阵 |
| id | 规范化正文的 SHA-256，建议用于关联检索标注 |
| repo、path | 来源仓库与文件路径。8 个路径按保守规则改用带 sha256 前缀的路径摘要，重建时自动匹配 |
| blob | Git 文件对象 ID，不是仓库提交号 |
| raw_sha256 | 含头部的源文本 SHA-256 |
| license | 上游仓库的许可标签，不等同于逐文件授权 |
| part | 固定快照中的原始分片文件名 |
| gold_candidate | 1 表示可参与 Gold 评分，0 表示仅保留在检索库 |

来源仓库可能更新或下线，复现实验请使用固定快照。第三方 Skill 的权利与署名要求归各自来源所有。
