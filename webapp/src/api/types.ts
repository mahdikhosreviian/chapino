export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface UserSummary {
  id: string;
  username: string;
  phone_number: string | null;
  email: string;
  first_name: string;
  last_name: string;
  is_staff: boolean;
  customer_id: string | null;
}

export interface UserMe extends UserSummary {
  is_active: boolean;
  date_joined: string;
  last_login: string | null;
  permissions: string[];
}

export interface AuthTokens {
  access: string;
  refresh: string;
  token_type: string;
  expires_in: number;
  user: UserSummary;
}

export interface RefreshResponse {
  access: string;
  refresh: string;
}

export interface Session {
  access: string;
  refresh: string;
  user: UserSummary;
}

export interface OTPChallenge {
  detail: string;
  challenge_id: string;
  expires_in: number;
  resend_after: number;
}

export interface CustomerProfile {
  id: string;
  username: string;
  phone_number: string;
  email: string;
  first_name: string;
  last_name: string;
  customer_type: "individual" | "legal";
  customer_type_display: string;
  company_name: string;
  national_id: string;
  economic_code: string;
  group: { id: string; code: string; name: string } | null;
  created_at: string;
  updated_at: string;
}

export interface CustomerAddress {
  id: string;
  label: string;
  receiver_name: string;
  receiver_phone: string;
  province: string;
  city: string;
  postal_code: string;
  address_line: string;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export interface CustomerContact {
  id: string;
  full_name: string;
  role_title: string;
  phone: string;
  email: string;
  is_primary: boolean;
  notes: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface SelfOrganization {
  id: string;
  name: string;
  legal_name: string;
  phone: string;
  email: string;
  address: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface PublicCategorySummary {
  id: string;
  code: string;
  name: string;
}

export interface PublicCategory extends PublicCategorySummary {
  description: string;
  parent: PublicCategorySummary | null;
  sort_order: number;
}

export interface PublicImage {
  id: string;
  url: string;
  alt_text: string;
  sort_order: number;
}

export interface PublicProductionMethod {
  id: string;
  code: string;
  name: string;
  description: string;
  sort_order: number;
}

export interface PublicOptionValue {
  id: string;
  code: string;
  name: string;
  description: string;
  sort_order: number;
  incompatible_value_ids: string[];
}

export interface PublicOption {
  id: string;
  code: string;
  name: string;
  description: string;
  sort_order: number;
  values: PublicOptionValue[];
}

export interface PublicOptionGroup {
  id: string;
  code: string;
  name: string;
  description: string;
  sort_order: number;
  options: PublicOption[];
}

export interface PublicAttribute {
  id: string;
  code: string;
  label: string;
  data_type: string;
  data_type_display: string;
  unit: string;
  is_required: boolean;
  options: unknown;
  validation_rules: Record<string, unknown>;
  sort_order: number;
  preset_value: unknown;
}

export interface PublicVariant {
  id: string;
  sku: string;
  name: string;
  option_values: Array<{ id?: string; code?: string; name?: string }>;
}

export interface PublicDocument {
  id: string;
  title: string;
  url: string;
  sort_order: number;
}

export interface PublicProductList {
  id: string;
  sku: string;
  name: string;
  slug: string;
  category: PublicCategorySummary;
  short_description: string;
  availability_status: string;
  availability_status_display: string;
  production_methods: Array<Record<string, unknown>>;
  primary_image: PublicImage | null;
}

export interface PublicProductDetail extends Omit<PublicProductList, "primary_image" | "production_methods"> {
  primary_image: PublicImage | null;
  production_methods: Array<Record<string, unknown> & { id?: string; name?: string; code?: string }>;
  description: string;
  attributes: PublicAttribute[];
  option_groups: PublicOptionGroup[];
  variants: PublicVariant[];
  images: PublicImage[];
  documents: PublicDocument[];
}

export interface QuoteRequest {
  id: string;
  status: string;
  product_id: string | null;
  service_code_id: string | null;
  requested_attributes: Record<string, unknown>;
  notes: string;
  created_at: string;
  updated_at: string;
  reviewed_at: string | null;
  resulting_quote_id: string | null;
}

export interface StaffQuoteRequest extends QuoteRequest {
  customer_id: string;
  reviewer_id: string | null;
  decision_reason: string;
}

export interface QuoteSummary {
  id: string;
  quote_number: string;
  status: string;
  currency: string;
  valid_from: string;
  valid_until: string;
  subtotal_toman: number;
  adjustments_total_toman: number;
  grand_total_toman: number;
  accepted_at: string | null;
  created_at: string;
}

export interface StaffQuoteSummary extends QuoteSummary {
  customer_id: string;
  supersedes_id: string | null;
}

export interface QuoteLine {
  line_number?: number;
  id?: string;
  kind?: string;
  item_kind?: string;
  quantity: string;
  components?: unknown[];
  adjustments?: unknown[];
  visible_breakdown?: unknown;
  applied_rule_versions?: unknown[];
  line_total_toman: number;
  [key: string]: unknown;
}

export interface QuoteDetail extends QuoteSummary {
  items: QuoteLine[];
}

export interface StaffQuoteDetail extends StaffQuoteSummary {
  snapshot_hash: string;
  minimum_floor_toman: number;
  created_by_id: string;
  accepted_by_id: string | null;
  items: QuoteLine[];
  adjustments: Array<Record<string, unknown>>;
}

export interface OrderSummary {
  id: string;
  order_number: string;
  status: string;
  channel: string;
  fulfillment_mode: string;
  currency: string;
  subtotal_toman: number;
  adjustments_total_toman: number;
  grand_total_toman: number;
  current_revision_number: number;
  created_at: string;
  updated_at: string;
}

export interface StaffOrderSummary extends OrderSummary {
  customer_id: string;
  customer_group_id: string | null;
  created_by_id: string;
  confirmed_at: string | null;
  on_hold_at: string | null;
  cancelled_at: string | null;
}

export interface OrderItem {
  line_number: number;
  kind: string;
  target_kind?: string;
  target_name?: string;
  target_reference?: string;
  quantity: string;
  components?: unknown[];
  adjustments?: unknown[];
  line_total_toman: number;
  selected_production_method_id?: string | null;
  attribute_values?: unknown;
  currency?: string;
}

export interface OrderContact {
  receiver_name: string;
  phone: string;
  email: string;
}

export interface OrderAddress {
  receiver_name: string;
  receiver_phone: string;
  province: string;
  city: string;
  postal_code: string;
  address_line: string;
}

export interface CancellationRequest {
  id: string;
  order_id?: string;
  order_status?: string;
  status: string;
  reason: string;
  previous_order_status?: string;
  decision_reason: string;
  reviewed_at: string | null;
  created_at: string;
  requester_id?: string;
  reviewer_id?: string | null;
  initiated_by_staff?: boolean;
}

export interface OrderNote {
  id: string;
  visibility: string;
  body: string;
  created_at: string;
  author_id?: string;
  author_username?: string;
  request_id?: string;
}

export interface OrderDetail extends Omit<OrderSummary, "channel" | "fulfillment_mode"> {
  channel: string | null;
  fulfillment_mode: string | null;
  contact: OrderContact | null;
  address: OrderAddress | null;
  items: OrderItem[];
  notes: OrderNote[];
  status_history: Array<Record<string, unknown>>;
  cancellation_requests: CancellationRequest[];
  confirmed_at: string | null;
  cancelled_at: string | null;
  cancellation_reason: string | null;
  customer_id?: string;
  customer_group_id?: string | null;
  created_by_id?: string;
  on_hold_at?: string | null;
  on_hold_by_id?: string | null;
  on_hold_reason?: string;
  cancelled_by_id?: string | null;
  revisions?: Array<Record<string, unknown>>;
}

export interface ProcessingJob {
  job_type: string;
  status: string;
  error_code: string;
  finished_at: string | null;
}

export interface FileVersion {
  id: string;
  version_number: number;
  original_filename: string;
  detected_format: string;
  size_bytes: number;
  checksum_sha256: string;
  checksum: unknown;
  processing_jobs: ProcessingJob[];
  created_at: string;
}

export interface DesignFile {
  id: string;
  order_id: string;
  order_item_id: string | null;
  display_name: string;
  current_version_number: number;
  versions: FileVersion[];
  created_at: string;
  updated_at: string;
}

export interface StaffFileVersion extends FileVersion {
  uploaded_by_id?: string;
  request_id?: string;
}

export interface StaffDesignFile extends Omit<DesignFile, "versions"> {
  order_number?: string;
  owner_id: string;
  created_by_id: string;
  request_id?: string;
  versions: StaffFileVersion[];
}

export interface DownloadGrantResponse {
  id?: string;
  download_url: string;
  expires_at?: string;
  file_version_id?: string;
  [key: string]: unknown;
}

export interface UploadSession {
  id: string;
  order_id: string;
  order_item_id: string | null;
  design_file_id: string | null;
  original_filename: string;
  total_size_bytes: number;
  chunk_size_bytes: number;
  total_chunks: number;
  expected_checksum_sha256: string;
  status: string;
  expires_at: string;
  completed_version_id: string | null;
  completed_at: string | null;
  failure_code: string;
  uploaded_chunks: number[];
  created_at: string;
}

export interface SupportAttachment {
  id: string;
  original_filename: string;
  size_bytes: number;
  detected_format: string;
  created_at?: string;
}

export interface Ticket {
  id: string;
  ticket_number: string;
  order: string | null;
  category: string;
  priority: string;
  status: string;
  subject: string;
  description: string;
  resolution_summary: string;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface StaffTicket extends Ticket {
  customer: string;
  created_by: string;
  assigned_to: string | null;
  closed_by: string | null;
  request_id: string;
}

export interface TicketMessage {
  id: string;
  ticket: string;
  body: string;
  is_staff_reply: boolean;
  is_internal_note?: boolean;
  attachments?: SupportAttachment[];
  created_at: string;
}

export interface Conversation {
  id: string;
  conversation_number: string;
  order: string | null;
  subject: string;
  status: string;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface StaffConversation extends Conversation {
  customer: string;
  created_by: string;
  assigned_to: string | null;
  closed_by: string | null;
  request_id: string;
}

export interface ConversationMessage {
  id: string;
  conversation: string;
  body: string;
  is_staff_reply: boolean;
  created_at: string;
}

export interface NotificationItem {
  id: string;
  event_type: string;
  title: string;
  body: string;
  source_type: string;
  source_id: string;
  payload: Record<string, unknown>;
  read_at: string | null;
  created_at: string;
}

export interface NotificationPreference {
  id: string;
  channel: string;
  event_type: string | null;
  is_enabled: boolean;
  updated_at: string;
}

export interface NotificationDelivery {
  id: string;
  notification: string;
  channel: string;
  provider: string | null;
  provider_code: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  next_retry_at: string | null;
  last_error_code: string;
  last_error_message: string;
  rendered_subject: string;
  rendered_body: string;
  provider_message_id: string;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationTemplate {
  id: string;
  code: string;
  event_type: string;
  channel: string;
  name: string;
  subject_template: string;
  body_template: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface NotificationProvider {
  id: string;
  channel: string;
  code: string;
  name: string;
  provider_kind: string;
  is_active: boolean;
  is_default: boolean;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface ReportCatalogItem {
  code: string;
  title: string;
  description: string;
  required_permissions: string[];
  default_range_days: number;
  max_range_days: number;
}

export interface ReportExportJob {
  id: string;
  report_code: string;
  export_format: string;
  parameters: Record<string, unknown>;
  status: string;
  result_filename: string;
  size_bytes: number | null;
  checksum_sha256: string;
  error_code: string;
  error_message: string;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ReportEnvelope {
  report_code: string;
  title: string;
  description: string;
  generated_at: string;
  currency: string;
  parameters: { start_date: string; end_date: string };
  required_permissions: string[];
  data: unknown;
}

export interface StaffCustomer {
  id: string;
  user: UserSummary;
  customer_type: string;
  customer_type_display: string;
  company_name: string;
  national_id: string;
  economic_code: string;
  group: { id: string; code: string; name: string } | null;
  address_count: number;
  created_at: string;
  updated_at: string;
}

export interface StaffCustomerDetail extends StaffCustomer {
  addresses: CustomerAddress[];
}

export interface CustomerNote {
  id: string;
  author_id: string;
  author_username: string;
  body: string;
  request_id: string;
  created_at: string;
  updated_at: string;
}

export interface CustomerTag {
  id: string;
  label: string;
  created_at: string;
  updated_at: string;
}

export interface CustomerDiscount {
  id: string;
  customer_id: string;
  code: string;
  name: string;
  description: string;
  discount_type: string;
  percentage: string | null;
  amount_toman: number | null;
  valid_from: string;
  valid_until: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CustomerActivity {
  id: string;
  activity_type: string;
  summary: string;
  description: string;
  actor_id: string | null;
  system_actor: boolean;
  metadata: Record<string, unknown>;
  request_id: string;
  created_at: string;
}

export interface CustomerCreditAccount {
  id: string;
  customer_id: string;
  currency: string;
  credit_limit_toman: number;
  outstanding_balance_toman: number;
  is_active: boolean;
  approved_by: string | null;
  approved_at: string | null;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface Organization {
  id: string;
  name: string;
  legal_name: string;
  national_id: string;
  economic_code: string;
  phone: string;
  email: string;
  address: string;
  notes: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface OrganizationRole {
  id: string;
  code: string;
  name: string;
  description?: string;
}

export interface OrganizationMember {
  id: string;
  organization?: string;
  customer?: string | StaffCustomer;
  user?: UserSummary;
  role?: OrganizationRole | string;
  role_detail?: OrganizationRole;
  is_active: boolean;
  created_at?: string;
}

export interface AuditLog {
  id: number | string;
  actor_id: string | null;
  system_actor: boolean;
  action: string;
  entity_type: string;
  entity_id: string;
  reason: string;
  request_id: string;
  before_state: unknown;
  after_state: unknown;
  created_at: string;
}

export interface SecurityEvent {
  id: number | string;
  event_type: string;
  outcome: string;
  actor_id: string | null;
  identifier: string;
  ip_address: string | null;
  request_id: string;
  path: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface DataAccessLog {
  id: number | string;
  actor_id: string | null;
  system_actor: boolean;
  access_type: string;
  entity_type: string;
  entity_id: string;
  reason: string;
  ip_address: string | null;
  request_id: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface ProductionStage {
  id: string;
  job_id: string;
  template_id: string | null;
  code: string;
  name: string;
  sequence: number;
  status: string;
  requires_quality_check: boolean;
  planned_duration_minutes: number | null;
  pause_reason: string;
  actual_start_at: string | null;
  actual_end_at: string | null;
  good_quantity: number | null;
  defective_quantity: number | null;
  notes: string;
  request_id?: string;
  created_at: string;
  updated_at: string;
}

export interface ProductionJob {
  id: string;
  order_id: string;
  order_item_id: string | null;
  job_number: string;
  status: string;
  approved_versions: unknown;
  readiness_snapshot_hash: string;
  pause_reason: string;
  planned_start_at: string | null;
  actual_start_at: string | null;
  actual_end_at: string | null;
  actual_cost_toman: number | null;
  cost_reason: string;
  created_by_id: string;
  updated_by_id: string | null;
  request_id: string;
  created_at: string;
  updated_at: string;
  stages: ProductionStage[];
}

export interface ProductionEstimateStage {
  stage_id: string;
  code: string;
  status: string;
  planned_duration_minutes: number | null;
  estimated_minutes: number | null;
}

export interface ProductionEstimate {
  job_id: string;
  available: boolean;
  reason: string;
  estimated_completion_at: string | null;
  estimated_remaining_minutes: number | null;
  missing_durations: string[];
  stage_estimates: ProductionEstimateStage[];
}

export interface ProductionIssue {
  id: string;
  job_id: string;
  stage_id: string | null;
  issue_type: string;
  title: string;
  description: string;
  is_blocking: boolean;
  status: string;
  resolution_note: string;
  resolved_by_id: string | null;
  resolved_at: string | null;
  created_by_id: string;
  request_id: string;
  created_at: string;
  updated_at: string;
}

export interface ProductionQualityCheck {
  id: string;
  job_id: string;
  stage_id: string | null;
  status: string;
  checklist: unknown;
  notes: string;
  checked_by_id: string | null;
  checked_at: string | null;
  created_by_id: string;
  request_id: string;
  created_at: string;
  updated_at: string;
}

export interface OutsourcedProduction {
  id: string;
  job_id: string;
  stage_id: string | null;
  supplier_name: string;
  description: string;
  status: string;
  cost_toman: number | null;
  actual_start_at: string | null;
  actual_end_at: string | null;
  external_reference: string;
  created_by_id: string;
  request_id: string;
  created_at: string;
  updated_at: string;
}

export interface ProductionMaterialUsage {
  id: string;
  job_id: string;
  stage_id: string;
  material_id: string;
  location_id: string;
  lot_id: string | null;
  reservation_id: string | null;
  quantity: string;
  unit: string;
  inventory_usage_id: string | null;
  recorded_by_id: string;
  request_id: string;
  created_at: string;
}

export interface ProductionWaste {
  id: string;
  job_id: string;
  stage_id: string;
  material_id: string | null;
  location_id: string | null;
  lot_id: string | null;
  inventory_usage_id: string | null;
  quantity: string;
  unit: string;
  reason: string;
  recorded_by_id: string;
  request_id: string;
  created_at: string;
}

export interface PaginatedOrArray<T> {
  count?: number;
  next?: string | null;
  previous?: string | null;
  results?: T[];
}
