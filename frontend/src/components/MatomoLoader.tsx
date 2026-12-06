import { useEffect } from 'react'
import { useCookieConsentContext } from './CookieConsentContext'

declare global {
  interface Window {
    _paq?: unknown[]
  }
}

const MATOMO_SCRIPT_ID = 'matomo-script'

export default function MatomoLoader() {
  const { hasConsent } = useCookieConsentContext()
  const matomoUrl = (import.meta.env.VITE_MATOMO_URL as string | undefined)?.replace(/\/+$/, '')
  const siteId = import.meta.env.VITE_MATOMO_SITE_ID as string | undefined
  const allowed = hasConsent('analytics')

  useEffect(() => {
    if (!matomoUrl || !siteId || !allowed) return

    const _paq = (window._paq = window._paq ?? [])
    if (!document.getElementById(MATOMO_SCRIPT_ID)) {
      // disableCookies → tracking sans cookies ; discardHashTag(false) → le hash
      // porte les routes du portfolio (#/project/…) et doit rester dans l'URL
      _paq.push(
        ['disableCookies'],
        ['discardHashTag', false],
        ['enableLinkTracking'],
        ['enableHeartBeatTimer'],
        ['setTrackerUrl', `${matomoUrl}/matomo.php`],
        ['setSiteId', siteId]
      )
      const script = document.createElement('script')
      script.id = MATOMO_SCRIPT_ID
      script.async = true
      script.src = `${matomoUrl}/matomo.js`
      document.head.appendChild(script)
    }

    let lastUrl: string | undefined
    const track = () => {
      const url = window.location.href
      if (url === lastUrl) return
      if (lastUrl) _paq.push(['setReferrerUrl', lastUrl])
      _paq.push(
        ['setCustomUrl', url],
        ['setDocumentTitle', document.title],
        ['trackPageView']
      )
      lastUrl = url
    }

    track()
    window.addEventListener('hashchange', track)

    return () => {
      window.removeEventListener('hashchange', track)
      document.getElementById(MATOMO_SCRIPT_ID)?.remove()
    }
  }, [matomoUrl, siteId, allowed])

  return null
}
