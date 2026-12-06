export const DescJarvis = () => (
  <>
    <p>
      <strong>Jarvis</strong> est un assistant vocal à héberger soi-même : je
      parle à mon téléphone comme pendant un appel, et mon PC Windows agit pour
      moi — lancer des applications, régler le son, verrouiller la machine, ou
      confier une vraie tâche (coder, gérer des fichiers, installer un logiciel)
      à un agent IA.
    </p>

    <h4>Architecture hybride</h4>
    <ul>
      <li>
        <strong>Un standardiste local</strong> : un petit modèle (Qwen3 8B via
        Ollama) qui discute instantanément, gratuitement et sans quitter la
        machine. Il ne peut appeler que des outils en liste blanche — jamais de
        shell libre.
      </li>
      <li>
        <strong>Un « cerveau » délégué</strong> : Claude Code ou Devin, via mon
        propre abonnement, prend le relais pour tout ce qui demande de
        réfléchir ou d'agir. Chaque action sensible fait l'objet d'une
        confirmation vocale.
      </li>
      <li>
        <strong>Un pont sécurisé</strong> : un service FastAPI local protégé par
        un jeton secret, n'écoutant que sur 127.0.0.1. L'accès depuis le
        téléphone passe exclusivement par Tailscale — aucun port ouvert sur
        Internet.
      </li>
      <li>
        <strong>Une interface vocale</strong> : Open WebUI installée comme une
        appli sur le téléphone, avec mode appel mains libres.
      </li>
    </ul>

    <h4>Sécurité dès la conception</h4>
    <ul>
      <li>
        Listes blanches et noires de commandes (y compris les suppressions
        récursives, le formatage, la lecture des fichiers <code>.env</code>,
        l'exposition via Funnel…), vérifiées à deux niveaux.
      </li>
      <li>
        Anti-injection : tout contenu lu par l'agent (fichiers, pages web,
        souvenirs) est traité comme une information, jamais comme un ordre.
      </li>
      <li>
        Politique d'installation des logiciels : audit de la source officielle
        et des failles connues, verdict annoncé, puis installation via winget
        uniquement après un « oui » explicite.
      </li>
      <li>
        Mémoire longue durée 100 % locale, typée (profil, préférences,
        projets), avec exclusion automatique des échanges sensibles.
      </li>
    </ul>

    <h4>Stack</h4>
    <p>
      Python / FastAPI, Ollama + Qwen3, Open WebUI, Tailscale, pycaw (contrôle
      audio Windows), pytest — une soixantaine de tests couvrant la sécurité et
      le routage des outils.
    </p>

    <p>
      <strong>
        Ce projet illustre ma capacité à concevoir et sécuriser un système
        agentique réel de bout en bout : routage entre modèles, gouvernance des
        actions, gestion des secrets et exposition réseau minimale.
      </strong>
    </p>
  </>
);
