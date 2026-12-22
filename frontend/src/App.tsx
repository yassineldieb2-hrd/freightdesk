import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useEffect } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { DecisionSheet } from './components/DecisionSheet'
import { DemoBanner } from './components/DemoBanner'
import { SimulateDialog } from './components/SimulateDialog'
import { SiteHeader } from './components/SiteHeader'
import { CustomersPage, NetworkPage, ShipmentsPage } from './pages/DataPages'
import { IncidentReview } from './pages/IncidentReview'
import { IncidentProvider } from './state/incident'

const TITLES: Record<string, string> = {
  '/incidents': 'Incident review',
  '/shipments': 'Shipments',
  '/customers': 'Customers',
  '/network': 'Network',
}

export default function App() {
  const location = useLocation()
  const reduce = useReducedMotion()

  useEffect(() => {
    document.title = `${TITLES[location.pathname] ?? 'FreightDesk'} — FreightDesk`
  }, [location.pathname])

  return (
    <IncidentProvider>
      <div className="relative flex min-h-dvh flex-col overflow-x-hidden">
        <SiteHeader />
        {/* Opacity-only crossfade: transforms here would re-anchor the fixed artwork mid-transition. */}
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={location.pathname}
            className="flex flex-1 flex-col"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1, transition: { duration: reduce ? 0.1 : 0.22, ease: [0.23, 1, 0.32, 1] } }}
            exit={{ opacity: 0, transition: { duration: reduce ? 0.08 : 0.14, ease: [0.23, 1, 0.32, 1] } }}
          >
            <Routes location={location}>
              <Route path="/" element={<Navigate to="/incidents" replace />} />
              <Route path="/incidents" element={<IncidentReview />} />
              <Route path="/shipments" element={<ShipmentsPage />} />
              <Route path="/customers" element={<CustomersPage />} />
              <Route path="/network" element={<NetworkPage />} />
              <Route path="*" element={<Navigate to="/incidents" replace />} />
            </Routes>
          </motion.div>
        </AnimatePresence>
        <DecisionSheet />
        <SimulateDialog />
        <DemoBanner />
      </div>
    </IncidentProvider>
  )
}
