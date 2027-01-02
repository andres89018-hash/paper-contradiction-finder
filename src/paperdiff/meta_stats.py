"""Zero-dependency effect sizes, meta-analytic pooling and consensus meter."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import List, Tuple


def _pooled(mt: float, st: float, nt: int, mc: float, sc: float, nc: int) -> Tuple[float, float, int]:
    if nt < 2 or nc < 2:
        raise ValueError("each group needs n >= 2")
    df = nt + nc - 2
    sp = math.sqrt(((nt - 1) * st**2 + (nc - 1) * sc**2) / df)
    if sp == 0:
        raise ValueError("pooled SD is zero")
    d = (mt - mc) / sp
    se = math.sqrt((nt + nc) / (nt * nc) + d * d / (2 * (nt + nc)))
    return d, se, df


def compute_cohens_d(mean_treat: float, sd_treat: float, n_treat: int,
                     mean_ctrl: float, sd_ctrl: float, n_ctrl: int) -> Tuple[float, float]:
    d, se, _ = _pooled(mean_treat, sd_treat, n_treat, mean_ctrl, sd_ctrl, n_ctrl)
    return d, se


def compute_hedges_g(mean_treat: float, sd_treat: float, n_treat: int,
                     mean_ctrl: float, sd_ctrl: float, n_ctrl: int) -> Tuple[float, float]:
    d, se, df = _pooled(mean_treat, sd_treat, n_treat, mean_ctrl, sd_ctrl, n_ctrl)
    j = 1 - 3 / (4 * df - 1)
    return d * j, se * j


@dataclass(frozen=True)
class MetaAnalysisSummary:
    k_studies: int
    fixed_effect: float
    fixed_ci95: Tuple[float, float]
    random_effect: float
    random_ci95: Tuple[float, float]
    cochrane_q: float
    tau_squared: float
    i_squared_pct: float
    heterogeneity_level: str

    def to_dict(self) -> dict:
        return asdict(self)


def pool_effect_sizes(effects: List[Tuple[float, float]]) -> MetaAnalysisSummary:
    if not effects:
        raise ValueError("effects must not be empty")
    if any(se <= 0 for _, se in effects):
        raise ValueError("standard errors must be > 0")
    k = len(effects)
    w = [1 / se**2 for _, se in effects]
    sw = sum(w)
    fixed = sum(wi * e for wi, (e, _) in zip(w, effects)) / sw
    fse = math.sqrt(1 / sw)
    q = sum(wi * (e - fixed) ** 2 for wi, (e, _) in zip(w, effects))
    df = k - 1
    c = sw - sum(wi * wi for wi in w) / sw
    tau2 = max(0.0, (q - df) / c) if df > 0 and c > 0 else 0.0
    i2 = max(0.0, ((q - df) / q) * 100) if q > 0 else 0.0
    level = "LOW" if i2 < 25 else ("MODERATE" if i2 < 75 else "HIGH")
    wr = [1 / (se**2 + tau2) for _, se in effects]
    swr = sum(wr)
    rand = sum(wi * e for wi, (e, _) in zip(wr, effects)) / swr
    rse = math.sqrt(1 / swr)
    return MetaAnalysisSummary(
        k_studies=k,
        fixed_effect=fixed,
        fixed_ci95=(fixed - 1.96 * fse, fixed + 1.96 * fse),
        random_effect=rand,
        random_ci95=(rand - 1.96 * rse, rand + 1.96 * rse),
        cochrane_q=q,
        tau_squared=tau2,
        i_squared_pct=i2,
        heterogeneity_level=level,
    )


@dataclass(frozen=True)
class ConsensusMeter:
    topic: str
    total_papers: int
    supporting_pct: float
    null_pct: float
    contradicting_pct: float
    weighted_consensus_score: float
    verdict: str

    def to_dict(self) -> dict:
        return asdict(self)


def compute_consensus_meter(topic: str, papers: list) -> ConsensusMeter:
    sup = nul = con = 0.0
    for p in papers:
        w = max(0.0, float(getattr(p, "evidence_weight", 0.0) or 0.0))
        d = getattr(p, "effect_direction", "UNCLEAR")
        if d == "POSITIVE":
            sup += w
        elif d == "NEGATIVE":
            con += w
        elif d == "NULL":
            nul += w
    total = sup + nul + con
    n = len(papers)
    if total <= 0:
        return ConsensusMeter(topic, n, 0.0, 0.0, 0.0, 0.0, "INSUFFICIENT_EVIDENCE")
    sp, npc, cp = sup / total * 100, nul / total * 100, con / total * 100
    score = (sup - con) / total
    top = max(sp, npc, cp)
    informative = sum(
        1 for p in papers if getattr(p, "effect_direction", "UNCLEAR") in ("POSITIVE", "NEGATIVE", "NULL")
    )
    if informative < 3:
        verdict = "INSUFFICIENT_EVIDENCE"
    elif top >= 75:
        verdict = "STRONG_CONSENSUS"
    elif top >= 60:
        verdict = "MODERATE_CONSENSUS"
    else:
        verdict = "CONTESTED"
    return ConsensusMeter(topic, n, sp, npc, cp, score, verdict)
