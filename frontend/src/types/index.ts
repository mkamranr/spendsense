export interface User {
  id: string
  email: string
  full_name: string
  default_currency: string
  timezone: string
  created_at: string
  statement_retention_days?: number | null
}

export const CARD_NETWORKS = ['Visa', 'Mastercard', 'Amex', 'Diners', 'Discover', 'UnionPay', 'JCB', 'Other'] as const
export type CardNetwork = (typeof CARD_NETWORKS)[number]

export interface CreditCard {
  id: string
  bank_name: string
  card_name: string
  nickname: string | null
  last_four_digits: string
  card_network: CardNetwork
  currency: string
  color: string
  statement_closing_day: number | null
  payment_due_day: number | null
  source?: 'manual' | 'statement'
  is_active: boolean
  notes: string | null
  created_at: string
}

export type CardInput = Omit<CreditCard, 'id' | 'created_at'>

export interface Category {
  id: string
  parent_id: string | null
  system_key: string | null
  name: string
  description: string | null
  icon: string | null
  color: string
  sort_order: number
  is_system: boolean
  is_active: boolean
}

export interface CategoryNode extends Category {
  children: CategoryNode[]
}

export interface CurrencyTotal {
  currency: string
  amount: string
}

export interface PeriodRange {
  start: string
  end: string
}

export interface LargestTransaction {
  id: string
  date: string | null
  description: string
  merchant_name: string | null
  amount: string
}

export interface Overview {
  currency: string
  currencies: string[]
  period: PeriodRange
  previous_period: PeriodRange
  net_spend: string
  previous_net_spend: string
  change_pct: string | null
  gross_spend: string
  refunds: string
  fees: string
  payments: string
  transaction_count: number
  average_transaction: string | null
  largest_transaction: LargestTransaction | null
  uncategorized_count: number
  active_card_count: number
  pending_review_count: number
  has_data: boolean
}

export interface Currency {
  code: string
  name: string
  minor_units: number
  common: boolean
}

export type ProcessingStatus =
  | 'password_required' | 'uploaded' | 'queued' | 'extracting' | 'normalizing' | 'categorizing' | 'awaiting_review' | 'completed' | 'failed'

export interface Statement {
  id: string
  credit_card_id: string | null
  original_filename: string
  file_type: 'pdf' | 'csv' | 'xlsx' | 'xls'
  file_size: number
  has_file: boolean
  page_count: number | null
  used_ocr: boolean
  detected_bank: string | null
  statement_start_date: string | null
  statement_end_date: string | null
  period_source: 'extracted' | 'user' | 'inferred' | null
  opening_balance: string | null
  closing_balance: string | null
  total_debits: string | null
  total_credits: string | null
  currency: string | null
  currency_source: 'user' | 'document' | 'card' | 'default' | null
  processing_status: ProcessingStatus
  password_protected: boolean
  progress: number
  error_message: string | null
  extraction_confidence: string | null
  transaction_count: number
  reconciliation: {
    status?: 'match' | 'mismatch' | 'unavailable'
    extracted_debits?: string
    extracted_credits?: string
    checks?: Record<string, { extracted: string; statement: string; match: boolean }>
  }
  warnings: string[]
  created_at: string
  processed_at: string | null
  imported_at: string | null
}

export const TRANSACTION_TYPES = [
  'purchase', 'refund', 'reversal', 'payment', 'cash_advance', 'fee', 'interest', 'adjustment', 'unknown',
] as const
export type TransactionType = (typeof TRANSACTION_TYPES)[number]

export interface Issue {
  code: string
  message: string
  severity: 'error' | 'warning' | 'info'
}

export interface Transaction {
  id: string
  statement_id: string | null
  credit_card_id: string | null
  row_index: number
  transaction_date: string | null
  posting_date: string | null
  original_description: string
  normalized_description: string
  category_id: string | null
  merchant_id: string | null
  merchant_name: string | null
  suggested_category_id: string | null
  suggestion_source: CategorizationSource | null
  suggestion_confidence: string | null
  suggestion_reason: string | null
  categorization_confidence: string | null
  transaction_type: TransactionType
  direction: 'debit' | 'credit'
  amount: string | null
  currency: string
  original_amount: string | null
  original_currency: string | null
  exchange_rate: string | null
  reference_number: string | null
  categorization_source: string | null
  is_manually_categorized: boolean
  review_status: 'pending' | 'approved'
  is_excluded: boolean
  is_duplicate: boolean
  duplicate_of_id: string | null
  extraction_confidence: string | null
  issues: Issue[]
  notes: string | null
}

export interface TransactionPage {
  items: Transaction[]
  total: number
  page: number
  page_size: number
}

export interface CategorySpend {
  category_id: string | null
  name: string
  color: string
  parent_name: string | null
  amount: string
  previous_amount: string
  change_pct: string | null
  percentage: string
  count: number
}

export interface MonthSpend {
  month: string
  amount: string
  gross: string
  refunds: string
  count: number
}

export interface MerchantSpend {
  merchant_id: string | null
  name: string
  amount: string
  count: number
  average: string
  first_seen: string | null
  last_seen: string | null
}

export interface MerchantAnalytics {
  top_by_spend: MerchantSpend[]
  most_frequent: MerchantSpend[]
  new_merchants: MerchantSpend[]
  inactive_merchants: MerchantSpend[]
}

export interface DailyOut {
  days: { date: string; amount: string; count: number; unusual: boolean }[]
  average: string
  median: string
  threshold: string | null
}

export interface CardSpend {
  card_id: string | null
  name: string
  last_four: string | null
  color: string
  amount: string
  count: number
  percentage: string
}

export interface ComparisonOut {
  current: string
  rows: { label: string; amount: string | null; difference: string | null; change_pct: string | null }[]
  highlights: string[]
}

export interface CategoryTrend {
  category_id: string | null
  name: string
  color: string
  series: MonthSpend[]
  total: string
  share_pct: string
  average: string
  highest_month: string | null
  lowest_month: string | null
  trend: 'up' | 'down' | 'flat'
}

export interface PatternsOut {
  weekday_total: string
  weekend_total: string
  weekday_daily_average: string
  weekend_daily_average: string
  weekend_days: number[]
  by_weekday: { weekday: number; label: string; amount: string; count: number; average_per_day: string }[]
  large_purchases: LargestTransaction[]
  large_threshold: string | null
  frequent_small: MerchantSpend[]
  small_threshold: string | null
  biggest_increases: CategorySpend[]
  biggest_decreases: CategorySpend[]
}

export type CategorizationSource = 'manual' | 'user_rule' | 'learned' | 'merchant' | 'keyword' | 'llm'
export type CategoryScope = 'this' | 'merchant_future' | 'merchant_all'

export const MATCH_TYPES = ['contains', 'starts_with', 'ends_with', 'exact', 'regex', 'merchant', 'country'] as const
export type MatchType = (typeof MATCH_TYPES)[number]

export interface Rule {
  id: string
  rule_name: string
  match_type: MatchType
  match_value: string | null
  merchant_id: string | null
  min_amount: string | null
  max_amount: string | null
  category_id: string
  priority: number
  is_active: boolean
  source: 'manual' | 'correction'
  match_count: number
  created_at: string
  description: string
}

export interface Merchant {
  id: string
  name: string
  builtin_name: string | null
  is_builtin: boolean
  country: string | null
  website: string | null
  default_category_id: string | null
  rule_category_id: string | null
  rule_id: string | null
  transaction_count: number
  last_seen: string | null
  aliases: string[]
}

export interface AISettings {
  ai_enabled: boolean
  privacy_level: 'never' | 'local' | 'cloud'
  description_sharing: 'anonymized' | 'full'
  allow_aggregates: boolean
  feature_categorization: boolean
  feature_insights: boolean
  feature_merchant_names: boolean
  feature_assistant: boolean
  cloud_consent_at: string | null
}

export interface AIPreset {
  label: string
  type: 'local' | 'cloud'
  base_url: string
  needs_key: boolean
  model_hint: string
}

export interface AIProvider {
  id: string
  provider_name: string
  preset: string
  provider_type: 'local' | 'cloud'
  effective_type: 'local' | 'cloud'
  base_url: string
  model_name: string
  has_api_key: boolean
  api_key_hint: string | null
  configuration: { temperature: number; max_tokens: number; timeout: number; retries: number; verify_tls: boolean }
  is_enabled: boolean
  last_test_ok: boolean | null
  last_tested_at: string | null
}

export interface AIDecision {
  allowed: boolean
  reason: string
  destination: string
}

export interface AIPreview {
  destination: { name: string; base_url: string; model: string; type: 'local' | 'cloud'; declared_type: string } | null
  categorization: { decision: AIDecision; system_prompt: string; payload: unknown }
  insights: { decision: AIDecision; system_prompt: string; payload: unknown }
}

export interface AIInsights {
  summary: string
  observations: { title: string; detail: string; category: string | null }[]
  cached: boolean
  created_at: string
  provider: string
  model: string
}
