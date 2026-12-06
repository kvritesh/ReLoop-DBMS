-- =====================================================================
--  ReLoop - Event Resource Circulation System
--  File 01: Tables, keys and constraints  (MySQL 8.0.16+ / InnoDB)
--  Every table is in 3NF (in fact BCNF) - see docs/NORMALIZATION.md
--
--  Run order: 01_schema -> 02_seed -> 03_views -> 04_triggers -> 05_procedures
--  `python scripts/setup_db.py` runs all five files in this order.
--  If running by hand in MySQL Workbench, first execute:
--      CREATE DATABASE reloop CHARACTER SET utf8mb4; USE reloop;
-- =====================================================================

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS activity_log, damage_reports, maintenance, allocations, request_items, requests,
                     resource_units, resources, categories, events, venues, members, departments;
SET FOREIGN_KEY_CHECKS = 1;

-- ---------------------------------------------------------------------
-- 1. DEPARTMENTS: academic departments / student bodies that host events
--    and contribute resources to the shared pool.
-- ---------------------------------------------------------------------
CREATE TABLE departments (
    dept_id      INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    dept_code    VARCHAR(10)   NOT NULL,
    dept_name    VARCHAR(100)  NOT NULL,
    building     VARCHAR(80)   NULL,
    created_at   TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_departments PRIMARY KEY (dept_id),
    CONSTRAINT uq_dept_code   UNIQUE (dept_code),
    CONSTRAINT uq_dept_name   UNIQUE (dept_name),
    CONSTRAINT ck_dept_code   CHECK (REGEXP_LIKE(dept_code, '^[A-Z]{2,10}$', 'c'))
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 2. MEMBERS: people who organise events, review requests or run the store.
-- ---------------------------------------------------------------------
CREATE TABLE members (
    member_id    INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    dept_id      INT UNSIGNED  NOT NULL,
    full_name    VARCHAR(100)  NOT NULL,
    email        VARCHAR(120)  NOT NULL,
    phone        VARCHAR(15)   NULL,
    role         ENUM('ORGANIZER','COORDINATOR','STOREKEEPER','ADMIN') NOT NULL DEFAULT 'ORGANIZER',
    is_active    BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_members       PRIMARY KEY (member_id),
    CONSTRAINT uq_member_email  UNIQUE (email),
    CONSTRAINT ck_member_email  CHECK (email LIKE '%_@_%._%'),
    CONSTRAINT ck_member_phone  CHECK (phone IS NULL OR phone REGEXP '^[0-9+][0-9 -]{6,14}$'),
    CONSTRAINT fk_members_dept  FOREIGN KEY (dept_id) REFERENCES departments (dept_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 3. VENUES
-- ---------------------------------------------------------------------
CREATE TABLE venues (
    venue_id     INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    venue_name   VARCHAR(100)  NOT NULL,
    building     VARCHAR(80)   NOT NULL,
    capacity     INT UNSIGNED  NOT NULL,
    is_outdoor   BOOLEAN       NOT NULL DEFAULT FALSE,
    CONSTRAINT pk_venues        PRIMARY KEY (venue_id),
    CONSTRAINT uq_venue_name    UNIQUE (venue_name),
    CONSTRAINT ck_venue_capacity CHECK (capacity BETWEEN 1 AND 20000)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 4. EVENTS: hosted by a department, run by an organiser, held at a venue.
-- ---------------------------------------------------------------------
CREATE TABLE events (
    event_id            INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    title               VARCHAR(150)  NOT NULL,
    event_type          ENUM('FEST','WORKSHOP','SEMINAR','SPORTS','CULTURAL','CONFERENCE','MEETUP') NOT NULL,
    dept_id             INT UNSIGNED  NOT NULL,
    organizer_id        INT UNSIGNED  NOT NULL,
    venue_id            INT UNSIGNED  NOT NULL,
    start_date          DATE          NOT NULL,
    end_date            DATE          NOT NULL,
    expected_attendance INT UNSIGNED  NOT NULL DEFAULT 50,
    status              ENUM('PLANNED','ONGOING','COMPLETED','CANCELLED') NOT NULL DEFAULT 'PLANNED',
    description         VARCHAR(500)  NULL,
    created_at          TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_events            PRIMARY KEY (event_id),
    CONSTRAINT uq_event_title_date  UNIQUE (title, start_date),
    CONSTRAINT ck_event_dates       CHECK (end_date >= start_date),
    CONSTRAINT ck_event_duration    CHECK (DATEDIFF(end_date, start_date) <= 14),
    CONSTRAINT ck_event_attendance  CHECK (expected_attendance BETWEEN 1 AND 20000),
    CONSTRAINT fk_events_dept       FOREIGN KEY (dept_id)      REFERENCES departments (dept_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_events_organizer  FOREIGN KEY (organizer_id) REFERENCES members (member_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_events_venue      FOREIGN KEY (venue_id)     REFERENCES venues (venue_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    INDEX ix_events_dates (start_date, end_date),
    INDEX ix_events_status (status)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 5. CATEGORIES of reusable resources
-- ---------------------------------------------------------------------
CREATE TABLE categories (
    category_id    INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    category_name  VARCHAR(60)   NOT NULL,
    description    VARCHAR(255)  NULL,
    CONSTRAINT pk_categories     PRIMARY KEY (category_id),
    CONSTRAINT uq_category_name  UNIQUE (category_name)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 6. RESOURCES: the catalogue (a *type* of item, e.g. "Wireless Microphone").
--    single_use_cost  = money a department would otherwise spend per event
--                       (rental / disposable alternative)  -> cost avoided per reuse
--    waste_per_use_kg = disposable waste avoided every time the item is reused
-- ---------------------------------------------------------------------
CREATE TABLE resources (
    resource_id       INT UNSIGNED   NOT NULL AUTO_INCREMENT,
    category_id       INT UNSIGNED   NOT NULL,
    resource_name     VARCHAR(100)   NOT NULL,
    sku               VARCHAR(20)    NOT NULL,
    unit_value        DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
    single_use_cost   DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
    waste_per_use_kg  DECIMAL(8,3)   NOT NULL DEFAULT 0.000,
    description       VARCHAR(255)   NULL,
    CONSTRAINT pk_resources          PRIMARY KEY (resource_id),
    CONSTRAINT uq_resource_name      UNIQUE (resource_name),
    CONSTRAINT uq_resource_sku       UNIQUE (sku),
    CONSTRAINT ck_resource_value     CHECK (unit_value >= 0),
    CONSTRAINT ck_resource_single    CHECK (single_use_cost >= 0),
    CONSTRAINT ck_resource_waste     CHECK (waste_per_use_kg >= 0),
    CONSTRAINT fk_resources_category FOREIGN KEY (category_id) REFERENCES categories (category_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 7. RESOURCE_UNITS: individual physical items with an asset tag.
--    owner_dept_id    = department that contributed the unit to the shared pool.
--    storage_location = where this particular unit is kept; independent of the
--                       owner (pooled units are often kept in the Central Store).
--    asset_tag is an opaque label: no query derives anything from its text.
--    Live status (available / reserved / checked out / in maintenance) is NOT
--    stored: it is derived from allocations + maintenance in view v_unit_status.
-- ---------------------------------------------------------------------
CREATE TABLE resource_units (
    unit_id           INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    resource_id       INT UNSIGNED  NOT NULL,
    owner_dept_id     INT UNSIGNED  NOT NULL,
    asset_tag         VARCHAR(20)   NOT NULL,
    condition_state   ENUM('NEW','GOOD','FAIR','DAMAGED','RETIRED') NOT NULL DEFAULT 'GOOD',
    acquired_on       DATE          NOT NULL,
    storage_location  VARCHAR(80)   NOT NULL DEFAULT 'Central Store',
    notes             VARCHAR(255)  NULL,
    CONSTRAINT pk_resource_units  PRIMARY KEY (unit_id),
    CONSTRAINT uq_unit_asset_tag  UNIQUE (asset_tag),
    CONSTRAINT fk_units_resource  FOREIGN KEY (resource_id)   REFERENCES resources (resource_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_units_owner     FOREIGN KEY (owner_dept_id) REFERENCES departments (dept_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    INDEX ix_units_resource_condition (resource_id, condition_state)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 8. REQUESTS: an organiser asks the pool for resources for an event.
-- ---------------------------------------------------------------------
CREATE TABLE requests (
    request_id    INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    event_id      INT UNSIGNED  NOT NULL,
    requested_by  INT UNSIGNED  NOT NULL,
    request_date  DATE          NOT NULL DEFAULT (CURRENT_DATE),
    priority      ENUM('LOW','NORMAL','HIGH') NOT NULL DEFAULT 'NORMAL',
    status        ENUM('PENDING','APPROVED','REJECTED','FULFILLED','CANCELLED') NOT NULL DEFAULT 'PENDING',
    reviewed_by   INT UNSIGNED  NULL,
    reviewed_on   DATE          NULL,
    review_note   VARCHAR(255)  NULL,
    CONSTRAINT pk_requests          PRIMARY KEY (request_id),
    CONSTRAINT ck_request_reviewed  CHECK (status IN ('PENDING','CANCELLED') OR reviewed_by IS NOT NULL),
    CONSTRAINT ck_request_review_dt CHECK (reviewed_on IS NULL OR reviewed_on >= request_date),
    CONSTRAINT fk_requests_event     FOREIGN KEY (event_id)     REFERENCES events (event_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_requests_requester FOREIGN KEY (requested_by) REFERENCES members (member_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    -- RESTRICT (not CASCADE) because reviewed_by also appears in ck_request_reviewed
    CONSTRAINT fk_requests_reviewer  FOREIGN KEY (reviewed_by)  REFERENCES members (member_id)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    INDEX ix_requests_status (status)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 9. REQUEST_ITEMS: weak entity - which resource and how many, per request.
--    Composite primary key (request_id, resource_id).
-- ---------------------------------------------------------------------
CREATE TABLE request_items (
    request_id     INT UNSIGNED      NOT NULL,
    resource_id    INT UNSIGNED      NOT NULL,
    qty_requested  SMALLINT UNSIGNED NOT NULL,
    purpose        VARCHAR(150)      NULL,
    CONSTRAINT pk_request_items   PRIMARY KEY (request_id, resource_id),
    CONSTRAINT ck_item_qty        CHECK (qty_requested BETWEEN 1 AND 500),
    CONSTRAINT fk_items_request   FOREIGN KEY (request_id)  REFERENCES requests (request_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_items_resource  FOREIGN KEY (resource_id) REFERENCES resources (resource_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 10. ALLOCATIONS: a specific physical unit assigned to a request.
--     The resource type is NOT stored here: it is a fact about the unit
--     (unit_id -> resource_id) and is read through resource_units. Storing it
--     again would create the transitive dependency
--     allocation_id -> unit_id -> resource_id (a 3NF violation).
--     Lifecycle: RESERVED -> CHECKED_OUT -> RETURNED   (or RESERVED -> CANCELLED)
-- ---------------------------------------------------------------------
CREATE TABLE allocations (
    allocation_id     INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    request_id        INT UNSIGNED  NOT NULL,
    unit_id           INT UNSIGNED  NOT NULL,
    status            ENUM('RESERVED','CHECKED_OUT','RETURNED','CANCELLED') NOT NULL DEFAULT 'RESERVED',
    allocated_on      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    checked_out_on    DATETIME      NULL,
    returned_on       DATETIME      NULL,
    return_condition  ENUM('NEW','GOOD','FAIR','DAMAGED') NULL,
    return_notes      VARCHAR(255)  NULL,
    CONSTRAINT pk_allocations         PRIMARY KEY (allocation_id),
    CONSTRAINT uq_alloc_request_unit  UNIQUE (request_id, unit_id),
    CONSTRAINT ck_alloc_checkout      CHECK (status NOT IN ('CHECKED_OUT','RETURNED') OR checked_out_on IS NOT NULL),
    CONSTRAINT ck_alloc_returned      CHECK (status <> 'RETURNED' OR (returned_on IS NOT NULL AND return_condition IS NOT NULL)),
    CONSTRAINT ck_alloc_return_order  CHECK (returned_on IS NULL OR returned_on >= checked_out_on),
    CONSTRAINT fk_alloc_request       FOREIGN KEY (request_id) REFERENCES requests (request_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_alloc_unit          FOREIGN KEY (unit_id) REFERENCES resource_units (unit_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    INDEX ix_alloc_unit_status (unit_id, status),
    INDEX ix_alloc_status (status)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 11. MAINTENANCE: repair tickets for a unit. Opened automatically by a
--     trigger when a unit is returned DAMAGED, or manually by the storekeeper.
--     Which return (if any) raised a ticket is recorded in damage_reports,
--     not here, so this table has no nullable foreign key and no
--     maintenance_id -> allocation_id -> unit_id transitive dependency.
-- ---------------------------------------------------------------------
CREATE TABLE maintenance (
    maintenance_id  INT UNSIGNED   NOT NULL AUTO_INCREMENT,
    unit_id         INT UNSIGNED   NOT NULL,
    issue           VARCHAR(255)   NOT NULL,
    reported_on     DATE           NOT NULL DEFAULT (CURRENT_DATE),
    status          ENUM('OPEN','IN_PROGRESS','RESOLVED','WRITTEN_OFF') NOT NULL DEFAULT 'OPEN',
    repair_cost     DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
    resolved_on     DATE           NULL,
    CONSTRAINT pk_maintenance        PRIMARY KEY (maintenance_id),
    CONSTRAINT ck_maint_cost         CHECK (repair_cost >= 0),
    CONSTRAINT ck_maint_dates        CHECK (resolved_on IS NULL OR resolved_on >= reported_on),
    CONSTRAINT ck_maint_closed       CHECK (status IN ('OPEN','IN_PROGRESS') OR resolved_on IS NOT NULL),
    CONSTRAINT fk_maint_unit         FOREIGN KEY (unit_id)       REFERENCES resource_units (unit_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    INDEX ix_maint_status (status)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 12. DAMAGE_REPORTS: records that a damaged return raised a maintenance
--     ticket - an optional one-to-one relationship between allocations and
--     maintenance, stored as its own relation (no NULLs). Both columns are
--     candidate keys: one return raises at most one ticket and one ticket
--     comes from at most one return.
-- ---------------------------------------------------------------------
CREATE TABLE damage_reports (
    allocation_id   INT UNSIGNED  NOT NULL,
    maintenance_id  INT UNSIGNED  NOT NULL,
    CONSTRAINT pk_damage_reports        PRIMARY KEY (allocation_id),
    CONSTRAINT uq_damage_maintenance    UNIQUE (maintenance_id),
    CONSTRAINT fk_damage_allocation     FOREIGN KEY (allocation_id)  REFERENCES allocations (allocation_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_damage_maintenance    FOREIGN KEY (maintenance_id) REFERENCES maintenance (maintenance_id)
        ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 13. ACTIVITY_LOG: append-only audit trail written by triggers.
--     Deliberately has no foreign keys so history survives deletions; the
--     details text is a point-in-time snapshot, never queried as data.
-- ---------------------------------------------------------------------
CREATE TABLE activity_log (
    log_id       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    entity_type  VARCHAR(30)     NOT NULL,
    entity_id    INT UNSIGNED    NOT NULL,
    action       VARCHAR(40)     NOT NULL,
    details      VARCHAR(255)    NULL,
    logged_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_activity_log PRIMARY KEY (log_id),
    INDEX ix_log_time (logged_at)
) ENGINE = InnoDB;
