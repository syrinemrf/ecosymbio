"""Client HTTP minimal (bibliotheque standard) de l'API JSON v1 d'EcoSymbio."""
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlparse

API_PATH = "/ecosymbio/api/v1"
TIMEOUT_SECONDS = 30


class EcoSymbioError(Exception):
    """Erreur renvoyée par l'API ou de configuration ; le message ne contient jamais la clé d'API."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _check_url(url):
    parsed = urlparse(url)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise EcoSymbioError("ECOSYMBIO_URL doit être en https (http n'est accepté que pour localhost).")
    if not parsed.hostname:
        raise EcoSymbioError("ECOSYMBIO_URL est invalide.")
    return url.rstrip("/")


class EcoSymbioClient:
    def __init__(self, base_url=None, api_key=None):
        base_url = base_url or os.environ.get("ECOSYMBIO_URL", "")
        api_key = api_key or os.environ.get("ECOSYMBIO_API_KEY", "")
        if not base_url or not api_key:
            raise EcoSymbioError(
                "Configuration manquante : définir ECOSYMBIO_URL et ECOSYMBIO_API_KEY "
                "(clé d'API Odoo de l'utilisateur portail : Mon compte > Sécurité > Clés d'API).")
        self.base = _check_url(base_url) + API_PATH
        self._key = api_key

    def request(self, method, path, body=None, params=None):
        url = self.base + path
        if params:
            url += "?" + "&".join("%s=%s" % (k, v) for k, v in params.items())
        headers = {"Authorization": "Bearer " + self._key, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310 (URL validée)
                return json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            if exc.code == 207:   # import partiel : le détail ligne par ligne est utile à l'appelant
                return json.loads(payload)
            try:
                message = json.loads(payload).get("error") or "erreur"
            except ValueError:
                message = "erreur"
            raise EcoSymbioError("API EcoSymbio (%s) : %s" % (exc.code, message), status=exc.code) from None
        except urllib.error.URLError as exc:
            raise EcoSymbioError("API EcoSymbio injoignable : %s" % exc.reason) from None
