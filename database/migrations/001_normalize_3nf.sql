-- =====================================================================
--  ReLoop migration 001 - strict 3NF (run by scripts/migrate_3nf.py)
--
--  Converts a database built with the original schema to the normalized
--  schema WITHOUT losing data:
--    * allocations.resource_id removed   (derivable: unit_id -> resource_id)
--    * maintenance.allocation_id moved   into new relation damage_reports
--  The runner first proves both changes are lossless (every dropped value is
--  reproducible from the remaining tables) and takes no action otherwise.
--  Views, triggers and routines are re-created afterwards from files 03-05.
-- =====================================================================

-- 1. Drop dependent objects (re-created from 03/04/05 after the change)
DROP TRIGGER IF EXISTS trg_allocations_before_insert;
DROP TRIGGER IF EXISTS trg_allocations_after_insert;
DROP TRIGGER IF EXISTS trg_allocations_before_update;
DROP TRIGGER IF EXISTS trg_allocations_after_update;
DROP TRIGGER IF EXISTS trg_maintenance_before_insert;
DROP TRIGGER IF EXISTS trg_maintenance_after_insert;
DROP TRIGGER IF EXISTS trg_maintenance_before_update;
DROP TRIGGER IF EXISTS trg_maintenance_after_update;
DROP TRIGGER IF EXISTS trg_requests_before_update;
DROP TRIGGER IF EXISTS trg_requests_after_update;
DROP TRIGGER IF EXISTS trg_events_after_update;
DROP VIEW IF EXISTS v_department_impact, v_request_fulfilment, v_event_overview, v_resource_inventory, v_unit_status;
DROP PROCEDURE IF EXISTS sp_auto_allocate;
DROP FUNCTION IF EXISTS fn_available_units;

-- 2. New relation for the optional 1:1 "damaged return raised ticket" link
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

INSERT INTO damage_reports (allocation_id, maintenance_id)
SELECT allocation_id, maintenance_id FROM maintenance WHERE allocation_id IS NOT NULL;

-- 3. maintenance: remove the column that caused maintenance_id -> allocation_id -> unit_id
ALTER TABLE maintenance DROP FOREIGN KEY fk_maint_allocation;
ALTER TABLE maintenance DROP COLUMN allocation_id;

-- 4. allocations: remove resource_id (unit_id -> resource_id); reference requests directly
ALTER TABLE allocations DROP FOREIGN KEY fk_alloc_request_item;
-- (the runner drops the index MySQL created for that foreign key, if present)
ALTER TABLE allocations DROP COLUMN resource_id;
ALTER TABLE allocations
    ADD CONSTRAINT fk_alloc_request FOREIGN KEY (request_id) REFERENCES requests (request_id)
        ON UPDATE CASCADE ON DELETE CASCADE;

-- 5. Sample-data corrections that remove accidental dependencies (guarded: a
--    row is only changed if it still holds the original sample value)
--    a) host department is independent of the organiser's own department
UPDATE events e
  JOIN members cur ON cur.member_id = e.organizer_id AND cur.full_name = 'Neha Sharma'
  JOIN members nw  ON nw.full_name  = 'Vikram Singh'
   SET e.organizer_id = nw.member_id
 WHERE e.title = 'Blood Donation Drive';
UPDATE requests rq
  JOIN events  e   ON e.event_id   = rq.event_id AND e.title = 'Blood Donation Drive'
  JOIN members cur ON cur.member_id = rq.requested_by AND cur.full_name = 'Neha Sharma'
  JOIN members nw  ON nw.full_name  = 'Vikram Singh'
   SET rq.requested_by = nw.member_id;
UPDATE events e
  JOIN members cur ON cur.member_id = e.organizer_id AND cur.full_name = 'Neha Sharma'
  JOIN members nw  ON nw.full_name  = 'Siddharth Rao'
   SET e.organizer_id = nw.member_id
 WHERE e.title = 'Republic Day Celebration';
--    b) storage location is a fact about the unit, not about its owner
UPDATE resource_units u
  JOIN departments d ON d.dept_id = u.owner_dept_id
   SET u.storage_location = 'Central Store'
 WHERE u.unit_id % 5 = 0 AND d.dept_code NOT IN ('SAC','CULT')
   AND u.storage_location = CONCAT(d.dept_code, ' Store Room');
UPDATE resource_units u
  JOIN departments d ON d.dept_id = u.owner_dept_id
   SET u.storage_location = 'Student Centre Annex'
 WHERE u.unit_id % 9 = 0 AND d.dept_code IN ('SAC','CULT')
   AND u.storage_location = 'Central Store';
