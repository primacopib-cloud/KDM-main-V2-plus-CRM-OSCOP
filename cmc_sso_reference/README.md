# Raccordement SSO CMC → Centrale (contrat « CMC ↔ Centrale & Enchères v1 »)

Module de référence à intégrer côté **CMC** (cmc.objectifscopoutremer.com) pour boucler le SSO
avec la Centrale (centrale.objectifscopoutremer.com), protocole **cmc-centrale.v1**.

## Ce que fait déjà la Centrale (côté centrale.objectifscopoutremer.com)

- `GET /api/sso/start?issuer=...&protocol=cmc-centrale.v1&next=/chemin`
  → génère un `state` (32 octets hex), le lie au navigateur via un cookie `Secure;HttpOnly;SameSite=None`,
  et redirige (303) vers `{CMC}/centrale/connexion?state=...`.
- `POST /api/sso/callback` (formulaire `token` + `state`)
  → force HS256, vérifie tous les claims (iss/aud/purpose/sub/iat/nbf/exp/jti/state, durée ≤ 90 s),
  compare le `state` au cookie navigateur, consomme atomiquement `state` et `jti`,
  rattache via `(iss, sub)` à un compte existant, pose la session.

## Ce que doit implémenter la CMC (ce module)

| Endpoint | Rôle |
|---|---|
| `GET /centrale/connexion?state=...` | Authentifie l'utilisateur CMC (sa session), émet un code à usage unique, redirige le navigateur vers la Centrale (POST formulaire auto-submit vers `{CENTRALE_TARGET_URL}/api/sso/callback` avec `token`+`state`). |
| `POST /api/sso/start` | Broker : la Centrale demande un code à usage unique (signature HMAC). |
| `POST /api/sso/callback` | Échange le code contre le JWT HS256 d'identité (claims cmc-centrale.v1). |

## Fichier

- `sso_centrale.py` : routeur FastAPI prêt à monter (`app.include_router(sso_centrale.router)`).

## Points d'intégration à adapter côté CMC

1. **`_current_cmc_user(request)`** : remplacez le stub par l'authentification réelle CMC
   (session cookie / JWT local). Doit retourner `{'user_id','organization_id','email','full_name'}`.
2. **`CENTRALE_TARGET_URL`** : origine exacte du portail Centrale (audience `aud`).
3. **`CMC_ISSUER`** : origine exacte de la CMC (issuer `iss`).
4. **`CENTRALE_SYNC_SECRET`** : secret partagé (≥ 32 octets), **identique** à celui de la Centrale,
   fourni par variable d'environnement (jamais en clair, jamais dans les logs/URL).
5. **Stockage des codes** : le module utilise un dict en mémoire (mono-instance). En production
   multi-instance, remplacez `_codes` par Redis/DB avec TTL et consommation atomique.

## Vérifications de sécurité (déjà implémentées)

- JWT **HS256 forcé** (rejette `none`/RS*), signature HMAC-SHA256.
- Claims obligatoires validés côté Centrale : `iss`, `aud`, `purpose=centrale_sso`, `sub`,
  `user_id`, `organization_id`, `email`, `full_name`, `iat`, `nbf`, `exp`, `jti`, `state`.
- Durée du jeton ≤ 90 s, `exp`/`nbf` respectés.
- `state` comparé en temps constant au cookie navigateur ; consommé une seule fois.
- `jti` consommé une seule fois (anti-rejeu).
- Code à usage unique (TTL 90 s), consommé atomiquement.
- En-têtes `Cache-Control: no-store` + `Referrer-Policy: no-referrer` côté Centrale.
- Aucune auto-création de compte : rattachement strict via `(iss, sub)`.

## Variables d'environnement à fournir (CMC)

```
CENTRALE_TARGET_URL=https://centrale.objectifscopoutremer.com
CMC_ISSUER=https://cmc.objectifscopoutremer.com
CENTRALE_SYNC_SECRET=<secret partagé ≥ 32 octets>
```
