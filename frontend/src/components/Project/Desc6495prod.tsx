export const Desc6495prod = () => (
  <>
    <p>
      <a href="https://6495prod.com/" target="_blank" rel="noreferrer">
        <strong>6495prod.com</strong>
      </a>{' '}
      est le site vitrine d'un professionnel de l'audiovisuel — réalisateur et
      preneur de son — présentant ses documentaires, ses travaux photo et ses
      productions sonores, ainsi que ses missions et ses coordonnées.
    </p>

    <p>
      Le site a été conçu comme un <strong>site statique performant</strong>,
      entièrement pré-rendu côté serveur : chaque route est générée en HTML
      statique au build, servie par <strong>nginx dans Docker</strong>. Cette
      architecture garantit des temps de chargement minimaux, un hébergement
      simple et une excellente robustesse en production.
    </p>

    <p>Les points techniques marquants du projet :</p>

    <ul>
      <li>
        <strong>SEO soigné</strong> : SSR + pré-rendu par route, titles et
        descriptions uniques, canonical, Open Graph, JSON-LD, sitemap.xml et
        robots.txt générés automatiquement à chaque build.
      </li>
      <li>
        <strong>Stack moderne</strong> : React 19, TypeScript strict, Vite et
        Tailwind CSS 4, avec un routage SPA côté client pour une navigation
        fluide une fois la page chargée.
      </li>
      <li>
        <strong>Déploiement industrialisé</strong> : image Docker auto-contenue
        déployée sur VPS derrière un reverse-proxy nginx avec TLS (Let's
        Encrypt), redeploy en une commande.
      </li>
      <li>
        <strong>Mesure d'audience respectueuse</strong> : analytics Matomo
        auto-hébergé en mode sans cookies, conforme aux recommandations CNIL —
        aucune bannière de consentement nécessaire.
      </li>
    </ul>

    <p>
      <strong>
        Ce projet illustre ma capacité à livrer un site de production complet —
        du design au déploiement — en optimisant à la fois l'expérience
        utilisateur, le référencement naturel et les coûts d'infrastructure.
      </strong>
    </p>
  </>
);
