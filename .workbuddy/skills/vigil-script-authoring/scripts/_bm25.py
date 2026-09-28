"""BM25 索引与打分（自实现 30 行）.

算法选型依据: 见 .workbuddy/skills/vigil-knowledge-curation/SKILL.md §3.4
    - 实测 jieba+BM25 召回准确度 87.5% (vs n-gram 62.5%)
    - 索引规模相对 n-gram 小 6.6 倍
    - 高频通用词由 IDF 自动衰减，无需人工干预
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Iterable, List


def build_index(docs_tokens: List[List[str]]) -> dict:
    """构建 BM25 索引.

    Args:
        docs_tokens: 每个文档已切分的 token 列表

    Returns:
        {
            "N": 文档数,
            "avg_dl": 平均文档长度,
            "doc_lens": 每个文档的 token 数,
            "idf": {term: idf_score},
            "df": {term: 出现该词的文档数},
        }
    """
    N = len(docs_tokens)
    doc_lens = [len(d) for d in docs_tokens]
    avg_dl = sum(doc_lens) / max(N, 1)

    df: Counter = Counter()
    for d in docs_tokens:
        for term in set(d):
            df[term] += 1

    idf = {
        term: math.log((N - cnt + 0.5) / (cnt + 0.5) + 1)
        for term, cnt in df.items()
    }
    return {
        "N": N,
        "avg_dl": avg_dl,
        "doc_lens": doc_lens,
        "idf": idf,
        "df": dict(df),
    }


def score(
    query_tokens: Iterable[str],
    doc_tokens: List[str],
    idf: dict,
    avg_dl: float,
    *,
    k1: float = 1.5,
    b: float = 0.75,
    stopwords: set | None = None,
) -> float:
    """对单个文档计算 BM25 分.

    Args:
        query_tokens: 查询词列表
        doc_tokens: 文档 token 列表
        idf: build_index 输出的 idf 字典
        avg_dl: 平均文档长度
        k1, b: BM25 标准参数
        stopwords: 强制忽略的词集合（即使 IDF > 0 也不计分）

    Returns:
        BM25 累积分（无上限，越高越相关）
    """
    if not doc_tokens:
        return 0.0
    tf = Counter(doc_tokens)
    dl = len(doc_tokens)
    s = 0.0
    sw = stopwords or set()
    for q in query_tokens:
        if q in sw:
            continue
        if q not in idf:
            continue
        f = tf.get(q, 0)
        if f == 0:
            continue
        s += idf[q] * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / max(avg_dl, 1)))
    return s


def pairwise_similarity(
    tokens_a: List[str],
    tokens_b: List[str],
    idf: dict,
    avg_dl: float,
) -> float:
    """对称的双向 BM25 相似度（用于同义函数聚类建议）.

    Returns:
        归一化的相似度 [0, 1]
    """
    if not tokens_a or not tokens_b:
        return 0.0
    s_ab = score(tokens_a, tokens_b, idf, avg_dl)
    s_ba = score(tokens_b, tokens_a, idf, avg_dl)
    self_a = score(tokens_a, tokens_a, idf, avg_dl) or 1.0
    self_b = score(tokens_b, tokens_b, idf, avg_dl) or 1.0
    return (s_ab / self_a + s_ba / self_b) / 2.0


if __name__ == "__main__":
    # smoke test
    docs = [
        ["popup", "dismiss", "弹窗", "关闭"],
        ["tab", "switch", "切换"],
        ["search", "poi", "搜索"],
    ]
    idx = build_index(docs)
    print("idf:", {k: round(v, 2) for k, v in idx["idf"].items()})
    s = score(["popup", "弹窗"], docs[0], idx["idf"], idx["avg_dl"])
    print(f"score(popup,弹窗 ↔ doc0) = {s:.2f}")
