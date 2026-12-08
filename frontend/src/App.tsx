import { Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import { LoginPage, RegisterPage } from './pages/Auth'
import { CategoriesPage } from './pages/Categories'
import { CreditCardsPage } from './pages/CreditCards'
import { DashboardPage } from './pages/Dashboard'
import { SettingsPage } from './pages/Settings'
import { AssistantPage } from './pages/Assistant'
import { MerchantsPage } from './pages/Merchants'
import { ReportsPage } from './pages/Reports'
import { SubscriptionsPage } from './pages/Subscriptions'
import { ReviewPage } from './pages/Review'
import { AnalyticsPage } from './pages/Analytics'
import { HelpPage } from './pages/Static'
import { TransactionsPage } from './pages/Transactions'
import { UploadPage } from './pages/Upload'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="upload" element={<UploadPage />} />
        <Route path="statements/:id" element={<ReviewPage />} />
        <Route path="transactions" element={<TransactionsPage />} />
        <Route path="cards" element={<CreditCardsPage />} />
        <Route path="categories" element={<CategoriesPage />} />
        <Route path="merchants" element={<MerchantsPage />} />
        <Route path="subscriptions" element={<SubscriptionsPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="assistant" element={<AssistantPage />} />
        <Route path="analytics" element={<AnalyticsPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="help" element={<HelpPage />} />
        <Route path="*" element={<DashboardPage />} />
      </Route>
    </Routes>
  )
}
