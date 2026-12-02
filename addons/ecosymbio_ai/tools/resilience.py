"""Resilience du reseau d'echanges : fonctions pures, sans Odoo (testables seules).

Ancrage dans la litterature :
- Xu, Liu, Nallapaneni, Fraccascia & Chopra (2026), Reliability Engineering & System Safety 275, 112746 :
  la diversite des fournisseurs par flux et l'acces rapide a des fournisseurs de secours renforcent la resilience
  d'un reseau de symbiose ; la dependance et l'heterogeneite de dependance l'affaiblissent.
- Mollica, Nastasi & Fraccascia (2026), Business Strategy and the Environment 35(4) : la rupture d'un lien
  bilateral (desequilibre offre / demande) menace le reseau ; renforcer chaque lien compte.

Ce module rend ces notions OPERATIONNELLES pour un facilitateur, a partir des donnees de la plateforme :
- un *flux d'approvisionnement* est (receveur, matiere recue) ; un *debouche* est (fournisseur, matiere offerte) ;
- un flux est *couvert* s'il a au moins deux fournisseurs actuels ou au moins un fournisseur de secours ;
- un fournisseur de secours est un autre membre qui publie aujourd'hui une offre compatible (au sens du moteur) ;
- la simulation de defaillance est du PREMIER ORDRE et deterministe : on retire une entreprise, on mesure les
  flux perdus et la part que les secours declares pourraient absorber, dans la limite de leurs quantites.
  Pas d'effet en cascade au-dela, pas de stocks tampons, pas de delais : ce sont les limites assumees.
"""

SECURE = "secure"        # au moins deux fournisseurs (ou preneurs) actuels
BACKED = "backed"        # un seul, mais un secours existe
FRAGILE = "fragile"      # un seul, aucun secours


def concentration(values):
    """Indice de Herfindahl-Hirschman des parts (1 = un seul fournisseur, 1/n = parfaitement reparti)."""
    total = float(sum(values))
    if total <= 0:
        return None
    return sum((v / total) ** 2 for v in values)


def _status(n_current, n_backup):
    if n_current >= 2:
        return SECURE
    return BACKED if n_backup else FRAGILE


def streams(links, side):
    """Regroupe les liens par flux.

    links : liste de dicts {supplier, receiver, s_mat, n_mat, kg, co2}.
    side "in" : flux d'approvisionnement (receiver, n_mat) -> {fournisseur: kg} ;
    side "out" : debouches (supplier, s_mat) -> {preneur: kg}.
    """
    out = {}
    for link in links:
        if side == "in":
            key, other = (link["receiver"], link["n_mat"]), link["supplier"]
        else:
            key, other = (link["supplier"], link["s_mat"]), link["receiver"]
        row = out.setdefault(key, {"partners": {}, "kg": 0.0, "co2": 0.0})
        row["partners"][other] = row["partners"].get(other, 0.0) + link["kg"]
        row["kg"] += link["kg"]
        row["co2"] += link.get("co2") or 0.0
    return out


def analyse(links, backups_in, backups_out):
    """Indicateurs de resilience du reseau.

    backups_in : {(receiver, n_mat): {partenaire: capacite_kg}} ; backups_out : {(supplier, s_mat): {...}}.
    Les partenaires deja fournisseurs (ou preneurs) du flux, et l'entreprise elle-meme, sont exclus des secours.
    """
    result = {}
    for side, backups in (("in", backups_in), ("out", backups_out)):
        rows = []
        for key, row in streams(links, side).items():
            current = row["partners"]
            spare = {p: c for p, c in (backups.get(key) or {}).items() if p not in current and p != key[0] and c > 0}
            rows.append({
                "company": key[0], "material": key[1], "kg": row["kg"], "co2": row["co2"],
                "n_current": len(current), "n_backup": len(spare), "backup_kg": sum(spare.values()),
                "hhi": concentration(list(current.values())),
                "status": _status(len(current), len(spare)),
                "partners": dict(current),
            })
        rows.sort(key=lambda r: (r["status"] != FRAGILE, r["status"] != BACKED, -r["kg"]))
        total = sum(r["kg"] for r in rows)
        covered = sum(r["kg"] for r in rows if r["status"] != FRAGILE)
        result[side] = {
            "streams": rows,
            "n": len(rows),
            "single": sum(1 for r in rows if r["n_current"] == 1),
            "fragile": sum(1 for r in rows if r["status"] == FRAGILE),
            "coverage": (covered / total) if total else None,
            "avg_partners": (sum(r["n_current"] for r in rows) / len(rows)) if rows else None,
        }
    result["critical"] = criticality(result["in"]["streams"], result["out"]["streams"])
    return result


def criticality(in_rows, out_rows):
    """Masse annuelle qu'une entreprise est SEULE a assurer, sans secours : son poids de point de defaillance.

    Classement par CO2e evite en jeu (l'indicateur central de la plateforme), puis par masse : un flux lourd mais
    sans gain climatique estime (gravats, par exemple) passe apres un flux plus leger a fort impact.
    """
    score = {}
    for side, rows in (("in", in_rows), ("out", out_rows)):
        for r in rows:
            if r["status"] != FRAGILE:
                continue
            (partner,) = r["partners"].keys()
            entry = score.setdefault(partner, {"partner": partner, "kg": 0.0, "co2": 0.0, "streams": 0,
                                               "roles": [], "pairs": []})
            entry["kg"] += r["kg"]
            entry["co2"] += r["co2"]
            entry["streams"] += 1
            # seul fournisseur d'un preneur (cote "in") ou seul preneur d'un fournisseur (cote "out")
            role = "supplier" if side == "in" else "receiver"
            if role not in entry["roles"]:
                entry["roles"].append(role)
            pair = (partner, r["company"]) if side == "in" else (r["company"], partner)
            if pair not in entry["pairs"]:
                entry["pairs"].append(pair)
    return sorted(score.values(), key=lambda e: (-e["co2"], -e["kg"], e["partner"]))


def simulate(links, backups_in, backups_out, removed):
    """Retire l'entreprise `removed` et estime ce qui est perdu et ce que les secours declares absorbent.

    Allocation gloutonne, flux les plus lourds d'abord : la capacite d'un secours n'est utilisee qu'une fois
    pour une meme matiere. Les fournisseurs (ou preneurs) actuels restants ne sont PAS supposes pouvoir
    augmenter leurs volumes : on ne connait pas leur marge.
    """
    lost = []
    for side in ("in", "out"):
        for key, row in streams(links, side).items():
            company = key[0]
            if company == removed or removed not in row["partners"]:
                continue
            kg = row["partners"][removed]
            share = kg / row["kg"] if row["kg"] else 0.0
            lost.append({"side": side, "company": company, "material": key[1], "kg": kg,
                         "co2": row["co2"] * share, "key": key})
    lost.sort(key=lambda r: -r["kg"])
    used = {}
    for row in lost:
        pool = (backups_in if row["side"] == "in" else backups_out).get(row["key"]) or {}
        need = row["kg"]
        got = 0.0
        for partner, cap in sorted(pool.items(), key=lambda pc: -pc[1]):
            if partner in (removed, row["company"]):
                continue
            slot = (row["side"], partner, row["material"])
            free = cap - used.get(slot, 0.0)
            take = min(free, need - got)
            if take > 0:
                used[slot] = used.get(slot, 0.0) + take
                got += take
            if got >= need:
                break
        row["recovered_kg"] = got
        row["recovered_share"] = got / need if need else 1.0
        del row["key"]
    lost_in = [r for r in lost if r["side"] == "in"]
    lost_out = [r for r in lost if r["side"] == "out"]

    def total(rows, field):
        return sum(r[field] for r in rows)

    lost_kg = total(lost, "kg")
    recovered = total(lost, "recovered_kg")
    return {
        "removed": removed,
        "supply_lost_kg": total(lost_in, "kg"), "supply_recovered_kg": total(lost_in, "recovered_kg"),
        "outlet_lost_kg": total(lost_out, "kg"), "outlet_recovered_kg": total(lost_out, "recovered_kg"),
        "co2_at_risk": sum(r["co2"] * (1 - r["recovered_share"]) for r in lost),
        "recovery_share": (recovered / lost_kg) if lost_kg else None,
        "affected": len({r["company"] for r in lost}),
        "rows": lost,
    }
