export type Me = {
  user: { id: string; email: string; display_name: string };
  organization: { id: string; name: string; slug: string; default_currency: string };
  roles: string[];
  permissions: string[];
};

export type RequestLine = {
  id: string;
  position: number;
  description: string;
  specification: string | null;
  quantity: string;
  unit: string;
  category: string | null;
  mandatory_requirements: { kind: string; value: unknown; label?: string }[];
  target_unit_price: string | null;
};

export type PurchaseRequest = {
  id: string;
  request_number: string;
  requester_id: string;
  title: string;
  justification: string | null;
  department: string | null;
  cost_center: string | null;
  currency: string;
  required_by: string | null;
  delivery_location: string | null;
  total_estimate: string | null;
  status: string;
  version: number;
  submitted_at: string | null;
  approved_at: string | null;
  created_at: string;
  lines: RequestLine[];
};

export type Supplier = {
  id: string;
  legal_name: string;
  display_name: string;
  tax_identifier: string | null;
  country: string | null;
  region: string | null;
  city: string | null;
  status: string;
  risk_status: string;
  typical_lead_time_days: number | null;
  capacity_units: number | null;
  currency: string;
  payment_terms: string | null;
  minimum_order_value: string | null;
  bank_details_recorded: boolean;
  notes: string | null;
  created_at?: string;
  contacts?: SupplierContact[];
  evidence?: SupplierEvidence[];
};

export type SupplierContact = {
  id: string;
  name: string;
  email: string | null;
  phone: string | null;
  role_title: string | null;
  is_primary: boolean;
};

export type SupplierEvidence = {
  id: string;
  evidence_type: string;
  observed_value: string;
  source_uri: string | null;
  verified_status: string;
  valid_until: string | null;
};

export type RFQ = {
  id: string;
  rfq_number: string;
  request_id: string;
  response_deadline: string;
  currency: string;
  delivery_location: string | null;
  required_documents: string[];
  status: string;
  version: number;
  created_at: string;
  invitations: {
    supplier_id: string;
    supplier_name: string | null;
    status: string;
    invited_at: string;
    responded_at: string | null;
  }[];
  specification_snapshot: {
    title?: string;
    request_number?: string;
    lines?: { description: string; quantity: string; unit: string }[];
  };
};

export type QuoteLine = {
  id: string;
  position: number;
  description: string;
  quantity: string;
  unit: string;
  unit_price: string;
  tax_percent: string | null;
  line_total: string;
  lead_time_days: number | null;
  meets_specification: boolean | null;
  provenance: Record<string, unknown>;
};

export type Quote = {
  id: string;
  rfq_id: string;
  supplier_id: string;
  supplier_name: string | null;
  version: number;
  quote_number: string | null;
  quote_date: string | null;
  valid_until: string | null;
  currency: string;
  payment_terms: string | null;
  incoterm: string | null;
  delivery_days: number | null;
  warranty_months: number | null;
  status: string;
  extraction_confidence: number | null;
  review_notes: string | null;
  created_at: string;
  lines: QuoteLine[];
  costs: {
    id: string;
    cost_type: string;
    amount: string;
    currency: string;
    is_recoverable: boolean;
    notes: string | null;
  }[];
};

export type ComparisonResult = {
  id: string;
  supplier_id: string;
  supplier_name: string | null;
  quote_id: string;
  eligibility: "ELIGIBLE" | "INELIGIBLE" | "INCOMPLETE";
  exclusions: { requirement: string; verdict: string; detail: string }[];
  quoted_subtotal: string | null;
  delivered_cost: string | null;
  financing_cost: string | null;
  tco: string | null;
  currency: string;
  cost_breakdown: Record<string, unknown> & {
    net_merchandise?: string | null;
    freight?: string | null;
    insurance?: string | null;
    duties?: string | null;
    handling?: string | null;
    warranty?: string | null;
    recoverable_tax?: string | null;
    non_recoverable_tax?: string | null;
    early_payment_discount?: string | null;
    financing_benefit?: string | null;
    prepayment_cost?: string | null;
    landed_cost?: string | null;
    missing_inputs?: string[];
    lines?: unknown[];
  };
  weighted_score: string | null;
  score_components: Record<string, string | null>;
  rank: number | null;
  completeness: {
    covered_lines: number;
    total_lines: number;
    missing_inputs: string[];
    has_tco: boolean;
  };
};

export type ComparisonRun = {
  id: string;
  rfq_id: string;
  policy_id: string;
  policy_version: string;
  status: string;
  created_by: string;
  created_at: string;
  policy_snapshot: Record<string, unknown>;
  quote_version_snapshot: unknown[];
  results?: ComparisonResult[];
};

export type Award = {
  id: string;
  rfq_id: string;
  comparison_run_id: string;
  supplier_id: string;
  supplier_name: string | null;
  quote_id: string;
  proposed_by: string;
  rationale: string;
  deviations: string[];
  decision: string;
  decided_by: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  approval_id: string | null;
  version: number;
  created_at: string;
};

export type PurchaseOrder = {
  id: string;
  po_number: string;
  supplier_id: string;
  award_decision_id: string;
  quote_id: string;
  currency: string;
  subtotal: string;
  tax_total: string;
  shipping_total: string;
  grand_total: string;
  delivery_terms: string | null;
  payment_terms: string | null;
  expected_delivery: string | null;
  status: string;
  version: number;
  approved_at: string | null;
  issued_at: string | null;
  created_at: string;
  lines: {
    id: string;
    position: number;
    description: string;
    unit: string;
    quantity_ordered: string;
    unit_price: string;
    tax_percent: string | null;
    line_total: string;
  }[];
  receipts?: Receipt[];
  terms_snapshot: Record<string, unknown>;
};

export type Receipt = {
  id: string;
  receipt_number: string;
  purchase_order_id: string;
  received_at: string;
  location: string | null;
  condition_notes: string | null;
  lines: {
    id: string;
    purchase_order_line_id: string;
    quantity_received: string;
    quantity_rejected: string;
  }[];
};

export type Invoice = {
  id: string;
  supplier_id: string;
  created_by: string;
  document_id: string | null;
  purchase_order_id: string | null;
  invoice_number: string;
  invoice_date: string;
  due_date: string | null;
  currency: string;
  subtotal: string;
  tax_total: string;
  total: string;
  status: string;
  version: number;
  extraction_confidence: number | null;
  posted_at: string | null;
  created_at: string;
  lines: {
    id: string;
    position: number;
    purchase_order_line_id: string | null;
    description: string;
    quantity: string;
    unit_price: string;
    tax_percent: string | null;
    line_total: string;
  }[];
  matches: {
    id: string;
    match_type: string;
    outcome: string;
    variances: {
      code: string;
      severity: string;
      message: string;
      expected: string | null;
      actual: string | null;
      line_ref: string | null;
    }[];
    summary: string | null;
    created_at: string;
  }[];
};

export type LedgerEntry = {
  id: string;
  invoice_id: string;
  posting_reference: string;
  line_number: number;
  account_code: string;
  description: string;
  debit: string;
  credit: string;
  currency: string;
  posted_at: string;
  posted_by: string;
  approval_id: string;
};

export type Policy = {
  id: string;
  name: string;
  version: string;
  currency: string;
  weights: Record<string, string>;
  thresholds: Record<string, string>;
  cost_model: Record<string, string | boolean>;
  is_active: boolean;
};

export type AuditEvent = {
  id: string;
  actor_id: string | null;
  actor_email: string | null;
  action: string;
  object_type: string;
  object_id: string | null;
  before_version: number | null;
  after_version: number | null;
  metadata: Record<string, unknown>;
  occurred_at: string;
};

export type Discovery = {
  request_id: string;
  requirements: { kind: string; value: string; label: string }[];
  eligible: DiscoveryCandidate[];
  excluded: DiscoveryCandidate[];
  counts: { eligible: number; excluded: number };
};

export type DiscoveryCandidate = {
  supplier_id: string;
  legal_name: string;
  display_name: string;
  country: string | null;
  region: string | null;
  lead_time_days: number | null;
  capacity_units: number | null;
  currency: string;
  outcomes: {
    requirement: string;
    value: string;
    verdict: string;
    observed: string | null;
    detail: string;
  }[];
  summary: string;
  exclusions?: {
    requirement: string;
    value: string;
    verdict: string;
    observed: string | null;
    detail: string;
  }[];
};
