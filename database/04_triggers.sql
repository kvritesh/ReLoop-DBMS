-- =====================================================================
--  ReLoop - File 04: Triggers (business rules enforced INSIDE the database)
--
--  Historical seed data is bulk-loaded BEFORE these triggers are created;
--  from then on every live change made by the app passes through them.
--  Error code SQLSTATE '45000' = user-defined business-rule violation.
-- =====================================================================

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

DELIMITER $$

-- ---------------------------------------------------------------------
-- T1. Validate every new allocation:
--     * unit must belong to the requested resource type
--     * unit must not be damaged, retired or under maintenance
--     * request must be APPROVED and the allocation must start as RESERVED
--     * NO DOUBLE BOOKING: unit may not be reserved for another event whose
--       dates overlap, and may not be promised while it is physically
--       checked out (not yet returned) to anyone
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_allocations_before_insert
BEFORE INSERT ON allocations
FOR EACH ROW
BEGIN
    DECLARE v_unit_resource INT UNSIGNED;
    DECLARE v_condition     VARCHAR(10);
    DECLARE v_tag           VARCHAR(20);
    DECLARE v_req_status    VARCHAR(10);
    DECLARE v_start         DATE;
    DECLARE v_end           DATE;
    DECLARE v_msg           VARCHAR(255);

    SELECT resource_id, condition_state, asset_tag
      INTO v_unit_resource, v_condition, v_tag
      FROM resource_units WHERE unit_id = NEW.unit_id;

    IF v_unit_resource <> NEW.resource_id THEN
        SET v_msg = CONCAT('Unit ', v_tag, ' does not belong to the requested resource type');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    IF v_condition IN ('DAMAGED','RETIRED') THEN
        SET v_msg = CONCAT('Unit ', v_tag, ' is ', v_condition, ' and cannot be allocated');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    IF EXISTS (SELECT 1 FROM maintenance
                WHERE unit_id = NEW.unit_id AND status IN ('OPEN','IN_PROGRESS')) THEN
        SET v_msg = CONCAT('Unit ', v_tag, ' is under maintenance');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    SELECT rq.status, e.start_date, e.end_date
      INTO v_req_status, v_start, v_end
      FROM requests rq JOIN events e ON e.event_id = rq.event_id
     WHERE rq.request_id = NEW.request_id;

    IF v_req_status <> 'APPROVED' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only APPROVED requests can receive allocations';
    END IF;

    IF NEW.status <> 'RESERVED' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'A new allocation must start in RESERVED state';
    END IF;

    IF EXISTS (SELECT 1
                 FROM allocations a
                 JOIN requests rq2 ON rq2.request_id = a.request_id
                 JOIN events   e2  ON e2.event_id    = rq2.event_id
                WHERE a.unit_id = NEW.unit_id
                  AND (a.status = 'CHECKED_OUT'
                       OR (a.status = 'RESERVED'
                           AND e2.start_date <= v_end
                           AND e2.end_date   >= v_start))) THEN
        SET v_msg = CONCAT('Double booking blocked: unit ', v_tag,
                           ' is checked out or already reserved for overlapping dates');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;
END$$

-- T2. Audit every reservation.
CREATE TRIGGER trg_allocations_after_insert
AFTER INSERT ON allocations
FOR EACH ROW
BEGIN
    INSERT INTO activity_log (entity_type, entity_id, action, details)
    SELECT 'unit', NEW.unit_id, 'RESERVED',
           CONCAT(u.asset_tag, ' reserved for request #', NEW.request_id)
      FROM resource_units u WHERE u.unit_id = NEW.unit_id;
END$$

-- ---------------------------------------------------------------------
-- T3. Enforce the allocation state machine and stamp timestamps.
--     RESERVED -> CHECKED_OUT | CANCELLED,   CHECKED_OUT -> RETURNED
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_allocations_before_update
BEFORE UPDATE ON allocations
FOR EACH ROW
BEGIN
    DECLARE v_msg VARCHAR(255);

    IF NEW.status <> OLD.status THEN
        IF NOT ((OLD.status = 'RESERVED'    AND NEW.status IN ('CHECKED_OUT','CANCELLED'))
             OR (OLD.status = 'CHECKED_OUT' AND NEW.status = 'RETURNED')) THEN
            SET v_msg = CONCAT('Invalid allocation transition ', OLD.status, ' -> ', NEW.status);
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
        END IF;

        IF NEW.status = 'CHECKED_OUT' THEN
            IF EXISTS (SELECT 1 FROM allocations a
                        WHERE a.unit_id = NEW.unit_id
                          AND a.status = 'CHECKED_OUT'
                          AND a.allocation_id <> NEW.allocation_id) THEN
                SIGNAL SQLSTATE '45000'
                    SET MESSAGE_TEXT = 'Unit has not been returned from its previous event yet';
            END IF;
            IF EXISTS (SELECT 1 FROM maintenance m
                        WHERE m.unit_id = NEW.unit_id AND m.status IN ('OPEN','IN_PROGRESS')) THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unit is under maintenance';
            END IF;
            SET NEW.checked_out_on = COALESCE(NEW.checked_out_on, NOW());
        END IF;

        IF NEW.status = 'RETURNED' THEN
            IF NEW.return_condition IS NULL THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Return condition must be recorded';
            END IF;
            SET NEW.returned_on = COALESCE(NEW.returned_on, NOW());
        END IF;
    END IF;
END$$

-- ---------------------------------------------------------------------
-- T4. React to allocation changes:
--     * RETURNED -> copy the inspected condition to the unit; if DAMAGED,
--       automatically open a maintenance ticket; close the request
--       (FULFILLED) once nothing is outstanding.
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_allocations_after_update
AFTER UPDATE ON allocations
FOR EACH ROW
BEGIN
    DECLARE v_tag VARCHAR(20);

    IF NEW.status <> OLD.status THEN
        SELECT asset_tag INTO v_tag FROM resource_units WHERE unit_id = NEW.unit_id;

        IF NEW.status = 'CHECKED_OUT' THEN
            INSERT INTO activity_log (entity_type, entity_id, action, details)
            VALUES ('unit', NEW.unit_id, 'CHECKED_OUT',
                    CONCAT(v_tag, ' issued for request #', NEW.request_id));

        ELSEIF NEW.status = 'RETURNED' THEN
            UPDATE resource_units
               SET condition_state = NEW.return_condition
             WHERE unit_id = NEW.unit_id;

            INSERT INTO activity_log (entity_type, entity_id, action, details)
            VALUES ('unit', NEW.unit_id, 'RETURNED',
                    CONCAT(v_tag, ' returned in ', NEW.return_condition, ' condition'));

            IF NEW.return_condition = 'DAMAGED' THEN
                INSERT INTO maintenance (unit_id, allocation_id, issue, reported_on)
                VALUES (NEW.unit_id, NEW.allocation_id,
                        CONCAT('Returned damaged', IFNULL(CONCAT(': ', NEW.return_notes), '')),
                        CURRENT_DATE);
            END IF;

            IF NOT EXISTS (SELECT 1 FROM allocations
                            WHERE request_id = NEW.request_id
                              AND status IN ('RESERVED','CHECKED_OUT')) THEN
                UPDATE requests SET status = 'FULFILLED'
                 WHERE request_id = NEW.request_id AND status = 'APPROVED';
            END IF;

        ELSEIF NEW.status = 'CANCELLED' THEN
            INSERT INTO activity_log (entity_type, entity_id, action, details)
            VALUES ('unit', NEW.unit_id, 'RELEASED',
                    CONCAT(v_tag, ' reservation cancelled (request #', NEW.request_id, ')'));
        END IF;
    END IF;
END$$

-- T5a. A ticket linked to an allocation must be for that allocation's unit
--      (maintenance.unit_id is kept for manual tickets that have no allocation).
CREATE TRIGGER trg_maintenance_before_insert
BEFORE INSERT ON maintenance
FOR EACH ROW
BEGIN
    IF NEW.allocation_id IS NOT NULL AND NEW.unit_id <>
       (SELECT unit_id FROM allocations WHERE allocation_id = NEW.allocation_id) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Maintenance unit does not match the unit of the linked allocation';
    END IF;
END$$

-- T5. Audit new maintenance tickets.
CREATE TRIGGER trg_maintenance_after_insert
AFTER INSERT ON maintenance
FOR EACH ROW
BEGIN
    INSERT INTO activity_log (entity_type, entity_id, action, details)
    SELECT 'unit', NEW.unit_id, 'MAINTENANCE_OPENED',
           CONCAT(u.asset_tag, ': ', LEFT(NEW.issue, 200))
      FROM resource_units u WHERE u.unit_id = NEW.unit_id;
END$$

-- T6. Closed tickets cannot be reopened; closing stamps the date.
CREATE TRIGGER trg_maintenance_before_update
BEFORE UPDATE ON maintenance
FOR EACH ROW
BEGIN
    IF OLD.status IN ('RESOLVED','WRITTEN_OFF') AND NEW.status <> OLD.status THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'A closed maintenance ticket cannot be reopened';
    END IF;
    IF NEW.status IN ('RESOLVED','WRITTEN_OFF') AND OLD.status IN ('OPEN','IN_PROGRESS') THEN
        SET NEW.resolved_on = COALESCE(NEW.resolved_on, CURRENT_DATE);
    END IF;
END$$

-- T7. Repaired units come back as GOOD; written-off units are RETIRED.
CREATE TRIGGER trg_maintenance_after_update
AFTER UPDATE ON maintenance
FOR EACH ROW
BEGIN
    IF NEW.status <> OLD.status THEN
        IF NEW.status = 'RESOLVED' THEN
            UPDATE resource_units SET condition_state = 'GOOD'
             WHERE unit_id = NEW.unit_id AND condition_state = 'DAMAGED';
        ELSEIF NEW.status = 'WRITTEN_OFF' THEN
            UPDATE resource_units SET condition_state = 'RETIRED'
             WHERE unit_id = NEW.unit_id;
        END IF;
        INSERT INTO activity_log (entity_type, entity_id, action, details)
        SELECT 'unit', NEW.unit_id, CONCAT('MAINTENANCE_', NEW.status),
               CONCAT(u.asset_tag, ' ticket #', NEW.maintenance_id, ' -> ', NEW.status,
                      ' (cost Rs ', NEW.repair_cost, ')')
          FROM resource_units u WHERE u.unit_id = NEW.unit_id;
    END IF;
END$$

-- ---------------------------------------------------------------------
-- T8. Request state machine + review date stamping.
--     PENDING -> APPROVED | REJECTED | CANCELLED
--     APPROVED -> FULFILLED | CANCELLED,   REJECTED -> PENDING (resubmit)
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_requests_before_update
BEFORE UPDATE ON requests
FOR EACH ROW
BEGIN
    DECLARE v_msg VARCHAR(255);

    IF NEW.status <> OLD.status THEN
        IF NOT ((OLD.status = 'PENDING'  AND NEW.status IN ('APPROVED','REJECTED','CANCELLED'))
             OR (OLD.status = 'APPROVED' AND NEW.status IN ('FULFILLED','CANCELLED'))
             OR (OLD.status = 'REJECTED' AND NEW.status = 'PENDING')) THEN
            SET v_msg = CONCAT('Invalid request transition ', OLD.status, ' -> ', NEW.status);
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
        END IF;

        IF NEW.status IN ('APPROVED','REJECTED') THEN
            SET NEW.reviewed_on = COALESCE(NEW.reviewed_on, CURRENT_DATE);
        END IF;
        IF NEW.status = 'PENDING' THEN
            SET NEW.reviewed_by = NULL, NEW.reviewed_on = NULL;
        END IF;

        IF NEW.status = 'CANCELLED' AND EXISTS (SELECT 1 FROM allocations
                WHERE request_id = NEW.request_id AND status = 'CHECKED_OUT') THEN
            SIGNAL SQLSTATE '45000'
                SET MESSAGE_TEXT = 'Units are still checked out - record their return before cancelling';
        END IF;
    END IF;
END$$

-- T9. Cancelling a request releases its reservations; log every change.
CREATE TRIGGER trg_requests_after_update
AFTER UPDATE ON requests
FOR EACH ROW
BEGIN
    IF NEW.status <> OLD.status THEN
        IF NEW.status = 'CANCELLED' THEN
            UPDATE allocations SET status = 'CANCELLED'
             WHERE request_id = NEW.request_id AND status = 'RESERVED';
        END IF;
        INSERT INTO activity_log (entity_type, entity_id, action, details)
        VALUES ('request', NEW.request_id, CONCAT('REQUEST_', NEW.status),
                CONCAT('Request #', NEW.request_id, ' ', OLD.status, ' -> ', NEW.status));
    END IF;
END$$

-- T10. Cancelling an event cascades to its open requests (and, through T9,
--      releases every reserved unit back to the pool).
CREATE TRIGGER trg_events_after_update
AFTER UPDATE ON events
FOR EACH ROW
BEGIN
    IF NEW.status <> OLD.status THEN
        IF NEW.status = 'CANCELLED' THEN
            UPDATE requests SET status = 'CANCELLED'
             WHERE event_id = NEW.event_id AND status IN ('PENDING','APPROVED');
        END IF;
        INSERT INTO activity_log (entity_type, entity_id, action, details)
        VALUES ('event', NEW.event_id, CONCAT('EVENT_', NEW.status),
                CONCAT(NEW.title, ': ', OLD.status, ' -> ', NEW.status));
    END IF;
END$$

DELIMITER ;
