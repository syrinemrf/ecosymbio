"""Evaluation hors ligne du critere "Precedents reels" : retrouver le secteur receveur d'un echange documente.

Protocole (leave-one-case-out, classement filtre) :
  * pour chaque echange de test (code EWC, NACE donneur, NACE receveur connus), tous les echanges du MEME CAS
    sont retires du corpus : le modele n'a jamais vu l'entreprise ni la filiere qu'il doit retrouver ;
  * on classe les secteurs receveurs (classes NACE a 4 chiffres vues dans le corpus restant) ;
  * "filtre" : les autres receveurs reels du meme dechet dans le meme cas ne comptent pas comme des erreurs ;
  * metriques Hit@k et MRR a trois granularites (classe 4 chiffres, groupe 3, division 2) ; un receveur
    absent du corpus restant est compte comme un echec (la couverture est rapportee) ;
  * egalites : rang attendu sous departage aleatoire (calcul exact) ; IC 95 % par bootstrap par cas
    (les echanges d'un meme cas ne sont pas independants).

Sorties : docs/evaluation/results.json et results.md. Aucune graine cachee : --seed (defaut 2026).
"""
import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addons" / "ecosymbio_ai"))
from tools import precedent as P  # noqa: E402

CSV = ROOT / "addons" / "ecosymbio_ai" / "data" / "precedents.csv"
KS = (1, 3, 5, 10)
LEVELS = {"classe (4 chiffres)": 4, "groupe (3)": 3, "division (2)": 2}


def tie_stats(scores, target_key):
    """(g, t) : nombre de candidats strictement meilleurs, et taille du groupe ex aequo incluant la cible."""
    target = scores[target_key]
    g = sum(1 for k, v in scores.items() if v > target + 1e-12)
    t = sum(1 for k, v in scores.items() if abs(v - target) <= 1e-12)
    return g, t


def metrics_from(g, t):
    out = {f"hit@{k}": min(1.0, max(0.0, (k - g) / t)) for k in KS}
    out["mrr"] = sum(1.0 / (g + i) for i in range(1, t + 1)) / t
    return out


def aggregate(scores, n):
    agg = {}
    for code, v in scores.items():
        key = code[:n]
        if v > agg.get(key, -1.0):
            agg[key] = v
    return agg


def baseline_scores(name, train, ewc, donor, candidates):
    pop = Counter()
    for case_recv in {(e["case"], e["receiver"]) for e in train}:
        pop[case_recv[1]] += 1
    total = max(1, len(train))
    if name == "popularite":
        return {c: pop[c] for c in candidates}
    if name in ("ewc_exact", "ewc_chapitre"):
        n = 6 if name == "ewc_exact" else 2
        cnt = Counter()
        for e in train:
            if any(code[:n] == ewc[:n] for code in e["ewc"]):
                cnt[e["receiver"]] += 1
        return {c: cnt[c] + pop[c] / (total + 1) for c in candidates}   # popularite pour departager
    raise ValueError(name)


def methods():
    """La methode principale est la premiere. Les constantes (lambda = 0.5, alpha = 1) sont fixees a priori ;
    les autres lignes sont des ablations et une etude de sensibilite, jamais une selection sur le jeu de test."""
    k = {"mode": "kernel"}
    return {
        "S_p V2 noyau (lambda=0.5, alpha=1)": P.Config(**k),
        "V2 sans lissage hierarchique": P.Config(hier_ewc=False, hier_nace=False, **k),
        "V2 sans lissage EWC": P.Config(hier_ewc=False, **k),
        "V2 sans lissage NACE": P.Config(hier_nace=False, **k),
        "V2 sans secteur donneur": P.Config(use_donor=False, **k),
        "V2 sans code EWC (secteurs seuls)": P.Config(use_ewc=False, **k),
        "V2 sans a priori (alpha=0)": P.Config(alpha=0.0, **k),
        "V2 alpha=0.5": P.Config(alpha=0.5, **k),
        "V2 alpha=2": P.Config(alpha=2.0, **k),
        "V2 alpha=4": P.Config(alpha=4.0, **k),
        "V2 lambda=0.25": P.Config(lam=0.25, **k),
        "V2 lambda=0.75": P.Config(lam=0.75, **k),
        "V1 OU bruite (premiere conception)": P.Config(),
    }


def run(seed=2026, boots=2000, csv_path=CSV):
    corpus = P.load_corpus(csv_path)
    tests = [e for e in corpus if len(e["receiver"]) == 4 and len(e["donor"]) == 4]
    cases = sorted({e["case"] for e in tests})
    names = list(methods()) + ["popularite", "ewc_exact", "ewc_chapitre"]
    per = {lvl: {m: defaultdict(list) for m in names} for lvl in LEVELS}   # lvl -> methode -> cas -> [metrics]
    covered = {lvl: 0 for lvl in LEVELS}
    for q in tests:
        train = [e for e in corpus if e["case"] != q["case"]]
        candidates = sorted({e["receiver"] for e in train if len(e["receiver"]) == 4})
        # receveurs reels du meme dechet dans le meme cas : filtres
        same = {e["receiver"] for e in corpus if e["case"] == q["case"] and e["donor"] == q["donor"]
                and set(e["ewc"]) & set(q["ewc"])} - {q["receiver"]}
        ewc = q["ewc"][0]
        raw = {}
        for m, cfg in methods().items():
            raw[m] = dict(P.rank_receivers(train, ewc, q["donor"], candidates, cfg, exclude_case=q["case"]))
        for b in ("popularite", "ewc_exact", "ewc_chapitre"):
            raw[b] = baseline_scores(b, train, ewc, q["donor"], candidates)
        for lvl, n in LEVELS.items():
            target = q["receiver"][:n]
            if not any(c[:n] == target for c in candidates):
                for m in names:
                    per[lvl][m][q["case"]].append({"hit@1": 0, "hit@3": 0, "hit@5": 0, "hit@10": 0, "mrr": 0})
                continue
            covered[lvl] += 1
            drop = {s[:n] for s in same} - {target}
            for m in names:
                agg = {k: v for k, v in aggregate(raw[m], n).items() if k not in drop}
                g, t = tie_stats(agg, target)
                per[lvl][m][q["case"]].append(metrics_from(g, t))
    rng = random.Random(seed)
    results = {"n_queries": len(tests), "n_cases": len(cases),
               "coverage": {lv: covered[lv] / len(tests) for lv in LEVELS}, "levels": {}}
    keys = [f"hit@{k}" for k in KS] + ["mrr"]
    for lvl, n in LEVELS.items():
        sums = {m: {c: {k: sum(x[k] for x in v) for k in keys} | {"n": len(v)} for c, v in per[lvl][m].items()}
                for m in names}
        n_cand = len({e["receiver"][:n] for e in corpus if len(e["receiver"]) == 4})
        rand = {f"hit@{k}": min(1.0, k / n_cand) for k in KS}
        rand["mrr"] = sum(1 / i for i in range(1, n_cand + 1)) / n_cand
        samples = [[rng.choice(cases) for _ in cases] for _ in range(boots)]

        def boot(fn):
            vals = sorted(fn(s) for s in samples)
            return vals[int(0.025 * boots)], vals[int(0.975 * boots) - 1]

        def mean(m, k, s):
            num = sum(sums[m][c][k] for c in s if c in sums[m])
            den = sum(sums[m][c]["n"] for c in s if c in sums[m])
            return num / den if den else 0.0

        table = {}
        for m in names:
            table[m] = {}
            for k in keys:
                point = mean(m, k, cases)
                lo, hi = boot(lambda s, m=m, k=k: mean(m, k, s))
                table[m][k] = {"value": point, "ci": [lo, hi]}
        best_base = max(("popularite", "ewc_exact", "ewc_chapitre"), key=lambda b: table[b]["mrr"]["value"])
        primary = names[0]
        lo, hi = boot(lambda s: mean(primary, "mrr", s) - mean(best_base, "mrr", s))
        results["levels"][lvl] = {
            "candidats": n_cand, "aleatoire": rand, "table": table, "meilleure_baseline": best_base,
            "delta_mrr_vs_baseline": {
                "value": table[primary]["mrr"]["value"] - table[best_base]["mrr"]["value"],
                "ci": [lo, hi]},
        }
    return results


def to_markdown(res):
    lines = ["# Evaluation du critere « Precedents reels »\n",
             f"{res['n_queries']} echanges de test, {res['n_cases']} cas (MAESTRI, CC BY-SA 4.0). Leave-one-case-out, "
             "classement filtre, IC 95 % par bootstrap par cas.\n"]
    for lvl, data in res["levels"].items():
        lines += [f"\n## {lvl}\n", f"{data['candidats']} secteurs candidats ; couverture des receveurs reels : "
                  f"{100 * res['coverage'][lvl]:.0f} %.\n",
                  "| Methode | Hit@1 | Hit@3 | Hit@5 | Hit@10 | MRR |", "|---|---|---|---|---|---|"]
        r = data["aleatoire"]
        lines.append("| aleatoire (analytique) | " + " | ".join(f"{r[k]:.3f}" for k in
                     ("hit@1", "hit@3", "hit@5", "hit@10", "mrr")) + " |")
        for m, row in data["table"].items():
            cells = [f"{row[k]['value']:.3f} [{row[k]['ci'][0]:.3f}, {row[k]['ci'][1]:.3f}]"
                     for k in ("hit@1", "hit@3", "hit@5", "hit@10", "mrr")]
            lines.append(f"| {m} | " + " | ".join(cells) + " |")
        d = data["delta_mrr_vs_baseline"]
        lines.append(f"\nMRR(S_p) - MRR({data['meilleure_baseline']}) = {d['value']:+.3f} "
                     f"[{d['ci'][0]:+.3f}, {d['ci'][1]:+.3f}]\n")
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--boots", type=int, default=2000)
    a = ap.parse_args()
    out = run(a.seed, a.boots)
    d = ROOT / "docs" / "evaluation"
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    (d / "results.md").write_text(to_markdown(out), encoding="utf-8")
    print(to_markdown(out))
