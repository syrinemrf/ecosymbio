"""Outils MCP d'EcoSymbio.

Principes (voir README) :
  * l'assistant agit pour UNE entreprise : celle de la clé d'API (jamais un paramètre d'outil) ;
  * il voit exactement ce que voit l'entreprise (identité de la contrepartie masquée avant l'accord des deux parties) ;
  * les outils qui engagent l'entreprise (publier, répondre, confirmer) sont signalés comme tels : l'assistant doit
    obtenir l'accord explicite de l'utilisateur avant de les appeler.
"""
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .client import EcoSymbioClient

INSTRUCTIONS = (
    "EcoSymbio met en relation des entreprises qui ont des surplus de matière avec celles qui en ont besoin. "
    "Tu agis pour une seule entreprise (celle de la clé d'API). L'identité de la contrepartie est masquée tant que "
    "les deux parties n'ont pas accepté : ne tente jamais de la deviner. Les actions qui engagent l'entreprise "
    "(publier une annonce, répondre à une opportunité, confirmer un échange) exigent l'accord explicite de "
    "l'utilisateur. Les scores sont des aides à la décision explicables, et les CO2 évités des estimations "
    "données avec une fourchette."
)

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
ACT = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
UPSERT = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def build_server(client=None):
    """Construit le serveur ; `client` injectable pour les tests."""
    mcp = FastMCP("ecosymbio", instructions=INSTRUCTIONS)
    holder = {"client": client}

    def api():
        if holder["client"] is None:
            holder["client"] = EcoSymbioClient()
        return holder["client"]

    @mcp.tool(annotations=READ)
    def list_materials() -> list:
        """Catalogue des matières (code, nom, catégorie, dangereuse ou non). À consulter avant de publier."""
        return api().request("GET", "/materials")

    @mcp.tool(annotations=READ)
    def list_my_listings(kind: str) -> list:
        """Annonces de l'entreprise. kind = 'surplus' (à céder) ou 'need' (besoin)."""
        return api().request("GET", "/" + _kind(kind))

    @mcp.tool(annotations=UPSERT)
    def publish_listing(kind: str, material: str, quantity: float, unit: str = "kg", external_ref: str = "",
                        date_from: str = "", date_to: str = "", recurrence: str = "none", max_disclosure: str = "2",
                        min_lot_kg: float = 0.0, unit_price: float = 0.0, max_distance_km: float = 0.0,
                        max_price_per_kg: float = 0.0, accept_hazardous: bool = False, publish: bool = True) -> dict:
        """Crée ou met à jour une annonce de l'entreprise et, par défaut, la publie (le moteur cherche alors des
        partenaires). Engage l'entreprise : demander l'accord de l'utilisateur d'abord.

        kind : 'surplus' ou 'need'. material : code du catalogue (voir list_materials). unit : 'kg' ou 't'.
        external_ref : référence de l'ERP ; la renvoyer met à jour l'annonce au lieu d'en créer une autre.
        Dates au format AAAA-MM-JJ. max_disclosure : '0' anonyme, '1' profil sectoriel, '2' identité après accord.
        min_lot_kg et unit_price ne valent que pour un surplus ; max_distance_km, max_price_per_kg et
        accept_hazardous que pour un besoin.
        """
        kind = _kind(kind)
        row = {"material": material, "quantity": quantity, "unit": unit, "recurrence": recurrence,
               "max_disclosure": max_disclosure}
        for key, value in (("external_ref", external_ref), ("date_from", date_from), ("date_to", date_to)):
            if value:
                row[key] = value
        if kind == "surplus":
            row.update(min_lot_kg=min_lot_kg, unit_price=unit_price)
        else:
            row.update(max_distance_km=max_distance_km, max_price_per_kg=max_price_per_kg,
                       accept_hazardous=accept_hazardous)
        return api().request("POST", "/" + kind, body=row, params={"publish": "1"} if publish else None)

    @mcp.tool(annotations=READ)
    def list_opportunities() -> list:
        """Opportunités d'échange proposées au moteur pour l'entreprise (score, explication, niveau de divulgation)."""
        return api().request("GET", "/opportunities")

    @mcp.tool(annotations=READ)
    def get_opportunity(match_id: int) -> dict:
        """Détail d'une opportunité : score par critère (criteria_used = critères réellement pris en compte),
        explication, CO2 évité estimé (fourchette), contrepartie (anonyme jusqu'à l'accord des deux parties)."""
        return api().request("GET", "/opportunities/%d" % match_id)

    @mcp.tool(annotations=ACT)
    def respond_to_opportunity(match_id: int, decision: str) -> dict:
        """Répond à une opportunité : 'interested' (intérêt, révèle le profil sectoriel), 'accepted' (accord ; si
        l'autre partie accepte aussi, l'identité est révélée et un échange est planifié) ou 'refused'.
        Engage l'entreprise : demander l'accord explicite de l'utilisateur d'abord."""
        if decision not in ("interested", "accepted", "refused"):
            raise ValueError("decision doit valoir interested, accepted ou refused.")
        return api().request("POST", "/opportunities/%d/respond" % match_id, body={"decision": decision})

    @mcp.tool(annotations=READ)
    def get_my_summary() -> dict:
        """Tableau de bord de mon entreprise : CO2e evite sur 12 mois (estimation), opportunites en attente,
        securite de mes approvisionnements et debouches (nombre de partenaires et de secours, jamais leur identite),
        surplus qui expirent sans preneur, position anonyme dans le reseau. Lecture seule."""
        return api().request("GET", "/me/summary")

    @mcp.tool(annotations=READ)
    def list_exchanges() -> list:
        """Échanges planifiés ou réalisés de l'entreprise, avec les confirmations des deux parties."""
        return api().request("GET", "/exchanges")

    @mcp.tool(annotations=ACT)
    def confirm_exchange(exchange_id: int) -> dict:
        """Confirme que l'échange a bien eu lieu, pour l'entreprise de la clé. Il est réalisé (et compté dans
        l'impact) quand les deux parties ont confirmé. Engage l'entreprise : demander l'accord de l'utilisateur."""
        return api().request("POST", "/exchanges/%d/confirm" % exchange_id)

    return mcp


def _kind(kind):
    if kind not in ("surplus", "need"):
        raise ValueError("kind doit valoir 'surplus' ou 'need'.")
    return kind


def main():
    build_server().run()   # transport stdio : l'assistant lance ce processus avec ECOSYMBIO_URL et ECOSYMBIO_API_KEY


if __name__ == "__main__":
    main()
