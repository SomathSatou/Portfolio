import React from 'react'

interface VpsApplication {
  slug: string
  name: string
  domain: string
  url: string
  description: string
  authorized: boolean
}

const apps = [
  {
    name: 'IRL RPG',
    description: 'Suivi muscu gamifié — séances, XP, badges, classement',
    hash: '#/irlrpg',
    icon: '🏋️',
    color: 'from-irlrpgPrimary/15 to-irlrpgLight/15',
    border: 'border-irlrpgPrimary/30',
    hoverColor: 'group-hover:text-irlrpgPrimary dark:group-hover:text-irlrpgLight',
    linkColor: 'text-irlrpgPrimary dark:text-irlrpgLight',
  },
  {
    name: 'JDR — Le Monde de Lug',
    description: 'Campagnes, fiches perso, marchand, jardin alchimique',
    hash: '#/jdr',
    icon: '🎲',
    color: 'from-jdrPrimary/15 to-jdrLight/15',
    border: 'border-jdrPrimary/30',
    hoverColor: 'group-hover:text-jdrPrimary dark:group-hover:text-jdrLight',
    linkColor: 'text-jdrPrimary dark:text-jdrLight',
  },
]

export default function HubPerso() {
  const [vpsApps, setVpsApps] = React.useState<VpsApplication[] | null>(null)
  const [sessionChecked, setSessionChecked] = React.useState(false)

  React.useEffect(() => {
    fetch('/api/auth/me/', { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => setVpsApps(data?.applications ?? null))
      .catch(() => setVpsApps(null))
      .finally(() => setSessionChecked(true))
  }, [])

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-950 flex flex-col">
      {/* Header */}
      <header className="bg-white dark:bg-gray-900 border-b border-gray-200 dark:border-gray-800">
        <div className="max-w-4xl mx-auto px-4 py-6 flex items-center justify-between animate-fadeIn">
          <div>
            <h1 className="text-2xl font-bold text-gradient">Mon Espace</h1>
            <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
              Accédez à vos applications
            </p>
          </div>
          <a
            href="#/"
            className="text-sm text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 no-underline transition-colors"
          >
            ← Portfolio
          </a>
        </div>
      </header>

      {/* App cards */}
      <main className="flex-1 max-w-4xl mx-auto w-full px-4 py-10">
        <div className="mb-8 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-gray-800 dark:text-gray-100">Applications</h2>
          <a
            href="#/perso/account"
            className="text-sm text-primary dark:text-primaryLight hover:underline no-underline"
          >
            Mon compte →
          </a>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 stagger-children">
          {apps.map((app) => (
            <a
              key={app.name}
              href={app.hash}
              className={`group block rounded-xl border ${app.border} bg-gradient-to-br ${app.color} p-6 no-underline transition-all hover:shadow-xl hover:-translate-y-1 animate-slideUp`}
            >
              <div className="text-4xl mb-3 transition-transform duration-300 group-hover:scale-110 group-hover:-rotate-6">{app.icon}</div>
              <h2 className={`text-lg font-bold text-gray-800 dark:text-gray-100 ${app.hoverColor} transition-colors`}>
                {app.name}
              </h2>
              <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
                {app.description}
              </p>
              <div className={`mt-4 text-xs font-medium ${app.linkColor} opacity-0 -translate-x-1 group-hover:opacity-100 group-hover:translate-x-0 transition-all duration-300`}>
                Ouvrir →
              </div>
            </a>
          ))}
        </div>

        {/* Solutions VPS — visibles selon les autorisations du compte */}
        <div className="mt-12">
          <h2 className="text-lg font-semibold text-gray-800 dark:text-gray-100 mb-4">Solutions</h2>
          {vpsApps === null ? (
            <div className="card text-center">
              {sessionChecked ? (
                <>
                  <p className="text-sm text-gray-500 dark:text-gray-400 mb-4">
                    Connectez-vous pour voir les solutions auxquelles vous avez accès.
                  </p>
                  <a href="#/login" className="btn btn-primary no-underline">Se connecter</a>
                </>
              ) : (
                <p className="text-sm text-gray-400">Chargement…</p>
              )}
            </div>
          ) : (
            <ul className="space-y-2">
              {vpsApps.map((app) => (
                <li key={app.slug} className="card !p-4 flex items-center justify-between gap-4">
                  <div className="min-w-0">
                    <div className="font-medium text-gray-800 dark:text-gray-100 truncate">{app.name}</div>
                    <div className="text-xs text-gray-500 dark:text-gray-400 truncate">{app.description}</div>
                  </div>
                  {app.authorized ? (
                    <a href={app.url} className="shrink-0 text-sm font-medium text-accent1 no-underline hover:underline">
                      {app.domain} →
                    </a>
                  ) : (
                    <span className="shrink-0 text-xs text-gray-400 dark:text-gray-500">
                      🔒 non autorisé
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </main>
    </div>
  )
}
