"""Optional, local suggestions only. Never let model output run commands."""

import http.client
import json

from .core import PROFILES, clean, resource, suggestions

GENERIC = list(dict.fromkeys(r for _, rows in PROFILES for r in rows))


def propose(title, apps, model="", catalog=None):
    # Open apps stay local (rule-based fallback). Ollama only sees the title and generic PROFILES resources.
    title = clean(title)
    fallback = suggestions(title, apps)
    if not model:
        return dict(source="Règles locales", resources=fallback)
    catalog = [r for r in dict.fromkeys(catalog or GENERIC) if r in GENERIC][:120]
    try:
        conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=12)
        prompt = (
            "Choisis uniquement les ressources indispensables pour la tâche. Réponds en JSON avec une clé ids, tableau d’indices entiers. Tâche et catalogue : "
            + json.dumps([title, list(enumerate(catalog))], ensure_ascii=False)
        )
        conn.request(
            "POST",
            "/api/generate",
            json.dumps(
                dict(
                    model=model,
                    prompt=prompt,
                    stream=False,
                    format="json",
                    options={"temperature": 0},
                )
            ),
            {"Content-Type": "application/json"},
        )
        result = json.loads(conn.getresponse().read(65536))
        ids = json.loads(result["response"])["ids"]
        picked = list(
            dict.fromkeys(
                resource(catalog[i]) for i in ids if type(i) is int and 0 <= i < len(catalog)
            )
        )
        if picked:
            return dict(source="Ollama · " + model, resources=picked[:10])
    except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
        pass
    return dict(
        source="Modèle indisponible ou réponse vide. Règles locales", resources=fallback
    )
