-- FreightDesk schema v1
-- Works on Supabase Postgres (15+) and plain Postgres. Idempotent: safe to re-run.
-- All timestamps are timestamptz (UTC). Money is EUR (numeric).

create extension if not exists btree_gist;

-- ───────────────────────── reference data ─────────────────────────

create table if not exists customers (
  id                   bigint generated always as identity primary key,
  code                 text not null unique,
  name                 text not null,
  country              text not null check (country in ('PL','DE')),
  city                 text not null,
  language             text not null default 'pl' check (language in ('pl','en','de')),
  contact_name         text not null,
  contact_email        text not null check (contact_email like '%@%'),
  sla_tier             text not null default 'standard' check (sla_tier in ('standard','priority','critical')),
  late_penalty_eur_per_hour numeric(10,2) not null default 0 check (late_penalty_eur_per_hour >= 0),
  created_at           timestamptz not null default now()
);

create table if not exists drivers (
  id                   bigint generated always as identity primary key,
  code                 text not null unique,
  full_name            text not null,
  phone                text not null unique,
  language             text not null default 'pl' check (language in ('pl','en','de')),
  status               text not null default 'on_duty' check (status in ('on_duty','off_duty','resting','sick')),
  shift_start          timestamptz,
  shift_end            timestamptz,
  driving_minutes_today integer not null default 0 check (driving_minutes_today >= 0),
  max_driving_minutes  integer not null default 540 check (max_driving_minutes > 0), -- EU 561/2006: 9h daily
  created_at           timestamptz not null default now()
);

create table if not exists vehicles (
  id                   bigint generated always as identity primary key,
  registration         text not null unique,
  vehicle_type         text not null check (vehicle_type in ('tractor_trailer','rigid_truck','van')),
  capacity_kg          integer not null check (capacity_kg > 0),
  capacity_pallets     integer not null check (capacity_pallets > 0),
  home_depot           text not null,
  current_location     text not null,
  current_lat          double precision not null check (current_lat between -90 and 90),
  current_lon          double precision not null check (current_lon between -180 and 180),
  status               text not null default 'available'
                         check (status in ('available','on_route','unloading','broken_down','maintenance')),
  driver_id            bigint references drivers(id) on delete set null,
  cost_per_km_eur      numeric(6,2) not null default 1.20 check (cost_per_km_eur > 0),
  version              integer not null default 1,
  created_at           timestamptz not null default now()
);
create unique index if not exists vehicles_driver_uniq on vehicles(driver_id) where driver_id is not null;

create table if not exists shipments (
  id                   bigint generated always as identity primary key,
  reference            text not null unique,
  customer_id          bigint not null references customers(id),
  vehicle_id           bigint references vehicles(id) on delete set null,
  route_sequence       integer,                       -- order within the vehicle's plan
  origin_name          text not null,
  origin_lat           double precision not null,
  origin_lon           double precision not null,
  destination_name     text not null,
  destination_lat      double precision not null,
  destination_lon      double precision not null,
  weight_kg            integer not null check (weight_kg > 0),
  pallets              integer not null check (pallets > 0),
  cargo_description    text not null,
  status               text not null default 'planned'
                         check (status in ('planned','in_transit','unloading','delivered','at_risk','reassigned','cancelled')),
  version              integer not null default 1,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);
create index if not exists shipments_vehicle_idx on shipments(vehicle_id, route_sequence);
create index if not exists shipments_customer_idx on shipments(customer_id);
create index if not exists shipments_status_idx on shipments(status);

create table if not exists delivery_appointments (
  id                   bigint generated always as identity primary key,
  shipment_id          bigint not null references shipments(id) on delete cascade,
  kind                 text not null check (kind in ('pickup','delivery')),
  location_name        text not null,
  window_start         timestamptz not null,
  window_end           timestamptz not null,
  scheduled_at         timestamptz not null,           -- planned arrival
  service_minutes      integer not null default 45 check (service_minutes >= 0),
  estimated_at         timestamptz,                    -- latest system estimate (null = on plan)
  status               text not null default 'scheduled'
                         check (status in ('scheduled','at_risk','missed','rescheduled','completed')),
  updated_at           timestamptz not null default now(),
  check (window_end > window_start),
  unique (shipment_id, kind)
);
create index if not exists appointments_scheduled_idx on delivery_appointments(scheduled_at);

-- ───────────────────────── operations ─────────────────────────

create table if not exists driver_messages (
  id                   bigint generated always as identity primary key,
  external_id          text not null unique,           -- idempotency key from the channel / webhook
  driver_id            bigint references drivers(id),
  vehicle_id           bigint references vehicles(id),
  sender_phone         text,
  channel              text not null default 'webhook',
  body                 text not null check (length(body) between 1 and 4000),
  received_at          timestamptz not null default now()
);

create table if not exists incidents (
  id                   bigint generated always as identity primary key,
  driver_message_id    bigint references driver_messages(id),
  vehicle_id           bigint references vehicles(id),
  driver_id            bigint references drivers(id),
  shipment_id          bigint references shipments(id),
  incident_type        text not null
                         check (incident_type in ('unloading_delay','loading_delay','breakdown','traffic','accident','border_delay','other')),
  delay_minutes        integer check (delay_minutes is null or delay_minutes between 0 and 4320),
  delay_certainty      text not null check (delay_certainty in ('confirmed','estimated','unknown')),
  location_text        text,
  urgency              text not null default 'medium' check (urgency in ('low','medium','high','critical')),
  language             text,
  summary              text,
  status               text not null default 'open'
                         check (status in ('needs_clarification','open','analysed','awaiting_approval','approved','rejected','resolved','failed')),
  clarification_question text,
  extraction           jsonb not null default '{}'::jsonb,   -- raw validated AI/rules output
  extraction_source    text not null,                         -- anthropic | ollama | rules
  impact               jsonb,                                  -- output of impact analysis
  occurred_at          timestamptz not null,
  version              integer not null default 1,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);
create index if not exists incidents_status_idx on incidents(status, created_at desc);
create index if not exists incidents_vehicle_idx on incidents(vehicle_id);

create table if not exists recovery_recommendations (
  id                   bigint generated always as identity primary key,
  incident_id          bigint not null references incidents(id) on delete cascade,
  rank                 integer not null,
  action_type          text not null check (action_type in ('absorb_delay','reschedule_appointments','reassign_shipment')),
  title                text not null,
  replacement_vehicle_id bigint references vehicles(id),
  shipment_ids         bigint[] not null default '{}',
  feasible             boolean not null,
  infeasible_reasons   text[] not null default '{}',
  estimated_cost_eur   numeric(10,2) not null,
  cost_breakdown       jsonb not null default '{}'::jsonb,
  late_minutes_after   integer not null default 0,
  score                numeric(12,2) not null,
  explanation          text not null,
  customer_drafts      jsonb not null default '[]'::jsonb,
  plan                 jsonb not null default '{}'::jsonb,     -- concrete schedule changes if approved
  status               text not null default 'proposed' check (status in ('proposed','selected','rejected','superseded','stale')),
  created_at           timestamptz not null default now(),
  unique (incident_id, rank)
);

create table if not exists approval_decisions (
  id                   bigint generated always as identity primary key,
  incident_id          bigint not null references incidents(id) on delete cascade,
  recommendation_id    bigint references recovery_recommendations(id),
  decision             text not null check (decision in ('approved','rejected','modified')),
  decided_by           text not null,
  reason               text,
  modifications        jsonb,
  created_at           timestamptz not null default now()
);
create index if not exists approvals_incident_idx on approval_decisions(incident_id);

-- Hard guarantee against double-booking a replacement vehicle (DB-level, race-proof).
create table if not exists vehicle_reservations (
  id                   bigint generated always as identity primary key,
  vehicle_id           bigint not null references vehicles(id),
  incident_id          bigint not null references incidents(id) on delete cascade,
  period               tstzrange not null,
  created_at           timestamptz not null default now(),
  exclude using gist (vehicle_id with =, period with &&)
);

create table if not exists notifications (
  id                   bigint generated always as identity primary key,
  incident_id          bigint references incidents(id) on delete cascade,
  channel              text not null check (channel in ('email','driver_app','slack','sms')),
  audience             text not null check (audience in ('customer','driver','dispatcher')),
  recipient            text not null,
  subject              text,
  body                 text not null,
  language             text,
  status               text not null default 'draft' check (status in ('draft','queued','sent_simulated','sent','failed')),
  delivery_mode        text not null default 'simulated' check (delivery_mode in ('simulated','live')),
  idempotency_key      text not null unique,
  attempts             integer not null default 0,
  last_error           text,
  created_at           timestamptz not null default now(),
  sent_at              timestamptz
);
create index if not exists notifications_incident_idx on notifications(incident_id);
create index if not exists notifications_status_idx on notifications(status);

create table if not exists activity_logs (
  id                   bigint generated always as identity primary key,
  entity_type          text not null,
  entity_id            bigint,
  action               text not null,
  actor                text not null default 'system',
  details              jsonb not null default '{}'::jsonb,
  created_at           timestamptz not null default now()
);
create index if not exists activity_created_idx on activity_logs(created_at desc);
create index if not exists activity_entity_idx on activity_logs(entity_type, entity_id);

create table if not exists demo_state (
  id                   integer primary key default 1 check (id = 1),
  demo_now             timestamptz not null,           -- frozen simulation clock
  seeded_at            timestamptz not null default now()
);

-- ───────────────────────── access control ─────────────────────────
-- Row Level Security on, no policies: Supabase anon/authenticated roles get nothing.
-- Only the backend (service role / owner connection) can read or write.
do $$
declare t text;
begin
  foreach t in array array['customers','drivers','vehicles','shipments','delivery_appointments','driver_messages',
                           'incidents','recovery_recommendations','approval_decisions','vehicle_reservations',
                           'notifications','activity_logs','demo_state']
  loop
    execute format('alter table %I enable row level security', t);
  end loop;
end $$;
