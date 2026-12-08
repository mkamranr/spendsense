import { ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { PageHeader } from '../components/layout/AppLayout'

export function HelpPage() {
  const items = [
    ['Where is my data stored?', 'Only on the server running SpendSense. There are no third-party analytics, trackers or bank connections.'],
    ['Do you store my card number?', 'No. Only the last four digits, used to tell your cards apart. Never enter a full card number, CVV or PIN.'],
    ['Which currencies are supported?', 'All ISO 4217 currencies, including AED, USD, PKR, INR, SAR, EUR and GBP. Each transaction keeps its own currency, and totals are shown per currency; SpendSense never converts or mixes them.'],
    ['Do I need AI?', 'No. Categorization works with built-in rules. Connecting a local or cloud model will be optional and off by default.'],
    ['Can I change the categories?', 'Yes. Rename, recolour, hide or merge any category, and create your own under the Categories page.'],
    ['How does automatic categorization work?', 'In order: your own rules, then what you taught it (the same correction twice for a merchant), then a built-in database of ~230 merchants, then keyword patterns. A category you set by hand on a transaction is never overwritten. No AI is needed.'],
    ['What does the assistant send to AI?', 'Nothing, unless you allow it. Common questions are understood by built-in rules. If AI is on, only your question and your category names are sent to interpret it; the answer is always calculated from your data by SpendSense itself.'],
    ['How are subscriptions found?', 'A merchant that charges you on a regular schedule (weekly, monthly, quarterly or yearly) with a steady amount, at least 3 times (twice for yearly). Bills like electricity may vary in amount. Confirm or dismiss each one on the Subscriptions page.'],
    ['How do I delete everything?', 'Settings → General Settings → Delete account removes your account and all data permanently.'],
  ]
  return (
    <>
      <PageHeader title="Help" subtitle="How SpendSense works and how it protects your data." />
      <div className="card max-w-3xl divide-y divide-line">
        {items.map(([q, a]) => (
          <details key={q} className="group px-6 py-4">
            <summary className="cursor-pointer list-none font-medium marker:hidden">{q}</summary>
            <p className="mt-2 text-sm text-muted">{a}</p>
          </details>
        ))}
      </div>
      <p className="mt-6 flex items-center gap-2 text-sm text-muted"><ShieldCheck className="h-4 w-4" /> SpendSense is self-hosted. <Link to="/settings" className="text-brand-500 hover:underline">Manage your data</Link></p>
    </>
  )
}
