import React from 'react'
import { loginErrorMessage } from '../lib/auth'
import Input from './ui/Input'

/**
 * Login hub — ouvre la session Django (cookie `sessionid` partagé
 * sur *.automia.org) qui déverrouille les solutions protégées par
 * le gate nginx auth_request. `?next=` doit rester un domaine automia.
 */
function nextTarget(): string {
  const query = window.location.hash.split('?')[1] ?? ''
  const next = new URLSearchParams(query).get('next') ?? ''
  try {
    const url = new URL(next)
    if (url.protocol === 'https:' && /(^|\.)automia\.org$/.test(url.hostname)) {
      return url.toString()
    }
  } catch {
    /* paramètre absent ou invalide */
  }
  return '#/perso'
}

export default function SessionLoginPage() {
  const [email, setEmail] = React.useState('')
  const [password, setPassword] = React.useState('')
  const [error, setError] = React.useState('')
  const [loading, setLoading] = React.useState(false)

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    if (!email || !password) {
      setError('Veuillez remplir tous les champs.')
      return
    }
    setLoading(true)
    try {
      const response = await fetch('/api/auth/session/login/', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      })
      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw { response: { status: response.status, data } }
      }
      window.location.href = nextTarget()
    } catch (err) {
      setError(loginErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-950 flex items-center justify-center px-4">
      <div className="card max-w-md w-full">
        <h1 className="text-2xl font-bold text-gradient text-center mb-1">Connexion</h1>
        <p className="text-center text-sm text-gray-500 dark:text-gray-400 mb-6">
          Espace AutomIA — accès aux solutions protégées
        </p>

        <form onSubmit={onSubmit} className="space-y-4" autoComplete="on">
          <Input
            id="session-login-email"
            type="email"
            label="Adresse email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
            required
          />
          <Input
            id="session-login-password"
            type="password"
            label="Mot de passe"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />

          {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}

          <button type="submit" className="btn btn-primary w-full" disabled={loading}>
            {loading ? 'Connexion…' : 'Se connecter'}
          </button>
        </form>

        <p className="mt-6 text-sm text-center text-gray-500 dark:text-gray-400">
          <a href="#/" className="text-primary dark:text-primaryLight hover:underline no-underline">
            ← Retour au portfolio
          </a>
        </p>
      </div>
    </div>
  )
}
