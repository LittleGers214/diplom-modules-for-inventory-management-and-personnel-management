export type ApiErrorBody = {
  code: string
  message: string
  field_errors: Record<string, string>
  trace_id: string
}

export type Page<T> = { items: T[]; total: number; page: number; page_size: number }

export type Me = {
  portrait_key?: string | null
  id: string
  login: string
  roles: string[]
  permissions: string[]
  scope: 'own' | 'departments' | 'organization'
  department_ids: string[]
  employee_id: string | null
  must_change_password: boolean
}

export type RecordBase = {
  id: string
  created_at: string
  updated_at: string
  version: number
  is_active: boolean
}

export type Department = RecordBase & { code: string; name: string; parent_id: string | null }
export type Location = RecordBase & { code: string; name: string; department_id: string }
export type Employee = RecordBase & {
  portrait_key?: string | null
  personnel_number: string
  full_name: string
  position: string
  department_id: string
  user_id: string | null
}
export type NamedRecord = RecordBase & {
  name: string
  description: string
  basis_number?: string
  basis_date?: string
  basis_issuer?: string
  document_url?: string
}
export type CategoryRule = RecordBase & { category_id: string; admission_type_id: string }
export type UserRecord = RecordBase & {
  login: string
  must_change_password: boolean
  scope: Me['scope']
  roles: string[]
  department_ids: string[]
}
export type AuditEvent = {
  id: string
  created_at: string
  user_id: string | null
  action: string
  object_type: string
  object_id: string | null
  department_id: string | null
  result: string
  trace_id: string
  before: Record<string, unknown>
  after: Record<string, unknown>
}

export type EventType = RecordBase & { name: string; description: string }
export type EventStatus = 'draft' | 'published' | 'completed' | 'cancelled'
export type EventRecord = RecordBase & {
  title: string
  event_type_id: string
  description: string
  starts_at: string
  ends_at: string
  venue: string
  organizer_id: string
  capacity: number
  enrollment_opens_at: string
  enrollment_closes_at: string
  admission_type_id: string | null
  admission_validity_days: number | null
  status: EventStatus
  cancellation_reason: string | null
  department_ids: string[]
  enrolled_count: number
}
export type Enrollment = RecordBase & {
  event_id: string
  employee_id: string
  status: 'enrolled' | 'cancelled' | 'attended' | 'absent'
  enrolled_by: string
  cancellation_reason: string | null
}
export type EventResult = RecordBase & {
  enrollment_id: string
  outcome: 'passed' | 'failed' | 'absent'
  result_date: string
  score: string | number | null
  comment: string
  recorded_by: string
}
export type Admission = RecordBase & {
  employee_id: string
  admission_type_id: string
  source_result_id: string | null
  basis: string
  valid_from: string
  valid_until: string
  issued_by: string
  revoked_at: string | null
  revoked_by: string | null
  revocation_reason: string | null
  status: 'active' | 'scheduled' | 'expired' | 'revoked'
}

export type ReadinessProfile = RecordBase & { name: string; description: string; department_id: string | null; expiry_warning_days: number; admission_type_ids: string[]; asset_category_ids: string[] }
export type ReadinessRequirement = { kind: 'admission' | 'asset'; reference_id: string; name: string; status: 'ready' | 'warning' | 'blocked' | 'planned'; explanation: string; valid_until: string | null; recommended_event_id: string | null; available_asset_id: string | null }
export type ReadinessAssessment = { portrait_key?: string | null; employee_id: string; employee_name: string; department_id: string; profile_id: string; profile_name: string; status: 'ready' | 'warning' | 'blocked' | 'planned'; completion_percent: number; explanation: string; requirements: ReadinessRequirement[] }
export type ReadinessDashboard = { items: ReadinessAssessment[]; total: number; ready: number; warning: number; blocked: number; planned: number }
export type DemoRun = RecordBase & { scenario: 'assets' | 'inventory' | 'inventory_quick' | 'processes' | 'full' | 'relocation'; status: string; current_step: number; started_by: string; expires_at: string; state: Record<string, unknown> }
export type DemoStep = { run: DemoRun; title: string; narration: string; view: string; completed: boolean; step_index: number; context: Record<string, string> }

export type AssetStatus = 'stored' | 'in_use' | 'repair' | 'written_off' | 'annulled'
export type Asset = RecordBase & {
  accounting_department_name?: string
  physical_department_name?: string
  location_name?: string
  responsible_name?: string | null
  user_name?: string | null
  physical_department_id: string | null
  name: string
  category_id: string
  inventory_number: string
  registered_at: string
  department_id: string
  location_id: string
  responsible_employee_id: string | null
  user_employee_id: string | null
  serial_number: string
  description: string
  purchase_cost: string | number | null
  currency: string
  purchased_at: string | null
  barcode: string
  status: AssetStatus
  label_print_count: number
  last_label_printed_at: string | null
  annulment_reason: string | null
}

export type AssetTransferStatus = 'pending' | 'accepted' | 'rejected' | 'cancelled'
export type AssetTransfer = RecordBase & {
  details?: { asset_name: string; inventory_number: string; barcode: string; source: string; destination: string; destination_department: string; accounting_department: string; recipient: string; custodian: string } | null
  transfer_type: 'responsibility' | 'usage' | 'relocation'
  to_storage: boolean
  verified_barcode: string | null
  receipt_request_id: string | null
  request_number: string
  waybill_number: string | null
  asset_id: string
  from_department_id: string
  from_location_id: string
  from_employee_id: string | null
  from_user_employee_id: string | null
  to_department_id: string
  to_location_id: string
  to_employee_id: string
  basis: string
  comment: string
  status: AssetTransferStatus
  created_by: string
  decided_by: string | null
  decided_at: string | null
  decision_comment: string | null
}

export type InventoryStatus = 'draft' | 'open' | 'review' | 'approval' | 'closed' | 'cancelled'
export type InventoryProgress = { snapshot_total: number; found_unique: number; coverage_percent: number | null; discrepancy_objects: number }
export type Inventory = RecordBase & {
  number: string
  title: string
  basis: string
  starts_on: string
  ends_on: string
  status: InventoryStatus
  department_ids: string[]
  location_ids: string[]
  participant_user_ids: string[]
  created_by: string
  progress: InventoryProgress
  opened_at: string | null; collection_finished_at: string | null; submitted_at: string | null
  approved_by: string | null; approved_at: string | null; closed_at: string | null
  cancellation_reason: string | null; rejection_reason: string | null
}
export type InventorySnapshot = {
  id: string; asset_id: string; asset_version: number; barcode: string; inventory_number: string; name: string
  department_id: string; location_id: string; responsible_employee_id: string | null; asset_status: string
}
export type InventoryObservation = {
  id: string; request_id?: string; result_kind: 'found' | 'duplicate' | 'outside_scope' | 'unknown' | 'inactive' | 'location_conflict'
  asset_id: string | null; barcode: string; message: string; observed_at: string; actual_location_id?: string
  photo_required?: boolean; photo_count?: number; sync_version?: number
}
export type InventoryOfflinePackage = { inventory: Inventory; offline_until: string; snapshot: InventorySnapshot[]; locations: Location[] }
export type InventoryDiscrepancy = {
  id: string; code: string; asset_id: string | null; barcode: string; expected: Record<string, unknown>; actual: Record<string, unknown>
  decision: string | null; comment: string | null; reviewed_by: string | null; resolved_at: string | null
}
export type DashboardSlice = { key: string; label: string; value: number }
export type InventoryDashboard = {
  calculated_at: string; timezone: string; totals: Record<string, number | null>; statuses: DashboardSlice[]
  discrepancy_codes: DashboardSlice[]; departments: DashboardSlice[]; recent_inventories: Inventory[]
}
