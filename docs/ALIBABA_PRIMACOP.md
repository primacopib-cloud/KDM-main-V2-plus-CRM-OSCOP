# Alibaba.com et PRIMACOP — recette et mise en service

**État initial** • Connecteur désactivé. La livraison du code ne lie aucun compte, ne publie aucun produit et ne déclenche aucun achat. La première étape est une recette en environnement isolé. Aucune action « Apply Online » n’est automatisée.

## 1. Vérifier la révision à livrer

Le projet est KDM-main-V2-plus-CRM-OSCOP. Cette contribution part du commit `12b08751f7ca513bc02ef7c35d775a0b2f5c5497` de `conflict_031026_1221`. Cette branche et `main` divergent. Le nom de branche et les écrans visibles sur le site ne suffisent pas à établir le commit effectivement déployé.

1. Relever le SHA des deux services actifs dans la plateforme d’hébergement ou les métadonnées des images. Conserver les artefacts actuels, leur configuration et une sauvegarde restaurable de MongoDB.
2. Comparer les sources du déploiement à la base de cette contribution. Si elles diffèrent, reporter seulement les changements de la PR sur une branche issue de la révision réellement servie. Contrôler les différences de schémas, de routes et de paiement. Ne pas remplacer une branche d’exploitation par la branche de décembre.
3. Construire le frontend et le serveur avec les versions et fichiers de verrouillage du projet. Démarrer en préproduction HTTPS avec une base distincte et des comptes fictifs. Lancer les tests ci-dessous. Ne jamais copier des jetons de production dans la préproduction.
4. Livrer d’abord avec `ALIBABA_ENABLED=false`. Activer ensuite chaque étape séparément après recette. Aucun changement de DNS ou de prestataire n’est nécessaire dans le code.

## 2. Configuration privée du serveur

Les noms suivants sont des variables d’environnement. Seule l’AppKey est un identifiant public. Conserver les secrets dans le coffre de l’hébergeur, hors des sources et du navigateur. Les paramètres sont chargés au démarrage des instances.

| Variable | Paramètre attendu |
|---|---|
| `ALIBABA_ENABLED` | `false` par défaut. Entrer explicitement `true` pour activer le mode choisi. |
| `ALIBABA_MODE` | `simulation`, `lecture` ou `production`. Une autre valeur désactive le module. |
| `ALIBABA_ADMIN_IDS` | Identifiants internes séparés par des virgules. Le compte doit aussi être actif et avoir le rôle SUPER_ADMIN ou OSCOP_SUPER_ADMIN. |
| `JWT_SECRET_KEY` | Secret d’authentification existant, fort et propre au service. Minimum de 32 caractères pour les accès réels. Préparer séparément toute rotation. |
| `ALIBABA_APP_KEY` | `506472` pour PRIMACOP INTERNATIONAL BUSINESS, Buyer Procurement Solution. |
| `ALIBABA_APP_SECRET` | Secret saisi directement dans le coffre par le titulaire. |
| `ALIBABA_TOKEN_KEY` | Clé Fernet indépendante, générée avec Fernet.generate_key() dans le coffre. Sauvegarder et contrôler son accès. Elle protège aussi les adresses. Prévoir un rechiffrement avant rotation. |
| `ALIBABA_PRIMACOP_VENDOR_ID` | Valeur de vendors.id du vendeur PRIMACOP approuvé. Vérifier le SIRET de référence 43323070300020 avant toute publication. |
| `ALIBABA_REDIRECT_URI` | `https://centrale.objectifscopoutremer.com/api/alibaba/callback` |
| `ALIBABA_PREVIEW_REDIRECT_URI` | En lecture uniquement, URI HTTPS stable et préenregistrée, sur un hôte distinct. Lui donner aussi la même valeur dans ALIBABA_REDIRECT_URI sur cette instance. |
| `ALIBABA_SYNC_MINUTES` | 30 par défaut, de 5 à 55. Adapter le volume aux quotas constatés. |
| `ALIBABA_PUBLISH_ENABLED` | `false` par défaut. Autorise la publication manuelle en production. |
| `ALIBABA_TRANSFERS_APPROVED` | `false` tant que les flux de données vers les destinataires, les informations clients et leur protection ne sont pas validés. |
| `ALIBABA_ORDER_PERMISSION_VERIFIED` | `false` tant que les permissions et l’absence de débit automatique de la méthode de création ne sont pas établies. |
| `ALIBABA_ORDER_CREATE_ENABLED` | `false` par défaut. Le paiement en ligne du pilote et la confirmation individuelle d’achat ne s’ouvrent que si les quatre options précédentes sont vraies en production. |
| `ALIBABA_WAREHOUSE_CN` | Facultatif. Objet JSON d’entrepôt approuvé avec name, approved, contact_person, city, zip, address et telephone. Le téléphone contient country égal à 86, area et number, sous forme de chaînes. |
| `STRIPE_MODE`, `STRIPE_KDMARCHE_LIVE_KEY`, `STRIPE_KDMARCHE_ACCOUNT_ID` | Le paiement client exige le mode live, la clé dédiée et l’identifiant du compte KDMARCHÉ contrôlé côté Stripe. Aucun repli sur le compte O’SCOP. Ne pas modifier le mode global pour essayer ce module. |
| `ALIBABA_STRIPE_WEBHOOK_SECRET` | Secret du point de notification Stripe dédié au pilote, distinct des autres endpoints. |

## 3. Recette sans dépense

**Simulation** • Renseigner seulement les identifiants des administrateurs de test, activer le module et choisir le mode simulation. Ouvrir Super Admin → Alibaba PRIMACOP dans `/super-admin?tab=alibaba`. Lancer le diagnostic, sélectionner une variante parmi les cinq exemples, l’importer deux fois, vérifier le brouillon unique et compléter le titre français, la catégorie et les droits. Comparer les coûts pour 97139 Les Abymes. Tester la publication privée, la synchronisation, la suspension et les commandes fictives. Vérifier l’absence d’écriture dans les ventes, produits et paiements commerciaux.

**Lecture réelle sous autorisation du titulaire** • Déployer d’abord le callback derrière le proxy HTTPS. Conserver l’hôte, les cookies et les paramètres OAuth à destination de FastAPI. Exclure les paramètres de l’URL, cookies, signatures, corps de requête et réponses privées des journaux, outils de suivi et caches. Un GET sans paramètres à `/api/alibaba/callback` doit répondre HTTP 400, sans page React ni liaison. Le frontend et le serveur doivent utiliser la même origine pour la liaison.

Dans Alibaba.com Open Platform → App Console → Manage → Edit, remplacer l’adresse provisoire par l’URI exacte validée pour cet environnement. Vérifier le statut de l’application et ses permissions. Les captures fournies montrent le statut Test. Les groupes actifs ne garantissent pas la disponibilité de chaque opération. Ne jamais tester le droit de création en envoyant une commande.

En mode lecture, utiliser « Connecter PRIMACOP ». Le titulaire s’authentifie chez Alibaba. Comparer l’identité masquée au compte acheteur professionnel avant la première confirmation. En cas de doute, déconnecter et contrôler le compte auprès d’Alibaba. Le serveur lie le retour à l’administrateur, au navigateur et à un état éphémère à usage unique. Il conserve l’empreinte de l’acheteur. Un autre acheteur est refusé. La déconnexion locale ne remplace pas la révocation dans la console Alibaba.

Vérifier la liste internationale de cinq produits au maximum, le détail et le stock d’une variante. Essayer un identifiant si la recherche est refusée. Distinguer une liste vide, un refus de permission et un quota atteint. Essayer le fret en GP au 97139 sans coordonnées nominatives. Les autres méthodes restent non testées jusqu’à validation de leur contrat réel. Aucun paiement, achat ou affichage public dans ce mode.

## 4. Vente pilote et responsabilités

- Une commande représente une variante, une quantité fixe, une destination et un vendeur. Le parcours de livraison est indépendant du panier EXW, des promotions générales, du crédit, du paiement à réception et du paiement fractionné. Un prix remisé doit être validé via un nouveau devis. KDMARCHÉ vend, encaisse, facture et assure le SAV. PRIMACOP effectue l’achat fournisseur. O’SCOP conserve ses circuits distincts.
- Importer uniquement les fiches et images dont l’usage est autorisé. Contrôler la conformité, les produits réglementés, les documents et la traduction avant publication. Aucun traitement automatique des formalités douanières. La desserte GP exige une offre vérifiée pour le code postal indiqué. Aucun remplacement par FR.
- Les frais du lot sont en euros, le prix source dans sa devise. Le taux indique les euros pour une unité de devise source. Saisir uniquement les coûts supplémentaires réellement retenus. Un zéro est un choix explicite. Pour le groupage, isoler le premier trajet fournisseur vers la Chine dans le fret contrôlé par API. Ventiler le second trajet, la manutention et la distribution locale dans les autres postes du devis. Conserver le justificatif des deux trajets et la référence d’entrepôt. Aucune connexion à un transitaire n’est présumée. La réception en entrepôt ne vaut pas livraison finale.
- Le pilote n’accepte que des prix complets sans solde à réception. Valider taux, change, frais, délai, Incoterm et coût rendu avec les responsables compétents. La TVA de vente est distincte du coût. Prix unitaire HT arrondi au centime supérieur. Avec 32 € de coût, une majoration de 25 % donne 40 € et un taux de marque de 25 % donne 42,67 €. Devis valable 24 h. Stock à actualiser sous une heure. Aucun encaissement pour une offre périmée ou incertaine.
- L’acheteur habilité est identifié via son organisation, son abonnement, son accès KDMARCHÉ et sa zone. Il accepte la version du devis. Le serveur revérifie l’offre, le stock, le fret et le compte marchand avant de créer la session Checkout carte en EUR. Une même requête doit conserver son request_id. Le retour à la page catalogue ne prouve aucun règlement.
- Configurer le webhook marchand HTTPS `/api/alibaba/stripe-webhook` avec le corps brut et la signature Stripe. Événements attendus — `payment_intent.succeeded`, `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `charge.refunded`, `refund.created`, `charge.dispute.created`, `payment_intent.canceled`. Vérifier en environnement contrôlé les notifications, leur ordre et leurs doublons. Ne pas ouvrir les ventes si la preuve signée manque.
- Après contrôle de l’intention, de la dernière charge, du compte, du montant intégral et de la devise, le rapprochement crée un brouillon unique. La facture est à traiter manuellement par KDMARCHÉ depuis les tâches de facturation. L’ancien générateur de facture ne sait pas garantir le vendeur et les taxes de cette vente.
- Un administrateur habilité vérifie le lot, les pièces, le destinataire et la marge, recopie la référence puis confirme. Le contrôle final relit le paiement, le devis, le stock et le fret. L’appel de création peut engager PRIMACOP. Le paiement fournisseur est manuel dans Alibaba. Aucun paiement fournisseur par cette application.

## 5. Données, surveillance et retour arrière

| Collections | Fonction et reprise |
|---|---|
| primacop_oauth, primacop_controls | État OAuth, paire chiffrée, échéances et verrou de renouvellement. Suspension et génération par mode. |
| primacop_sim_products, alibaba_sim_lots | Simulation isolée des produits et achats réels. |
| primacop_products | Clé déterministe par vendeur, compte, produit et variante. Données source, texte édité, validation et dernier devis. |
| products, zone_prices, zone_stocks | Projection publiée par variante et zone. Identifiant local préfixé pac-. Stock distant sans retrait EXW. |
| orders | Instantané privé de l’offre, rôles, prix et adresses chiffrées. Le suivi client limite les données à l’organisation habilitée. |
| alibaba_stripe_proofs, alibaba_billing_tasks | Preuve unique par intention. Tâche de facturation ou de contrôle par vente. |
| alibaba_lots | Référence unique par commande dédiée, état fournisseur, référence Alibaba, colis et historique. |
| primacop_leases, primacop_history, connector_sync_events | Baux, journal privé et résumé dans le journal commun hors simulation. |

Les identifiants MongoDB assurent l’unicité des offres, des lots et des preuves. Les index complémentaires sont créés de façon additive au démarrage. Contrôler les droits de création d’index, le chiffrement des sauvegardes, la durée de conservation des données et la restauration des clés avant mise en service.

Le serveur reprend les tâches depuis MongoDB. Renouvellement contrôlé toutes les 10 minutes, paiements par lots de 25 toutes les 5 minutes, catalogue par lots de 50, suivi de 20 achats par heure. Seules les lectures transitoires sont réessayées. Contrôler le journal et les retards de traitement. Un stock trop ancien bloque l’achat même si la fiche reste visible.

**Incident** • Suspendre depuis le panneau. Le suivi et les contrôles de paiement peuvent continuer. Aucun brouillon antérieur à la suspension ne doit repartir automatiquement. Traiter manuellement les sessions Stripe déjà ouvertes et les ventes payées. Une contestation ou annulation nécessite le contrôle séparé du paiement client et de l’achat fournisseur. Gérer aussi les retours et la seconde étape de groupage avec le SAV.

**Résultat incertain** • Ne jamais renvoyer la création. Comparer la référence partenaire, le compte, la quantité et le montant dans Alibaba. Si une référence fournisseur est disponible, contrôler le suivi. Sinon rapprocher manuellement dans la console et consigner la décision avant toute nouvelle opération.

**Arrêt complet** • Suspendre d’abord, désactiver les options de création et de publication, puis désactiver le module et redémarrer les instances. Le suivi automatique et les webhooks dédiés s’arrêtent aussi. Organiser la surveillance manuelle et la reprise des événements Stripe. Si nécessaire, restaurer les artefacts précédents après retrait des offres PRIMACOP du catalogue. Conserver les historiques et ne pas supprimer les commandes.

## 6. Vérifications avant toute mise en production

Dans l’environnement de test du serveur, exécuter depuis backend après installation des dépendances du projet.

```sh
python -m pip install mongomock-motor==0.0.36 mongomock==4.3.0
python -m pytest -q tests/test_primacop*.py
```

Dans frontend, utiliser le gestionnaire du projet pour exécuter la suite React avec le filtre PrimacopPanel puis construire le paquet de production. Vérifier les parcours sur le site de recette avec les vrais rôles, une base MongoDB isolée et les paramètres du proxy.

| Cas | Contrôle de recette |
|---|---|
| T01 à T04 | Module éteint, droits d’accès, origine, retour invalide, rejeu, mauvais compte, renouvellement concurrent. |
| T05 et T06 | Droits Buyer effectifs, liste, fiche, stock, quota, import répété, texte corrigé conservé et visibilité privée. |
| T07 et T08 | GP 97139, refus, groupage incomplet, prix ou délai modifié, rupture, paliers, change et marge. |
| T09 et T10 | EXW et vendeurs tiers inchangés. Aucun achat pour les faux paiements, acomptes, doubles preuves, contestations ou remboursements. |
| T11 et T12 | Confirmation simultanée, coupure après envoi, rapprochement, deux colis, retour et protection des données privées. |
| T13 | Suspension, redémarrage, reprise contrôlée et non-régression globale du catalogue, des paniers, des factures, d’O’SCOP, de LOLODRIVE et des paiements existants. |

Les tests locaux utilisent des doubles de services. Restent à valider sur l’infrastructure cible le déploiement complet, l’accord du compte, chaque méthode Alibaba réelle, le fret, le dispositif de facturation, les notifications du marchand et les autres parcours métier. Ne pas présenter ces points comme validés par les simulations.

## Références techniques

- [Alibaba.com — Dropshipping](https://openapi.alibaba.com/doc/doc.htm#/?docId=125) et [autorisation Buyer ISV](https://openapi.alibaba.com/doc/doc.htm#/?docId=99)
- [Groupes de permissions](https://openapi.alibaba.com/doc/doc.htm#/?docId=54), [signature](https://openapi.alibaba.com/doc/doc.htm#/?docId=60) et [protocole](https://openapi.alibaba.com/doc/doc.htm#/?docId=61)
- [Liste internationale](https://openapi.alibaba.com/doc/api.htm#/api?cid=7&path=/eco/buyer/product/check&methodType=GET) et [création d’une commande](https://openapi.alibaba.com/doc/api.htm#/api?cid=8&path=/buynow/order/create&methodType=GET/POST)
- [Stripe — notifications](https://docs.stripe.com/webhooks) et [sessions Checkout](https://docs.stripe.com/api/checkout/sessions/create)
- [IETF — sécurité OAuth 2.0](https://www.rfc-editor.org/rfc/rfc9700.html) et [Douane française — importer dans un DROM](https://www.douane.gouv.fr/demarche/importer-un-bien-dans-un-drom)
